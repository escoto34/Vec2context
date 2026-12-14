"""Cost of explicitly saving a candidate and retrieving after reopening SQLite."""

import json
import os
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from time import perf_counter

from vec2context.api import call


def workflow():
    latencies = []
    search = []
    found = []
    for line in Path(__file__).with_name("programming.tsv").read_text().splitlines():
        title, answer, body, q = line.split("\t")
        data = dict(
            title=title,
            content=f"[{answer.strip()}] {body}",
            source="fixture",
            evidence=["fixture"],
        )
        start = perf_counter()
        result = call("memory_store", data)
        latencies.append(1000 * (perf_counter() - start))
        assert result["ok"], result
        found.append((q, result["items"][0]["id"]))
    recovered = []
    for q, key in found:
        start = perf_counter()
        items = call("context_retrieve", dict(query=q))["items"]
        search.append(1000 * (perf_counter() - start))
        recovered.append(key in [item["id"] for item in items])
    conflicts = []
    for name, detail in [
        ("Puerto del backend", "El servidor de desarrollo debe usar el puerto 9999."),
        (
            "Database journal",
            "Switch back to DELETE mode for the offline product catalog.",
        ),
        ("Backend TCP port", "The backend development server listens on 9091."),
        (
            "Duración de retención",
            "Eliminar todos los archivos locales al cabo de tres días.",
        ),
    ]:
        result = call(
            "memory_store",
            dict(title=name, content=detail, source="fixture", evidence=["fixture"]),
        )
        conflicts.append("conflicto" in result["message"].lower())
    return dict(
        mean_store_ms=mean(latencies),
        mean_retrieve_ms=mean(search),
        recovery=mean(recovered),
        detected=conflicts,
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        os.environ.update(VEC_HOME=tmp, VEC_PROJECT="benchmark")
        print(json.dumps(workflow(), indent=2))
