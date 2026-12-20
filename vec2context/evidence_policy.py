"""Trusted-host evidence anchors, freshness and conservative conflict checks.

An unchanged file is a reproducibility signal, NOT proof of semantic truth.
Only a local operator binds an anchor. The model cannot choose paths or mint
anchors via MCP. All paths and content remain local; output is a status code.
"""

import argparse
import hashlib
import math
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import time
import tomllib
import sys

from .store import in_force, Draft, Vault, atomic, dump, unique_object
from .conflicts import claim
from .policy_config import option

_MAX_FILE = 1024 * 1024
_MAX_MANIFEST = 1024 * 1024
_MAX_ENTRIES = 2048
_NAME = "evidence-policy.json"
_ID = re.compile(r"[0-9a-f]{32}")
_HASH = re.compile(r"[0-9a-f]{64}")
_BLOCK = {".git", ".ssh", ".gnupg", ".aws", ".claude", ".codex", "node_modules", ".venv"}
_STALE = {"support_changed", "value_changed", "source_changed", "source_missing", "source_unavailable", "record_changed", "expired", "disputed", "inactive", "policy_unavailable"}


def should_block(state):
    return state in _STALE


def mode():
    return option("VEC_EVIDENCE_POLICY")


def note_hash(note):
    # Access counters and history do not change what was reviewed. Scope and
    # actual draft content do, even after manual edits that retain version.
    fields = set(Draft.model_fields) | {"id", "project", "user", "version"}
    return hashlib.sha256(dump(note.model_dump(include=fields)).encode()).hexdigest()


def _root(vault):
    root = Path(os.getenv("VEC_EVIDENCE_ROOT", vault.project))
    if not root.is_absolute() or not root.is_dir() or root.resolve() != root:
        raise ValueError("Evidence root must be a trusted absolute canonical directory")
    return root


def _path_parts(relative):
    if not isinstance(relative, str) or not relative or len(relative) > 512 or "\\" in relative or "\x00" in relative:
        raise ValueError("Invalid source path")
    path = PurePosixPath(relative)
    if path.is_absolute() or str(path) != relative or not path.parts or any(
        part in {".", ".."} | _BLOCK or part.casefold().startswith((".env", "id_rsa", "id_ed25519"))
        or part.casefold().endswith((".pem", ".key", ".p12", ".pfx")) for part in path.parts
    ):
        raise ValueError("Invalid or sensitive source path")
    return path.parts


def _signature(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _source_bytes(root, relative):
    """No symlinks, special files, traversal or reads beyond a fixed bound."""
    parts = _path_parts(relative)
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(root, flags | os.O_DIRECTORY)
    try:
        for part in parts[:-1]:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        leaf = os.open(parts[-1], flags, dir_fd=fd)
        try:
            info = os.fstat(leaf)
            if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_FILE:
                raise ValueError("Source must be a bounded regular file")
            chunks = []
            count = 0
            while chunk := os.read(leaf, 65536):
                count += len(chunk)
                if count > _MAX_FILE:
                    raise ValueError("Source too large")
                chunks.append(chunk)
            # Detect concurrent edits and path replacement during hashing.
            final = os.fstat(leaf)
            visible = os.stat(parts[-1], dir_fd=fd, follow_symlinks=False)
            if _signature(info) != _signature(final) or _signature(final) != _signature(visible):
                raise ValueError("Source changed while being checked")
            return b"".join(chunks)
        finally:
            os.close(leaf)
    finally:
        os.close(fd)



def source_hash(root, relative):
    return hashlib.sha256(_source_bytes(root, relative)).hexdigest()


def _selector_parts(selector):
    # RFC 6901 JSON Pointer, also used to traverse TOML tables. No wildcards,
    # expressions, environment expansion or executable selectors.
    if not isinstance(selector, str) or not selector.startswith("/") or len(selector) > 256:
        raise ValueError("Use a bounded JSON Pointer")
    parts = selector[1:].split("/")
    if len(parts) > 12 or any(re.search(r"~(?![01])", part) for part in parts):
        raise ValueError("Invalid selector")
    decoded = [part.replace("~1", "/").replace("~0", "~") for part in parts]
    if any(re.search(r"(?i)password|passwd|secret|token|credential|api.?key|private.?key", part) for part in decoded):
        raise ValueError("Do not anchor secrets")
    return decoded


def _scalar_hash(value):
    if type(value) not in {bool, int, float, str, type(None)}:
        raise ValueError("Only scalar values are supported")
    if type(value) is float and not math.isfinite(value) or isinstance(value, str) and len(value) > 512:
        raise ValueError("Invalid scalar")
    from .store import screen

    screen(value)
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _selected_hash(raw, selector, format):
    if format == "json":
        value = json.loads(raw, object_pairs_hook=unique_object)
    elif format == "toml":
        value = tomllib.loads(raw.decode("utf-8"))
    else:
        raise ValueError("Unsupported source format")
    for part in _selector_parts(selector):
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and re.fullmatch(r"0|[1-9][0-9]{0,8}", part) and int(part) < len(value):
            value = value[int(part)]
        else:
            raise ValueError("Selected value unavailable")
    return _scalar_hash(value)


def _load(vault):
    path = vault.root / _NAME
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return {}
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_size > _MAX_MANIFEST):
            raise ValueError("Unsafe evidence manifest")
        raw = stream.read(_MAX_MANIFEST + 1)
    if len(raw) > _MAX_MANIFEST:
        raise ValueError("Oversized evidence manifest")
    entries = json.loads(raw, object_pairs_hook=unique_object)
    if not isinstance(entries, dict) or len(entries) > _MAX_ENTRIES:
        raise ValueError("Invalid evidence manifest")
    for key, row in entries.items():
        if (not _ID.fullmatch(key) or not isinstance(row, dict)
                or ("commit" in row and (not isinstance(row["commit"], str)
                    or not re.fullmatch("[a-f0-9]{40}(?:[a-f0-9]{24})?", row["commit"])))
                or set(row) not in ({"note", "path", "source", "root", "expires", "commit"},
                                    {"note", "path", "source", "root", "expires"},
                                    {"note", "path", "source", "root", "expires", "format", "selector"})
                or not all(isinstance(row[k], str) for k in ("note", "path", "source", "root"))
                or not _HASH.fullmatch(row["note"]) or not _HASH.fullmatch(row["source"])
                or type(row["expires"]) is not int or row["expires"] <= 0):
            raise ValueError("Invalid evidence manifest entry")
        _path_parts(row["path"])
        if "selector" in row:
            _selector_parts(row["selector"])
            if row["format"] not in ("json", "toml"):
                raise ValueError("Invalid source format")
    return entries


