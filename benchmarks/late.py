"""Calibrate thresholds on synthetic late facts with unrelated queries."""

import json
import os
import sqlite3
from contextlib import closing
from vec2context.retrieval import Index, _embed, _load

CASES = [
    ("Cuando llueve viajo en el metro.", "how do I travel when it rains"),
    (
        "El desayuno favorito es pan con aguacate.",
        "what do I like to eat for breakfast",
    ),
    (
        "Los lunes por la noche ensayo con mi guitarra.",
        "which instrument do I play on Monday nights",
    ),
    ("El perro se llama Canela.", "what is the name of my dog"),
    (
        "Cada verano visito a mis abuelos en Lisboa.",
        "where do I visit my grandparents in summer",
    ),
    (
        "El despliegue necesita dos revisiones independientes.",
        "how many reviewers are required for deployment",
    ),
    ("Para los exámenes estudio en la biblioteca.", "where do I study for exams"),
    (
        "Para renovar los certificados se usa un temporizador de systemd.",
        "what renews the certificates",
    ),
]
NEGATIVE = [
    "coffee grinder",
    "Where did I park the car?",
    "Who manages my bank account?",
    "which hospital treats migraines",
    "how to install matplotlib",
    "how old is my sister",
    "Where is the swimming pool",
    "when was my last holiday in Mexico",
]


def measure():
    if not os.getenv("VEC_E5_DIR"):
        raise ValueError("Set VEC_E5_DIR")
    with closing(sqlite3.connect(":memory:")) as db:
        i = Index(db)
        for n, (fact, _) in enumerate(CASES):
            i.put(
                dict(
                    id=str(n),
                    level=3,
                    title="Diario",
                    tags=[],
                    entities=[],
                    content="Se registraron pagos mensuales en la contabilidad. " * 90
                    + "\n"
                    + (fact + " ") * 10,
                    relations=[],
                    confidence=0.9,
                    importance=0.8,
                    validation="verified",
                )
            )
        tokenizer, _ = _load(i.directory)
        samples = []
        for query in [q for _, q in CASES] + NEGATIVE:
            vector = _embed(i.directory, [tokenizer.encode("query: " + query).ids])[0]
            samples.append(i.vectors.nearest(vector, None, len(CASES)))
        return {
            str(cutoff): dict(
                correct_top1=sum(
                    row[0][0] == str(n) and row[0][1] >= cutoff
                    for n, row in enumerate(samples[: len(CASES)])
                ),
                false_hits=sum(row[0][1] >= cutoff for row in samples[len(CASES) :]),
            )
            for cutoff in (0.80, 0.81, 0.82, 0.83, 0.84, 0.85)
        }


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
