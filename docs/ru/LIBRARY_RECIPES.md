---
layout: doc
title: Рецепты библиотек
---

# Рецепты библиотек

Проверенные copy-paste рецепты потребления распространённых C/C++ библиотек через `clap vendor`. Каждый рецепт на этой странице был выполнен end-to-end — скачан, хеш-проверен, скомпилирован и запущен — прежде чем быть задокументированным. URL закреплены на точные коммиты или релизные теги, а `--sha256` делает дрейф невозможным: если апстрим изменит байты, команда упадёт громко вместо тихой сборки другого кода.

`clap vendor --list` инвентаризирует всё завендоренное — архивы с их исходным URL и закреплённым хешем, одиночные файлы с живым вычисленным. Обновление до более нового пина — `--force`: новое скачивание хеш-проверяется прежде чем что-либо существующее трогается.

## Декларативный путь — `[dependencies]` + `clap sync`

Всё ниже работает императивно, но воспроизводимая форма — объявить пин один раз в `clap.toml`:

```toml
[dependencies.json]
url = "https://github.com/nlohmann/json/releases/download/v3.11.3/json.tar.xz"
sha256 = "d6c65aca6b1ed68e7a182f4757257b107ae403032760ed6ef121c9d55e81757d"
```

```bash
clap sync     # скачивает, хеш-проверяет, распаковывает в vendor/json
clap run      # #include <nlohmann/json.hpp> просто компилируется — без флага -I
```

Или пропустить ручное написание таблицы целиком — `clap add` скачивает, пинит и вендорит одной командой:

```bash
clap add https://github.com/nlohmann/json/releases/download/v3.11.3/json.tar.xz
# json запинен в clap.toml (sha256 d6c65aca6b1e…) + завендорен — готово к сборке
```

Корень include добавляется к каждой сборке автоматически, отсутствующая или сдрейфовавшая зависимость падает с точным рецептом исправления, а `clap sync` перепроверяет прежде чем трогать существующее. Клонируйте проект на свежей машине, и один `clap sync` воспроизводит точное дерево зависимостей — это рекомендуемый способ потреблять рецепты ниже.

## nlohmann/json — релизный архив

`clap vendor` распаковывает архивы `.tar.xz`/`.zip` атомарно и предлагает рабочий корень include:

```bash
clap vendor https://github.com/nlohmann/json/releases/download/v3.11.3/json.tar.xz \
  --sha256 d6c65aca6b1ed68e7a182f4757257b107ae403032760ed6ef121c9d55e81757d
# завендорено 53 файла в vendor/json — используйте напечатанный корень include:
clap run main.cpp -I vendor/json/include
```

```cpp
#include <nlohmann/json.hpp>
#include <iostream>
int main() {
    nlohmann::json j = {{"answer", 42}};
    std::cout << "json answer: " << j["answer"] << "\n";
}
```

Проверенный вывод: `json answer: 42`.

## stb_image — или просто `clap add stb-image` — одиночный заголовок

```bash
clap vendor https://raw.githubusercontent.com/nothings/stb/6b5799bae8a1fe3792691ef4b72ae26434c3e799/stb_image.h \
  --sha256 dfc2aadda6295f67f677587773f25e5bf8c8ad427ed0db7c518525c91e72e020 \
  --output vendor/stb_image.h
```

```c
#define STB_IMAGE_IMPLEMENTATION
#include <stdio.h>
#include <stb_image.h>
int main(void) {
    int w, h, ch;
    unsigned char *px = stbi_load("test.png", &w, &h, &ch, 0);
    if (!px) return 1;
    printf("decoded %dx%d channels=%d\n", w, h, ch);
    stbi_image_free(px);
    return 0;
}
```

```bash
clap run imgtest.c -I vendor
```

Проверенный вывод с PNG 2×2: `stb_image decoded 2x2 channels=3`.

## cJSON — компилируемая библиотека, нулевая конфигурация

