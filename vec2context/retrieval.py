"""Transaction-neutral index for a single trusted scope. No runtime downloads."""

import hashlib
import json
import math
import os
import re
import sqlite3
import unicodedata
from bisect import bisect_right
from collections import Counter
from functools import lru_cache
from itertools import filterfalse, islice
from pathlib import Path
from typing import Protocol

import sqlite_vec


def tokens(text: str) -> int:
    """A portable estimate, not a model-specific tokenizer."""
    return (len(text.encode()) + 2) // 3


@lru_cache(maxsize=1)
def _local_tokenizer(path, signature):
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(path))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    return tokenizer


def estimate(text):
    """Count raw text only. Keep retrieval budgets independent of this diagnostic."""
    configured = os.getenv("VEC_TOKENIZER_FILE")
    if not configured:
        return tokens(text), "Estimación"
    path = Path(configured)
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise ValueError("Tokenizador local inválido")
    info = path.stat()
    signature = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    tokenizer = _local_tokenizer(path, signature)
    return len(tokenizer.encode(text, add_special_tokens=False).ids), "Texto sin plantilla ni tokens especiales"


_STOP = set(
    """a al and are as at be by can como con cual de del do does el en es esta
for from how i in is it la las los me mi my of on or para por que se the to un una
we what when where which why with y you hola hello gracias thanks""".split()
)


_CAMEL_SPLIT = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


_MULTI_SOURCE = {"compare", "both", "between", "total", "across", "combined",
                 "compara", "comparar", "ambos", "entre", "cuantos", "cuantas"}


def terms(text: str) -> list[str]:
    text = text.casefold()
    if not text.isascii():
        decomposed = unicodedata.normalize("NFKD", text)
        text = "".join(filterfalse(unicodedata.combining, decomposed))
    return [word for word in re.findall(r"[^\W_]+", text) if word not in _STOP]


def _identifier_parts(text):
    # Retain the original compact spelling and normalize added words exactly as prose.
    for raw in re.findall(r"[^\W_]+", text):
        if _CAMEL_SPLIT.search(raw):
            yield from terms(_CAMEL_SPLIT.sub(" ", raw))


def search_terms(text):
    words = terms(text)
    if os.getenv("VEC_CODE_TERMS") == "1":
        words.extend(_identifier_parts(text))
    return words


def _normalized_match_start(body, words):
    normalized, offsets = [], []
    for i, char in enumerate(body):
        for c in unicodedata.normalize("NFKD", char.casefold()):
            if not unicodedata.combining(c):
                normalized.append(c)
                offsets.append(i)
    expression = re.compile(r"\b(?:" + "|".join(map(re.escape, words)) + r")\b")
    match = expression.search("".join(normalized))
    return offsets[match.start()] if match else 0


def _supported(card, words):
    _, title, body, _, _, _, _, tags = card
    return len(set(words).intersection(terms(f"{title} {tags} {body}"))) >= 2


def _near_duplicate(left, right):
    if min(len(left), len(right)) < 0.9 * max(len(left), len(right)):
        return False
    shared = len(left & right)
    return shared >= 0.9 * max(1, len(left) + len(right) - shared)


def _mmr(order, ranks, cards):
    """Greedy lexical MMR on the bounded candidate set. Preserve tie order."""
    if len(order) < 2:
        return order
    features = {key: set(terms(cards[key][1] + " " + cards[key][2][:512])) for key in order}
    relevance = {key: ranks[key] / ranks[order[0]] for key in order}
    penalty = dict.fromkeys(order, 0.0)
    selected = []
    while penalty:
        key = max(penalty, key=lambda k: 0.7 * relevance[k] - 0.3 * penalty[k])
        selected.append(key)
        del penalty[key]
        for k in penalty:
            shared = len(features[k] & features[key])
            union = len(features[k]) + len(features[key]) - shared
            penalty[k] = max(penalty[k], shared / max(union, 1))
    return selected


