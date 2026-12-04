"""Create the GitHub release (and tag) for the version in pyproject.toml.

The release pipeline only fires on the tag, and the tag is created by
`gh release create` — forgetting that step after merging the version-bump
PR silently means no release at all (this has happened twice). This script
makes the step trivial and correct: reads the version, extracts the notes
from CHANGELOG.md verbatim, creates or updates the release.

Usage: python3 scripts/tag_release.py [title]
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    version = re.search(
        r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M
    ).group(1)
    tag = f"v{version}"
    changelog = (ROOT / "CHANGELOG.md").read_text()
    match = re.search(rf"^## {re.escape(version)}\n(.*?)(?=^## |\Z)", changelog, re.M | re.S)
    if not match:
        print(f"no CHANGELOG entry for {version} — write it first", file=sys.stderr)
        return 2
    notes = f"## {version}\n" + match.group(1).strip() + "\n"
    title = sys.argv[1] if len(sys.argv) > 1 else version
    notes_file = Path(f"/tmp/clap-release-notes-{version}.md")
    notes_file.write_text(notes)
    existing = subprocess.run(
        ["gh", "release", "view", tag, "--repo", "BRATAN-CORP/clap"],
        capture_output=True, text=True,
    )
    if existing.returncode == 0:
        subprocess.run(
            ["gh", "release", "edit", tag, "--notes-file", str(notes_file), "--title", title, "--repo", "BRATAN-CORP/clap"],
            check=True,
        )
        print(f"updated existing release {tag}")
        return 0
    subprocess.run(
        ["gh", "release", "create", tag, "--notes-file", str(notes_file), "--title", title, "--target", "main", "--repo", "BRATAN-CORP/clap"],
        check=True,
    )
    print(f"created release {tag} — pipeline firing")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
