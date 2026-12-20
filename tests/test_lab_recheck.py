import json
import os
from types import SimpleNamespace

from benchmarks import lab_recheck


def test_recheck_isolates_each_vault(monkeypatch):
    paths = []
    monkeypatch.setenv("VEC_TELEMETRY_FILE", "never-read")
    monkeypatch.setenv("VEC_TRACK_USAGE", "sidecar")

    def run(cmd, *, env, **kwargs):
        assert "VEC_TELEMETRY_FILE" not in env and "VEC_TRACK_USAGE" not in env
        paths.append(env["VEC_HOME"])
        assert os.path.isdir(paths[-1])
        return SimpleNamespace(returncode=0, stdout=json.dumps({"metric": 1}))

    monkeypatch.setattr(lab_recheck.subprocess, "run", run)
    report = lab_recheck.evaluate(["context"], [], None)
    assert report["context_budget"]["status"] == "measured"
    assert report["usage"]["status"] == report["ollama"]["status"] == "pending"
    assert len(set(paths)) == len(paths) > 1 and not any(map(os.path.exists, paths))


def test_failed_or_missing_backend_is_never_measured(monkeypatch):
    monkeypatch.setattr(lab_recheck, "find_spec", lambda _: None)
    monkeypatch.setattr(lab_recheck.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(returncode=1, stderr="failed"))
    report = lab_recheck.evaluate(["storage", "ann"], [], None)
    assert report["manifest"]["status"] == report["advanced"]["status"] == "blocked"
    assert report["usage"]["status"] == "failed"
