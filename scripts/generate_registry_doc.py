"""Generate docs/REGISTRY.md and docs/ru/REGISTRY.md from CURATED_DEPENDENCIES.

The catalog is derived data — hand-editing it would drift within a week.
tests/test_clap.py regenerates both pages and fails if the committed copy
differs, so the docs can never fall behind the registry.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from clap_compiler.cli import CURATED_DEPENDENCIES

EN_INTRO = """---
layout: doc
title: Pin registry
---

# The curated pin registry

{count} libraries ship inside the CLI itself, each pinned to exact bytes and re-verified against its hash on every download. One word adds any of them to a project:

```bash
clap add yyjson
```

Bare `clap add` prints this same list. Every pin was evaluated live before inclusion — compiled, run, cross-compiled for Windows, and checked against musl where the upstream design allows it — and the continuous sweep re-verifies the whole registry; the evidence lives in [platform validation](./PLATFORM_VALIDATION). Pins marked portable compile-verify for `x86_64-windows` from a Linux host.

"""

RU_INTRO = """---
layout: doc
title: Реестр пинов
---

# Кураторский реестр пинов

{count} библиотек встроены прямо в CLI — каждая запинена на точные байты и перепроверяется по хэшу при каждой загрузке. Одно слово добавляет любую в проект:

```bash
clap add yyjson
```

Голый `clap add` печатает этот же список. Каждый пин перед включением проверялся вживую — компиляция, запуск, кросс-компиляция для Windows и проверка на musl где позволяет дизайн апстрима — а постоянный свип перепроверяет весь реестр; доказательства в [platform validation](../PLATFORM_VALIDATION) (EN). Описания пинов — на английском, как и в самом CLI.

"""


def esc(text: str) -> str:
    return text.replace("|", "\\|")


def render_table() -> str:
    by_category: dict[str, list[tuple[str, str]]] = {}
    for name in sorted(CURATED_DEPENDENCIES):
        pin = CURATED_DEPENDENCIES[name]
        description = pin.get("description", "")
        platforms = pin.get("platforms")
        if platforms:
            description += f" — **platforms: {', '.join(platforms)}**"
        by_category.setdefault(pin.get("category", "uncategorized"), []).append(
            (name, description)
        )
    parts = []
    for category in sorted(by_category):
        entries = sorted(by_category[category])
        parts.append(f"## {category} ({len(entries)})\n")
        parts.append("| pin | description |")
        parts.append("| --- | --- |")
        for name, description in entries:
            parts.append(f"| `{name}` | {esc(description)} |")
        parts.append("")
    return "\n".join(parts)


def render(locale: str) -> str:
    count = len(CURATED_DEPENDENCIES)
    intro = (EN_INTRO if locale == "en" else RU_INTRO).format(count=count)
    return intro + render_table().rstrip() + "\n"


def main() -> int:
    root = Path(__file__).parents[1]
    en = root / "docs" / "REGISTRY.md"
    ru = root / "docs" / "ru" / "REGISTRY.md"
    en.write_text(render("en"), encoding="utf-8", newline="\n")
    ru.write_text(render("ru"), encoding="utf-8", newline="\n")
    print(f"generated {en} and {ru}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