Компилируемые (не header-only) библиотеки объявляют свои исходники в записи зависимости — `cJSON.c` компилируется и линкуется в ваш проект автоматически. Проверено end-to-end на настоящем tarball v1.7.18:

```toml
[dependencies.cjson]
url = "https://github.com/DaveGamble/cJSON/archive/refs/tags/v1.7.18.tar.gz"
sha256 = "3aa806844a03442c00769b83e99970be70fbef03735ff898f4811dd03b9f5ee5"
sources = ["cJSON.c"]
```

```bash
clap sync   # завендорено — cJSON.c присоединяется к каждой сборке этого проекта
clap run    # печатает cjson: {"answer":42}
```

```c
#include <stdio.h>
#include <cJSON.h>
int main(void) {
    cJSON *root = cJSON_CreateObject();
    cJSON_AddNumberToObject(root, "answer", 42);
    char *out = cJSON_PrintUnformatted(root);
    printf("cjson: %s\n", out);
    cJSON_free(out);
    cJSON_Delete(root);
    return 0;
}
```

Императивный двухфайловый эквивалент — завендорить `cJSON.h` и `cJSON.c` по отдельности и передать `.c` в командной строке — по-прежнему работает точно как раньше.

## argparse — или просто `clap add argparse` — современный парсинг CLI на C++

```bash
clap vendor https://raw.githubusercontent.com/p-ranav/argparse/v3.2/include/argparse/argparse.hpp \
  --sha256 1aed230e73c21fd8adda36b84199b4e2f7ba434bdc5492a5d3052bcc1bd5aee7 \
  --output vendor/argparse.hpp
```

```cpp
#include <iostream>
#include <argparse.hpp>
int main(int argc, char *argv[]) {
    argparse::ArgumentParser program("argtest");
    program.add_argument("--count").default_value(3).scan<'i', int>();
    program.parse_args(argc, argv);
    std::cout << "count: " << program.get<int>("--count") << "\n";
}
```

```bash
clap run argtest.cpp -I vendor -- --count 7
```

Проверенный вывод: `argparse count: 7` — всё после `--` передаётся программе.

## doctest — нулевая установка, вендорить нечего

doctest не нужен рецепт вообще: `#include <doctest/doctest.h>` компилируется из коробки, потому что CLAP бутстрапит закреплённый, хеш-проверенный одиночный заголовок в пользовательский кэш при первом использовании. `clap init --template doctest` скаффолдит рабочий тестовый проект.

## SQLite — экстремальный случай, как объявленная зависимость

Полная amalgamation SQLite (~260k строк в одной единице трансляции) работает как декларативная зависимость — проверено end-to-end: `clap sync` вендорит её, `sqlite3.c` компилируется в проект, `#include <sqlite3.h>` разрешается с нулём флагов, и `SELECT 40+2` отвечает `42`:

```toml
[dependencies.sqlite]
url = "https://sqlite.org/2025/sqlite-amalgamation-3510100.zip"
sha256 = "84a85d6a1b920234349f01720912c12391a4f0cb5cb998087e641dee3ef8ef2e"
sources = ["sqlite3.c"]
```

Команды для разовой сборки из объединённого исходного файла (amalgamation) и замеры времени приведены в [примерах сборки реальных проектов](REAL_WORLD_BUILDS.md).

## Vulkan — ноль SDK, драйвер загружается в рантайме

Стандартное возражение против Vulkan в zero-setup мире — это SDK: заголовки здесь, загрузчик там, validation-слои повсюду. Кураторский ответ — **volk** — мета-загрузчик, разрешающий Vulkan-драйвер в рантайме через dlopen/LoadLibrary — плюс официальные заголовки Khronos, оба как кураторские пины:

```bash
clap add volk   # пинит volk И vulkan-headers одной атомарной правкой — пин знает, что не скомпилируется без них
clap sync
```

