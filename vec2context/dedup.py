"""Exact candidate pruning for duplicate and policy checks, not approximate recall."""

from collections import defaultdict
from dataclasses import dataclass

from .conflicts import claim
from .retrieval import terms
from .store import digest


def normalized(text):
    return " ".join(text.casefold().split())


def prefix(words):
    # Global lexical order. J > .94 implies overlap of the prefixes: if
    # their first common term lay beyond either prefix, too few terms remain.
    ordered = sorted(words)
    return tuple(ordered[: len(ordered) - (94 * len(ordered) // 100) + 1])


@dataclass(frozen=True)
class Features:
    title: str
    content_hash: str
    prefix: tuple[str, ...]
    length: int
    policy: tuple | None


def features(note):
    words = set(terms(note.content))
    return Features(normalized(note.title), digest(normalized(note.content)),
                    prefix(words), len(words), claim(note))


class CandidateIndex:
    """Rebuild compact postings from validated (optionally cached) features.

    Include exact body, title and policy matches independently of similarity.
    Preserve original vault order, including which conflict wins.
    """

    def __init__(self, docs, feature_for=features):
        self.rows = []
        self.exact = defaultdict(list)
        self.titles = defaultdict(list)
        self.policies = defaultdict(list)
        self.postings = defaultdict(list)
        for doc in docs:
            if doc.status != "active":
                continue
            f = feature_for(doc)
            i = len(self.rows)
            self.rows.append((doc, f))
            self.exact[f.content_hash].append(i)
            self.titles[f.title].append(i)
            if f.policy:
                self.policies[f.policy[0]].append(i)
            for word in f.prefix:
                self.postings[word].append(i)

    def candidates(self, incoming):
        selected = set(self.exact.get(incoming.content_hash, ()))
        selected.update(self.titles.get(incoming.title, ()))
        if incoming.policy:
            selected.update(self.policies.get(incoming.policy[0], ()))
        if incoming.length > 12:
            for word in incoming.prefix:
                for i in self.postings.get(word, ()):
                    length = self.rows[i][1].length
                    if 100 * min(length, incoming.length) >= 94 * max(length, incoming.length):
                        selected.add(i)
        return (self.rows[i] for i in sorted(selected))
