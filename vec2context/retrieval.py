"""Transaction-neutral index for a single trusted scope. No runtime downloads."""

import hashlib
import json
import math
import os
import re
import sqlite3
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import sqlite_vec


def tokens(text: str) -> int:
    """A portable estimate, not a model-specific tokenizer."""
    return (len(text.encode()) + 2) // 3


_STOP = set(
    """a al and are as at be by can como con cual de del do does el en es esta
for from how i in is it la las los me mi my of on or para por que se the to un una
we what when where which why with y you hola hello gracias thanks""".split()
)


def terms(text: str) -> list[str]:
    text = unicodedata.normalize("NFKD", text.casefold())
    words = re.findall(
        r"[^\W_]+", "".join(c for c in text if not unicodedata.combining(c))
    )
    return [word for word in words if word not in _STOP]


def _hash_embedding(text: str) -> bytes:
    """Signed word and character trigram features, usable without model files."""
    values = [0.0] * 768
    for word in sorted(set(terms(text))):
        for i in range(-1, len(word) - 2):
            feature = word if i < 0 else word[i : i + 3]
            h = hashlib.blake2s(feature.encode(), digest_size=4).digest()
            values[int.from_bytes(h[:3], "little") % len(values)] += (
                1 if h[3] < 128 else -1
            ) * (2.0 if i < 0 else 0.5)
    norm = math.hypot(*values)
    if not norm:
        values[0] = norm = 1
    return sqlite_vec.serialize_float32([v / norm for v in values])


@lru_cache(maxsize=1)
def _model(directory, stamp):
    from tokenizers import Tokenizer
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    return tokenizer, ort.InferenceSession(
        str(directory / "model.onnx"), options, providers=["CPUExecutionProvider"]
    )


def _load(directory):
    return _model(
        directory,
        tuple(
            (directory / file).stat().st_mtime_ns
            for file in ("tokenizer.json", "model.onnx")
        ),
    )


def _windows(directory, text):
    """Yield character offsets and prefixed XLM-R inputs, never split a note ID."""
    if not directory:
        yield 0, text
        return
    tokenizer, _ = _load(directory)
    enc = tokenizer.encode("passage: " + text)
    ids = enc.ids
    if len(ids) <= 512:
        yield 0, ids
        return
    prefix = tokenizer.encode("passage:").ids[:-1]
    offsets = enc.offsets
    start = len(prefix)
    while start < len(ids) - 1:
        end = min(start + 256, len(ids) - 1)
        yield (
            max(0, offsets[start][0] - len("passage: ")),
            prefix + ids[start:end] + ids[-1:],
        )
        if end == len(ids) - 1:
            break
        start = end - 32


def _embed(directory, inputs):
    if not directory:
        return [_hash_embedding(text) for text in inputs]
    import numpy as np

    _, session = _load(directory)
    width = max(map(len, inputs))
    ids = np.full((len(inputs), width), 1, dtype=np.int64)
    mask = np.zeros_like(ids)
    for i, row in enumerate(inputs):
        ids[i, : len(row)] = row
        mask[i, : len(row)] = 1
    data = {
        "input_ids": ids,
        "attention_mask": mask,
        "token_type_ids": np.zeros_like(ids),
    }
    hidden = session.run(None, {x.name: data[x.name] for x in session.get_inputs()})[0]
    mask = data["attention_mask"][:, :, None].astype(np.float32)
    pooled = (hidden * mask).sum(1) / mask.sum(1)
    pooled /= np.linalg.norm(pooled, axis=1, keepdims=True)
    return [row.astype("<f4").tobytes() for row in pooled]


class VectorStore(Protocol):
    def put(self, key: str, level: int, embedding: bytes, offset: int) -> None: ...
    def delete(self, key: str) -> None: ...
    def clear(self) -> None: ...
    def nearest(
        self, embedding: bytes, level: int | None, k: int
    ) -> list[tuple[str, float, int, bool]]: ...


