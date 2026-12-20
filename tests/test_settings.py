import pytest

from vec2context import settings


def test_registry_covers_core_groups_and_redacts_paths(monkeypatch):
    monkeypatch.setenv("VEC_HOME", "/secret/path/vault")
    monkeypatch.setenv("VEC_PROJECT", "/secret/repo")
    monkeypatch.setenv("VEC_TRACK_USAGE", "sidecar")
    snap = settings.snapshot(redact_paths=True)
    assert snap["VEC_HOME"]["value"] == "<configured>"
    assert snap["VEC_PROJECT"]["value"] == "<configured>"
    assert snap["VEC_TRACK_USAGE"]["value"] == "sidecar"
    assert snap["VEC_TRACK_USAGE"]["valid"] is True
    assert settings.get("VEC_TRACK_USAGE") == "sidecar"


def test_invalid_setting_rejected(monkeypatch):
    monkeypatch.setenv("VEC_VECTOR_BACKEND", "unknown")
    with pytest.raises(ValueError):
        settings.get("VEC_VECTOR_BACKEND")
    assert settings.snapshot()["VEC_VECTOR_BACKEND"]["valid"] is False
