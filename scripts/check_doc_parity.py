#!/usr/bin/env python3
"""Structural parity check between the English docs and their Russian mirror.

Translations legitimately differ in prose, so this compares only what must
stay identical across languages:

- asset references (`/assets/...` in poster/data-src/src attributes)
- proof-card counts on the demo pages
- interactive shell answers and autoplay commands on the landing pages
- invocations in shell code blocks (commands are language-invariant)

Maintainer-facing documents (PLATFORM_VALIDATION, PUBLISHING, ROADMAP, ...)
intentionally exist only in English and are not mirrored; everything else in
docs/*.md that has a docs/ru/ counterpart is checked.
"""

import json
import re
import sys
from collections import Counter
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"

ASSET_RE = re.compile(r'(?:poster|data-src|src)="(/assets/[^"]+)"')
CARD_RE = re.compile(r'class="card proof-card"')
SHELL_DATA_RE = re.compile(r"<pre\b(?=[^>]*\bdata-shell-data\b)[^>]*>(.*?)</pre>", re.S)
CODEBLOCK_RE = re.compile(r"^```([^\n]*)\n(.*?)^```[ \t]*$", re.M | re.S)
SHELL_LANGUAGES = {"", "bash", "sh", "shell", "console", "text", "zsh", "fish", "powershell", "ps1", "cmd"}
COMMAND_LINE_RE = re.compile(r"^\s*(?:\$\s+)?(clap\s+.+|pip\s+install\s+.+|curl\s+-.+)$")
TRAILING_COMMENT_RE = re.compile(r"\s{2,}#.*$")


def asset_refs(text: str) -> list[str]:
    return sorted(ASSET_RE.findall(text))


def card_count(text: str) -> int:
    return len(CARD_RE.findall(text))


def shell_contract(text: str) -> tuple[list[str], list[str]]:
    """Match the browser's JSON.parse(pre.textContent), not the JSON formatting."""
    match = SHELL_DATA_RE.search(text)
    if not match:
        if re.search(r"\sdata-shell(?=[\s=>])", text):
            raise ValueError("missing data-shell-data")
        return [], []
    try:
        data = json.loads(unescape(match.group(1)))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON ({exc.msg} at line {exc.lineno})") from exc
    if not isinstance(data, dict) or not isinstance(data.get("answers"), dict) or not data["answers"]:
        raise ValueError("expected a non-empty answers object")
    answers = data["answers"]
    for key, answer in answers.items():
        if not isinstance(answer, dict) or not isinstance(answer.get("out"), str):
            raise ValueError(f"answer {key!r} has no text output")
    autoplay = data.get("autoplay", [])
    if not isinstance(autoplay, list):
        raise ValueError("expected an autoplay array")
    commands = []
    for index, step in enumerate(autoplay):
        if not isinstance(step, dict):
            raise ValueError(f"invalid autoplay step {index}")
        if isinstance(step.get("out"), str) and step["out"]:
            continue
        command = step.get("cmd")
        if not isinstance(command, str) or not command:
            raise ValueError(f"autoplay step {index} has no command or output")
        if command != "clear" and " ".join(command.split()) not in answers:
            raise ValueError(f"autoplay command {command!r} has no answer")
        commands.append(command)
    return sorted(answers), commands


def command_lines(text: str) -> list[str]:
    """Consume whole fences before filtering by language. Skipping an opening C
    fence otherwise lets its closing fence swallow the next shell example."""
    lines = []
    for language, block in CODEBLOCK_RE.findall(text):
        if language.strip().lower() not in SHELL_LANGUAGES:
            continue
        for line in block.splitlines():
            match = COMMAND_LINE_RE.match(line)
            if match:
                lines.append(TRAILING_COMMENT_RE.sub("", match.group(1)).rstrip())
    return sorted(lines)


def difference(en: list[str], ru: list[str]) -> str:
    """Preserve repeated examples when explaining a mismatch."""
    detail = []
    for label, delta in (
        ("missing in ru", Counter(en) - Counter(ru)),
        ("extra in ru", Counter(ru) - Counter(en)),
    ):
        if delta:
            items = [f"{cmd} ({delta[cmd]}x)" if delta[cmd] > 1 else cmd for cmd in sorted(delta)[:4]]
            detail.append(f"{label}: " + " | ".join(items))
    return "; ".join(detail)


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
            problems.append(f"{pair}: asset references differ ({difference(en_assets, ru_assets)})")

        shells = []
        for label, text in (("en", en), ("ru", ru)):
            try:
                shells.append(shell_contract(text))
            except ValueError as exc:
                problems.append(f"{pair} ({label}): hero shell data: {exc}")
        if len(shells) == 2:
            (en_keys, en_play), (ru_keys, ru_play) = shells
            if en_keys != ru_keys:
                problems.append(f"{pair}: shell answer keys differ ({difference(en_keys, ru_keys)})")
            if en_play != ru_play:
                problems.append(f"{pair}: shell autoplay commands differ (en {en_play}, ru {ru_play})")

        en_cards, ru_cards = card_count(en), card_count(ru)
        if en_cards != ru_cards:
            problems.append(f"{pair}: proof-card count differs (en {en_cards}, ru {ru_cards})")

        en_cmds, ru_cmds = command_lines(en), command_lines(ru)
        if en_cmds != ru_cmds:
            problems.append(f"{pair}: command lines differ ({difference(en_cmds, ru_cmds)})")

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
