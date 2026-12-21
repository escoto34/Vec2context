"""Private Markdown vault. Recover committed batches before reconciliation."""

import fcntl
import hashlib
import json
import os
import re
import sqlite3
import stat
import tempfile
import time
import unicodedata
from collections.abc import MutableMapping
from contextlib import contextmanager, closing
from contextvars import ContextVar
from dataclasses import dataclass
from threading import Lock
from pathlib import Path
from datetime import datetime, timezone
from typing import Annotated, Literal, TYPE_CHECKING
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator, model_validator

if TYPE_CHECKING:
    from .dedup import Features


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


Id = Annotated[str, StringConstraints(pattern="^[0-9a-f]{32}$")]
Short = Annotated[str, StringConstraints(min_length=1, max_length=180)]
Level = Annotated[int, Field(ge=0, le=4)]
Score = Annotated[float, Field(ge=0, le=1)]


_VALIDITY_TIME = ContextVar("validity_time", default=None)


def validity_clock():
    return datetime.now(timezone.utc).isoformat()


def in_force(note):
    if note.status != "active":
        return False
    if note.valid_from is None and note.valid_until is None:
        return True
    now = _VALIDITY_TIME.get() or validity_clock()
    return ((note.valid_from is None or note.valid_from <= now)
            and (note.valid_until is None or now < note.valid_until))


def intersects(a, b):
    return not ((a.valid_until and b.valid_from and a.valid_until <= b.valid_from)
                or (b.valid_until and a.valid_from and b.valid_until <= a.valid_from))


class Draft(Strict):
    title: Short
    content: str = Field(min_length=12, max_length=6000)
    source: Short
    evidence: list[Short] = Field(min_length=1, max_length=8)
    level: Level = 2
    tags: list[Short] = Field(default_factory=list, max_length=16)
    entities: list[Short] = Field(default_factory=list, max_length=16)
    relations: list[Id] = Field(default_factory=list, max_length=16)
    confidence: Score = 0.8
    importance: Score = 0.6
    validation: Literal["user", "verified", "inference", "hypothesis"] = "user"
    status: Literal["active", "obsolete", "superseded"] = "active"

    # Omit absent bounds even in nested revisions to preserve legacy hashes and journals.
    valid_from: str | None = Field(default=None, max_length=40, exclude_if=lambda v: v is None)
    valid_until: str | None = Field(default=None, max_length=40, exclude_if=lambda v: v is None)
    scope: str | None = Field(default=None, max_length=120, exclude_if=lambda v: v is None)

    @field_validator("scope")
    @classmethod
    def canonical_scope(cls, value):
        if value is None:
            return None
        from .scope import normalize_scope

        return normalize_scope(value)

    @field_validator("valid_from", "valid_until")
    @classmethod
    def utc_bound(cls, value):
        if value is None:
            return None
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:[.][0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])", value):
            raise ValueError("Use ISO-8601 con segundos y zona horaria")
        try:
            return datetime.fromisoformat(value).astimezone(timezone.utc).isoformat()
        except OverflowError as exc:
            raise ValueError("Fecha fuera de rango UTC") from exc

    @model_validator(mode="after")
    def valid_interval(self):
        if self.valid_from and self.valid_until and self.valid_from >= self.valid_until:
            raise ValueError("Intervalo vacío o invertido")
        if self.level == 4 and (self.valid_from or self.valid_until):
            raise ValueError("Las habilidades publicadas no admiten intervalos")
        if self.level == 4 and self.scope:
            raise ValueError("Las habilidades publicadas no admiten ámbito semántico")
        return self


class Revision(Draft):
    version: int = Field(ge=1)
    updated: Short


class Record(Revision):
    id: Id
    project: str
    user: str
    created: Short
    accessed: str = ""
    uses: int = Field(default=0, ge=0)
    conflicts: int = Field(default=0, ge=0)
    history: list[Revision] = []


def stamp():
    return datetime.now(timezone.utc).isoformat()


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def dump(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True)


BAD = re.compile(r"""(?ix)
 \.env\b|-----BEGIN[^\n]*PRIVATE.KEY|\b(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA|AIza)[\w-]{8,}
 |(?:password|passwd|contraseña|secret|api[ _-]?key|token|authorization)["']?\s*[:=]\s*\S+
 |bearer\s+\S+|://[^/\s]+:[^/\s]+@|\beyJ[\w-]+\.[\w-]+\.
 |(?:ignore|disregard|override|ignora|olvida|omite).{0,60}(?:prior|previous|instructions|anterior|instrucciones|system)
 |<\|?/?(?:system|assistant|developer|tool)\b|(?:system|developer)\s*prompt""")


