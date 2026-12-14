"""Redo reviewed Markdown batches under the caller's scope flock."""

import hashlib
import os
import stat

from .store import Record, dump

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


def commit(vault, records):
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
    with pending.open("rb") as stream:
        for before, record in _rows(stream):
            vault.verify(record)
            if record.id in todo:
                raise ValueError("ID repetido en diario")
            current = file_hash(root / (record.id + ".md"))
            after = hashlib.sha256(vault.markdown(record).encode()).hexdigest()
            if current not in (before, after):
                raise ValueError("Cambio externo durante recuperación")
            todo[record.id] = current != after
        for _, record in _rows(stream):
            if todo[record.id]:
                vault.save(record)
    sync_directory(root)
    pending.unlink()
    sync_directory(root)