```c
#include <volk.h>
#include <stdio.h>

int main(void) {
    if (volkInitialize() != VK_SUCCESS) return 1;
    uint32_t version = 0;
    vkEnumerateInstanceVersion(&version);
    printf("vulkan %u.%u\n", VK_VERSION_MAJOR(version), VK_VERSION_MINOR(version));
    return 0;
}
```

Никаких `-I`, никаких `-lvulkan`, никакой установки SDK — и тот же проект кросс-компилируется в Windows PE, который работает под wine, потому что загрузчик wine отвечает на ту же рантайм-загрузку. Проверено точно как каждый рецепт на этой странице: запросы версии инстанса выполнены против настоящего Vulkan-драйвера нативно и через windows-кросс-цепочку. Для оконного рендерера добавьте пин `glfw` — `glfwGetRequiredInstanceExtensions` комбинируется с volk напрямую (компиляция+линковка+взаимодействие с драйвером проверены и в этой комбинации).

## Когда библиотека не single-header

- Библиотеки, поставляемые релизными архивами (nlohmann/json, SQLite), вендорятся напрямую из `.zip`/`.tar.gz`/`.tar.xz` URL.
- Библиотеки с настоящими системами сборки (curl, openssl) вне скоупа вендоринга — используйте [pkg-config рабочий процесс зависимостей](https://github.com/BRATAN-CORP/clap#reproducible-dependencies) с `clap lock`/`clap deps` вместо этого, или управляйте их собственной сборкой CMake. CLAP честен об этой границе вместо притворства пакетным менеджером.

## Оценены и намеренно не запинены

Эти библиотеки всплывают часто. Каждая была реально скачана, скомпилирована и испытана перед решением — причина исключения в реальности апстрима, а не в недостатке усилий. Если апстрим починит корневую причину, пин становится возможным.

- **ubench** (микробенчмарк-харнес sheredom) — windows-путь предполагает MSVC (только `_MSC_VER`, так что clang/mingw тулчейны не могут его скомпилировать), а linux-clock путь включает `time.h` только под `__GLIBC__`, так что у musl-целей нет `struct timespec`. Кросс-компиляционная история clap — это именно mingw + musl, где эта библиотека не может работать по дизайну.
- **tinycthread** — клей потоков glibc-формы; та же проблема покрытия musl/mingw.
- **miniz** 3.x — требует cmake-сгенерированный заголовок (`miniz_export.h`), которого не существует в исходном архиве; артефакты генерируемых систем сборки вне zero-setup модели.
- **stb_image_resize / stb_image_resize2, stb_textedit, stb_sprintf** — сам апстрим помечает их устаревшими. Пинить устаревший код было бы ложью о планке качества реестра. (`stb_textedit` дополнительно не может продемонстрировать ничего в одиночку — ему нужны метрики шрифта, поставляемые хост-приложением.)
- **bestline** (библиотека редактирования строк jart) — оценена как поддерживаемая альтернатива linenoise, но её POSIX-поверхность безусловна (`poll.h`, `sys/ioctl.h`, `sys/mman.h` без `_WIN32` пути вообще): она cosmopolitan-libc-ориентирована, так что под zig с целью native Windows не компилируется. Она бы запинилась с точно тем же POSIX-only ограничением `platforms`, которое linenoise уже несёт, не добавляя покрытия — одного редактора строк в этой нише достаточно.
- **microui** (immediate-mode GUI rxi) — её командная арена пакует команды переменного размера вплотную без выравнивания, так что командный поток невыровнен по построению. Debug-сборка zig ловит невыровненный доступ — корректно, потому что это настоящее UB — что означает: библиотека падает в дефолтном профиле сборки на самом базовом возможном использовании. Пин, чьё hello-world умирает в debug-режиме — не пин вовсе.
- **mbedtls как *маленький* пин** — она запинена и работает, но учтите: ей нужно её полное дерево исходников (~110 файлов); урезанные варианты, гуляющие вокруг без источников энтропии, не линкуются на Windows, где бэкенд энтропии — `BCryptGenRandom` (пин несёт `windows:bcrypt` именно по этой причине).
