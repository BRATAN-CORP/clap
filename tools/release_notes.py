#!/usr/bin/env python3
"""Extract release notes for one exact version from CHANGELOG.md."""

import argparse
import re
import sys
from pathlib import Path


def extract_release_notes(changelog: str, version: str) -> str:
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?", version):
        raise ValueError(f"invalid release version: {version}")
    pattern = re.compile(rf"^## {re.escape(version)}\s*$", re.MULTILINE)
    match = pattern.search(changelog)
    if not match:
        raise ValueError(f"CHANGELOG.md has no release section for {version}")
    next_heading = re.compile(r"^## ", re.MULTILINE).search(changelog, match.end())
    end = next_heading.start() if next_heading else len(changelog)
    body = changelog[match.end() : end].strip()
    if not body:
        raise ValueError(f"CHANGELOG.md release section for {version} is empty")
    return body + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--changelog", type=Path, default=Path("CHANGELOG.md"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        notes = extract_release_notes(
            args.changelog.read_text(encoding="utf-8"), args.version
        )
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"release notes error: {exc}", file=sys.stderr)
        return 1
    if args.output:
        args.output.write_text(notes, encoding="utf-8")
    else:
        print(notes, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
