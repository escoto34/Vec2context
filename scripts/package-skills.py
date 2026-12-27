"""Package the four standalone skills with their license for GitHub Releases."""

from pathlib import Path
import tomllib
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
version = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
target = root / "dist" / f"vec2context-skills-{version}.zip"
target.parent.mkdir(exist_ok=True)
with ZipFile(target, "w", ZIP_DEFLATED) as archive:
    archive.write(root / "LICENSE", "LICENSE")
    for path in sorted((root / "skills").glob("vec-*/SKILL.md")):
        archive.write(path, path.relative_to(root / "skills"))
print(target)