def _hash_embedding(text: str) -> bytes:
    """Signed word and character trigram features, usable without model files."""
    values = [0.0] * 768
    # Count half-unit weights before hashing; common trigrams are hashed once.
    # A one-character programming language (e.g. R or C) is a valid word.
    weights = Counter()
    for word in set(search_terms(text)):
        weights[word] += 4
        weights.update(word[i : i + 3] for i in range(len(word) - 2))
    for feature, weight in weights.items():
        h = hashlib.blake2s(feature.encode(), digest_size=4).digest()
        values[int.from_bytes(h[:3], "little") % len(values)] += (
            1 if h[3] < 128 else -1
        ) * (weight * 0.5)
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


def _model_stamp(directory):
    files = [(directory / name).stat() for name in ("tokenizer.json", "model.onnx")]
    return tuple((f.st_dev, f.st_ino, f.st_size, f.st_mtime_ns, f.st_ctime_ns) for f in files)


def _load(directory):
    return _model(directory, _model_stamp(directory))


def _window_ranges(offsets, text, start, stop, adaptive=False):
    boundaries = []
    if adaptive:
        starts = [span[0] for span in offsets[start:stop]]
        pattern = r"\n[ \t]*\n|\n(?=#{1,6} )"
        if adaptive == "code":
            pattern += r"|\n(?=[ \t]*(?:(?:async )?(?:def|function|fn)|class|impl|struct)\s)"
        for m in re.finditer(pattern, text):
            boundaries.append(start + bisect_right(starts, m.end() + len("passage: ") - 1))
    while start < stop:
        end = min(start + 256, stop)
        if adaptive and end < stop:
            i = bisect_right(boundaries, end) - 1
            if i >= 0 and boundaries[i] >= start + 192:
                end = boundaries[i]
        yield start, end
        if end == stop:
            break
        start = end - 32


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
    policy = os.getenv("VEC_WINDOW_POLICY", "fixed")
    adaptive = policy if policy != "fixed" else False
    for start, end in _window_ranges(offsets, text, len(prefix), len(ids) - 1, adaptive):
        yield (
            max(0, offsets[start][0] - len("passage: ")),
            prefix + ids[start:end] + ids[-1:],
        )


def _mean_pool(hidden, lengths):
    import numpy as np

    # Inputs are right-padded; summing only valid tokens avoids allocating a
    # second B x L x D tensor. No change to the mean-pooling formula.
    pooled = np.stack([
        row[:length].sum(axis=0, dtype=np.float32) / np.float32(length)
        for row, length in zip(hidden, lengths, strict=True)
    ])
    norms = np.linalg.norm(pooled, axis=1, keepdims=True)
    if not np.isfinite(pooled).all() or not np.isfinite(norms).all() or (norms == 0).any():
        raise ValueError("Invalid embedding returned by model")
    return pooled / norms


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
    pooled = _mean_pool(hidden, list(map(len, inputs)))
    return [row.astype("<f4").tobytes() for row in pooled]


class VectorStore(Protocol):
    def put(self, key: str, level: int, embedding: bytes, offset: int) -> None: ...
    def delete(self, key: str) -> None: ...
    def clear(self) -> None: ...
    def nearest(
        self, embedding: bytes, level: int | None, k: int
    ) -> list[tuple[str, float, int, bool]]: ...


class SQLiteVectors:
    def __init__(self, db: sqlite3.Connection, *, single_window=False):
        self.db = db
        self.single_window = single_window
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

    def nearest(self, embedding, level, k, allowed=None):
        if allowed is not None and not allowed:
            return []
        clause = "" if allowed is None else " AND id IN (" + ",".join("?" for _ in allowed) + ")"
        if self.single_window and level is None and allowed is None and k > 0:
            # With non-null IDs and only offset zero the primary key already
            # guarantees one vector per note. Check in the same SQLite snapshot.
            # LIMIT 0 skips the distance scan for a multi-window index.
            rows = self.db.execute(
                """SELECT id, 1-vec_distance_cosine(v,?) AS sim, offset, 0
                   FROM embeddings ORDER BY sim DESC,id
                   LIMIT CASE WHEN EXISTS (
                       SELECT 1 FROM embeddings WHERE offset IS NOT 0 OR id IS NULL
                   ) THEN 0 ELSE ? END""",
                (embedding, k),
            ).fetchall()
            if rows:
                return rows
        # SQLite returns the bare offset from the row contributing the single MAX.
        # Group before LIMIT so many windows of one note consume a single slot.
        return self.db.execute(
            f"""SELECT id, max(1-vec_distance_cosine(v,?)) AS sim,offset,count(*)>1 FROM embeddings
            WHERE (? IS NULL OR level=?){clause} GROUP BY id ORDER BY sim DESC,id LIMIT ?""",
            (embedding, level, level, *(allowed or ()), k),
        ).fetchall()


