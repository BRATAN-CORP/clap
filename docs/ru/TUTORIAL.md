---
layout: doc
title: Первые десять минут с CLAP
---

# Первые десять минут с CLAP

Путь от нуля до протестированного проекта. Каждая команда ниже выполнена в точности как написана перед публикацией этой страницы. Никакой установки компилятора, прав администратора и редактирования PATH — если есть Python (а на Windows и он не обязателен), ты готов.

## 1. Установка

```bash
pip install clap-compiler
```

Или one-liner, которому на Windows Python не нужен вообще:

```powershell
irm https://bratan-corp.github.io/clap/install.ps1 | iex   # Windows PowerShell
curl -fsSL https://bratan-corp.github.io/clap/install.sh | sh   # Linux/macOS
```

## 2. Первая программа (одна минута)

<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-quickstart-poster.jpg" aria-label="Установка, init, сборка, запуск — вся первая минута одним дублем" data-src="/assets/demo-quickstart.mp4" style="width:100%;border-radius:8px"></video>

```bash
clap init hello
cd hello
clap run
```

Первый запуск скачивает закреплённый, проверенный по хэшу компилятор в пользовательский кэш — около минуты, с честными сообщениями о прогрессе вместо молчания. Всё остальное — мгновенно:

```
Hello from CLAP
```

Посмотри, что создалось: `main.c` (или `.cpp`), маленький `clap.toml` и `.gitignore`, который уже исключает артефакты сборки и зависимости.

## 3. Сломай — и прочитай первую ошибку (две минуты)

<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-firstfail-poster.jpg" aria-label="Первая ошибка сборки: ошибка владеет экраном, затем исправлено и запущено" data-src="/assets/demo-firstfail.mp4" style="width:100%;border-radius:8px"></video>

Открой `main.c` и удали точку с запятой. Выполни `clap build`:

```
[1/2] compiling main.c
main.c:4:5: error: expected ';' after expression
```

Собственная диагностика компилятора — с кареткой, указывающей на строку — владеет экраном. Никакой простыни шума сборочной системы вокруг. Верни точку с запятой, пересобери — проходит. (`clap build --verbose` покажет точные команды компилятора, когда они действительно нужны.)

## 4. Watch-режим: цикл «правка-запуск» исчезает (одна минута)

<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-watch-poster.jpg" aria-label="Watch-режим пересобирает и перезапускает при сохранении" data-src="/assets/demo-watch.mp4" style="width:100%;border-radius:8px"></video>

```bash
clap run --watch
```

Теперь отредактируй приветствие в `main.c` и сохрани. CLAP пересоберёт инкрементально и перезапустит программу — команду сборки ты больше не печатаешь никогда. Ctrl-C останавливает.

## 5. Первый настоящий тест (три минуты)

<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-doctest-poster.jpg" aria-label="Тесты doctest находятся и зеленеют" data-src="/assets/demo-doctest.mp4" style="width:100%;border-radius:8px"></video>

C++-проекты получают фреймворк doctest одним словом:

```bash
clap init calc --template cpp
cd calc
clap add doctest --dev
```

`--dev` здесь важен: doctest — тестовый фреймворк, а значит его место в `[dev-dependencies]` — он виден тестовым сборкам и невидим продакшн-сборкам. Без флага пин ложится в production-зависимости и компилируется в бинарь, который вы отдаёте пользователям. `clap add` скачивает заголовок, проверяет его по закреплённому хэшу, пишет пин в `clap.toml` и раскладывает по vendor — `#include <doctest.h>` теперь компилируется в тестах с нулём флагов. Напиши `test_calc.cpp`:

```cpp
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include <doctest.h>

int add(int a, int b) { return a + b; }

TEST_CASE("addition works") {
    CHECK(add(2, 2) == 4);
    CHECK(add(-1, 1) == 0);
}
```

```bash
clap test test_calc.cpp
```

```
[doctest] assertions: 2 | 2 passed | 0 failed |
[doctest] Status: SUCCESS!
```

Для plain-C тестов в учебном стиле (каждый файл — самостоятельная программа) есть готовый layout:

```bash
clap init lab --template test
cd lab
clap test        # tests/ подхватывается автоматически — аргументы не нужны
```

```
PASS test_arithmetic in 0.001s
PASS test_boolean in 0.001s
2 tests: 2 passed, 0 failed
```

## 5b. Свежие пины за десять секунд

<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-update-poster.jpg" aria-label="clap update обновляет протухшие пины явно" data-src="/assets/demo-update.mp4" style="width:100%;border-radius:8px"></video>

Кураторские пины движутся по мере того, как реестр проверяет новые апстрим-релизы. Посмотри что устарело — и обнови одним шагом:

```bash
clap update           # только отчёт — ничего не меняется
clap update --apply   # перепиновывает устаревшие
```

Каждый пин перепроверяется побайтово при следующем `clap sync`, так что обновление не может молча изменить то, против чего ты собираешь.

## 5c. Принятие существующего кода (две минуты)

<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-lz4-adopt-poster.jpg" aria-label="clap init --adopt пишет clap.toml вокруг дерева LZ4" data-src="/assets/demo-lz4-adopt.mp4" style="width:100%;border-radius:8px"></video>

Уже есть исходники? Не надо застраивать поверх них — примите их:

```bash
cd your-project
clap init --adopt .
```

Принятие пишет только `clap.toml` вокруг того, что уже есть. Оно рекурсивно
обходит дерево (пропуская tests/examples/bench — они не часть артефакта),
резолвит каждый quoted `#include` по заголовкам дерева и само выводит
include-директории — каноническая форма lib/programs реальных C-проектов
просто работает. Несколько `main()` в одном дереве (случай lua/luac)?
Остаётся вероятная основная точка входа, остальные исключаются с инструкцией
как поменять.

Дальше тот же цикл: `clap build`, `clap run`, `clap test`. Дословные
доказательства на SQLite, lua и lz4 — в [REAL_WORLD_BUILDS.md](../REAL_WORLD_BUILDS.md),
ни один не потребовал ни единой правки.

## 6. Куда дальше

- **[COMMANDS.md](../COMMANDS.md)** — полный референс: кросс-компиляция на Windows/macOS/Linux-aarch64 одним флагом `--target`, полностью статические musl-бинарники, санитайзеры, покрытие, CMake-проекты, pkg-config зависимости
- **Выпустить релиз, когда готово** — `clap dist` пакует релизные архивы для
  Linux (статический musl, x86+ARM) и Windows с контрольными суммами одной командой;
  `clap install` кладёт бинарник в `~/.local/bin`; проекты, созданные с `clap init --ci`,
  уже выпускают релизы сами при push тега
- **[GAME_TUTORIAL.md](GAME_TUTORIAL.md)** — ваша первая игра за пятнадцать
  минут: окно на raylib, управление с клавиатуры, Windows .exe для друга
- **[LIBRARY_RECIPES.md](../LIBRARY_RECIPES.md)** — проверенные copy-paste рецепты популярных библиотек
- **[TROUBLESHOOTING.md](../TROUBLESHOOTING.md)** — когда что-то пошло не так

Сидишь в редакторе? [Расширение для VS Code](https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler) выполняет всё это из сайдбара и Test Explorer.
