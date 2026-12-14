"""Private Markdown vault. Only the derived index is transactional."""

import fcntl
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import time
import unicodedata
from contextlib import contextmanager, closing
from pathlib import Path
from datetime import datetime, timezone
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


Id = Annotated[str, StringConstraints(pattern="^[0-9a-f]{32}$")]
Short = Annotated[str, StringConstraints(min_length=1, max_length=180)]
Level = Annotated[int, Field(ge=0, le=4)]
Score = Annotated[float, Field(ge=0, le=1)]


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


def screen(data):
    if isinstance(data, dict):
        for value in data.values():
            screen(value)
    elif isinstance(data, list):
        for value in data:
            screen(value)
    elif isinstance(data, str):
        clean = " ".join(
            "".join(
                c
                for c in unicodedata.normalize("NFKC", data)
                if unicodedata.category(c) != "Cf"
            ).split()
        )
        if BAD.search(clean) or "\x00" in data:
            raise ValueError("Posible secreto o instrucción incrustada")


def atomic(path, text):
    with tempfile.NamedTemporaryFile(
        mode="w", dir=path.parent, delete=False, encoding="utf8"
    ) as f:
        try:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


class Vault:
    def __init__(self):
        self.project = os.getenv("VEC_PROJECT") or str(Path.cwd().resolve())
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
        self.docs = {}

    def verify(self, d):
        if (d.user, d.project) != (self.user, self.project):
            raise ValueError("Ámbito incorrecto")
        screen(d.model_dump())
        return d

    def save(self, d):
        meta = self.verify(d).model_dump()
        body = meta.pop("content")
        atomic(
            self.root / (d.id + ".md"), "---\n" + dump(meta) + "\n---\n" + body + "\n"
        )
        self.docs[d.id] = d

    def audit(self, action, key):
        with (self.root / "events.jsonl").open("a") as log:
            print(dump([stamp(), action, key]), file=log)

    def remove(self, key):
        (self.root / (key + ".md")).unlink()
        del self.docs[key]
        self.audit("delete", key)

    @contextmanager
    def open(self, rebuild=False):
        if (self.root / "lock").is_symlink():
            raise ValueError("Bloqueo inválido")
        with (self.root / "lock").open("a") as lock:
            end = time.monotonic() + 10
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() > end:
                        raise TimeoutError("Memoria ocupada")
                    time.sleep(0.025)
            if any(p.is_symlink() for p in self.root.iterdir()):
                raise ValueError("Enlace simbólico en ámbito privado")
            self.docs = {}
            for p in self.root.glob("*.md"):
                try:
                    if p.is_symlink():
                        raise ValueError
                    start, meta, sep, body = p.read_text().split("\n", 3)
                    d = self.verify(
                        Record.model_validate(dict(json.loads(meta), content=body))
                    )
                    if start != "---" or sep != "---" or p.stem != d.id:
                        raise ValueError
                    self.docs[d.id] = d
                except (ValueError, TypeError, ValidationError):
                    raise ValueError("Markdown inválido o inseguro") from None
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
                self.index = Index(db)
                self.sync()
                yield self
                self.sync()

    def sync(self):
        changed = []
        old = dict(self.db.execute("SELECT * FROM manifest"))
        for key, d in self.docs.items():
            if (
                d.status != "active"
                or d.confidence < 0.5
                or d.validation == "hypothesis"
            ):
                continue
            data = d.model_dump(exclude={"history", "uses", "accessed", "conflicts"})
            h = digest(str(self.index.fingerprint) + dump(data))
            if old.pop(key, None) != h:
                changed.append(data)
                self.db.execute("INSERT OR REPLACE INTO manifest VALUES(?,?)", (key, h))
        self.index.put_many(changed)
        for key in old:
            self.index.delete(key)
            self.db.execute("DELETE FROM manifest WHERE id=?", (key,))
