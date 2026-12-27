"""Install a selected, bundled skill into a user-specified agent directory."""

import argparse
from pathlib import Path


def main():
    package = Path(__file__).resolve().parent
    root = package / "skills"
    if not root.is_dir():  # Source checkout or editable install.
        root = package.parent / "skills"
    skills = {p.parent.name: p for p in root.glob("vec-*/SKILL.md")}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skill", choices=sorted(skills))
    parser.add_argument(
        "destination", type=Path, help="Parent directory, e.g. .agents/skills"
    )
    args = parser.parse_args()
    target = args.destination / args.skill
    try:
        content = skills[args.skill].read_bytes()
        target.mkdir(parents=True)
        with (target / "SKILL.md").open("xb") as output:
            output.write(content)
    except OSError as exc:
        parser.error(str(exc))
    print(target / "SKILL.md")


if __name__ == "__main__":
    main()
