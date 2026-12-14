"""Synthetic, offline policy ablation. Retrieval accuracy is not LLM accuracy."""

import json
import os
from pathlib import Path
from statistics import mean, median
import tempfile
import time
from unittest.mock import patch

from vec2context import call
from vec2context.evidence_policy import bind
from vec2context.preventive import plan_recall
from vec2context.retrieval import tokens
from vec2context.store import Vault, dump

# Each note expresses a different project decision. Questions deliberately
# include some lexical gaps, generic tasks and unrelated requests.
NOTES = [
    ("auth", "Authentication policy", "Use opaque server-side sessions; signed browser credentials are not part of the design."),
    ("db", "Database migration policy", "Take a verified backup before applying schema changes in staging."),
    ("ui", "Frontend design", "The interface uses the existing component library and accessible controls."),
    ("api", "Backend API contract", "Preserve the versioned routes and the existing response format."),
    ("deploy", "Deployment release", "Release only tagged builds after the production readiness check."),
    ("tests", "Testing fixtures", "Run integration tests against isolated ephemeral fixtures."),
    ("perf", "Performance benchmark", "Measure p95 latency on the same fixed dataset before changing the cache."),
    ("backup", "Backup retention", "Keep encrypted snapshots for 35 days before pruning them."),
    ("dep", "Dependency compatibility", "Do not upgrade the framework until the compatibility suite passes."),
    ("checkpoint", "Current checkpoint", "Next step: finish the accessibility tests and review the pull request."),
]
CASES = [
    ("Añade un login", "auth"), ("Implement authentication", "auth"),
    ("Add a sign-in page", "auth"), ("Añade autenticación", "auth"),
    ("Migra el esquema", "db"), ("Change the database migration", "db"),
    ("Refactor CSS", "ui"), ("Mejora la interfaz", "ui"),
    ("Add endpoints", "api"), ("Modifica las rutas", "api"),
    ("Deploy the new build", "deploy"), ("Publica la versión", "deploy"),
    ("Add unit tests", "tests"), ("Agrega pruebas", "tests"),
    ("Reduce latency", "perf"), ("Optimiza rendimiento", "perf"),
    ("Restore the backups", "backup"), ("Revisa la retención", "backup"),
    ("Update dependencies", "dep"), ("Actualiza las dependencias", "dep"),
    ("Continúa", "checkpoint"), ("Resume", "checkpoint"),
    ("Hola", None), ("What is 2+2?", None), ("Capital de Turquía", None),
    ("How does a volcano work?", None), ("Tell me a joke", None),
    ("Explain why the sky is blue", None), ("password=syntheticvalue", None),
    ("Thanks", None),
]


def measure():
    ids = {}
    for name, title, content in NOTES:
        result = call("memory_store", dict(title=title, content=content,
                      source="synthetic/" + name, evidence=["Synthetic fixture"],
                      validation="verified", level=1 if name == "checkpoint" else 2))
        if not result["ok"]:
            raise RuntimeError(result)
        ids[name] = result["items"][0]["id"]
    methods = ("explicit_only", "raw_query", "preventive_compact", "preventive_advanced", "all_advanced")
    data = {}
    for method in methods:
        positives, negatives, sizes, latencies, precision, calls = [], [], [], [], [], 0
        for prompt, expected in CASES:
            start = time.perf_counter_ns()
            result = None
            if method == "raw_query":
                from vec2context.store import screen
                try:
                    screen(prompt)
                except ValueError:
                    pass
                else:
                    result = call("context_retrieve", {"query": prompt, "limit": 3, "budget": 320})
            elif method != "explicit_only":
                plan = plan_recall(prompt, mode="all" if method == "all_advanced" else "conservative",
                                   profile="compact" if method == "preventive_compact" else "advanced")
                if plan:
                    result = call("context_retrieve", {"query": plan.query, "limit": plan.limit, "budget": plan.budget})
            calls += result is not None
            rows = result.get("items", []) if result else []
            found = {row["id"] for row in rows if "summary" in row or "content" in row}
            if expected:
                hit = ids[expected] in found
                positives.append(hit)
                precision.append(int(hit) / max(1, len(found)))
            else:
                negatives.append(not found)
            sizes.append(tokens(dump(rows)) if result is not None else 0)
            latencies.append((time.perf_counter_ns() - start) / 1e6)
        data[method] = dict(cases=len(CASES), retrieval_calls=calls, positive_recall=mean(positives),
                            positive_precision=mean(precision), negative_abstention=mean(negatives),
                            mean_estimated_item_tokens=mean(sizes), median_ms=median(latencies))
    return data, ids


def evidence_bench(root, ids):
    path = root / "policy.json"
    path.write_text('{"policy":{"auth":"opaque"},"other":0}')
    key = ids["auth"]
    with Vault().open(index=False) as vault:
        bind(vault, key, path.name, selector="/policy/auth", expected="opaque")
    result = {}
    for policy in ("off", "warn", "strict"):
        samples, sizes = [], []
        with patch.dict(os.environ, {"VEC_EVIDENCE_POLICY": policy}):
            for _ in range(50):
                start = time.perf_counter_ns()
                row = call("context_retrieve", {"query": "authentication", "limit": 3, "budget": 320})
                samples.append((time.perf_counter_ns() - start) / 1e6)
                sizes.append(tokens(dump(row["items"])))
            first = call("memory_get", {"id": key})
            path.write_text('{"policy":{"auth":"opaque"},"other":1}')
            unchanged = call("memory_get", {"id": key})
            path.write_text('{"policy":{"auth":"signed"},"other":1}')
            changed = call("memory_get", {"id": key})
            result[policy] = dict(median_retrieval_ms=median(samples), mean_estimated_item_tokens=mean(sizes),
                                  initial_review=first["items"][0].get("review") if first["items"] else None,
                                  unrelated_edit_review=unchanged["items"][0].get("review") if unchanged["items"] else None,
                                  changed_read_allowed=changed["ok"],
                                  changed_review=changed["items"][0].get("review") if changed["items"] else None)
            path.write_text('{"policy":{"auth":"opaque"},"other":0}')
    return result


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "repo"
        root.mkdir()
        env = dict(VEC_HOME=str(Path(tmp) / "vault"), VEC_PROJECT=str(root),
                   VEC_CONTEXT_POLICY="off", VEC_EVIDENCE_POLICY="off", VEC_RELATION_DEPTH="0",
                   VEC_PREVENTIVE_RECALL="off", VEC_VECTOR_BACKEND="exact")
        with patch.dict(os.environ, env, clear=False):
            for name in ("VEC_TELEMETRY_FILE", "VEC_TELEMETRY_SESSION", "VEC_E5_DIR", "VEC_EVIDENCE_ROOT"):
                os.environ.pop(name, None)
            retrieval, ids = measure()
            print(json.dumps({"synthetic": True, "retrieval": retrieval, "evidence": evidence_bench(root, ids)}, indent=2))


if __name__ == "__main__":
    main()
