# 👏 CLAP

<img src="https://raw.githubusercontent.com/BRATAN-CORP/clap/main/docs/public/assets/clap-icon-512.png" alt="CLAP icon" width="96">

**Компилируй и запускай C/C++ без установки компилятора.**

[English](https://github.com/BRATAN-CORP/clap/blob/main/README.md) | Русский

[![CI](https://github.com/BRATAN-CORP/clap/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/BRATAN-CORP/clap/actions/workflows/test.yml)
[![PyPI](https://img.shields.io/pypi/v/clap-compiler.svg)](https://pypi.org/project/clap-compiler/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/BRATAN-CORP/clap/blob/main/LICENSE)
[![Site](https://img.shields.io/badge/site-demo%20videos%20%C2%B7%20docs-0d1117)](https://bratan-corp.github.io/clap/ru/)

![CLAP quickstart — install, init, build, run](https://raw.githubusercontent.com/BRATAN-CORP/clap/main/docs/public/assets/demo-quickstart.gif)

Один `pip install` — и `clap run main.c` просто работает: на чистой Windows-машине, голом Linux-сервере или новом маке. CLAP сам скачивает закреплённый, проверенный по хэшам clang-тулчейн в твой пользовательский кэш при первой сборке — и больше не мешает. Без инсталлера Visual Studio, без зеркал MinGW, без редактирования `PATH`, без админки.

А когда проект перерастает один файл, CLAP растёт вместе с ним, вместо того чтобы заставлять тебя учить систему сборки: тесты, которые бегут сами, библиотеки в одно слово, watch-режим, кросс-компиляция, статические бинарники. И это не на словах: все 83 портируемых пинов реестра проходят проверку компиляцией и исполнением для `x86_64-windows` с Linux-хоста под wine.

## 60 секунд

```bash
pip install clap-compiler
clap init hello
clap run hello
```

Или вовсе без проекта — аркада сама подъезжает к браузеру, ноль файлов в твоём каталоге, «Коробейники» прилагаются:

```bash
clap play tetris
```

Или one-liner в стиле rustup — Python на Windows не нужен, он привозит свой:

```powershell
irm https://bratan-corp.github.io/clap/install.ps1 | iex   # Windows PowerShell
curl -fsSL https://bratan-corp.github.io/clap/install.sh | sh   # Linux/macOS
```

Альтернативы: самодостаточный [portable zip](https://github.com/BRATAN-CORP/clap/releases), `scoop install clap/clap-compiler` ([бакет](https://github.com/BRATAN-CORP/scoop-clap)), [расширение VS Code](https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler).

## Что ты получаешь

- **Тулчейн с нулевой установкой** — настоящий clang (через zig cc), закреплённый и проверенный по SHA-256, живёт в пользовательском кэше
- **Мгновенность `clap run`** — компиляция и запуск одной командой; `--watch` пересобирает и перезапускает на лету
- **Тесты из коробки** — doctest поднимается сам: пишешь `TEST_CASE`, запускаешь `clap test` — фильтры, параллельность, JUnit
- **Библиотеки в одно слово** — `clap add sqlite` вендорит её с хэш-пином, компилируется с нулём флагов; `clap add owner/repo` закрепляет любой GitHub-репозиторий на точном коммите HEAD; `clap update` освежает и то и другое по мере движения апстримов
- **Формы настоящих проектов** — `[[targets]]` в clap.toml собирает сервер, клиента и их общую библиотеку одной командой с топологической межтаргетной линковкой; `core = { path = "../core" }` собирает соседний clap-проект на месте и линкует как библиотеку, `{ git = ..., ref = ... }` пинит версионируемый upstream с ревьюбельными резолюциями в `clap.lock.json`
- **Принимает реальную экосистему, не только greenfield** — `clap init --adopt` читает дерево так, как дерево читает себя само: probe-словарь `configure.ac` (`AC_CHECK_HEADERS`/`FUNCS`/`REPLACE_FUNCS`/`SEARCH_LIBS`, `PKG_CHECK_MODULES`, `AC_ARG_ENABLE`), выбор исходников самим makefile (automake `*_SOURCES` с корректной `EXTRA_`-семантикой), платформенные юниты по имени файла, гейтинг pkg-config модулей. tmux 3.4 собирается из zero-edit adoption и исполняет настоящие терминальные сессии; redis 7.2.4 отвечает на PING по настоящему RESP. `[[check]]`-пробы идут параллельно против целевого тулчейна, `[[configure]]` подставляет ответы в шаблоны config.h с честной restat-семантикой, probe-выбранные compat-юниты компилируются ровно когда платформа проваливает пробу — а `[features]` с `--features` несёт форму `--enable-foo`. `[project.platform.*] sources` выбирает единицы трансляции по цели — ninja кросс-собирается в windows exe, исполняющийся под wine. CMake-деревья переводятся нативно: `add_executable`/`add_library` становятся `[[targets]]` с link-рёбрами, без системного cmake — доказано end-to-end на тяжело-пробируемых гигантах: curl отвечает на реальные HTTP-запросы, bsdtar пишет и читает настоящие tar-архивы, libzmq линкуется shared и static с точной host-правдой платформенных проб, собственный tjunittest libjpeg-turbo проходит.
- **Кросс-компиляция как не-событие** — Windows `.exe` с Linux, статические musl-бинарники без зависимостей, WebAssembly в обеих формах: модули wasm32-wasi, исполняемые в wasmtime, и браузерные `wasm32-freestanding` — `clap init game --template wasm-game` скаффолдит играбельную змейку, где ввод, правила и рендеринг — весь на C, ноль игровой логики на JavaScript — а семейство уже полная аркада — wasm-pong, wasm-breakout, wasm-tetris, wasm-invaders, wasm-asteroids, wasm-synth, wasm-simon, wasm-maze, wasm-racer, wasm-lander, wasm-dungeon, wasm-crossing, wasm-platform и wasm-shmup и wasm-plasma и wasm-missile и wasm-boulder и wasm-lightcycle и wasm-sokoban и wasm-qix и wasm-centipede несут тот же контракт, двадцать две машины на чистом C; `clap dist` пакует релизные архивы под все платформы с контрольными суммами одной командой. И это не бумажное заявление: все 83 портируемых пина курируемого реестра компилируются и исполняются для `x86_64-windows` с Linux-хоста под wine
- **Интеграция с редактором** — расширение VS Code с нативным Test Explorer и F5-дебагом; `compile_commands.json` для clangd/neovim/CLion
- **Честный вывод** — человекочитаемый по умолчанию, стабильный `--json` для скриптов и агентов

## А чем не устраивает `gcc main.c`?

Честный вопрос — если gcc уже стоит, один файл действительно так прост, и CLAP для этого не нужен. Но на чистой машине gcc нет (Windows им не комплектовалась никогда), а один файл — это где начинаются вопросы, а не где они кончаются: второй файл, первый тест, первая библиотека, статический бинарь для сервера. CLAP — для всего, что идёт после того, как `gcc main.c` перестаёт быть всей историей. Уже всё настроено с CMake/Meson? Оставляй — `clap cmake .` драйвит существующие CMake-проекты закреплённым тулчейном.

![Браузерная аркада — векторные астероиды в freestanding wasm, автопилот на охоте](https://raw.githubusercontent.com/BRATAN-CORP/clap/main/docs/public/assets/demo-asteroids.gif)

![Первая ошибка сборки — ошибка компилятора владеет экраном](https://raw.githubusercontent.com/BRATAN-CORP/clap/main/docs/public/assets/demo-firstfail.gif)

## Документация

- **[Первые десять минут](https://bratan-corp.github.io/clap/ru/TUTORIAL.html)**: собери первую программу и добавь тесты.
- **[Справочник команд](https://bratan-corp.github.io/clap/ru/COMMANDS.html)**: команды, флаги, шаблоны и профили.
- **[Оглавление документации](https://bratan-corp.github.io/clap/README.html)**: все руководства и отчёты о проверках (на английском).
- **[Сравнение](https://bratan-corp.github.io/clap/ru/COMPARISON.html)**: когда выбрать CLAP, GCC, CMake, Meson или xmake.
- **[Примеры](https://github.com/BRATAN-CORP/clap/tree/main/examples)**: от Hello World до консольной утилиты для работы с JSON.
- **[Сайт проекта](https://bratan-corp.github.io/clap/ru/)** · [Видеогалерея](https://bratan-corp.github.io/clap/ru/DEMOS.html) · [Замеры производительности](https://bratan-corp.github.io/clap/ru/PERFORMANCE.html)
- **Руководства:** [подключение библиотек](https://bratan-corp.github.io/clap/ru/LIBRARY_RECIPES.html) · [интеграция с IDE](https://bratan-corp.github.io/clap/ru/IDE_INTEGRATION.html) · [решение частых проблем](https://bratan-corp.github.io/clap/ru/TROUBLESHOOTING.html)

## Статус

В CI модульные тесты запускаются на Linux. Отдельная проверка устанавливает фиксированную версию CLAP через GitHub Action и запускает программу на C под Windows, Linux и macOS. [Результаты проверок на разных платформах](https://bratan-corp.github.io/clap/PLATFORM_VALIDATION.html) доступны на английском.

Лицензия MIT. Хочешь помочь проекту? Начни с раздела [«Разработка»](https://bratan-corp.github.io/clap/ru/COMMANDS.html#разработка).
