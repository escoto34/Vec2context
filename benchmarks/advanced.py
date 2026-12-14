"""Synthetic component benchmarks, never read a real vault.

Run with OPENBLAS_NUM_THREADS=1 PYTHONPATH=. python benchmarks/advanced.py.
CatBoost and NumPy are optional experimental evaluation dependencies.
"""
import argparse
import json
import math
import random
import sqlite3
from statistics import median, mean
from time import perf_counter

from vec2context.api import _DuplicateMatcher
from vec2context.dedup import CandidateIndex, features, normalized
from vec2context.store import Draft
from vec2context.retrieval import Index, _mean_pool
from vec2context.experimental_routing import search_routed
from vec2context.experimental_vectors import quantize


def timing(fn, repetitions=5):
    values = []
    for _ in range(repetitions):
        start = perf_counter()
        fn()
        values.append((perf_counter() - start) * 1000)
    return median(values)


def duplicate_bench(n):
    rng = random.Random(42)
    vocab = [f"term{x:05d}" for x in range(5000)]
    docs = [Draft(title=f"Topic {i}", content=" ".join(rng.sample(vocab, 60)),
                  source="synthetic", evidence=["fixture"]) for i in range(n)]
    incoming = Draft(title="Incoming", content=" ".join(rng.sample(vocab, 60)),
                     source="synthetic", evidence=["fixture"])
    matcher, f = _DuplicateMatcher(incoming), features(incoming)
    cached = {id(d): features(d) for d in docs}

    def old():
        return [d for d in docs if matcher.matches(d, normalized(d.title))]

    def new(cache):
        candidates = CandidateIndex(docs, cache).candidates(f)
        return [d for d, feat in candidates if matcher.matches(d, feat.title)]

    assert old() == new(lambda d: cached[id(d)])
    return dict(notes=n, scan_ms=timing(old), cold_postings_ms=timing(lambda: new(features)),
                warm_postings_ms=timing(lambda: new(lambda d: cached[id(d)])),
                candidates=len(list(CandidateIndex(docs, lambda d: cached[id(d)]).candidates(f))))


def pool_bench():
    import numpy as np

    rng = np.random.default_rng(42)
    hidden = rng.normal(size=(8, 512, 384)).astype(np.float32)
    lengths = [32, 64, 128, 200, 256, 300, 400, 512]
    mask = (np.arange(512)[None, :] < np.array(lengths)[:, None])[:, :, None].astype(np.float32)

    def old():
        pooled = (hidden * mask).sum(1) / mask.sum(1)
        return pooled / np.linalg.norm(pooled, axis=1, keepdims=True)

    def new():
        return _mean_pool(hidden, lengths)
    assert np.allclose(old(), new(), atol=1e-6, rtol=1e-6)
    return dict(old_ms=timing(old, 50), new_ms=timing(new, 50),
                avoided_tensor_bytes=hidden.nbytes, max_absolute_delta=float(np.max(np.abs(old()-new()))))


def ann_bench(n, queries=100, dimension=384):
    import numpy as np
    from catboost import hnsw as h

    rng = np.random.default_rng(42)
    # Clustered synthetic vectors with both near-neighbor and random queries.
    centers = rng.normal(size=(64, dimension)).astype(np.float32)
    matrix = centers[rng.integers(64, size=n)] + rng.normal(0, .7, size=(n, dimension)).astype(np.float32)
    matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)
    q = matrix[rng.integers(n, size=queries)] + rng.normal(0, .04, size=(queries, dimension)).astype(np.float32)
    q[queries//2:] = rng.normal(size=q[queries//2:].shape)
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    k, pool_size = 10, 80
    truth, exact_times = [], []
    for query in q:
        start = perf_counter()
        scores = matrix @ query
        top = np.argpartition(-scores, k-1)[:k]
        truth.append(set(top))
        exact_times.append((perf_counter()-start)*1000)
    result = dict(notes=n, dimensions=dimension, queries=queries,
                  exact_p50_ms=median(exact_times), exact_p95_ms=sorted(exact_times)[math.ceil(.95*queries)-1])
    from vec2context.experimental_vectors import pack_int4, int4_scores

    start = perf_counter()
    packed, scale = pack_int4(matrix)
    build = (perf_counter()-start)*1000
    latencies, recall, raw = [], [], []
    for query, expected in zip(q, truth, strict=True):
        start = perf_counter()
        scores = int4_scores(packed, scale, query)
        ids = np.argpartition(-scores, (k-1, pool_size-1))[:pool_size]
        raw.append(len(set(ids[:k]) & expected)/k)
        selected = ids[np.argpartition(-(matrix[ids] @ query), k-1)[:k]]
        recall.append(len(set(selected) & expected)/k)
        latencies.append((perf_counter()-start)*1000)
    result["int4"] = dict(build_ms=build, raw_recall_at_10=mean(raw), recall_at_10=mean(recall),
                          p50_ms=median(latencies), p95_ms=sorted(latencies)[math.ceil(.95*queries)-1],
                          vector_payload_bytes=packed.nbytes+scale.nbytes)
    for quantized in (False, True):
        start = perf_counter()
        data = quantize(matrix) if quantized else matrix
        pool = h.Pool.from_bytes(data.tobytes(), h.EVectorComponentType.I8 if quantized else h.EVectorComponentType.Float, dimension)
        graph = h.Hnsw()
        graph.build(pool, h.EDistance.DotProduct, num_threads=2, report_progress=False, search_neighborhood_size=128)
        build = (perf_counter()-start)*1000
        latencies, recall = [], []
        for query, expected in zip(q, truth, strict=True):
            start = perf_counter()
            qq = quantize(query) if quantized else query
            ids = np.array([i for i, _ in graph.get_nearest(qq, pool_size, 128)])
            scores = matrix[ids] @ query
            selected = ids[np.argpartition(-scores, k-1)[:k]]
            recall.append(len(set(selected)&expected)/k)
            latencies.append((perf_counter()-start)*1000)
        result['int8' if quantized else 'float32'] = dict(build_ms=build, recall_at_10=mean(recall),
            p50_ms=median(latencies), p95_ms=sorted(latencies)[math.ceil(.95*queries)-1], vector_payload_bytes=data.nbytes)
    return result


def routing_bench(n):
    docs, queries = [], []
    for i in range(n):
        topic = i % 20
        docs.append(dict(id=str(i), title=f"Note {i}", content=f"Database procedure unique marker{i} for component{topic}",
                         tags=[f"domain{topic} component{topic}"], entities=[], level=2,
                         confidence=.9, importance=.7, relations=[], validation="verified"))
    for i in range(0, n, max(1,n//30)):
        queries.append((f"domain{i%20} component{i%20} marker{i}", str(i)))
    with sqlite3.connect(':memory:') as db:
        index=Index(db)
        index.put_many(docs)
        db.commit()
        output={}
        for label, search in [('global', lambda q: index.search(q)), ('topic', lambda q: search_routed(index,q)[0])]:
            times, hits=[],[]
            for query, expected in queries:
                start = perf_counter()
                items = search(query)
                times.append((perf_counter() - start) * 1000)
                hits.append(any(x['id']==expected for x in items))
            output[label]=dict(p50_ms=median(times),recall=mean(hits))
        return output


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--notes', type=int, default=5000)
    args=parser.parse_args()
    if args.notes < 100:
        parser.error('use at least 100 notes')
    print(json.dumps(dict(duplicate=duplicate_bench(args.notes),pool=pool_bench(),
                          ann=ann_bench(args.notes),routing=routing_bench(min(1000,args.notes))),indent=2))