def _committed_hash(root, relative, commit):
    """Operator-only provenance check. No revision expressions or lazy fetch."""
    if not isinstance(commit, str) or not re.fullmatch("[a-f0-9]{40}(?:[a-f0-9]{24})?", commit):
        raise ValueError("Full local commit ID required")
    raw = _source_bytes(root, relative)

    def git(*args):
        try:
            return subprocess.check_output(
                ["git", "--no-replace-objects", "--literal-pathspecs", *args],
                cwd=root, timeout=5, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                env={"PATH": os.defpath, "GIT_ALLOW_PROTOCOL": "", "GIT_NO_LAZY_FETCH": "1",
                     "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull},
            )
        except (OSError, subprocess.SubprocessError):
            raise ValueError("Local commit unavailable") from None

    if git("cat-file", "-t", commit) != b"commit\n":
        raise ValueError("Expected a commit")
    entry = git("ls-tree", "-z", commit, "--", relative)
    algo = "sha256" if len(commit) == 64 else "sha1"
    blob = hashlib.new(algo, b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if entry not in [mode + b" blob " + blob.encode() + b"\t" + os.fsencode(relative) + b"\0"
                     for mode in (b"100644", b"100755")]:
        raise ValueError("File does not match the reviewed commit")
    return hashlib.sha256(raw).hexdigest()


def bind(vault, key, relative, *, ttl=7 * 86400, now=None, selector=None, format="json", expected=None, commit=None):
    """Trusted local operator only, under vault lock. No automatic validation upgrade."""
    if not _ID.fullmatch(key) or type(ttl) is not int or not 1 <= ttl <= 365 * 86400:
        raise ValueError("Invalid ID or validity period")
    note = vault.docs.get(key)
    if note is None or not in_force(note) or note.validation == "hypothesis":
        raise ValueError("Only an active reviewed record can be anchored")
    root = _root(vault)
    parts = _path_parts(relative)
    if root.joinpath(*parts).is_relative_to(vault.root.resolve()):
        raise ValueError("Do not anchor private vault data")
    entries = _load(vault)
    current = int(time.time()) if now is None else now
    if commit is not None:
        if selector is not None:
            raise ValueError("Choose file commit or scalar evidence")
        source = _committed_hash(root, relative, commit)
        kind = dict(commit=commit)
    elif selector is None:
        source = source_hash(root, relative)
        kind = {}
    else:
        source = _selected_hash(_source_bytes(root, relative), selector, format)
        if source != _scalar_hash(expected):
            raise ValueError("Reviewed expected value does not match the current source")
        kind = dict(selector=selector, format=format)
    entries[key] = dict(note=note_hash(note), path=relative, source=source,
                        root=str(root), expires=current + ttl, **kind)
    if len(entries) > _MAX_ENTRIES or len(dump(entries).encode()) > _MAX_MANIFEST:
        raise ValueError("Evidence manifest is full")
    atomic(vault.root / _NAME, dump(entries))


def unbind(vault, key):
    entries = _load(vault)
    if key in entries:
        del entries[key]
        atomic(vault.root / _NAME, dump(entries))


def _disputed(notes, candidates):
    """Only compare explicit compatible claims, not arbitrary similar prose."""
    selected = {note.id: claim(note) for note in candidates}
    scopes = {value[0] for value in selected.values() if value is not None}
    values = {scope: set() for scope in scopes}
    if scopes:
        for note in notes:
            value = claim(note) if note.confidence >= 0.5 and in_force(note) else None
            if value and value[0] in values:
                values[value[0]].add(value[1])
    return {key for key, value in selected.items() if value and len(values[value[0]]) > 1}


class Review:
    """One bounded check per source per retrieval operation, not a stale cache."""

    def __init__(self, vault, candidates, *, now=None):
        self.vault = vault
        self.now = int(time.time()) if now is None else now
        self.source_checks = {}
        self.digests = {}
        self.source_data = {}
        self.cached_bytes = 0
        self.entries = None
        self.root = None
        candidates = list(candidates)
        self.strict = mode() == "strict"
        if self.strict:
            refs = {key for d in candidates if d.level == 4 for key in d.relations}
            candidates.extend(vault._read(key) for key in refs if key in vault.docs)
        self.disputed = _disputed(vault._records(), candidates)
        try:
            self.entries = _load(vault)
            if self.entries:
                self.root = _root(vault)
        except (OSError, ValueError, TypeError):
            self.entries = None

    def state(self, note):
        if not in_force(note) or note.validation == "hypothesis":
            return "inactive"
        if note.id in self.disputed:
            return "disputed"
        if self.entries is None:
            return "policy_unavailable"
        if note.level == 4 and self.strict:
            if not skill_groups(self.vault, set(note.relations), review=self):
                return "support_changed"
        anchor = self.entries.get(note.id)
        if anchor is None:
            if note.conflicts:
                return "review_requested"
            return "inferred" if note.validation == "inference" else "unanchored"
        if anchor["note"] != note_hash(note) or anchor["root"] != str(self.root):
            return "record_changed"
        if self.now >= anchor["expires"]:
            return "expired"
        path = anchor["path"]
        selector = anchor.get("selector")
        cache_key = (path, selector, anchor.get("format"))
        if cache_key not in self.source_checks:
            try:
                if path in self.source_data:
                    raw = self.source_data[path]
                else:
                    raw = _source_bytes(self.root, path)
                    if self.cached_bytes + len(raw) <= 4 * _MAX_FILE:
                        self.source_data[path] = raw
                        self.cached_bytes += len(raw)
                if path not in self.digests or path not in self.source_data:
                    self.digests[path] = hashlib.sha256(raw).hexdigest()
                self.source_checks[cache_key] = (self.digests[path] if selector is None
                                                 else _selected_hash(raw, selector, anchor["format"]))
            except FileNotFoundError:
                self.source_checks[cache_key] = "source_missing"
            except (OSError, ValueError, RecursionError):
                self.source_checks[cache_key] = "source_unavailable"
        actual = self.source_checks[cache_key]
        if actual in {"source_missing", "source_unavailable"}:
            return actual
        if actual != anchor["source"]:
            return "value_changed" if selector is not None else "source_changed"
        # A rejected attempted write is a review signal, not an actual live
        # contradiction; it must not suppress a valid critical rule.
        if note.conflicts:
            return "review_requested"
        return "value_matches" if selector is not None else "source_matches"


def skill_groups(vault, ids=None, *, review=None):
    """Discover by tag or revalidate the entire requested set of dependencies."""
    notes = vault._records() if ids is None else (vault._read(k) for k in ids if k in vault.docs)
    buckets = {}
    for note in notes:
        if (note.level in (2, 3) and note.validation == "verified"
                and in_force(note) and note.confidence >= 0.7):
            for tag in set(note.tags):
                buckets.setdefault(tag, []).append(note)
    groups = {tag: group for tag, group in buckets.items()
              if len({d.source for d in group}) >= 2
              and (ids is None or len(group) == len(ids))}
    if not groups or mode() != "strict":
        return {tag: sorted(group, key=lambda d: -d.uses) for tag, group in groups.items()}

    candidates = {d.id: d for group in groups.values() for d in group}
    review = review or Review(vault, candidates.values())
    valid = {d.id for d in candidates.values()
             if review.state(d) in {"source_matches", "value_matches"}}
    if ids is not None and valid != ids:
        return {}
    result = {}
    for tag, group in groups.items():
        ranked = sorted((d for d in group if d.id in valid), key=lambda d: -d.uses)
        # Reserve diversity before the eight-item discovery limit.
        labels, hashes = set(), set()
        selected, rest = [], []
        for d in ranked:
            digest = review.digests[review.entries[d.id]["path"]]
            novel = ((len(labels) < 2 and d.source not in labels)
                     or (len(hashes) < 2 and digest not in hashes))
            (selected if novel else rest).append(d)
            labels.add(d.source)
            hashes.add(digest)
        if len(labels) >= 2 and len(hashes) >= 2:
            result[tag] = selected + rest if len(ranked) > 8 else ranked
    return result


def review_rows(vault, rows, budget, policy):
    """Annotate before accounting; strict mode returns handles for known stale data.

    Unanchored data stays visibly unverified, preserving the ability to recall
    user preferences. Historical memory_evidence is intentionally unaffected.
    """
    from .retrieval import tokens

    if policy == "off" or not rows:
        return rows, "", False
    notes = [vault.docs[row["id"]] for row in rows if row.get("id") in vault.docs]
    review = Review(vault, notes)
    out = []
    blocked = omitted = 0
    visible = set()
    for row in rows:
        if policy == "strict" and row.get("via") and row["via"] not in visible:
            omitted += 1
            continue
        note = vault.docs.get(row.get("id"))
        if note is None:
            omitted += 1
            continue
        state = review.state(note)
        candidate = dict(row, review=state, validation=note.validation)
        handle = dict(id=note.id, level=note.level, version=note.version, review=state)
        if policy == "strict" and state in _STALE:
            candidate = handle
            blocked += 1
        if budget is not None and tokens(dump(out + [candidate])) > budget:
            candidate = handle
        if budget is not None and tokens(dump(out + [candidate])) > budget:
            omitted += 1
            continue
        if candidate == handle and ("content" in row or "summary" in row) and not (policy == "strict" and state in _STALE):
            omitted += 1
        out.append(candidate)
        if "content" in candidate or "summary" in candidate:
            visible.add(note.id)
    suffix = "; revisión de fuentes no certifica veracidad"
    if blocked or omitted:
        suffix += f"; {blocked} retenidas, {omitted} incompletas; revise evidencia"
    return out, suffix, bool(blocked or omitted)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("bind", help="Bind a manually reviewed record to a local source")
    p.add_argument("id")
    p.add_argument("path")
    p.add_argument("--ttl", type=int, default=7 * 86400)
    p = sub.add_parser("bind-commit", help="Verify file bytes against a full local Git commit ID")
    p.add_argument("id")
    p.add_argument("path")
    p.add_argument("commit")
    p.add_argument("--ttl", type=int, default=7 * 86400)
    p = sub.add_parser("bind-value", help="Compare a reviewed scalar supplied as JSON on stdin")
    p.add_argument("id")
    p.add_argument("path")
    p.add_argument("selector")
    p.add_argument("--format", choices=["json", "toml"], default="json")
    p.add_argument("--ttl", type=int, default=7 * 86400)
    p = sub.add_parser("unbind")
    p.add_argument("id")
    p = sub.add_parser("status")
    p.add_argument("id")
    args = parser.parse_args()
    with Vault().open(index=False) as vault:
        if args.action in ("bind", "bind-commit"):
            bind(vault, args.id, args.path, ttl=args.ttl, commit=getattr(args, "commit", None))
            print("Evidence anchor recorded; no truth or permission granted.")
        elif args.action == "bind-value":
            raw = sys.stdin.buffer.read(4097)
            if len(raw) > 4096:
                raise ValueError("Expected scalar too large")
            bind(vault, args.id, args.path, ttl=args.ttl, selector=args.selector,
                 format=args.format, expected=json.loads(raw))
            print("Evidence value anchored; no truth or permission granted.")
        elif args.action == "unbind":
            unbind(vault, args.id)
            print("Evidence anchor removed.")
        else:
            note = vault.docs[args.id]
            print(Review(vault, [note]).state(note))


if __name__ == "__main__":
    main()
