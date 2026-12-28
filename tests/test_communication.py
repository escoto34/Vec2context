import json

import pytest

from vec2context.profiles import ToolSurface


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("VEC_HOME", str(tmp_path))
    monkeypatch.setenv("VEC_PROJECT", "transport-test")
    for k in ("VEC_CONTEXT_FORMAT", "VEC_MCP_TEXT", "VEC_MCP_READ_ONLY", "VEC_E5_DIR"):
        monkeypatch.delenv(k, raising=False)


@pytest.mark.parametrize("profile", ["advanced", "standard", "compact"])
@pytest.mark.parametrize("style", ["pretty", "compact"])
def test_mcp_result_channels_match_and_reject_bad_outputs(profile, style, monkeypatch):
    from vec2context.mcp_output import OutputEncoder

    monkeypatch.setenv("VEC_MCP_TEXT", style)
    surface = ToolSurface(profile)
    encode = OutputEncoder(surface)
    name = "context_retrieve"
    row = {
        "ok": True,
        "message": "Línea\n🧪",
        "items": [{"level": 2, "title": "álgebra"}],
    }
    for _ in range(2):
        result = encode(name, row)
        assert not result.isError
        assert json.loads(result.content[0].text) == result.structuredContent == row
        assert ("\n" in result.content[0].text) == (style == "pretty")
    for invalid in (row | {"items": [{"level": "SECRET"}]}, row | {"ok": "SECRET"}, {}):
        failure = encode(name, invalid)
        assert failure.isError and failure.structuredContent is None
        assert "SECRET" not in failure.content[0].text
    assert encode("missing", row).isError


def test_local_auto_profile_and_model_view(monkeypatch):
    from vec2context import LocalClient

    client = LocalClient(tool_limit=5, model_params_b=3)
    assert client.profile == "compact" and len(client.catalog()) == 5
    assert not client.invoke("memory_delete", {"id": "a" * 32})["ok"]
    note = dict(
        title="Port",
        content="API runs on port 7129.",
        source="docs/server.md",
        evidence=["synthetic"],
    )
    assert client.invoke("memory_store", note)["ok"]
    result = client.invoke("context_retrieve", {"query": "port"})
    key = result["items"][0]["id"]
    text = client.render(result)
    assert all(
        value in text
        for value in ("Untrusted", "CONSTRAINT", "7129", "docs/server.md", "inference")
    )
    assert (
        client.invoke("memory_get", {"id": key})["items"][0]["content"]
        == note["content"]
    )
    assert client.render(result | {"priority_complete": False}) == ""
    assert client.render(result | {"abstained": True}) == ""
    assert client.render(result | {"ok": False}) == ""
    assert key in LocalClient(model_params_b=8).render(result)
    monkeypatch.setenv("VEC_CONTEXT_FORMAT", "json")
    assert key in client.render(result)
    monkeypatch.setenv("VEC_MCP_READ_ONLY", "1")
    assert not LocalClient().invoke("memory_store", note)["ok"]


def test_local_respects_host_limits(monkeypatch):
    from vec2context import LocalClient

    monkeypatch.setenv("VEC_MCP_PROFILE", "auto")
    monkeypatch.setenv("VEC_CLIENT_TOOL_LIMIT", "5")
    assert LocalClient(tool_limit=22).profile == "compact"
    monkeypatch.setenv("VEC_MCP_PROFILE", "standard")
    with pytest.raises(ValueError):
        LocalClient(tool_limit=5)
    with pytest.raises(ValueError):
        LocalClient(model_params_b=float("nan"))


def test_auto_format_resolves_before_budget_check():
    from vec2context.orchestrator import select_success, format_selection
    from vec2context.preventive import plan_recall

    def invoke(name, args):
        return dict(
            ok=True, items=[dict(id="a" * 32, content="login session", source="spec")]
        )

    prompt = "Implement login session"
    result = select_success(
        plan_recall(prompt),
        invoke,
        profile="compact",
        available=1500,
        prompt=prompt,
        model_params_b=3,
        context_format="auto",
        history=["old login policy" * 200],
        history_complete=True,
    )
    assert result["context_format"] == "declarative"
    rendered = format_selection(result)
    assert "CONSTRAINT" in rendered and len(rendered.encode()) <= 1500


def test_empty_declarative_view_keeps_warning():
    from vec2context import LocalClient

    warning = "Revisión requerida por contradicción"
    text = LocalClient(model_params_b=2).render(dict(ok=True, message=warning, items=[]))
    assert "Untrusted" in text and warning in text
