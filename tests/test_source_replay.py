from benchmarks import source_replay as replay


def test_growing_replay_is_paired_and_keeps_old_target_out_of_recent(monkeypatch):
    notes = [(f"Symbol{i}", f"demo/file{i}.py") for i in range(40)]
    monkeypatch.setattr(replay, "inventory", lambda _: notes.copy())
    rows = list(replay.cases("demo", 17))
    assert rows == list(replay.cases("demo", 17))
    assert len(rows) == 6
    for offset, size in ((0, 20), (3, 40)):
        group = rows[offset : offset + 3]
        assert {row["size"] for row, _, _ in group} == {size}
        assert len({prompt.splitlines()[-1] for _, prompt, _ in group}) == 1
        assert len({expected for _, _, expected in group}) == 1
        assert {row["arm"]: row["rank"] for row, _, _ in group} == {
            "empty": 0,
            "recent": 0,
            "F": 1,
        }
        for row, prompt, expected in group:
            assert (expected in prompt) == (row["arm"] == "F")


def test_scores_exact_path_without_logging_model_text(monkeypatch):
    monkeypatch.setattr(replay, "PACKAGES", ("mcp",))
    monkeypatch.setattr(
        replay, "cases", lambda package, seed: [({}, "question", "mcp/a.py")]
    )

    def chat(model, messages, seed, **kwargs):
        answer = "mcp/a.py\n" if seed == 17 else "extra mcp/a.py"
        return dict(
            message=dict(content=answer),
            input_tokens=8,
            output_tokens=4,
            done_reason="stop",
        )

    rows = list(replay.run("test", chat))
    assert [r["correct"] for r in rows] == [True, False]
    assert "extra" not in str(rows)


def test_exact_route_only_shortcuts_literal_queries(monkeypatch):
    monkeypatch.setattr(replay, "PACKAGES", ())
    monkeypatch.setattr(replay, "inventory", lambda _: [("LongName", "demo/path.py")])
    monkeypatch.setattr(replay.Index, "search", lambda *args, **kwargs: [])
    rows = [r for r in replay.transfer() if r["code"] == "exact_then_split"]
    assert len(rows) == 4
    for row in rows:
        assert row["first"] == row["found"] == int(row["query"] == "literal")
