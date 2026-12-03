# 👏 CLAP

<img src="docs/assets/clap-icon-512.png" alt="CLAP icon" width="96">

**C Like A Python — simple as clap.**

[English](https://github.com/BRATAN-CORP/clap/blob/main/README.md) | Русский

[![CI](https://github.com/BRATAN-CORP/clap/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/BRATAN-CORP/clap/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/BRATAN-CORP/clap/blob/main/LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Platforms](https://img.shields.io/badge/platforms-Windows%20%C2%B7%20Linux%20%C2%B7%20macOS-lightgrey.svg)](#поддержка-платформ)
[![PyPI](https://img.shields.io/pypi/v/clap-compiler.svg)](https://pypi.org/project/clap-compiler/)
[![VS Code Marketplace](https://img.shields.io/badge/VS%20Code%20Marketplace-published-007acc?logo=visualstudiocode&logoColor=white)](https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler)
[![Scoop](https://img.shields.io/badge/Scoop-clap--compiler-2ea44f)](https://github.com/BRATAN-CORP/scoop-clap)
[![Chocolatey](https://img.shields.io/badge/Chocolatey-moderation-orange)](https://community.chocolatey.org/packages/clap-compiler)

CLAP — это zero-setup frontend для компиляции C/C++: для тех случаев, когда нужно просто собрать проект, а не устраивать обряд посвящения в toolchain.

CLAP компилирует и запускает C/C++ код, не заставляя тебя сначала устанавливать компилятор.

На чистой машине никакого `gcc` не ждёт — на Windows его не было никогда. CLAP сам скачивает закреплённый, проверенный по хэшам компилятор в твой пользовательский кэш при первой сборке, а дальше не мешает. Без инсталлера Visual Studio, без зеркал MinGW, без редактирования `PATH`, без админки. `pip install clap-compiler`, `clap run main.c`, готово.

Один файл — это фокус для демонстрации, а не суть. Суть — всё то, ради чего люди обычно тянутся к системе сборки: CLAP даёт cargo-style workflow для C и C++ — тесты, которые запускаются сами, библиотеки, добавляемые одним словом, watch-режим, кросс-компиляция, статические бинарники, санитайзеры — с нулевой конфигурацией, пока она тебе реально не понадобится.

Под капотом CLAP — тонкий фронтенд над настоящим Clang (через Zig toolchain). Он **не** превращает C в Python; он просто убирает вечер настройки, стоящий между тобой и рабочим бинарником. С маскотом всё просто: 👏 — это clap, 🐍 — питонячья безцеремонность.

![Демо терминала CLAP](https://raw.githubusercontent.com/BRATAN-CORP/clap/main/docs/assets/terminal-demo.svg)

![CLAP quickstart — install, init, build, run](docs/assets/demo-quickstart.gif)

## А чем не устраивает `gcc main.c`?

Честный вопрос — заданный дословно на Reddit. Честные ответы:

**Тем, что на чистой машине gcc нет.** Windows им не комплектовалась никогда. Стандартные ответы — MSVC (инсталлер на гигабайты, лицензии, перезагрузка), MinGW (выбери дистрибутив, выбери зеркало, пропиши `PATH`, молись) или MSYS2/Cygwin/WSL (Linux-окружение, чтобы компилировать под Windows — со своей кривой обучения). Каждый — нормальный инструмент, но ни один не ставится за минуту. CLAP — ставится: один pip install, и компилятор приезжает сам, закреплённый и проверенный.

**И тем, что один файл — это где начинаются вопросы.** `gcc main.c` работает — пока тебе не нужен второй файл, раннер тестов, библиотека, warnings-as-errors, статический бинарник для сервера или Windows-сборка того, что ты написал на Linux. Именно в этот момент людям говорят «учи CMake». Ответ CLAP: не нужно образование по системам сборки, чтобы компилировать проекты малого и среднего размера. Тесты находятся и бегут сами, зависимости пинятся по хэшу и вендорятся одной командой, `clap build --profile x86_64-linux-musl` делает статический бинарь без зависимостей, `clap run main.c --watch` пересобирает на лету.

**Если у тебя уже всё настроено — оставляй.** gcc, clang, MSVC, CMake — CLAP их не заменяет. Он умеет драйвить существующие CMake-проекты приватным тулчейном и откатывается на системный компилятор, когда ты попросишь. Ценность — первый час на чистой машине и cargo-эргономика для проектов, не оправдывающих систему сборки.

## Что он умеет

- компилирует C как C, а C++ как C++ — мелочь, которую многие “простые” инструменты умудряются ломать;
- собирает смешанные C/C++ проекты: каждый файл компилируется в правильном режиме, линковка идёт C++ driver;
- сам поднимает приватный toolchain на Windows, Linux и macOS;
- умеет собирать Windows `.exe` из Linux или macOS;
- собирает обычные CMake-проекты через закреплённые Python-пакеты `cmake` и `ninja`;
- выдаёт нормальный человеческий вывод, а для редакторов, скриптов и агентов — структурированный JSON;
- использует системный компилятор только тогда, когда это явно нужно, либо как fallback, если приватный toolchain недоступен.

## Сравнение с альтернативами

CLAP — не замена системы сборки и не новый язык, а тонкий предсказуемый frontend над настоящими компиляторами:

| | CLAP | чистый CMake | Meson / xmake |
|---|---|---|---|
| Установка компилятора на Windows | закреплённый Zig скачивается и проверяется по SHA-256 автоматически | MSVC/MinGW ставите сами | компилятор ставите сами |
| Язык сборки | нет — компиляция файлов напрямую или поверх существующих CMake-проектов | CMake language | собственные DSL |
| Первый `hello` | `clap init hello && clap run` | CMakeLists, configure, build | build-файл, setup, compile |
| Воспроизводимый toolchain | закреплённая версия + проверка хэша в user cache | зависит от системы | зависит от системы |

Если CMake/Meson уже работает — оставайтесь: CLAP умеет управлять CMake-проектами, а не заменять их. Ценность — нулевая настройка в первую минуту на чистой машине, особенно Windows, и структурированный вывод для автоматизации.

## Установка

### Из PyPI

Через [pipx](https://pipx.pypa.io/) — лучший вариант для CLI:

```bash
pipx install clap-compiler
```

Или обычным pip:

```bash
python -m pip install clap-compiler
# после установки работает и `python -m clap_compiler`
```

GitHub всё ещё можно ставить напрямую через `pip install git+https://github.com/BRATAN-CORP/clap.git`, если нужны unreleased-изменения.

Нужен Python 3.10+. Для первой загрузки приватного toolchain нужен интернет; после этого сборки работают с `--offline`.

### Другие способы установки

| Канал | Статус |
| --- | --- |
| Scoop (Windows) | `scoop bucket add clap https://github.com/BRATAN-CORP/scoop-clap && scoop install clap/clap-compiler` |
| Portable zip | самодостаточный, Python не нужен — из [releases](https://github.com/BRATAN-CORP/clap/releases) |
| Расширение VS Code | [bratan-corp.clap-compiler](https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler) — интеграция с редактором, опционально |

Остальные каналы в работе — Chocolatey (модерация), winget, Homebrew, AUR, npm, Nix. Полная таблица статусов и заметки по упаковке: [`docs/PUBLISHING.md`](docs/PUBLISHING.md).

## Быстрый старт

```bash
clap init hello
cd hello
clap run

# другие заготовки:
# clap init app --template cpp
# clap init app --template mixed
# clap init app --template library
# clap init app --template cmake
# clap init app --template cmake-library
# clap init app --ci   # также сгенерировать workflow для GitHub Actions
# clap init --adopt .  # существующий код? записать только clap.toml, приняв твои исходники
```

Можно и без проекта:

```bash
clap run main.c
clap run main.cpp
clap build main.c -o hello
clap build main.c util.c -j 8  # компилировать объекты параллельно
clap build src/                  # каталоги раскрываются рекурсивно; glob-паттерны работают везде, даже в PowerShell
clap run main.c --sanitize undefined  # ловить undefined behaviour в рантайме
clap run main.c --system --sanitize address  # AddressSanitizer через системный GCC/Clang
clap build main.c --coverage       # включить coverage instrumentation GCC/Clang
clap run main.c --coverage-report  # записать .gcov files и text/JSON summaries
clap build main.c --timing         # показать phase и executed-edge timings
clap build main.c --check  # проверить синтаксис без линковки
clap build main.c --warnings --warnings-as-errors  # строгие предупреждения
clap build main.c --verbose  # показать точные команды компилятора и линкера
clap build main.c --dry-run  # посмотреть план сборки без артефактов
clap run main.c -- аргументы для программы
```

Если файлы не переданы и `clap.toml` не существует, CLAP консервативно autodiscover’ит простой layout: уникальный `main.c`/`main.cpp`-подобный entrypoint plus sibling source files в корне проекта или `src/`, либо ровно один source file в одном из этих мест. Ambiguous или recursive multi-directory projects всё ещё требуют explicit files или `clap.toml`; autodiscovery — это zero-config convenience, а не замена нормальной конфигурации проекта.

Полезные команды:

```bash
clap doctor       # compiler, build tools, pkg-config и cache state
clap doctor --probe  # скомпилировать маленькие C и C++ проверки
clap bootstrap    # скачать и проверить приватный toolchain заранее
clap toolchain list    # показать кэшированные toolchain’ы и размеры
clap toolchain info    # показать pinned/active toolchain details
clap toolchain verify  # проверить cached toolchain markers/executables
clap toolchain prune   # удалить устаревшие или битые кэши toolchain’ов
clap toolchain delete --yes  # удалить текущий кэшированный toolchain
clap inspect .    # стабильный JSON о проекте/toolchain/cache для редакторов и агентов
clap vscode       # записать VS Code tasks и IntelliSense configuration
clap lock         # записать versions/flags pkg-config dependencies
clap deps         # проверить dependency lock, paths и vcpkg status
clap build        # собрать без запуска
clap cmake .      # сконфигурировать и собрать CMake-проект
clap cmake . -j 8  # параллельная CMake-сборка
clap cmake . --release  # CMake-конфигурация Release
clap cmake . --install --prefix out  # собрать и установить в ./out
clap clean --cache  # удалить сборки и кэшированные toolchain’ы
clap completion bash  # напечатать shell completion текущего CLI
```


### Shell completion

CLAP генерирует completion scripts из того же argparse surface, который реально использует running CLI, поэтому new commands/flags не расходятся с hand-written completion file:

```bash
eval "$(clap completion bash)"   # текущий Bash shell
eval "$(clap completion zsh)"    # текущий Zsh shell
clap completion fish > ~/.config/fish/completions/clap.fish
```

Для persistent Bash installation запишите output как `~/.local/share/bash-completion/completions/clap`. Для persistent Zsh installation запишите его как `_clap` в directory из `fpath`. Bash completion behavior regression-tested напрямую; все три shell генерируются из одного parser metadata.

## Примеры

Маленькие запускаемые примеры лежат в [`examples/`](https://github.com/BRATAN-CORP/clap/tree/main/examples):

```bash
clap run examples/hello/main.c
clap run examples/mixed/answer.c examples/mixed/main.cpp
clap cmake examples/cmake
clap test examples/tests/test_arithmetic.c examples/tests/test_boolean.c

(cd examples/zero-config && clap run)       # autodiscover main.c + util.c
(cd examples/library && clap build)          # собрать libanswer.a / answer.lib
(cd examples/pkg-config-zlib && clap run) # если zlib виден через pkg-config
```

Смешанный пример здесь самый важный: `answer.c` компилируется как C, `main.cpp` как C++, а финальная линковка идёт через C++ driver.

Флаги компилятора идут в `--flag`; linker-only флаги — в `--link-flag` (для значений, которые начинаются с дефиса, используй `--link-flag=-lm`). Портабельные `-I`/`--include`, `-D`/`--define`, `--library`, `--library-path` и pkg-config `--package` переводятся в синтаксис GCC/Clang или MSVC. В Ninja и смешанных C/C++ сборках linker-only флаги не попадают в компиляцию объектов и добавляются только на линковке.

### Профили сборки

`--profile` выбирает маленький встроенный preset и не заменяет обычную конфигурацию проекта:

```bash
clap build main.c --profile debug
clap build main.c --profile release
clap build main.c --profile windows-x86_64
clap build main.c --profile windows-arm64
clap build main.c --profile linux-x86_64
clap build main.c --profile linux-arm64
clap build main.c --profile macos-x86_64
clap build main.c --profile macos-arm64
```

`debug` и `release` используют те же portable optimization/debug флаги, что `--debug` и `--release`. Cross-профили выбирают Zig/Clang target triples (`windows-x86_64` = `x86_64-windows-gnu`, `linux-x86_64` = `x86_64-linux-gnu`, `windows-arm64` = `aarch64-windows-gnu`, `linux-arm64` = `aarch64-linux-gnu`, macOS-профили используют соответствующие macOS triples). Профили `linux-x86_64-musl`/`linux-arm64-musl` дают полностью статические Linux-бинарники без единой runtime-зависимости. `clap targets` показывает все профили из CLI) Явные `--target`, `--release`, `--debug` или `--output` всё ещё важнее. Профильные сборки получают отдельные output names вроде `main-windows-x86_64.exe`, чтобы cross build не перезаписывал host binary.

Повторите `--profile`, чтобы собрать матрицу целей одной командой — каждая цель получает свой бинарь с суффиксом профиля:

```bash
clap build main.c --profile windows-x86_64 --profile macos-arm64 --profile linux-arm64
```

Матричные сборки работают только для `clap build`; комбинации с `run`/`test` и явным `--target` падают сразу, потому что запускать несколько cross-бинарей одной командой бессмысленно.

На Linux-хостах с qemu-user cross-бинари не только собираются, но и **выполняются** — `clap run --profile linux-arm64-musl` печатает реальный вывод ARM64-бинаря на x86_64-машине, прозрачно через binfmt_misc или qemu. Надёжная форма для этого — статические musl-сборки; см. [гайд по кросс-компиляции](docs/CROSS_COMPILATION.md).




### Объектники и библиотеки

По умолчанию CLAP собирает исполняемый файл, но direct build умеет и обычные артефакты компилятора:

```bash
clap build util.c --artifact object   # util.o / util.obj
clap build util.c --artifact static   # libutil.a / util.lib
clap build util.c --artifact shared   # libutil.so / util.dll / libutil.dylib
clap build util.c --artifact asm      # assembly util.s (Zig/GCC/Clang backend)
clap build util.c --artifact preprocess  # препроцессированный util.i
```

Если исходников несколько, `--artifact object` считает `-o` директорией и пишет по объектнику на файл. Статические архивы собираются через `zig ar`, MSVC `lib.exe` или системный `ar` — зависит от активного компилятора. Всё это работает вместе с `--ninja`, так что повторные сборки остаются инкрементальными. Assembly-артефакты тоже portable. MSVC создаёт документированные assembler listings через `/FA` и `/Fa`; объектный файл при этом отключить нельзя, поэтому CLAP прячет его как implementation detail в `.clap-assembly-objects`. Препроцессинг использует `/P` и `/Fi` на MSVC и `-E` на Zig/GCC/Clang.

## Windows без танцев с установкой

На Windows-машине, где есть только Python:

```powershell
python -m pip install clap-compiler
clap bootstrap
clap run main.c
```

CLAP скачивает закреплённый архив Zig, проверяет SHA-256 и точный размер, распаковывает его в пользовательский кэш и запускает оттуда. Глобальное состояние системы он не трогает. Параллельные первые запуски используют lock в кэше и не качают/не заменяют один и тот же toolchain дважды.

Windows-исполняемый файл можно собрать даже с Linux или macOS:

```bash
clap build main.c --target x86_64-windows-gnu
clap cmake . --target x86_64-windows-gnu  # CMake-проекты тоже умеют кросс-сборку
```

Для Windows-целей `.exe` добавляется автоматически. CMake-кросс-сборки используют target triple в стиле Zig/Clang, выставляют правильные CMake system name и processor и не пытаются запускать try-compile executables на хосте.

Для путей длиннее классического Windows `MAX_PATH` включите Win32 long-path support и запускайте CLAP из более короткой рабочей директории с явными deep input/output путями, например `clap build C:\deep\project\main.c -o C:\deep\project\main.exe`. CLAP держит compiler child processes Ninja в допустимой короткой рабочей директории и умеет запускать deep output binaries. Сам Windows не позволяет новому процессу унаследовать current directory длиннее `MAX_PATH`, поэтому `cd C:\deep\project` с последующим `clap ...` остаётся ограничением операционной системы, а не чем-то, что compiler frontend может обойти.

## Тестирование

Для CMake-проекта `clap test` собирает проект и запускает CTest. Для обычного исходника или executable-проекта с `clap.toml` команда собирает бинарник и запускает его: exit code программы и есть результат теста. Аргументы после `--` передаются тестовому executable:

```bash
clap test . -- --verbose
clap test tests/                 # .c/.cpp файлы внутри tests
clap test "tests/*.c"              # cross-platform glob expansion
clap test test_math.c test_string.c  # независимые test executables
clap test test_math.c test_string.c -j 2  # параллельный запуск независимых тестов
clap test tests/ --fail-fast            # остановить sequential tests после первого failure
clap test . --junit-xml build/test-results.xml
```

Explicit glob patterns вроде `"tests/*.c"` deterministic раскрываются самим CLAP, поэтому одинаково работают и на Windows без shell globbing. Если передать директорию `test`/`tests` без собственных `clap.toml`/`CMakeLists.txt`, CLAP консервативно раскрывает direct child `.c`/`.cpp` файлы как independent test sources; project directories не меняются. Если в `clap test` передано несколько исходников, CLAP собирает каждый файл как отдельный executable в `.clap-tests/`, запускает их последовательно по умолчанию или параллельно с `-j/--jobs` и собирает aggregate pass/fail результат. Для direct tests `--fail-fast` останавливает sequential execution после первого failure и сознательно rejected для parallel mode, потому что уже запущенные test processes нельзя честно “un-start”. Для CMake projects он mapping’ится в CTest `--stop-on-failure`. Это режим для независимых test binaries; общий production code лучше линковать через project configuration или CMake.

`--object-cache` (или `object_cache = true`) включает opt-in content-addressed object cache для direct и CMake GCC/Clang/Zig Ninja builds. Cache entries ключуются compiler identity/version, language mode, normalized compile flags, source content и содержимым compiler-reported dependencies; изменение project/system header запрещает stale reuse. Direct builds используют generated Ninja rules; CMake builds используют C/C++ compiler launchers, а CMake продолжает управлять configure/link/test logic. GCC/Clang `.gcno` coverage notes кэшируются как object sidecars при включённой coverage instrumentation. Relative project dependencies могут попадать в cache даже после переноса clean checkout. Cache ограничен 512 MiB по умолчанию (`CLAP_OBJECT_CACHE_MAX_BYTES` переопределяет это), битые entries игнорируются, а `clap clean --cache` удаляет его вместе с private toolchains. MSVC, dry-run/check, assembly и preprocessing вне scope. CMake object caching требует default Ninja generator CLAP и отклоняет user compiler or compiler-launcher overrides вместо silent replacement.

Локальные maintainer measurements для cold/no-op/incremental/coverage-report, raw-compiler/CMake comparison и object-cache builds лежат в [docs/PERFORMANCE.md](docs/PERFORMANCE.md) и обновляются через `python scripts/benchmark.py --format markdown --output docs/PERFORMANCE.md`.

`--junit-xml` записывает JUnit XML report для CI. Для direct-тестов в него попадает runtime executable; для CMake-тестов используется нативный per-test JUnit output CTest, когда он доступен, с простым fallback report, если CTest не смог записать файл. `--coverage` включает compiler coverage instrumentation для GCC/Clang direct и CMake builds. `--coverage-report [DIR]` дополнительно включает её, вызывает `gcov` (или `llvm-cov gcov` для Clang) и пишет `.gcov` files, line/branch `summary.txt`, `coverage-summary.json` и Cobertura-style `coverage.xml` с branch condition coverage, когда compiler сообщает branches; для CMake projects CLAP recursively использует test/run coverage data из CMake build tree и исключает compiler-probe files. Multiple independent direct test binaries получают isolated object directories, per-test reports и explicit aggregate summary; shared headers могут считаться один раз на test binary, потому что aggregate суммирует instrumented line instances. `--coverage-fail-under` и `--coverage-branch-fail-under` enforce line/branch thresholds из generated summary и fail CI при coverage regression; им нужен `--coverage-report`. `--timing` печатает время этапов toolchain, compile, run (если применимо) и total; в JSON те же значения доступны в поле `timing`. Для direct Ninja builds дополнительно выводятся conservative `timing_steps` entries для compile/link/archive edges, которые реально выполнялись в этом invocation, с per-edge millisecond durations и source mapping, когда object name можно связать с input. Поэтому no-op rebuild возвращает empty step list, а не делает вид, что cached edges выполнялись снова.

### Watch mode

`--watch` (`-w`) пересобирает и перезапускает автоматически при изменении исходников:

```bash
clap run main.c --watch
```

### Тестирование с doctest

Любая translation unit с `<doctest/doctest.h>` просто работает — CLAP сам скачивает pinned, SHA-256-проверенный single header [doctest](https://github.com/doctest/doctest) в user cache при первом использовании и добавляет include path автоматически. Без submodule, системного пакета или ручного скачивания:

```cpp
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include <doctest/doctest.h>

TEST_CASE("addition") {
    CHECK(2 + 2 == 4);
}
```

```bash
clap run test_math.cpp
```

### CI в один шаг — экшен `setup-clap`

`clap init --ci` генерирует workflow для трёх ОС на базе composite-экшена из этого репозитория. В своих workflow используй так же:

```yaml
- uses: BRATAN-CORP/clap/.github/actions/setup-clap@v0.58.0
  with:
    version: '0.58.0'   # пингуй оба вместе; пусто = последняя версия
- run: clap run test_math.cpp
```

Экшен ставит clap-compiler из PyPI и кэширует приватный zig-toolchain между запусками — после первого прогона холодный bootstrap в CI занимает секунды. Тег экшена и релиз, с которым он поставляется, — одно и то же: пингуй вместе, обновляй вместе.

### Декларативные зависимости — `clap add` и `clap sync`

Воспроизводимый способ подключать библиотеки: `clap add` пингует зависимость в `clap.toml` и вендорит одной командой — SHA-256 вычисляется сам, копировать хэш не нужно. Кураторские пины с проверенными хэшами встроены в CLI — `clap add doctest`, `clap add cjson`, `clap add sqlite`, `clap add nlohmann-json` — вообще без поиска URL. Компилируемые библиотеки тоже работают: ключ `sources` в таблице зависимости собирает `sqlite3.c` или `cJSON.c` прямо в твой проект, нулевая конфигурация:

```bash
clap add https://raw.githubusercontent.com/doctest/doctest/v2.4.11/doctest/doctest.h
```

`clap sync` скачивает, верифицирует и раскладывает все объявленные зависимости в `vendor/<name>/` — на свежем клоне одна команда воспроизводит точное дерево. Сборка сама добавляет include-roots: `#include <doctest.h>` компилится вообще без `-I`. Отсутствующая или дрифтанувшая зависимость роняет сборку с точным ремеди, а `clap deps` показывает статус синка, `clap doctor` показывает drift в проверке окружения, а `clap remove <имя>` снимает пин и удаляет vendored-дерево одной командой.

![Весь жизненный цикл зависимости: голый clap add показывает реестр, cjson собирается без флагов, remove убирает за собой](docs/assets/demo-lifecycle.gif)

### Vendoring single-header библиотек

Для других header-only зависимостей `clap vendor` скачивает pinned, hash-проверенную копию в проект — без submodule и пакетного менеджера:

```bash
clap vendor https://github.com/nlohmann/json/releases/download/v3.11.3/json.tar.xz \
  --sha256 d6c65aca6b1ed68e7a182f4757257b107ae403032760ed6ef121c9d55e81757d
clap run main.cpp -I vendor/json/include
```

Проверенные end-to-end рецепты для nlohmann/json, stb_image, cJSON, argparse, doctest и SQLite — в [docs/LIBRARY_RECIPES.md](docs/LIBRARY_RECIPES.md) (англ.).

SHA-256 обязателен: при mismatch ничего не записывается, повторный запуск с правильным hash идемпотентен, а существующий файл с другим hash никогда не перезаписывается молча. Коммитьте `vendor/` как обычный исходник.

Архивы тоже работают — `.zip`, `.tar.gz`, `.tgz`, `.tar.xz` и `.tar.bz2` проверяются по hash как blob, затем распаковываются в `vendor/<name>/` с защитой от path traversal (absolute paths, `..` members и links отклоняются, а не записываются). Если в архиве все файлы лежат в одной корневой директории-обёртке, она срезается. Marker `.clap-vendor.json` делает повторные запуски идемпотентными.

## CMake-проекты

Если в директории есть `CMakeLists.txt`, CLAP может собрать её как проект:

```bash
clap build .
clap build . --release
clap cmake . --cmake-target all --cmake-arg -DENABLE_TESTS=OFF
clap test . --debug
clap run .        # собрать и запустить единственный executable target
clap test .       # собрать и запустить CTest
clap clean        # удалить CLAP build-директории
```

CMake использует ту же логику выбора компилятора, что и обычная сборка. Если build-каталог уже был сконфигурирован другим компилятором или генератором, CLAP сбрасывает CMake-кэш вместо того, чтобы тихо использовать неправильный toolchain. `--release` и `--debug` переводятся в обычные CMake-типы `Release` и `Debug`; точный `--cmake-arg -DCMAKE_BUILD_TYPE=...` всё ещё может переопределить их, если проекту нужна другая конфигурация. `cmake` и `ninja` приходят из закреплённых зависимостей Python-пакета, поэтому CLAP не качает случайный latest-архив фоном.

## Конфигурация проекта

`clap.toml` позволяет маленькому проекту оставаться маленьким. Проекты, созданные через `clap init`, начинаются с Taplo-compatible `#:schema` comment на published project schema. В `sources` можно писать точные файлы или детерминированные glob-паттерны вроде `src/**/*.c`. Поддерживаемая configuration surface описана versioned JSON Schema в [`schema/project-v1.json`](schema/project-v1.json); её могут использовать редакторы и schema-aware TOML tooling для completion/validation. Unknown `[project]` keys, wrong types, unsupported platform tables и empty string list values считаются invalid, а не silently ignored. `entry` остаётся compatibility alias и используется только когда `sources` absent; в новых проектах лучше писать `sources`.

```toml
[project]
name = "hello"
sources = ["src/**/*.c", "src/util.c"]  # glob-паттерны тоже работают
# exclude_sources = ["src/generated/**", "tests/fixtures/**"]
output = "hello"
flags = ["-Wall"]
includes = ["include"]
defines = ["CONFIG_RELEASE=1"]
libraries = ["m"]
library_paths = ["lib"]
packages = ["zlib"]  # resolved through pkg-config
# vcpkg_root = "vendor/vcpkg"
# vcpkg_triplet = "x64-linux"
link_flags = []
std = "c11"
# artifact = "static"  # exe, object, static, shared, asm, preprocess
# sanitizers = ["address"]
# warnings = true
# warnings_as_errors = false
# compiler = "gcc"   # CLI --compiler overrides this
# ninja = false      # disable automatic incremental Ninja builds
# object_cache = true # reuse compatible direct-build objects across clean builds
# jobs = 4           # parallel compile jobs
# compile_commands = true  # always write editor metadata
# sbom = false             # write SPDX SBOMs for direct builds
# release = true           # optimized project builds by default
# debug = false            # debug info project builds by default
# или раздельно для смешанных C/C++ проектов:
# c_std = "c11"
# cpp_std = "c++20"

# Platform-specific additions are applied for the host platform,
# or for the selected target when cross-compiling:
# [project.platform.linux]
# includes = ["platform/linux/include"]
# libraries = ["m"]
# packages = ["libudev"]
#
# [project.platform.windows]
# includes = ["platform/windows/include"]
# libraries = ["user32"]
```

Дальше:

```bash
clap build
clap run
```

Файлы, переданные явно в командной строке, важнее значений из конфига. Так задумано: автоматизация должна уметь переопределить проект без редактирования файлов.

`[project.platform.windows]`, `[project.platform.linux]` и `[project.platform.macos]` могут добавлять `flags`, `link_flags`, `includes`, `defines`, `libraries`, `library_paths` и `packages` для конкретной ОС. Host build использует host platform; cross-build использует selected target triple. Значения additive после base project values: общая конфигурация остаётся в `[project]`, а platform-specific части уходят в эти tables. Unknown platform names/keys отклоняются, а не silently ignored.

Перед этим блоком vcpkg можно подключить через `vcpkg_root`/`vcpkg_triplet` в `clap.toml`, `--vcpkg-root`/`--vcpkg-triplet` или `VCPKG_ROOT`. Для direct builds CLAP добавляет `installed/<triplet>/include` в include paths и `installed/<triplet>/lib` (или `debug/lib` для debug builds) в library paths; сами библиотеки всё равно явно указываются через `libraries`/`--library`. Для CMake CLAP передаёт стандартный `scripts/buildsystems/vcpkg.cmake` toolchain и triplet, поэтому `find_package` и manifest mode vcpkg работают обычным образом.

`clap lock` записывает resolved pkg-config versions, compile flags и linker flags в `clap.lock.json`. `clap deps` показывает declared packages, lock status/version drift, concrete remediation actions, manual include/library paths и состояние vcpkg triplet в human output или schema-versioned JSON (`schema/deps-v1.json`). Формат lock описан versioned JSON Schema [`schema/lock-v1.json`](schema/lock-v1.json). Если такой lock существует, direct builds по умолчанию используют именно locked flags и проверяют, что installed `pkg-config --modversion` совпадает с lock; при mismatch сборка останавливается, пока lock не обновят через `clap lock`. `--no-lock` (также принимается alias `--ignore-lock`) временно игнорирует lock файл. Lock не делает системные библиотеки переносимыми между машинами — он делает их разрешение explicit и проверяемым.

## JSON для инструментов

```bash
clap build main.c --json
clap run main.c --json
```

JSON содержит основную команду компилятора, полный список `commands` для многоэтапных сборок, путь к результату, имя/версию/источник toolchain, разобранные диагностики, warnings, stdout/stderr и результат дочернего процесса для `run`. Это не JSON ради JSON, а нормальный интерфейс для редакторов и агентов. `clap inspect` следует версионированной схеме [`schema/inspect-v1.json`](https://github.com/BRATAN-CORP/clap/blob/main/schema/inspect-v1.json); schema version 1 additive-stable: интеграции могут полагаться на документированные поля и игнорировать будущие добавления. Отчёт также показывает object-cache setting, cache locations, entry count, byte usage и cache size limit.

`clap vscode` пишет mergeable `.vscode/tasks.json`, `c_cpp_properties.json`, `extensions.json` и `settings.json`. Помимо Microsoft C/C++ extension, он рекомендует Even Better TOML и связывает `clap.toml` с published project schema для completion/validation. Default task **CLAP: Build** генерирует `${workspaceFolder}/compile_commands.json`, который рекомендуемое Microsoft C/C++ extension использует для IntelliSense. Дополнительные generated tasks покрывают tests, JUnit reports, project inspection, dependency status, toolchain information и cleanup. Существующие unrelated VS Code tasks/settings сохраняются; malformed existing JSON CLAP не перезаписывает, чтобы не разрушить пользовательскую конфигурацию.

VS Code extension из [`editors/vscode`](editors/vscode) published на Visual Studio Marketplace как [CLAP Compiler](https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler). Он активируется для CLAP, CMake и ordinary C/C++ workspaces; добавляет Command Palette commands, editor-title Build/Run actions и native tasks для bootstrap/build/run/test/coverage/dependency/toolchain operations; парсит GCC/Clang-style и MSVC-style compiler output в native diagnostics; а также даёт Getting Started walkthrough, configure/build/run/test follow-through, cancellable process-tree-aware execution, overlap protection, settings recovery для missing executable, file-watch status refresh и компактный project status item, который во время работы становится cancellation action. Extension компилируется, тестируется в real VS Code extension host с fake и real CLAP executables и упаковывается в `.vsix` в CI/publication workflows.

CLAP автоматически использует Ninja для CMake-проектов и direct builds, когда bundled Ninja dependency доступна. `--ninja` остаётся явным opt-in флагом, а `--no-ninja` возвращает legacy immediate compile/link behavior:

```bash
clap build main.c                     # incremental by default
clap build main.c --ninja             # explicit Ninja opt-in
clap build main.c --no-ninja          # legacy direct commands
```

CLAP пишет `.clap-ninja/build.ninja`, компилирует каждый исходник один раз, отслеживает header dependencies и переиспользует object files, если они не изменились. Флаг `--compile-commands` дополнительно пишет `compile_commands.json` рядом с результатом для clangd и editor tooling, а `--compile-commands-output path/to/db.json` задаёт точный путь. CMake-сборки экспортируют такую же базу в build-директорию автоматически. Consumer setup и agent workflows описаны в [docs/COMPILE_COMMANDS.md](docs/COMPILE_COMMANDS.md).

## SPDX SBOM

CLAP умеет записывать SPDX 2.3 software bill of materials после успешной сборки:

```bash
clap build main.c --sbom
clap cmake . --sbom
clap cmake . --sbom --sbom-output sbom.spdx.json
```

При прямой сборке в SBOM попадают исходники, checksum результата, компилятор, библиотеки из linker flags и нестандартные include'ы. В CMake CLAP использует CMake File API, поэтому имена target'ов, артефакты, исходники, зависимости target'ов и библиотеки из link line приходят из модели самого CMake, а не из парсинга текста на коленке.

Честная граница: CLAP может сказать, что target линкуется с `openssl` или `z`, но не может магически узнать, из какого именно upstream-пакета взялась библиотека, если проект этого не сообщает. Provenance из Conan/vcpkg/system package manager всё равно должен приходить оттуда.

## Как устроен toolchain

CLAP закрепляет Zig `0.17.1` для каждой платформы и проверяет скачанный архив перед распаковкой. Пути внутри архива проверяются на traversal, ссылки в архиве отклоняются. Toolchain лежит в пользовательском кэше:

| Платформа | Кэш |
| --- | --- |
| Windows | `%LOCALAPPDATA%\CLAP` |
| macOS | `~/Library/Caches/CLAP` |
| Linux | `${XDG_CACHE_HOME:-~/.cache}/clap` |

`CLAP_CACHE` меняет расположение кэша. `--system` предпочитает уже установленный компилятор, `--offline` запрещает загрузки.

Это намеренно не самая эффектная часть проекта. Компилятор не должен зависеть от того, что случайно оказалось в `PATH` именно сегодня.

## Поддержка платформ

| Платформа | Нативная сборка | Windows cross-build | CMake |
| --- | ---: | ---: | ---: |
| Windows | да | нативный `.exe` | да |
| Linux | да | да | да |
| macOS | да | да | да |

Автоматический GitHub CI прогоняет Linux unit, packaging и Linux → Windows smoke checks. Нативный Windows smoke остаётся доступным как manual workflow, а maintainers используют `scripts/ci-local.sh` плюс реальную Windows/macOS validation для platform-sensitive изменений. После установки checkout dependencies через `python -m pip install -e .`, `python scripts/validate_platform.py --output report.json` запускает воспроизводимый end-to-end platform smoke: direct/CMake builds, Unicode paths, process-tree termination, toolchain verification, coverage при наличии GCC/Clang tools и опционально `--deep-path`; `--cold-cache` использует isolated empty CLAP cache для измерения first-run bootstrap behavior. Записанные baseline results и точная семантика лежат в [docs/PLATFORM_VALIDATION.md](docs/PLATFORM_VALIDATION.md).

## Почему CLAP, а не CMake, Meson или XMake?

CLAP не пытается заменить большие build-системы в зрелых проектах. Его узкая задача — первые десять минут: поставить один Python-пакет, получить проверенный compiler toolchain, собрать или запустить обычный C/C++ и при необходимости поднять существующий CMake-проект с pinned CMake/Ninja. CMake/Meson/XMake нужны, когда важна их полная модель проекта; CLAP нужен, когда главный барьер — сама установка компилятора, особенно на Windows или в agent/CI окружении.

## Честные ограничения

CLAP не заменяет Visual Studio и Windows SDK целиком. Если проекту нужны MSVC-специфичные расширения, MFC/ATL, proprietary SDK или экзотическая линковка, соответствующие компоненты Microsoft всё равно должны быть установлены. Когда они установлены, `clap --system` умеет находить MSVC через `vswhere` и подхватывать правильное окружение `vcvars` даже вне Developer PowerShell; `--compiler cl` запрашивает этот toolchain явно.

CLAP также не является новым языком программирования. “Python” здесь — про опыт установки и запуска, а не про синтаксис.

## Разработка

```bash
python -m pip install -e '.[dev]'
python -m ruff check src tests
python -m pytest -q
```

Актуальный engineering plan лежит в [docs/ROADMAP.md](docs/ROADMAP.md); local performance measurements — в [docs/PERFORMANCE.md](docs/PERFORMANCE.md); воспроизведённые platform failure modes и fixes — в [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md); coverage CI consumption описан в [docs/COVERAGE.md](docs/COVERAGE.md). Изменения лучше держать достаточно маленькими, чтобы их можно было честно описать одним commit message. Сам CLAP тоже должен оставаться маленьким. Заметки о релизах живут в [changelog](https://github.com/BRATAN-CORP/clap/blob/main/CHANGELOG.md) и на [странице releases](https://github.com/BRATAN-CORP/clap/releases).

## Лицензия

[MIT](https://github.com/BRATAN-CORP/clap/blob/main/LICENSE). Используйте, учите с ним, автоматизируйте, улучшайте.