class SQLiteVectors:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        db.enable_load_extension(True)
        try:
            sqlite_vec.load(db)
        finally:
            db.enable_load_extension(False)
        # A failed upgrade must leave the previous index readable.
        db.execute("SAVEPOINT migrate_vectors")
        try:
            self._ensure_schema(db)
        except sqlite3.Error:
            db.execute("ROLLBACK TO migrate_vectors")
            raise
        finally:
            db.execute("RELEASE migrate_vectors")

    @staticmethod
    def _ensure_schema(db):
        columns = {row[1] for row in db.execute("PRAGMA table_info(embeddings)")}
        if columns and "offset" not in columns:
            db.execute("ALTER TABLE embeddings RENAME TO legacy_embeddings")
        db.execute(
            "CREATE TABLE IF NOT EXISTS embeddings(id TEXT,level INTEGER,v BLOB,offset INTEGER, PRIMARY KEY(id,offset))"
        )
        if columns and "offset" not in columns:
            db.execute(
                "INSERT INTO embeddings SELECT id,level,v,0 FROM legacy_embeddings"
            )
            db.execute("DROP TABLE legacy_embeddings")

    def put(self, key, level, embedding, offset):
        self.db.execute(
            "INSERT OR REPLACE INTO embeddings VALUES(?,?,?,?)",
            (key, level, embedding, offset),
        )

    def delete(self, key):
        self.db.execute("DELETE FROM embeddings WHERE id=?", (key,))

    def clear(self):
        self.db.execute("DELETE FROM embeddings")

    def nearest(self, embedding, level, k):
        # SQLite returns the bare offset from the row contributing the single MAX.
        # Group before LIMIT so many windows of one note consume a single slot.
        return self.db.execute(
            """SELECT id, max(1-vec_distance_cosine(v,?)) AS sim,offset,count(*)>1 FROM embeddings
            WHERE (? IS NULL OR level=?) GROUP BY id ORDER BY sim DESC,id LIMIT ?""",
            (embedding, level, level, k),
        ).fetchall()


