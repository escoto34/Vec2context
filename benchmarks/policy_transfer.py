"""Small held-out-style stress fixture. Authored locally, never an independent external test."""
import json
from statistics import mean
import time
import sqlite3
import os
from unittest.mock import patch

from vec2context.preventive import plan_recall
from vec2context.retrieval import Index, tokens

NOTES = [
    ("User authentication", "A browser login expires after thirty minutes of inactivity."),
    ("Machine credentials", "Service credentials have a lifetime of six hours."),
    ("Shipping packages", "Publish stable releases only from a tag with two signatures."),
    ("Web publishing", "Editors may publish articles after a single review."),
    ("Database backup", "Prune nightly copies only after a full month."),
    ("Audit retention", "Keep compliance logs for a full year."),
    ("Image processing", "Remove redundant camera snapshots after import."),
    ("Despliegue de pruebas", "Las versiones candidatas se instalan en staging los jueves."),
    ("Acceso al portal", "La sesión se revoca al cambiar la contraseña."),
    ("Copias de seguridad", "Los respaldos de archivos se trasladan a cinta cada semana."),
]
CASES = [
    ("Review browser inactivity limits", 0), ("Cambia el login del navegador", 0),
    ("Review service credential lifetime", 1), ("Change machine credentials", 1),
    ("Review requirements for tagging stable packages", 2), ("Publish a stable release", 2),
    ("Publish a new web article", 3), ("Review editor permissions for articles", 3),
    ("Revisa las copias nocturnas de la base de datos", 4), ("Prune old database backups", 4),
    ("Change the audit log retention period", 5), ("Review compliance log expiry", 5),
    ("Remove old camera snapshots", 6), ("Fix the staging deployment calendar", 7),
    ("Revisa las sesiones del portal", 8), ("Change password revocation rules", 8),
    ("Revisa los respaldos a cinta", 9), ("Review archival tape rotation", 9),
    ("What time is sunrise?", None), ("Migrate the CSS theme", None),
    ("Review the lunch menu", None), ("Hola", None),
]


def evaluate(index, focus, mmr):
    hits, ranks, negatives, costs, latency = [], [], [], [], []
    with patch.dict(os.environ, VEC_INTENT_FOCUS=str(focus), VEC_MMR=str(mmr)):
        for prompt, target in CASES:
            start = time.perf_counter()
            plan = plan_recall(prompt)
            rows = index.search(plan.query, limit=3, budget=320) if plan else []
            latency.append((time.perf_counter()-start)*1000)
            costs.append(tokens(json.dumps(rows, ensure_ascii=False)))
            ids = [row["id"] for row in rows]
            if target is None:
                negatives.append(not ids)
            else:
                hits.append(str(target) in ids)
                ranks.append(1/(1+ids.index(str(target))) if hits[-1] else 0)
    return dict(recall3=mean(hits), mrr=mean(ranks), abstention=mean(negatives),
                estimated_tokens=mean(costs), mean_ms=mean(latency))


def run():
    with sqlite3.connect(":memory:") as db:
        index = Index(db)
        index.put_many([dict(id=str(i), level=2, title=title, content=text, tags=[],
                             entities=[], relations=[], confidence=.8, importance=.6, validation="user")
                        for i, (title, text) in enumerate(NOTES)])
        return {f"focus={f},mmr={m}": evaluate(index, f, m) for f in (0, 1) for m in (0, 1)}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
