"""Compare selector split decisions against a direct sum of squared errors."""
from random import Random
from statistics import mean

import pytest

from vec2context.success_orchestrator import _build_tree


@pytest.mark.parametrize("minimum", [1, 2, 4])
def test_tree_matches_exhaustive_split(minimum):
    rng = Random(740)
    for labels in [[1]*4 + [0]*8, [0]*4 + [1]*8, [rng.random() for _ in range(12)]]:
        def loss(group):
            avg = mean(group)
            return sum((v-avg)**2 for v in group)

        n = len(labels)
        best = min(range(minimum, n-minimum+1), key=lambda k: loss(labels[:k]) + loss(labels[k:]))
        indices = list(range(n))
        rng.shuffle(indices)
        root = _build_tree([[i] for i in range(n)], labels, indices, depth=0,
                           max_depth=1, min_leaf=minimum, prior=.5)
        assert root.threshold == best - .5
        assert root.left.count == best and root.right.count == n - best
