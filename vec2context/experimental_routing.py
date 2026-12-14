"""Opt-in lexical topic routing with explicit global fallback.

No change to the MCP contract or default ranking. The route is deliberately
conservative but can still miss evidence outside tagged notes. Measure first.
"""

from .retrieval import terms


def search_routed(index, query, *, budget=800, limit=10, level=None, mode="F"):
    words = list(dict.fromkeys(terms(query)))[:32]
    options = dict(budget=budget, limit=limit, level=level, mode=mode)
    if not words:
        return index.search(query, **options), "global"
    # One tagged theme must have at least two matching terms. A single keyword
    # cannot safely route an otherwise multilingual or underspecified query.
    expression = 'keywords : (' + ' OR '.join(f'"{w}"' for w in words) + ')'
    rows = index.db.execute(
        """SELECT id,keywords FROM passages JOIN cards ON cards.rowid=passages.rowid
        WHERE passages MATCH ? AND (? IS NULL OR level=?) LIMIT 801""",
        (expression, level, level),
    ).fetchall()
    if len(rows) > 800:
        return index.search(query, **options), "global"
    query_words = set(words)
    matches = [(key, len(query_words.intersection(terms(tags)))) for key, tags in rows]
    best = max((score for _, score in matches), default=0)
    candidates = [key for key, score in matches if score == best]
    if best < 2 or not candidates:
        return index.search(query, **options), "global"
    hits = index.search(query, allowed=candidates, **options)
    if not hits:
        return index.search(query, **options), "global"
    return hits, "topic"