class Index:
    def __init__(self, db: sqlite3.Connection, vectors: VectorStore | None = None):
        self.db = db
        self.vectors = vectors if vectors is not None else SQLiteVectors(db)
        self.directory = (
            Path(os.environ["VEC_E5_DIR"]).resolve()
            if os.getenv("VEC_E5_DIR")
            else None
        )
        self.fingerprint = "hash-v1"
        if self.directory:
            stamp = [
                (p.stat().st_size, p.stat().st_mtime_ns)
                for p in (
                    self.directory / "tokenizer.json",
                    self.directory / "model.onnx",
                )
            ]
            self.fingerprint = (
                "e5-v2-"
                + hashlib.sha256(str((self.directory, stamp)).encode()).hexdigest()
            )
        db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(
            title, keywords, content, tokenize='unicode61 remove_diacritics 2')""")
        if (
            sqlite3.sqlite_version_info >= (3, 42)
            and not db.execute(
                "SELECT 1 FROM passages_config WHERE k='secure-delete' AND v=1"
            ).fetchone()
        ):
            db.execute("INSERT INTO passages(passages,rank) VALUES('secure-delete',1)")
        db.execute("""CREATE TABLE IF NOT EXISTS cards(rowid INTEGER PRIMARY KEY,id TEXT UNIQUE, level INTEGER,
            confidence REAL, importance REAL, related TEXT, digest TEXT)""")

    def clear(self):
        self.db.execute("DELETE FROM passages")
        self.db.execute("DELETE FROM cards")
        self.vectors.clear()

    def delete(self, key):
        self.db.execute(
            "DELETE FROM passages WHERE rowid=(SELECT rowid FROM cards WHERE id=?)",
            (key,),
        )
        self.db.execute("DELETE FROM cards WHERE id=?", (key,))
        self.vectors.delete(key)
        if sqlite3.sqlite_version_info < (3, 42):
            self.db.execute("INSERT INTO passages(passages) VALUES('optimize')")

    def put(self, doc):
        self.put_many([doc])

    def put_many(self, docs):
        pending = {}
        for doc in {d["id"]: d for d in docs}.values():
            key = doc["id"]
            if doc["confidence"] < 0.5 or doc["validation"] == "hypothesis":
                self.delete(key)
                continue
            parts = (
                doc["title"],
                " ".join(doc["tags"] + doc["entities"]),
                doc["content"],
            )
            text = "\n".join(parts)
            digest = hashlib.sha256((self.fingerprint + text).encode()).hexdigest()
            old = self.db.execute(
                "SELECT rowid,digest,level FROM cards WHERE id=?", (key,)
            ).fetchone()
            if old is not None and old[1] == digest and old[2] == doc["level"]:
                rowid = old[0]
            else:
                self.delete(key)
                rowid = self.db.execute(
                    "INSERT INTO passages VALUES(?,?,?)", parts
                ).lastrowid
                pending[key] = (doc["level"], text)
            self.db.execute(
                "INSERT OR REPLACE INTO cards(rowid,id,level,confidence,importance,related,digest) VALUES(?,?,?,?,?,?,?)",
                (
                    rowid,
                    key,
                    doc["level"],
                    doc["confidence"],
                    doc["importance"],
                    json.dumps(doc["relations"]),
                    digest,
                ),
            )
        entries = [
            (key, level, offset, window)
            for key, (level, text) in pending.items()
            for offset, window in _windows(self.directory, text)
        ]
        for start in range(0, len(entries), 8):
            batch = entries[start : start + 8]
            encoded = _embed(self.directory, [entry[-1] for entry in batch])
            for (key, level, offset, _), embedding in zip(batch, encoded, strict=True):
                self.vectors.put(key, level, embedding, offset)

    def _card(self, key, level):
        return self.db.execute(
            """SELECT id,title,content,level,confidence,importance,related,keywords
            FROM cards JOIN passages ON cards.rowid=passages.rowid
            WHERE id=? AND (? IS NULL OR level=?)""",
            (key, level, level),
        ).fetchone()

    def search(
        self, query: str, budget=800, limit=10, mode="F", level=None
    ) -> list[dict]:
        words = list(dict.fromkeys(terms(query)))[:32]
        if not words or budget <= 0 or limit <= 0:
            return []
        ranks = Counter()
        pool = max(limit * 3, 30)
        lexical = set()
        anchors = {}
        segmented = set()
        if mode != "C":
            expression = " OR ".join(f'"{word}"' for word in words)
            matches = self.db.execute(
                """SELECT id FROM passages JOIN cards ON cards.rowid=passages.rowid
                WHERE passages MATCH ? AND (? IS NULL OR level=?)
                ORDER BY bm25(passages,3,2,1),id LIMIT ?""",
                (expression, level, level, pool),
            )
            for rank, (key,) in enumerate(matches, 1):
                ranks[key] += 1 / (60 + rank)
                if rank <= limit:
                    lexical.add(key)
        if mode != "B":
            encoded = query
            if self.directory:
                tokenizer, _ = _load(self.directory)
                ids = tokenizer.encode("query: " + query).ids
                encoded = ids[:511] + ids[-1:] if len(ids) > 512 else ids
            vector = _embed(self.directory, [encoded])[0]
            for rank, (key, sim, anchor, multiple) in enumerate(
                self.vectors.nearest(vector, level, pool), 1
            ):
                if multiple:
                    segmented.add(key)
                # With lexical evidence, weak vector matches can displace better BM25 hits.
                threshold = 0.82 if multiple and not lexical else 0.84
                if sim >= (threshold if self.directory else 0.22):
                    ranks[key] += 1 / (60 + rank)
                    anchors[key] = anchor
        cards = {key: self._card(key, level) for key in ranks}
        if mode in ("E", "F"):
            for key, card in cards.items():
                _, title, body, tier, confidence, importance, _, tags = card
                if mode == "E":
                    overlap = len(
                        set(words).intersection(terms(f"{title} {tags} {body}"))
                    ) / len(words)
                    ranks[key] += 0.024 * overlap
                else:
                    ranks[key] *= (0.7 + 0.2 * confidence + 0.1 * importance) * (
                        1.05 if tier in (1, 2) else 1
                    )
        order = [key for key, _ in ranks.most_common()]
        if mode == "F" and order:
            best = order[0]
            order = [
                key
                for key in order
                if ranks[key] >= 0.55 * ranks[best]
                or (key in lexical and key in segmented)
            ][: min(limit, 2 + len(words))]
            for key in json.loads(cards[best][6])[:2]:
                if key not in order and (row := self._card(key, level)):
                    cards[key] = row
                    order.append(key)
        results, seen = [], []
        for key in order:
            if tokens(json.dumps(results, ensure_ascii=False)) + 16 > budget:
                break
            _, title, body, tier, *_ = cards[key]
            if mode == "F":
                features = set(terms(body))
                if any(
                    len(features & old) >= 0.9 * max(1, len(features | old))
                    for old in seen
                ):
                    continue
                seen.append(features)
            start = min(
                (
                    m.start()
                    for word in words
                    if (m := re.search(rf"\b{re.escape(word)}\b", body, re.I))
                ),
                default=0,
            )
            offset = max(0, start - 35) if start > 140 else 0
            if anchors.get(key) and (mode == "C" or key not in lexical):
                offset = max(0, anchors[key] - len(title) - len(cards[key][7]) - 2)
            summary = " ".join(body[offset : offset + 180].split())
            result = dict(id=key, title=title, summary=summary, level=tier)
            if tokens(json.dumps(results + [result], ensure_ascii=False)) > budget:
                continue
            results.append(result)
            if len(results) >= limit:
                break
        return results
