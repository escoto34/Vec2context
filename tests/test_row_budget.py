import random

from vec2context.budget import RowBudget
from vec2context.retrieval import tokens
from vec2context.store import dump


def test_incremental_budget_matches_full_json():
    rng = random.Random(59)
    for budget in range(1, 320, 3):
        expected = []
        actual = []
        meter = RowBudget(actual, budget)
        for i in range(25):
            row = {
                "id": str(i),
                "text": "".join(rng.choices('é🧭"\\\n中文', k=rng.randrange(35))),
            }
            fits = tokens(dump(expected + [row])) <= budget
            if fits:
                expected.append(row)
            assert meter.try_append(row) == fits
            assert actual == expected
            assert meter.used == tokens(dump(expected))
            if i == 12:
                meter = RowBudget(actual, budget)
