"""Opt-in HNSW candidate generation; SQLite remains authoritative.

Optional CatBoost and NumPy are imported only when explicitly constructing this
adapter. Shared mode reuses one bounded graph across committed Vault openings.
No graph is written to disk. Exact reranking uses all windows of candidate IDs.
"""

from threading import RLock

from .retrieval import SQLiteVectors


_SHARED_LOCK = RLock()
_shared_graph = None
_MAX_GRAPH_BYTES = 64 * 1024 * 1024


def drop_shared():
    global _shared_graph
    with _SHARED_LOCK:
        _shared_graph = None


def quantize(matrix):
    """One positive scale per database or query preserves dot-product order
    before rounding and uses the full signed int8 range."""
    import numpy as np

    maximum = float(np.max(np.abs(matrix)))
    if not np.isfinite(maximum) or maximum == 0:
        raise ValueError("Cannot quantize an invalid vector")
    return np.rint(matrix * (127.0 / maximum)).clip(-127, 127).astype(np.int8)


class HNSWVectors(SQLiteVectors):
    def __init__(self, db, *, quantized=False, minimum=256, ef=128, oversample=8, shared=False):
        import numpy as np
        from catboost import hnsw

        super().__init__(db)
        if min(minimum, ef, oversample) < 1:
            raise ValueError("Positive HNSW parameters required")
        self.np = np
        self.hnsw = hnsw
        self.quantized = quantized
        self.minimum = minimum
        self.ef = ef
        self.oversample = oversample
        self._graphs = {}
        self.path = db.execute("PRAGMA database_list").fetchone()[2]
        self.shared = bool(shared and self.path)
        if self.shared:
            self._ensure_generation(db)

    @staticmethod
    def _ensure_generation(db):
        # A random transactionally updated token prevents reuse after rebuild,
        # external commits, or divergent transactions after rollback.
        db.execute("CREATE TABLE IF NOT EXISTS ann_generation (id INTEGER PRIMARY KEY CHECK(id=1), token BLOB NOT NULL)")
        if not db.execute("SELECT 1 FROM ann_generation WHERE id=1").fetchone():
            db.execute("INSERT INTO ann_generation VALUES(1,randomblob(16))")
        for event in ("INSERT", "UPDATE", "DELETE"):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS ann_generation_{event.lower()}
                AFTER {event} ON embeddings BEGIN
                UPDATE ann_generation SET token=randomblob(16) WHERE id=1;
                END""")

    def _invalidate(self):
        self._graphs.clear()
        if self.shared:
            drop_shared()

    def put(self, *args):
        self._invalidate()
        super().put(*args)

    def delete(self, key):
        self._invalidate()
        super().delete(key)

    def clear(self):
        self._invalidate()
        super().clear()

    def _graph(self, level):
        global _shared_graph
        if self.shared:
            token = self.db.execute("SELECT token FROM ann_generation WHERE id=1").fetchone()[0]
            stamp = (self.path, token, level, self.quantized, self.minimum, self.ef, self.oversample)
            if _shared_graph is not None and _shared_graph[0] == stamp:
                return _shared_graph[1]
            # Keep at most one graph across scopes, levels, and configurations.
            _shared_graph = None
        else:
            stamp = (self.db.execute("PRAGMA data_version").fetchone()[0], self.db.total_changes)
            if level in self._graphs and self._graphs[level][0] == stamp:
                return self._graphs[level][1]
        count, width = self.db.execute(
            "SELECT count(*),max(length(v)) FROM embeddings WHERE (? IS NULL OR level=?)",
            (level, level),
        ).fetchone()
        if count < self.minimum or count * (width or 0) > _MAX_GRAPH_BYTES:
            if self.shared:
                _shared_graph = (stamp, None)
            else:
                self._graphs[level] = (stamp, None)
            return None
        rows = self.db.execute(
            "SELECT id,offset,v FROM embeddings WHERE (? IS NULL OR level=?) ORDER BY id,offset",
            (level, level),
        ).fetchall()
        result = None
        if len(rows) >= self.minimum:
            np, h = self.np, self.hnsw
            matrix = np.stack([np.frombuffer(v, dtype="<f4") for _, _, v in rows])
            norms = np.linalg.norm(matrix, axis=1, keepdims=True)
            if np.isfinite(matrix).all() and (norms > 0).all():
                matrix = matrix / norms
                if self.quantized:
                    data = quantize(matrix)
                    dtype = h.EVectorComponentType.I8
                else:
                    data = matrix.astype(np.float32)
                    dtype = h.EVectorComponentType.Float
                pool = h.Pool.from_bytes(data.tobytes(), dtype, matrix.shape[1])
                graph = h.Hnsw()
                graph.build(pool, h.EDistance.DotProduct, num_threads=2,
                            report_progress=False, search_neighborhood_size=max(100, self.ef))
                result = (graph, pool, [key for key, _, _ in rows], matrix.shape[1])
        if self.shared:
            _shared_graph = (stamp, result)
        else:
            self._graphs[level] = (stamp, result)
        return result

    def nearest(self, embedding, level, k, allowed=None):
        if allowed is not None:
            return super().nearest(embedding, level, k, allowed=allowed)
        if k <= 0:
            return []
        # SQLite rollback can restore earlier contents without changing
        # total_changes. Never reuse or publish a graph inside a transaction.
        if self.db.in_transaction:
            self._invalidate()
            return super().nearest(embedding, level, k)
        with _SHARED_LOCK:
            entry = self._graph(level)
        if entry is None:
            return super().nearest(embedding, level, k)
        graph, pool, keys, dimension = entry
        np = self.np
        query = np.frombuffer(embedding, dtype="<f4")
        norm = np.linalg.norm(query)
        if len(query) != dimension or not np.isfinite(norm) or norm == 0:
            return super().nearest(embedding, level, k)
        query = query / norm
        if self.quantized:
            query = quantize(query)
        count = min(len(keys), k * self.oversample)
        with _SHARED_LOCK:
            matches = graph.get_nearest(query, count, max(count, self.ef))
        ids = sorted({keys[i] for i, _ in matches})
        if len(ids) < k or len(ids) > 900:
            return super().nearest(embedding, level, k)
        placeholders = ",".join("?" for _ in ids)
        return self.db.execute(
            f"""SELECT id,max(1-vec_distance_cosine(v,?)) AS sim,offset,count(*)>1
            FROM embeddings WHERE (? IS NULL OR level=?) AND id IN ({placeholders})
            GROUP BY id ORDER BY sim DESC,id LIMIT ?""",
            (embedding, level, level, *ids, k),
        ).fetchall()


def pack_int4(matrix):
    """Lab only. Two signed, symmetric 4-bit values per byte, per-row scales."""
    import numpy as np

    if matrix.ndim != 2 or matrix.shape[1] % 2 or not np.isfinite(matrix).all():
        raise ValueError("Expected finite even-width rows")
    scale = np.max(np.abs(matrix), axis=1, keepdims=True) / 7
    if not (scale > 0).all():
        raise ValueError("Invalid zero row")
    codes = (np.rint(matrix / scale).clip(-7, 7) + 7).astype(np.uint8)
    return codes[:, ::2] | (codes[:, 1::2] << 4), scale


def int4_scores(packed, scale, query):
    """Blockwise approximate dot products for candidate selection."""
    import numpy as np

    scores = np.empty(len(packed), dtype=np.float32)
    for start in range(0, len(packed), 512):
        block = packed[start:start+512]
        low = (block & 15).astype(np.float32) - 7
        high = (block >> 4).astype(np.float32) - 7
        scores[start:start+512] = (low @ query[::2] + high @ query[1::2]) * scale[start:start+512, 0]
    return scores
