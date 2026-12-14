---
layout: doc
title: Первые десять минут с CLAP
---

# Первые десять минут с CLAP

Начни в пустой папке и выполняй команды в одном терминале. Рядом появятся
три проекта: программа на C (`hello`), два теста на C (`lab`) и тест
на C++ (`calc`). Видеозаписи к шагам можно открыть по желанию.

## 1. Установи CLAP

Если уже есть Python версии 3.10 или новее и pip:

```bash
pip install clap-compiler
clap --version
```

Если на Windows нет Python, скачай `clap-portable.zip`
[со страницы релизов](https://github.com/BRATAN-CORP/clap/releases) и распакуй
архив. Дальше предполагается, что команда `clap` доступна в PATH.
В PowerShell вместо `clap` можно писать `& 'C:\путь к CLAP\clap.exe'`,
подставив свой путь.

## 2. Запусти программу на C

```bash
clap init hello
cd hello
clap run
```

При первой сборке CLAP скачает компилятор Zig и проверит контрольную
сумму SHA-256. Загрузка может занять несколько минут. В следующий раз
CLAP возьмёт компилятор из кэша. В конце вывода появится строка:

```text
Hello from CLAP
```

Открой в редакторе `hello/main.c`. Рядом лежат `clap.toml` с настройками
сборки и `.gitignore` со списком файлов, которые Git будет игнорировать.

::: details Видео: Первая сборка и запуск (0:12)
<video controls playsinline preload="none" width="884" height="542" poster="/assets/demo-quickstart-poster.jpg" aria-label="Первая сборка и запуск" src="/assets/demo-quickstart.mp4" style="width:100%;height:auto;border-radius:8px"></video>
:::

## 3. Разберись в сообщении об ошибке

Оставайся в папке `hello`. Удали точку с запятой в конце строки
`puts("Hello from CLAP");` и сохрани `main.c`. Запусти сборку:

```bash
clap build
```

Найди в выводе строку с `error:`. Для исходного шаблона и компилятора
по умолчанию она выглядит так (путь к файлу сокращён):

```text
main.c:4:28: error: expected ';' after expression
    4 |     puts("Hello from CLAP")
      |                            ^
```

`4:28` указывает на строку 4, столбец 28. Верни точку с запятой после
`)`, сохрани файл и повтори `clap build`. Чтобы увидеть команды вызова
компилятора, выполни `clap build --verbose`.

::: details Видео: Исправление ошибки сборки (0:23)
<video controls playsinline preload="none" width="884" height="542" poster="/assets/demo-firstfail-poster.jpg" aria-label="Исправление ошибки сборки" src="/assets/demo-firstfail.mp4" style="width:100%;height:auto;border-radius:8px"></video>
:::

## 4. Включи пересборку при сохранении

```bash
clap run --watch
```

Замени приветствие на `Hello again` и сохрани файл. CLAP снова запустит
программу, и в терминале появится новое приветствие. Перед следующим
шагом нажми **Ctrl+C**, чтобы остановить наблюдение.

::: details Видео: Пересборка при сохранении (0:09)
<video controls playsinline preload="none" width="884" height="542" poster="/assets/demo-watch-poster.jpg" aria-label="Пересборка при сохранении" src="/assets/demo-watch.mp4" style="width:100%;height:auto;border-radius:8px"></video>
:::

## 5. Запусти тесты

### Два теста на C без дополнительных библиотек

Перейди из `hello` на уровень выше. Шаблон создаст две самостоятельные
программы в `lab/tests/`. Для них не нужен `clap.toml`.

```bash
cd ..
clap init lab --template test
cd lab
clap test
```

Найди в выводе строки `PASS test_arithmetic`, `PASS test_boolean` и итог:

```text
2 tests: 2 passed, 0 failed
```

### Напиши тест на C++ с doctest

Перейди из `lab` на уровень выше и создай третий проект:

```bash
cd ..
clap init calc --template cpp
cd calc
clap add doctest --dev
```

Команда `clap add` скачает и проверит заголовочный файл. С флагом
`--dev` зависимость попадёт в раздел `[dev-dependencies.doctest]` файла
`calc/clap.toml`. Она будет доступна при сборке тестов, но не самой программы.

Создай в папке `calc` файл `test_calc.cpp` рядом с `main.cpp`:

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

```text
[doctest] assertions: 2 | 2 passed | 0 failed |
[doctest] Status: SUCCESS!
```

::: details Видео: Запуск тестов doctest (0:14)
<video controls playsinline preload="none" width="884" height="542" poster="/assets/demo-doctest-poster.jpg" aria-label="Запуск тестов doctest" src="/assets/demo-doctest.mp4" style="width:100%;height:auto;border-radius:8px"></video>
:::

### Проверь обновления

Оставайся в `calc`. Следующая команда проверит версии зависимостей
из `clap.toml`, но не изменит их:

```bash
clap update
```

В новом проекте ты увидишь `up to date: doctest`. Если появится новая
версия и ты решишь её установить, обнови зависимости и повтори тест:

```bash
clap update --apply
clap sync
clap test test_calc.cpp
```

::: details Видео: Обновление зависимости (0:32)
<video controls playsinline preload="none" width="884" height="542" poster="/assets/demo-update-poster.jpg" aria-label="Обновление зависимости" src="/assets/demo-update.mp4" style="width:100%;height:auto;border-radius:8px"></video>
:::

### Если уже есть исходники

Открой отдельный терминал в корневой папке проекта на C или C++,
где ещё нет `clap.toml`. Попроси CLAP создать файл настроек:

```bash
clap init --adopt .
```

Перед сборкой проверь список исходников и пути к заголовочным файлам
в `clap.toml`. Если в проекте несколько функций `main()`, убедись, что
выбран нужный файл.

::: details Видео: Подключение исходников LZ4 (0:43)
<video controls playsinline preload="none" width="884" height="542" poster="/assets/demo-lz4-adopt-poster.jpg" aria-label="Подключение исходников LZ4" src="/assets/demo-lz4-adopt.mp4" style="width:100%;height:auto;border-radius:8px"></video>
:::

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
