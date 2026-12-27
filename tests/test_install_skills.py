from pathlib import Path
import sys

import pytest

from vec2context.install_skills import main


def test_install_selected_skill(tmp_path, monkeypatch):
    root = tmp_path / "agent skills"
    monkeypatch.setattr(sys, "argv", ["vec2context-skills", "vec-recall", str(root)])
    main()
    installed = root / "vec-recall/SKILL.md"
    source = Path(__file__).resolve().parents[1] / "skills/vec-recall/SKILL.md"
    assert installed.read_bytes() == source.read_bytes()
    assert list(root.iterdir()) == [installed.parent]
    installed.write_text("local edits")
    with pytest.raises(SystemExit, match="2"):
        main()
    assert installed.read_text() == "local edits"


def test_reject_unknown_skill(tmp_path, monkeypatch):
    monkeypatch.setattr(
        sys, "argv", ["vec2context-skills", "../outside", str(tmp_path)]
    )
    with pytest.raises(SystemExit, match="2"):
        main()
    assert not list(tmp_path.iterdir())