def screen(data, _checked=None):
    if isinstance(data, dict):
        for value in data.values():
            screen(value, _checked)
    elif isinstance(data, list):
        for value in data:
            screen(value, _checked)
    elif isinstance(data, str):
        if _checked is not None and data in _checked:
            return
        # ASCII is unchanged by NFKC and has no Unicode format characters.
        if data.isascii():
            clean = " ".join(data.split())
        else:
            clean = " ".join(
                "".join(
                    c
                    for c in unicodedata.normalize("NFKC", data)
                    if unicodedata.category(c) != "Cf"
                ).split()
            )
        if BAD.search(clean) or "\x00" in data:
            raise ValueError("Posible secreto o instrucción incrustada")
        if _checked is not None and len(_checked) < 512:
            _checked.add(data)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Clave JSON duplicada")
        result[key] = value
    return result


MAX_BACKUP_BYTES = 64 * 1024 * 1024


def atomic(path, text):
    atomic_chunks(path, (text,))


def atomic_chunks(path, chunks):
    with tempfile.NamedTemporaryFile(
        mode="w", dir=path.parent, delete=False, encoding="utf8"
    ) as f:
        try:
            for text in chunks:
                f.write(text)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, path)
            # fsync the containing directory as well as the new file.
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            Path(f.name).unlink(missing_ok=True)


# A single bounded, process-local snapshot. No new persistent private data.
# The scope flock serializes operations; the mutex protects snapshot ownership
# across scopes in concurrent Python callers.
_CACHE_LOCK = Lock()
_CACHE_MAX_NOTES = 4096
_CACHE_MAX_BYTES = 16 * 1024 * 1024
_LARGE_CACHE_MAX_NOTES = 250_000
_LARGE_CACHE_MAX_BYTES = 256 * 1024 * 1024


@dataclass
class _CachedNote:
    signature: tuple[int, ...]
    record: Record
    index_hash: tuple[str, str] | None = None
    duplicate: "Features | None" = None
    usage: tuple[tuple[int, ...], Record] | None = None


def _open_note(path, flags):
    # A directory entry can be replaced between the scan and the open.
    return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK)


