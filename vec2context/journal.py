"""Redo reviewed Markdown batches under the caller's scope flock."""

import hashlib
import os
import stat
import re

from .store import Record, dump, atomic, digest

PENDING = ".vec-redo-v1"
PREPARE = ".vec-prepare-v1"


def sync_directory(root):
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def file_hash(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return "-"
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Destino de recuperación inválido")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def skill_path(root, record, create=False):
    if (record.level != 4 or len(record.title) > 63 or
            not re.fullmatch("[a-z][a-z0-9]*(-[a-z0-9]+)*", record.title)):
        raise ValueError("Skill inválida")
    directory = root
    for component in ("published", record.title):
        directory = directory / component
        if os.path.lexists(directory):
            if not stat.S_ISDIR(directory.lstat().st_mode):
                raise ValueError("Directorio de publicación inválido")
        elif create:
            directory.mkdir(mode=0o700)
            sync_directory(directory.parent)
    return directory / "SKILL.md"


def skill_text(record):
    return f"---\nname: {record.title}\ndescription: {dump(record.evidence[0])}\n---\n\n{record.content}\n"


def commit(vault, records, *, action="save"):
    """Commit point is the rename. No authoritative writes before it."""
    root = vault.root
    prepared = root / PREPARE
    pending = root / PENDING
    if os.path.lexists(pending):
        raise ValueError("Recuperación pendiente")
    digest = hashlib.sha256()
    fd = os.open(prepared, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        for record in records:
            vault.verify(record)
            before = file_hash(root / (record.id + ".md"))
            if action in ("publish", "withdraw"):
                before += ":" + action + ":" + file_hash(skill_path(root, record))
            elif action != "save":
                raise ValueError("Operación de diario inválida")
            line = (before + " " + dump(record.model_dump()) + "\n").encode()
            digest.update(line)
            stream.write(line)
        stream.write(digest.hexdigest().encode())
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(prepared, pending)
    sync_directory(root)
    recover(vault)


def _rows(stream):
    stream.seek(0)
    digest = hashlib.sha256()
    for line in stream:
        if not line.endswith(b"\n"):
            if line == digest.hexdigest().encode():
                return
            break
        digest.update(line)
        before, _, raw = line.partition(b" ")
        yield before.decode("ascii"), Record.model_validate_json(raw)
    raise ValueError("Diario incompleto o dañado")


def recover(vault):
    root = vault.root
    prepared = root / PREPARE
    pending = root / PENDING
    if os.path.lexists(prepared):
        if not stat.S_ISREG(prepared.lstat().st_mode):
            raise ValueError("Preparación inválida")
        prepared.unlink()
    if not os.path.lexists(pending):
        return
    info = pending.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Diario privado requerido")
    # Validate the entire stream before replay. Never overwrite a third state.
    todo = {}
    publications = set()
    with pending.open("rb") as stream:
        for before, record in _rows(stream):
            vault.verify(record)
            if record.id in todo:
                raise ValueError("ID repetido en diario")
            before, _, extra = before.partition(":")
            action, _, published_before = extra.partition(":")
            if action:
                if action not in ("publish", "withdraw") or record.title in publications:
                    raise ValueError("Operación de publicación inválida")
                publications.add(record.title)
                target = skill_path(root, record)
                published_after = digest(skill_text(record)) if action == "publish" else "-"
                if file_hash(target) not in (published_before, published_after):
                    raise ValueError("Cambio externo de publicación")
            current = file_hash(root / (record.id + ".md"))
            after = hashlib.sha256(vault.markdown(record).encode()).hexdigest()
            if action == "withdraw":
                after = "-"
            if current not in (before, after):
                raise ValueError("Cambio externo durante recuperación")
            todo[record.id] = (current != after, action)
        for _, record in _rows(stream):
            write, action = todo[record.id]
            if action == "withdraw":
                target = skill_path(root, record)
                target.unlink(missing_ok=True)
                if target.parent.exists():
                    sync_directory(target.parent)
                if write:
                    (root / (record.id + ".md")).unlink()
                (root / (record.id + ".usage")).unlink(missing_ok=True)
                vault.docs.pop(record.id, None)
                vault._dirty.add(record.id)
                vault._forget(record.id)
            else:
                if write:
                    vault.save(record)
                if action == "publish":
                    atomic(skill_path(root, record, create=True), skill_text(record))
    sync_directory(root)
    pending.unlink()
    sync_directory(root)