class Index:
    def __init__(self, db: sqlite3.Connection, vectors: VectorStore | None = None):
        self.db = db
        self.directory = (
            Path(os.environ["VEC_E5_DIR"]).resolve()
            if os.getenv("VEC_E5_DIR")
            else None
        )
        self.vectors = vectors if vectors is not None else SQLiteVectors(
            db, single_window=self.directory is None
        )
        self.fingerprint = "hash-v2"
        if self.directory:
            stamp = _model_stamp(self.directory)
            policy = os.getenv("VEC_WINDOW_POLICY", "fixed")
            if policy not in ("fixed", "markdown", "code"):
                raise ValueError("Unknown window policy")
            self.fingerprint = (
                "e5-v3-"
                + hashlib.sha256(str((self.directory, stamp, policy)).encode()).hexdigest()
            )
        self.code_terms = os.getenv("VEC_CODE_TERMS") == "1"
        if self.code_terms:
            self.fingerprint += "-code-v2"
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
        removed = self.db.execute(
            "DELETE FROM passages WHERE rowid=(SELECT rowid FROM cards WHERE id=?)",
            (key,),
        ).rowcount
        self.db.execute("DELETE FROM cards WHERE id=?", (key,))
        self.vectors.delete(key)
        if removed and sqlite3.sqlite_version_info < (3, 42):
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
            # Preserve field boundaries: concatenating title, tags and body
            # with newlines can collide when a title/body contains a newline.
            digest = hashlib.sha256(
                (self.fingerprint + json.dumps(parts, ensure_ascii=False)).encode()
            ).hexdigest()
            old = self.db.execute(
                "SELECT rowid,digest,level FROM cards WHERE id=?", (key,)
            ).fetchone()
            if old is not None and old[1] == digest and old[2] == doc["level"]:
                rowid = old[0]
            else:
                self.delete(key)
                indexed = parts
                if self.code_terms:
                    extra = " ".join(dict.fromkeys(_identifier_parts(text)))
                    indexed = (parts[0], parts[1] + "\n" + extra, parts[2])
                rowid = self.db.execute(
                    "INSERT INTO passages VALUES(?,?,?)", indexed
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
        entries = (
            (key, level, offset, window)
            for key, (level, text) in pending.items()
            for offset, window in _windows(self.directory, text)
        )
        while batch := list(islice(entries, 8)):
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
        self, query: str, budget=800, limit=10, mode="F", level=None, *, allowed=None
    ) -> list[dict]:
        words = list(dict.fromkeys(search_terms(query)))[:32]
        if not words or budget <= 0 or limit <= 0:
            return []
        if allowed is not None:
            allowed = tuple(dict.fromkeys(allowed))
            if not allowed:
                return []
            if len(allowed) > 800:
                raise ValueError("Candidate filter limited to 800 IDs")
            if not isinstance(self.vectors, SQLiteVectors):
                raise ValueError("Candidate filter requires SQLiteVectors")
        ranks = Counter()
        pool = max(limit * 3, 30)
        lexical = set()
        rescue = set()
        adaptive = (
            mode == "F" and os.getenv("VEC_ADAPTIVE_CUTOFF") == "1"
            and (len(words) >= 6 or not _MULTI_SOURCE.isdisjoint(words))
        )
        anchors = {}
        segmented = set()
        if mode != "C":
            expression = " OR ".join(f'"{word}"' for word in words)
            clause = "" if allowed is None else " AND id IN (" + ",".join("?" for _ in allowed) + ")"
            matches = self.db.execute(
                f"""SELECT id FROM passages JOIN cards ON cards.rowid=passages.rowid
                WHERE passages MATCH ? AND (? IS NULL OR level=?){clause}
                ORDER BY bm25(passages,3,2,1),id LIMIT ?""",
                (expression, level, level, *(allowed or ()), pool),
            )
            for rank, (key,) in enumerate(matches, 1):
                ranks[key] += 1 / (60 + rank)
                if rank <= limit:
                    lexical.add(key)
                    if adaptive and rank <= 3:
                        rescue.add(key)
        if mode != "B" and self.db.execute(
            "SELECT 1 FROM cards WHERE (? IS NULL OR level=?) LIMIT 1", (level, level)
        ).fetchone():
            encoded = query
            if self.directory:
                tokenizer, _ = _load(self.directory)
                ids = tokenizer.encode("query: " + query).ids
                encoded = ids[:511] + ids[-1:] if len(ids) > 512 else ids
            vector = _embed(self.directory, [encoded])[0]
            neighbors = (
                self.vectors.nearest(vector, level, pool) if allowed is None
                else self.vectors.nearest(vector, level, pool, allowed=allowed)
            )
            for rank, (key, sim, anchor, multiple) in enumerate(neighbors, 1):
                if multiple:
                    segmented.add(key)
                # With lexical evidence, weak vector matches can displace better BM25 hits.
                threshold = 0.82 if multiple and not lexical else 0.84
                if sim >= (threshold if self.directory else 0.22):
                    ranks[key] += 1 / (60 + rank)
                    anchors[key] = anchor
        cards = {}
        if ranks:
            placeholders = ",".join("?" for _ in ranks)
            cards = {row[0]: row for row in self.db.execute(
                f"""SELECT id,title,content,level,confidence,importance,related,keywords
                FROM cards JOIN passages ON cards.rowid=passages.rowid
                WHERE id IN ({placeholders}) AND (? IS NULL OR level=?)""",
                (*ranks, level, level),
            )}
        if mode in ("E", "F"):
            for key in ranks:
                card = cards[key]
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
                or (key in rescue and _supported(cards[key], words))
            ]
            if os.getenv("VEC_MMR") == "1":
                order = _mmr(order, ranks, cards)
            order = order[: min(limit, 2 + len(words))]
            for key in json.loads(cards[best][6])[:2]:
                if (allowed is None or key in allowed) and key not in order and (row := self._card(key, level)):
                    cards[key] = row
                    order.append(key)
        results, seen = [], []
        # JSON lists use two brackets and the default separator ", ".
        result_bytes = 2
        pattern = re.compile(r"\b(?:" + "|".join(map(re.escape, words)) + r")\b", re.I)
        for key in order:
            if (result_bytes + 2) // 3 + 16 > budget:
                break
            _, title, body, tier, *_ = cards[key]
            if mode == "F" and results and body == cards[results[0]["id"]][2]:
                # Equal bodies with no indexed terms have empty Jaccard sets.
                if not seen:
                    seen.append(set(terms(body)))
                if seen[0]:
                    continue
            match = pattern.search(body)
            start = match.start() if match else 0
            # FTS5 removes diacritics; recover the original character offset
            # when the literal regular expression misses an accented word.
            if not match and not body.isascii():
                start = _normalized_match_start(body, words)
            offset = max(0, start - 35) if start > 140 else 0
            if anchors.get(key) and (mode == "C" or key not in lexical):
                # Dense windows use the original text. FTS-only identifier
                # aliases follow the last newline, even for multiline tags.
                keywords = cards[key][7]
                if self.code_terms:
                    keywords = keywords.rpartition("\n")[0]
                offset = max(0, anchors[key] - len(title) - len(keywords) - 2)
            summary = " ".join(body[offset : offset + 180].split())
            result = dict(id=key, title=title, summary=summary, level=tier)
            size = result_bytes + len(json.dumps(result, ensure_ascii=False).encode())
            size += 2 if results else 0
            if (size + 2) // 3 > budget:
                continue
            # Only tokenize bodies when two candidates can actually fit.
            if mode == "F" and results:
                if not seen:
                    seen.append(set(terms(cards[results[0]["id"]][2])))
                features = set(terms(body))
                if any(_near_duplicate(features, old) for old in seen):
                    continue
                seen.append(features)
            results.append(result)
            result_bytes = size
            if len(results) >= limit:
                break
        return results