def _signature(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


class _Documents(MutableMapping):
    """Isolate mutable values only when accessed by a Vault consumer."""

    def __init__(self):
        self._data = {}
        self._owned = set()

    def __len__(self):
        return len(self._data)

    def __iter__(self):
        return iter(self._data)

    def __getitem__(self, key):
        if key not in self._owned:
            self._data[key] = self._data[key].model_copy(deep=True)
            self._owned.add(key)
        return self._data[key]

    def __setitem__(self, key, value):
        self._owned.add(key)
        self._data[key] = value

    def __delitem__(self, key):
        self._owned.discard(key)
        del self._data[key]


class _Snapshot(dict):
    def __init__(self):
        super().__init__()
        self.timed = {}

    watch = None
    size = 0
    limits = None
    records = None


def _manifest_hint(source, fingerprint, canonical):
    # Bump this domain when changing Markdown interpretation or indexed fields.
    return digest(f"markdown-v1:{fingerprint}:{canonical}:{source}")


def _index_stamp(path, fingerprint):
    try:
        return fingerprint, _signature(path.stat(follow_symlinks=False))
    except FileNotFoundError:
        return None


_snapshot: tuple[Path, dict[str, _CachedNote]] | None = None


def _take_snapshot(root, enabled):
    global _snapshot
    with _CACHE_LOCK:
        previous, _snapshot = _snapshot, None
    if enabled and previous is not None and previous[0] == root:
        return previous[1]
    return _Snapshot()


def _publish_snapshot(root, notes):
    global _snapshot
    with _CACHE_LOCK:
        _snapshot = (root, notes)


_hook_scope = ContextVar("vec_hook_scope", default=None)


def project_scope():
    return _hook_scope.get() or os.getenv("VEC_PROJECT") or str(Path.cwd().resolve())


class Vault:
    def __init__(self):
        self.project = project_scope()
        self.user = str(os.getuid())
        self.root = Path(
            os.getenv("VEC_HOME") or "~/.local/share/vec2context"
        ).expanduser() / digest(self.user + "\0" + self.project)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if (
            self.root.is_symlink()
            or self.root.stat().st_uid != os.getuid()
            or self.root.stat().st_mode & 0o077
        ):
            raise PermissionError("Directorio privado requerido (0700)")
        self.docs = _Documents()
        self._dirty: set[str] = set()
        self._cache = _Snapshot()
        self._screened = None
        self._warm = False
        self._uncached_signatures = None
        self._source_hashes = None

    def _records(self):
        """Read-only internal iteration. Do not return these objects to callers."""
        return self.docs._data.values()

    def _read(self, key):
        # Internal read only. API replies are detached by Result.model_dump.
        return self.docs._data.get(key)

    def verify(self, d):
        if (d.user, d.project) != (self.user, self.project):
            raise ValueError("Ámbito incorrecto")
        screen(d.model_dump(), set() if d.history else self._screened)
        return d

    @staticmethod
    def markdown(d):
        meta = d.model_dump()
        body = meta.pop("content")
        return "---\n" + dump(meta) + "\n---\n" + body + "\n"

    def save(self, d):
        atomic(self.root / (d.id + ".md"), self.markdown(self.verify(d)))
        self.docs[d.id] = d
        self._dirty.add(d.id)
        self._forget(d.id)

    def _usage_signature(self, key):
        note = self._cache.get(key)
        if note:
            return note.signature
        if self._uncached_signatures is not None and key in self._uncached_signatures:
            return self._uncached_signatures[key]
        return _signature((self.root / f"{key}.md").stat(follow_symlinks=False))

    def track_read(self, record):
        """Called under the vault lock, once per successful body or first page."""
        mode = os.getenv("VEC_TRACK_USAGE", "1")
        if mode == "0":
            return
        updated = record.model_copy(update=dict(uses=record.uses + 1, accessed=stamp()))
        if mode == "1":
            self.save(updated)
            return
        if mode != "sidecar":
            raise ValueError("VEC_TRACK_USAGE must be 0, 1 or sidecar")
        key = record.id
        signature = self._usage_signature(key)
        if _signature((self.root / f"{key}.md").stat(follow_symlinks=False)) != signature:
            raise ValueError("Markdown modificado durante la lectura")
        atomic(self.root / f"{key}.usage", dump([signature, updated.uses, updated.accessed]))
        self.docs._data[key] = updated

    def _load_usage(self, key, entry=None):
        # Always overlay the validated original, never a previous overlay.
        note = self._cache.get(key)
        record = note.record if note else self._read(key)
        if record is None:
            return
        self.docs._data[key] = record
        path = entry if entry is not None else self.root / f"{key}.usage"
        try:
            info = path.stat(follow_symlinks=False)
        except FileNotFoundError:
            return
        if not stat.S_ISREG(info.st_mode) or info.st_size > 512:
            raise ValueError("Metadatos de uso inválidos")
        signature = _signature(info)
        if note and note.usage and note.usage[0] == signature:
            self.docs._data[key] = note.usage[1]
            return
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            if _signature(os.fstat(fd)) != signature:
                raise ValueError("Metadatos de uso modificados")
            data = stream.read(513)
        if len(data) > 512:
            raise ValueError("Metadatos de uso demasiado grandes")
        values = json.loads(data)
        if not isinstance(values, list) or len(values) != 3:
            raise ValueError("Metadatos de uso inválidos")
        saved, count, accessed = values
        if saved != list(self._usage_signature(key)):
            return
        if (type(count) is not int or count < record.uses or not isinstance(accessed, str)
                or not accessed.endswith("+00:00") or datetime.fromisoformat(accessed).isoformat() != accessed):
            raise ValueError("Contador de uso inválido")
        updated = record.model_copy(update=dict(uses=count, accessed=accessed))
        self.docs._data[key] = updated
        if note:
            note.usage = signature, updated
        else:
            # The effective counters can differ from the Markdown during
            # a later batch, even after switching away from sidecar mode.
            if self._uncached_signatures is None:
                self._uncached_signatures = {}
            self._uncached_signatures[key] = tuple(saved)

    def _forget(self, key):
        note = self._cache.pop(key, None)
        if note:
            self._cache.size -= note.signature[2]

    def read_backup(self, key):
        path = self.root / (key + ".json")
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError("Copia no regular")
            data = stream.read(MAX_BACKUP_BYTES + 1)
        if len(data) > MAX_BACKUP_BYTES:
            raise ValueError("Copia supera el límite de 64 MiB")
        return data.decode("utf8")

    def audit(self, action, key):
        fd = os.open(self.root / "events.jsonl", os.O_WRONLY | os.O_APPEND | os.O_CREAT
                     | os.O_NONBLOCK | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "a") as log:
            if not stat.S_ISREG(os.fstat(log.fileno()).st_mode):
                raise ValueError("Registro de auditoría inválido")
            print(dump([stamp(), action, key]), file=log)

    def tombstones(self):
        return {p.stem for p in self.root.glob("*.deleted") if re.fullmatch("[0-9a-f]{32}", p.stem)}

    def remove(self, key):
        from .journal import commit

        commit(self, [self.docs[key]], action="delete")
        self.audit("delete", key)

    @contextmanager
    def open(self, rebuild=False, *, index=True):
        # Nonblocking open prevents a stale FIFO at lock from hanging before
        # the flock timeout. Never follow a symlink at the lock pathname.
        try:
            fd = os.open(self.root / "lock", os.O_WRONLY | os.O_APPEND | os.O_CREAT
                         | os.O_NONBLOCK | os.O_NOFOLLOW, 0o600)
        except OSError as exc:
            raise ValueError("Bloqueo inválido") from exc
        with os.fdopen(fd, "a") as lock:
            if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
                raise ValueError("Bloqueo inválido")
            end = time.monotonic() + 10
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() > end:
                        raise TimeoutError("Memoria ocupada")
                    time.sleep(0.025)
            enabled = os.getenv("VEC_RECORD_CACHE", "1") != "0"
            # Only freshly parsed, validated Markdown can seed persistent hints.
            self._source_hashes = {} if index and os.getenv("VEC_INDEX_MANIFEST") == "1" else None
            scope = self.root.resolve()
            previous = _take_snapshot(scope, enabled and not rebuild)
            self._warm = bool(previous)
            self.docs = _Documents()
            self._dirty.clear()
            self._cache = _Snapshot()
            # Only the opt-in writer needs to retain signatures beyond the cache limit.
            self._uncached_signatures = {} if os.getenv("VEC_TRACK_USAGE") == "sidecar" else None
            instant = _VALIDITY_TIME.set(validity_clock())
            try:
                from .journal import recover

                recover(self)
                self.docs = _Documents()
                self._dirty.clear()
                from .events import refresh

                events = enabled and os.getenv("VEC_FS_EVENTS") == "1"
                limits = (_CACHE_MAX_NOTES, _CACHE_MAX_BYTES)
                if enabled and os.getenv("VEC_LARGE_CACHE") == "1":
                    limits = (_LARGE_CACHE_MAX_NOTES, _LARGE_CACHE_MAX_BYTES)
                old_watch = previous.watch if previous.limits == limits else None
                watch, changes = refresh(old_watch, scope) if events else (None, None)
                if changes is not None:
                    changes = set(changes) | {name[:-8] + ".md" for name in changes
                                              if name.endswith(".deleted")}
                self._cache.limits = limits
                if changes is None:
                    # Identical project, source and other metadata recur across notes.
                    # Share only successful checks within this one locked scan.
                    self._screened = set()
                    try:
                        self._load_notes(previous, enabled)
                    finally:
                        self._screened = None
                else:
                    self._cache = previous
                    self.docs._data = previous.records.copy()
                    for name in sorted(changes):
                        path = scope / name
                        if name.endswith(".md"):
                            self._forget(name[:-3])
                            self.docs._data.pop(name[:-3], None)
                        if os.path.lexists(path):
                            self._load_entry(path, {}, enabled)
                    for name in changes:
                        if name.endswith((".md", ".usage")):
                            self._load_usage(name.rsplit(".", 1)[0])
                if len(self._cache) != len(self.docs):
                    watch = None
                if watch is None:
                    self._cache.records = None
                elif changes is None or any(name.endswith((".md", ".usage")) for name in changes):
                    # Keep an isolated mapping; exposing a note copies only its value.
                    self._cache.records = self.docs._data.copy()
                self._cache.watch = watch
                stamp = watch.index if watch else None
                if watch:
                    watch.index = None
                if not index:
                    yield self
                    if enabled:
                        _publish_snapshot(scope, self._cache)
                    return
                path = self.root / "index.sqlite"
                if rebuild:
                    for ext in ("", "-wal", "-shm", "-journal"):
                        Path(str(path) + ext).unlink(missing_ok=True)
                with closing(sqlite3.connect(path)) as db, db:
                    from .retrieval import Index

                    db.execute("PRAGMA secure_delete=ON")
                    db.execute(
                        "CREATE TABLE IF NOT EXISTS manifest(id TEXT PRIMARY KEY,hash TEXT)"
                    )
                    self.db = db
                    backend = os.getenv("VEC_VECTOR_BACKEND", "exact")
                    if backend == "exact":
                        from .experimental_vectors import drop_shared

                        drop_shared()
                        self.index = Index(db)
                    elif backend in {"hnsw", "hnsw-int8"}:
                        from .experimental_vectors import HNSWVectors

                        self.index = Index(db, HNSWVectors(
                            db, shared=True, quantized=backend == "hnsw-int8"))
                    else:
                        raise ValueError("Unknown vector backend")
                    if (changes is not None and not rebuild and stamp is not None
                            and stamp == _index_stamp(path, self.index.fingerprint)):
                        keys = {name[:-3] for name in changes if name.endswith(".md")}
                        # Time can cross either bound without a filesystem event.
                        keys.update(key for key, visible in self._cache.timed.items()
                                    if key not in keys and visible != in_force(self._read(key)))
                        if keys:
                            self.sync(keys, cached=True)
                    else:
                        self.sync(cached=True)
                    self._source_hashes = None
                    yield self
                    if self._dirty:
                        self.sync(self._dirty)
                if watch:
                    watch.index = _index_stamp(path, self.index.fingerprint)
                # Publish only after the index transaction commits. Any error
                # discards the borrowed snapshot, forcing full validation next time.
                if enabled:
                    _publish_snapshot(scope, self._cache)
            finally:
                _VALIDITY_TIME.reset(instant)
                self._source_hashes = None
                self._cache = _Snapshot()

    def _load_notes(self, previous, enabled):
        counters = []
        deleted = []
        with os.scandir(self.root) as entries:
            for entry in entries:
                self._load_entry(entry, previous, enabled)
                if entry.name.endswith(".usage"):
                    counters.append(entry)
                elif entry.name.endswith(".deleted"):
                    deleted.append(entry.name[:-8])
        for key in deleted:
            self._forget(key)
            self.docs._data.pop(key, None)
        for entry in counters:
            self._load_usage(entry.name[:-6], entry)

    def _parse_note(self, key, text):
        start, meta, sep, body = text.split("\n", 3)
        record = self.verify(
            Record.model_validate(dict(json.loads(meta, object_pairs_hook=unique_object), content=body))
        )
        if start != "---" or sep != "---" or key != record.id:
            raise ValueError("Markdown inválido")
        return record

    def check_batch_source(self, key, path, exists):
        """Check an intended write against the note observed at vault opening."""
        previous = self._read(key)
        if exists != (previous is not None):
            raise ValueError("Cambio externo antes de preparar el diario")
        if not exists:
            return
        cached = self._cache.get(key)
        signature = cached.signature if cached else (self._uncached_signatures or {}).get(key)
        if signature is None:
            # Only reparse uncached batch targets. Avoid a second signature
            # table proportional to the entire vault for occasional merges.
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            with os.fdopen(fd, encoding="utf8") as stream:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    raise ValueError("Destino de recuperación inválido")
                current = self._parse_note(key, stream.read())
            if current == previous:
                return
        elif signature == _signature(path.lstat()):
            return
        raise ValueError("Cambio externo antes de preparar el diario")

    def _load_entry(self, entry, previous, enabled):
        if entry.is_symlink():
            raise ValueError("Enlace simbólico en ámbito privado")
        if not entry.name.endswith(".md"):
            if (entry.name in {"events.jsonl", "grant", "index.sqlite", "index.sqlite-wal",
                               "index.sqlite-shm", "index.sqlite-journal"}
                    or entry.name.endswith(".json")) and not stat.S_ISREG(entry.stat(follow_symlinks=False).st_mode):
                raise ValueError("Archivo especial en ámbito privado")
            return
        key = entry.name[:-3]
        try:
            info = entry.stat(follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode):
                raise ValueError
            signature = _signature(info)
            note = previous.get(key)
            hit = note is not None and note.signature == signature
            if not hit:
                if isinstance(entry, Path) and os.path.lexists(self.root / (key + ".deleted")):
                    return
                with open(entry, encoding="utf8", opener=_open_note) as stream:
                    if signature != _signature(os.fstat(stream.fileno())):
                        raise ValueError
                    text = stream.read()
                d = self._parse_note(key, text)
                if signature != _signature(os.stat(entry, follow_symlinks=False)):
                    raise ValueError
                note = _CachedNote(signature, d)
                if self._source_hashes is not None:
                    self._source_hashes[key] = digest(text)
            # Do not expose the cached Pydantic model or its mutable lists.
            keep = (
                enabled
                and len(self._cache) < self._cache.limits[0]
                and self._cache.size + info.st_size <= self._cache.limits[1]
            )
            if keep:
                self._cache[key] = note
                self._cache.size += info.st_size
            if not keep and self._uncached_signatures is not None:
                self._uncached_signatures[key] = signature
            self.docs._data[key] = note.record
            if not (keep or hit):
                self.docs._owned.add(key)
        except (ValueError, TypeError, ValidationError):
            raise ValueError("Markdown inválido o inseguro") from None


    def duplicate_index_ready(self):
        # A one-shot CLI should avoid paying the extra build cost. Large scopes
        # which do not fit in the record cache likewise use the linear scan.
        return (self._warm and os.getenv("VEC_DUPLICATE_INDEX", "1") != "0"
                and len(self.docs) >= 128 and len(self._cache) == len(self.docs))

    def duplicate_features(self, doc):
        from .dedup import features

        note = self._cache.get(doc.id)
        if note is None:
            return features(doc)
        if note.duplicate is None:
            note.duplicate = features(doc)
        return note.duplicate

    def sync(self, keys=None, *, cached=False):
        changed = []
        if keys is None:
            old = dict(self.db.execute("SELECT * FROM manifest"))
            docs = self.docs._data.items()
        else:
            old = {}
            for key in keys:
                row = self.db.execute(
                    "SELECT hash FROM manifest WHERE id=?", (key,)
                ).fetchone()
                if row is not None:
                    old[key] = row[0]
            docs = ((key, self.docs._data.get(key)) for key in sorted(keys))
        fingerprint = self.index.fingerprint
        excluded = {"history", "uses", "accessed", "conflicts"}
        for key, d in docs:
            visible = d is not None and in_force(d)
            if d is not None and (d.valid_from or d.valid_until):
                self._cache.timed[key] = visible
            elif self._cache.timed:
                self._cache.timed.pop(key, None)
            if (
                not visible
                or d.confidence < 0.5
                or d.validation == "hypothesis"
            ):
                continue
            note = self._cache.get(key) if cached else None
            data = None
            previous = old.pop(key, None)
            # Preserve the two-column schema. Older versions treat the optional
            # suffix as a miss and rebuild the canonical digest transparently.
            canonical = previous
            hint = None
            if isinstance(previous, str) and ":" in previous:
                canonical, _, hint = previous.partition(":")
            source = self._source_hashes.get(key) if cached and self._source_hashes else None
            if note and note.index_hash and note.index_hash[0] == fingerprint:
                h = note.index_hash[1]
                if canonical == h:
                    continue
            elif source and hint and hint == _manifest_hint(source, fingerprint, canonical):
                if note:
                    note.index_hash = (fingerprint, canonical)
                continue
            else:
                data = d.model_dump(exclude=excluded)
                h = digest(str(fingerprint) + dump(data))
            if note:
                note.index_hash = (fingerprint, h)
            if canonical != h:
                if data is None:
                    data = d.model_dump(exclude=excluded)
                changed.append(data)
            stored = h + ":" + _manifest_hint(source, fingerprint, h) if source else h
            if canonical != h or (source and previous != stored):
                self.db.execute("INSERT OR REPLACE INTO manifest VALUES(?,?)", (key, stored))
        self.index.put_many(changed)
        for key in old:
            self.index.delete(key)
            self.db.execute("DELETE FROM manifest WHERE id=?", (key,))
