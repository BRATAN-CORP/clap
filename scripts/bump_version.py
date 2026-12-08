"""Bump the release version in every place that carries it.

The version lives in three files that must move together — pyproject.toml
(the build metadata), src/clap_compiler/__init__.py (the runtime constant),
and CHANGELOG.md (the notes heading). test_package_version_matches_project_metadata
catches a drift between the first two, but only after CI chews on the
branch for five minutes; this script makes the correct edit the easy edit.

usage: python3 scripts/bump_version.py 0.126.0
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    if len(sys.argv) != 2 or not re.fullmatch(r"\d+\.\d+\.\d+", sys.argv[1]):
        print("usage: python3 scripts/bump_version.py X.Y.Z", file=sys.stderr)
        return 2
    version = sys.argv[1]

    pyproject = ROOT / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8")
    text, n = re.subn(r'^version = "[^"]+"', f'version = "{version}"', text, count=1, flags=re.M)
    if n != 1:
        print("pyproject.toml: version line not found", file=sys.stderr)
        return 1
    pyproject.write_text(text, encoding="utf-8")

    init = ROOT / "src/clap_compiler/__init__.py"
    text = init.read_text(encoding="utf-8")
    text, n = re.subn(r'^__version__ = "[^"]+"', f'__version__ = "{version}"', text, count=1, flags=re.M)
    if n != 1:
        print("src/clap_compiler/__init__.py: __version__ not found", file=sys.stderr)
        return 1
    init.write_text(text, encoding="utf-8")

    changelog = ROOT / "CHANGELOG.md"
    text = changelog.read_text(encoding="utf-8")
    if f"## {version}" not in text:
        # seed the entry right under the header so release_notes.py finds it;
        # the prose is still a human's job — the heading is the machine's
        text = text.replace(
            "# Changelog\n",
            f"# Changelog\n\n## {version}\n\nTODO: write the release notes.\n",
            1,
        )
        changelog.write_text(text, encoding="utf-8")
        print(f"seeded the CHANGELOG entry for {version} — write the notes")
    print(f"bumped to {version} in pyproject.toml and __init__.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
