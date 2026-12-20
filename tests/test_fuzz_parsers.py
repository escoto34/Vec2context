"""Deterministic fuzz and property checks for parsers, scopes, and recovery."""

import random
import string

import pytest

from vec2context.conflicts import claim
from vec2context.evidence_policy import _selected_hash, _selector_parts
from vec2context.retrieval import terms
from vec2context.scope import is_exception, normalize_scope, parse_scope, scopes_conflict, scopes_overlap
from vec2context.store import Draft, Vault

_KEYS = ("env", "component", "version", "region", "feature", "mode", "role")
_VALS = ("prod", "dev", "staging", "frontend", "backend", "api", "v1.0", "2.x")


def test_scope_properties_deterministic():
    rng = random.Random(20261220)
    for _ in range(250):
        k_sample = rng.sample(_KEYS, rng.randint(1, 4))
        pairs = [(k, rng.choice(_VALS)) for k in k_sample]
        raw1 = ", ".join(f"{k}={v}" for k, v in pairs)
        rng.shuffle(pairs)
        raw2 = ";".join(f" {k.upper()} = {v.upper()} " for k, v in pairs)
        n1 = normalize_scope(raw1)
        n2 = normalize_scope(raw2)
        assert n1 == n2
        assert normalize_scope(n1) == n1
        assert scopes_conflict(n1, n2)
        assert scopes_overlap(n1, n2)
        assert not is_exception(n1, n2)
        assert is_exception(None, n1)
        assert parse_scope(n1) == parse_scope(n2)


def test_scope_fuzz_never_unexpected_exception():
    rng = random.Random(20261221)
    alphabet = string.ascii_letters + string.digits + "=,;:/_-.\x00\n\t "
    for _ in range(300):
        text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 48)))
        try:
            normalized = normalize_scope(text)
            assert normalize_scope(normalized) == normalized
        except ValueError:
            pass


def test_terms_and_claim_fuzz():
    rng = random.Random(20261222)
    alphabet = string.ascii_letters + string.digits + "_-./ \t\náéíóúñÁÉÍÓÚÑ"
    for _ in range(200):
        title = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 60))).strip() or "Rule"
        body = "".join(rng.choice(alphabet) for _ in range(rng.randint(12, 160))).strip()
        if len(body) < 12:
            body = body.ljust(12, "x")
        assert isinstance(terms(title + " " + body), list)
        d = Draft(title=title, content=body, source="fuzz", evidence=["check"])
        result = claim(d)
        assert result is None or len(result) == 2


def test_selector_and_value_parser_fuzz():
    for bad in ("", "no_slash", "/a~2b", "/secret", "/api_key", "/password", "/token", "/" + "a/" * 15):
        with pytest.raises(ValueError):
            _selector_parts(bad)
    for raw in (b"", b"{bad", b'{"a":1,"a":2}', b"[]"):
        with pytest.raises(ValueError):
            _selected_hash(raw, "/a", "json")
    for raw in (b"", b"[bad", b"a = ["):
        with pytest.raises(ValueError):
            _selected_hash(raw, "/a", "toml")


def test_parse_note_fuzz_rejects_corrupt_markdown(tmp_path, monkeypatch):
    monkeypatch.setenv("VEC_HOME", str(tmp_path / "vault"))
    monkeypatch.setenv("VEC_PROJECT", "fuzz-parse")
    v = Vault()
    samples = [
        "",
        "---",
        "---\n{}\n---\n",
        "---\n{\"id\":\"a\",\"id\":\"b\"}\n---\nbody text here",
        "---\nnot json\n---\nbody text here",
        "abc\n{}\n---\nbody text here",
        "---\n{}\n---\n\x00nullbyte",
    ]
    for sample in samples:
        with pytest.raises(ValueError):
            v._parse_note("0" * 32, sample)


def test_journal_rejects_seeded_mutations(tmp_path, monkeypatch):
    import io
    from vec2context import call, journal

    monkeypatch.setenv("VEC_HOME", str(tmp_path / "vault"))
    monkeypatch.setenv("VEC_PROJECT", "journal-fuzz")
    monkeypatch.delenv("VEC_E5_DIR", raising=False)
    call("memory_store", dict(title="Fixture", content="The release requires a build.",
                              source="test", evidence=["local"]))
    with Vault().open(index=False) as v:
        with monkeypatch.context() as patch:
            patch.setattr(journal, "recover", lambda _: None)
            journal.commit(v, list(v._records()))
        raw = (v.root / journal.PENDING).read_bytes()
    assert len(list(journal._rows(io.BytesIO(raw)))) == 1
    rng = random.Random(20261223)
    for _ in range(100):
        damaged = bytearray(raw)
        damaged[rng.randrange(len(raw))] ^= 1 << rng.randrange(8)
        with pytest.raises(ValueError):
            list(journal._rows(io.BytesIO(damaged)))
