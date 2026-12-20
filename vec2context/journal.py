"""Redo reviewed Markdown batches under the caller's scope flock."""

import hashlib
import json
import os
import stat
import re

from .store import Record, dump, atomic, digest, unique_object, _signature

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
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        if _signature(os.fstat(fd)) != _signature(info):
            raise ValueError("Cambio externo al abrir destino")
        result = hashlib.file_digest(stream, "sha256").hexdigest()
        if _signature(path.lstat()) != _signature(info):
            raise ValueError("Cambio externo al leer destino")
        return result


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
    if action not in {"save", "publish", "withdraw", "delete", "restore"}:
        raise ValueError("Operación de diario inválida")
    seen = set()
    publications = set()
    digest = hashlib.sha256()
    fd = os.open(prepared, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        for record in records:
            vault.verify(record)
            if record.id in seen:
                raise ValueError("ID repetido en diario")
            seen.add(record.id)
            path = root / (record.id + ".md")
            before = file_hash(path)
            vault.check_batch_source(record.id, path, before != "-")
            if action == "delete":
                before += ":delete:-"
            elif action == "restore" and os.path.lexists(root / (record.id + ".deleted")):
                before += ":restore:-"
            elif action in ("publish", "withdraw"):
                if record.title in publications:
                    raise ValueError("Publicación repetida en diario")
                publications.add(record.title)
                before += ":" + action + ":" + file_hash(skill_path(root, record))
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
        if not re.fullmatch(rb"(?:-|[a-f0-9]{64})(?::(?:publish|withdraw|delete|restore):(?:-|[a-f0-9]{64}))?", before):
            raise ValueError("Cabecera de diario inválida")
        record = Record.model_validate(json.loads(raw.decode("utf8"), object_pairs_hook=unique_object))
        yield before.decode("ascii"), record, hashlib.sha256(line).digest()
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
    # Validate the entire stream before replay. Keep only fixed-size fingerprints
    # per row and bind the second pass to the exact bytes checked in the first.
    def check_pending():
        if _signature(pending.lstat()) != _signature(info):
            raise ValueError("Cambio externo del diario")

    def needs_write(path, initial, final):
        current = file_hash(path)
        if current not in (initial, final):
            raise ValueError("Cambio externo durante recuperación")
        return current != final

    todo = {}
    publications = set()
    fd = os.open(pending, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        if _signature(os.fstat(fd)) != _signature(info):
            raise ValueError("Cambio externo del diario")
        for header, record, fingerprint in _rows(stream):
            vault.verify(record)
            if record.id in todo:
                raise ValueError("ID repetido en diario")
            before, _, extra = header.partition(":")
            action, _, published_before = extra.partition(":")
            published_after = None
            if action in ("delete", "restore"):
                if published_before != "-" or (action == "restore" and before != "-"):
                    raise ValueError("Operación de borrado o restauración inválida")
            elif action:
                if record.title in publications:
                    raise ValueError("Operación de publicación inválida")
                publications.add(record.title)
                published_after = digest(skill_text(record)) if action == "publish" else "-"
                needs_write(skill_path(root, record), published_before, published_after)
            after = "-" if action in ("withdraw", "delete") else digest(vault.markdown(record))
            needs_write(root / (record.id + ".md"), before, after)
            todo[record.id] = (fingerprint, before, after, action, published_before, published_after)

        check_pending()
        for _, record, fingerprint in _rows(stream):
            check_pending()
            entry = todo.pop(record.id, None)
            if not entry or entry[0] != fingerprint:
                raise ValueError("Cambio externo del diario")
            _, before, after, action, published_before, published_after = entry
            path = root / (record.id + ".md")
            if action == "withdraw":
                target = skill_path(root, record)
                needs_write(path, before, after)
                if needs_write(target, published_before, published_after):
                    target.unlink()
                if target.parent.exists():
                    sync_directory(target.parent)
            marker = root / (record.id + ".deleted")
            if action in ("withdraw", "delete"):
                needs_write(path, before, after)
                atomic(marker, "")
                if needs_write(path, before, after):
                    path.unlink()
                (root / (record.id + ".usage")).unlink(missing_ok=True)
                vault.docs.pop(record.id, None)
                vault._dirty.add(record.id)
                vault._forget(record.id)
            else:
                if needs_write(path, before, after):
                    vault.save(record)
                if action == "restore":
                    if file_hash(path) != after:
                        raise ValueError("Cambio externo durante restauración")
                    marker.unlink(missing_ok=True)
                if action == "publish":
                    if file_hash(path) != after:
                        raise ValueError("Cambio externo antes de publicar")
                    target = skill_path(root, record, create=True)
                    if needs_write(target, published_before, published_after):
                        atomic(target, skill_text(record))
                    else:
                        # A prior replacement may have stopped before its directory sync.
                        sync_directory(target.parent)
        if todo:
            raise ValueError("Diario incompleto")
    sync_directory(root)
    check_pending()
    pending.unlink()
    sync_directory(root)
