#!/usr/bin/env python3
"""Structural parity check between the English docs and their Russian mirror.

Translations legitimately differ in prose, so this compares only what must
stay identical across languages:

- asset references (`/assets/...` in poster/data-src/src attributes)
- proof-card counts on the demo pages
- interactive shell answer keys on the landing pages
- fenced code-block contents (commands are language-invariant)

Maintainer-facing documents (PLATFORM_VALIDATION, PUBLISHING, ROADMAP, ...)
intentionally exist only in English and are not mirrored; everything else in
docs/*.md that has a docs/ru/ counterpart is checked.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"

ASSET_RE = re.compile(r'(?:poster|data-src|src)="(/assets/[^"]+)"')
CARD_RE = re.compile(r'class="card proof-card"')
SHELL_KEY_RE = re.compile(r'^\s{2}"([^"]+)":\s*\{"out"', re.M)
CODEBLOCK_RE = re.compile(r"```(?:bash|sh|console|text)?\n(.*?)```", re.S)


def asset_refs(text: str) -> list[str]:
    return sorted(ASSET_RE.findall(text))


def card_count(text: str) -> int:
    return len(CARD_RE.findall(text))


def shell_keys(text: str) -> list[str]:
    return sorted(SHELL_KEY_RE.findall(text))


SHELL_DATA_RE = re.compile(r"<pre data-shell-data hidden>\n?(.*?)</pre>", re.S)


def shell_json_error(text: str) -> str | None:
    """The hero shell's script is data in the page: a JSON document inside a
    hidden pre. JSON.parse failing there kills the landing centerpiece
    silently — the shell renders empty and the catch swallows the error.
    A raw newline inside a string literal is the classic cause."""
    match = SHELL_DATA_RE.search(text)
    if not match:
        return None
    try:
        json.loads(match.group(1))
        return None
    except json.JSONDecodeError as exc:
        return f"invalid JSON ({exc.msg} at line {exc.lineno})"


COMMAND_LINE_RE = re.compile(r"^\s*(?:\$\s+)?(clap\s+[^\n]+|pip\s+install\s+[^\n]+|curl\s+[^\n]+)$", re.M)
TRAILING_COMMENT_RE = re.compile(r"\s{2,}#.*$")


CLAP_SUBCOMMANDS = (
    "add", "build", "clean", "cmake", "deps", "doctor", "init",
    "inspect", "run", "sync", "test", "update", "vendor", "delete",
)
CLAP_INVOCATION_RE = re.compile(
    r"^clap\s+(?:" + "|".join(CLAP_SUBCOMMANDS) + r"|-)(?:\s|$)"
)


def command_lines(text: str) -> list[str]:
    """Invocation lines inside fenced code blocks must be byte-identical across
    languages — a translated or drifted command is a broken user experience,
    unlike translated prose or comments. Lines are compared without their
    trailing comments, and placeholder tails after `--` are exempt. prose
    sentences happen to start with the same words ("clap evaluates ...",
    "curl 8.x is the deepest ...") — a clap line only counts as an invocation
    when its second token is a real subcommand or a flag."""
    lines = []
    for block in CODEBLOCK_RE.findall(text):
        for line in block.splitlines():
            match = re.match(r"^\s*(?:\$\s+)?(clap\s+.+|pip\s+install\s+.+|curl\s+.+)$", line)
            if match:
                command = TRAILING_COMMENT_RE.sub("", match.group(1)).rstrip()
                if command.startswith("clap ") and not CLAP_INVOCATION_RE.match(command):
                    continue
                if command.startswith("curl ") and not re.match(r"^curl\s+-", command):
                    continue
                lines.append(command)
    return sorted(lines)


EMBED_RE = re.compile(r'(?:data-arcade-pick|data-snake-src)="(/[^"]+)"')


def existence_problems() -> list[str]:
    """Every asset the pages reference must exist in docs/public — assets are
    served straight out of that directory. A reference whose file never got
    committed (the *.wasm gitignore rule silently eating arcade embeds was
    exactly this) is a live-site 404 that nothing else catches."""
    problems = []
    checked = set()
    for md in sorted(DOCS.glob("*.md")) + sorted((DOCS / "ru").glob("*.md")):
        text = md.read_text(encoding="utf-8")
        refs = set(ASSET_RE.findall(text)) | set(EMBED_RE.findall(text))
        for ref in sorted(refs - checked):
            checked.add(ref)
            target = DOCS / "public" / ref.lstrip("/")
            if not target.exists():
                problems.append(f"{md.name}: references {ref} but docs/public{ref} does not exist")
            elif ref.endswith("/index.html"):
                # the embed html references its wasm next to itself — check that too,
                # because an index without its binary is the same 404 wearing a suit
                html = target.read_text(encoding="utf-8", errors="replace")
                for wasm in sorted(set(re.findall(r'fetch\("([^"]+\.wasm)"\)', html))):
                    if not (target.parent / wasm).exists():
                        problems.append(f"{md.name}: embed {ref} fetches {wasm} but it does not exist beside it")
    return problems


def main() -> int:
    problems = []
    problems.extend(existence_problems())
    mirrored = 0
    for en_path in sorted(DOCS.glob("*.md")):
        ru_path = DOCS / "ru" / en_path.name
        if not ru_path.exists():
            continue
        mirrored += 1
        en = en_path.read_text(encoding="utf-8")
        ru = ru_path.read_text(encoding="utf-8")
        pair = f"{en_path.name} vs ru/{ru_path.name}"

        en_assets, ru_assets = asset_refs(en), asset_refs(ru)
        if en_assets != ru_assets:
            only_en = sorted(set(en_assets) - set(ru_assets))
            only_ru = sorted(set(ru_assets) - set(en_assets))
            detail = []
            if only_en:
                detail.append("missing in ru: " + ", ".join(only_en))
            if only_ru:
                detail.append("extra in ru: " + ", ".join(only_ru))
            problems.append(f"{pair}: asset references differ ({'; '.join(detail)})")

        en_keys, ru_keys = shell_keys(en), shell_keys(ru)
        if en_keys or ru_keys:
            if en_keys != ru_keys:
                only_en = sorted(set(en_keys) - set(ru_keys))
                only_ru = sorted(set(ru_keys) - set(en_keys))
                detail = []
                if only_en:
                    detail.append("missing in ru: " + ", ".join(only_en))
                if only_ru:
                    detail.append("extra in ru: " + ", ".join(only_ru))
                problems.append(f"{pair}: shell answer keys differ ({'; '.join(detail)})")


        for label, text in (("en", en), ("ru", ru)):
            err = shell_json_error(text)
            if err:
                problems.append(f"{pair} ({label}): hero shell data is {err}")

        en_cards, ru_cards = card_count(en), card_count(ru)
        if en_cards != ru_cards:
            problems.append(f"{pair}: proof-card count differs (en {en_cards}, ru {ru_cards})")

        en_cmds, ru_cmds = command_lines(en), command_lines(ru)
        if en_cmds != ru_cmds:
            only_en = sorted(set(en_cmds) - set(ru_cmds))
            only_ru = sorted(set(ru_cmds) - set(en_cmds))
            detail = []
            if only_en:
                detail.append("missing in ru: " + " | ".join(only_en[:4]))
            if only_ru:
                detail.append("extra in ru: " + " | ".join(only_ru[:4]))
            problems.append(f"{pair}: command lines differ ({'; '.join(detail)})")

    print(f"checked {mirrored} mirrored page pairs")
    if problems:
        print(f"\n{len(problems)} parity problem(s):")
        for problem in problems:
            print(f"  {problem}")
        return 1
    print("every mirrored page is structurally identical across languages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
