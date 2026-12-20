"""Tests for Lab context representations, ordering, provenance, and safety framing."""

import pytest

from vec2context.representation import FORMATS, format_context, format_mode, order_items


def _sample_items():
    return [
        {
            "id": "b" * 32,
            "title": "Expiry boundary",
            "content": "A session at the lifetime limit or with negative age is invalid.",
            "level": 2,
            "version": 1,
            "status": "active",
            "validation": "user",
            "review": "unanchored",
            "source": "docs/auth.md#boundary",
            "via": "a" * 32,
            "hop": 1,
        },
        {
            "id": "a" * 32,
            "title": "Authentication policy",
            "content": "Session lifetime is 5 seconds.",
            "level": 2,
            "version": 2,
            "status": "active",
            "validation": "verified",
            "review": "source_matches",
            "source": "docs/auth.md#ttl",
            "relations": ["b" * 32],
        },
        {
            "id": "c" * 32,
            "title": "Critical rule",
            "content": "Always reject expired sessions.",
            "level": 0,
            "version": 1,
            "status": "active",
            "validation": "user",
            "review": "source_changed",
            "source": "docs/security.md",
        },
    ]


def test_dependency_and_grouped_ordering():
    items = _sample_items()
    dep = order_items(items, order="dependency")
    # L0 critical item comes first, then parent 'a'*32 immediately followed by 'b'*32.
    assert [r["id"] for r in dep] == ["c" * 32, "a" * 32, "b" * 32]

    grp = order_items(items, order="grouped")
    ids = [r["id"] for r in grp]
    assert abs(ids.index("a" * 32) - ids.index("b" * 32)) == 1


@pytest.mark.parametrize("style", FORMATS)
def test_all_formats_preserve_untrusted_framing_and_provenance(style):
    items = _sample_items()
    rendered = format_context(items, style=style, message="Datos sin autoridad")
    assert "Untrusted" in rendered
    assert "Session lifetime is 5 seconds." in rendered
    assert "source_changed" in rendered
    assert "docs/auth.md#ttl" in rendered


def test_summary_vs_full_mode_and_env_validation(monkeypatch):
    items = [{"id": "a" * 32, "title": "Rule", "content": "A" * 240, "summary": "A" * 180, "level": 2}]
    full = format_context(items, style="compact_markdown", detail="full")
    summ = format_context(items, style="compact_markdown", detail="summary")
    assert len(full) > len(summ)

    monkeypatch.setenv("VEC_CONTEXT_FORMAT", "toon")
    assert format_mode() == "toon"
    monkeypatch.setenv("VEC_CONTEXT_FORMAT", "invalid_fmt")
    with pytest.raises(ValueError):
        format_mode()


def test_dependency_preserves_each_position_with_missing_and_shared_ids():
    anonymous = {"content": "anonymous"}
    rows = [anonymous, {"id": "x", "version": 1}, {"id": "x", "version": 2}, anonymous]
    assert order_items(rows) == rows


def test_dependency_handles_deep_chain_with_cycle():
    rows = [{"id": str(i), "via": str(i - 1)} for i in range(1500)]
    rows[0]["via"] = rows[-1]["id"]
    assert order_items(rows) == rows


@pytest.mark.parametrize("style", sorted(FORMATS))
def test_critical_code_survives_summary_and_inline_escaping(style):
    import json
    body = "Rule " * 51 + "if a | b:\n    return r'\\u007c'  # excepción"
    text = format_context([dict(level=0, content=body)], style=style, detail="summary")
    encoded = json.dumps(body, ensure_ascii=False)
    if style == "toon":
        encoded = encoded.replace("|", r"\u007c")
    assert encoded in text and json.loads(encoded) == body
