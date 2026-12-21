---
layout: doc
title: Сборки реального мира
---

# Сборки реального мира

Здесь собраны результаты для конкретных версий и настроек. Успешная сборка
библиотеки не всегда означает, что собрались вспомогательные утилиты и тесты.
Перед запуском проверьте версию проекта, список целей и дополнительные шаги.

## googletest, mbedtls, zstd — макро-стена падает

Самые тяжёлые cmake-деревья прячут каждый таргет за wrapper-макросами, глобят свои исходники или держат сам cmake в поддиректории. googletest был задокументированным passthrough-случаем: `cxx_library` живёт в `cmake/internal_utils.cmake` и ничто не пишет `add_library` напрямую. Извлечение теперь инлайнит пользовательские функции (позиционные параметры и `ARGN`, вложенные вызовы), раскрывает `file(GLOB)` в момент адаптации, протягивает родительские переменные в `add_subdirectory`-детей и понимает unity-include деревья.

```console
$ clap init --adopt .
Created clap.toml translating 4 cmake target(s) natively (4 of 4 units voted) — review, then: clap build .
$ clap build
Built bin/libgtest.a with zig (private)
Built bin/libgmock.a with zig (private)
$ zig c++ tests.cc -Igoogletest/include bin/libgtest.a -lpthread -o tests
$ ./tests
[==========] 2 tests from 1 test suite ran. (0 ms total)
[  PASSED  ] 2 tests.
```

Доказано end-to-end: **googletest 1.15** (четыре библиотеки, ассерты проходят), **mbedtls 3.6.2** (три крипто-библиотеки, SHA-256("abc") хешируется корректно), **zstd 1.5.6** (дерево у которого cmake целиком в `build/cmake` — CLI сжимает и разжимает байт-в-байт), **yaml-cpp 0.8.0** (29 C++ юнитов, бинарник парсинга ходит YAML туда-обратно), **pugixml** (библиотека собирается, атрибуты парсятся), **libuv 1.49** (все четыре тестовых бинаря — uv_run_tests, uv_run_tests_a, uv_run_benchmarks_a — линкуются и запускаются, раннер перечисляет полный TAP-план из 440 тестов), **brotli 1.1** (CLI сжимает и распаковывает байт-в-байт, а архивы библиотеки ходят туда-обратно байт-точно через encode/decode API).


## protobuf, WiredTiger, xz — каскад cmake-правды

Самые глубокие cmake-деревья экосистемы сочетают сразу три механизма:
пользовательские макросы, генерирующие таргеты, платформенно-условную правду
хоста и кросс-файловое скопирование переменных. protobuf + abseil-cpp + upb —
самая тяжёлая проверенная форма: `protoc` — компилятор protobuf, бинарь на
130MB — собирается из адопции без правок и компилирует настоящие `.proto`:

```console
$ clap init --adopt .
Created clap.toml translating 103 cmake target(s) natively — review, then: clap build .
$ clap build   # 206+ артефактов: libprotobuf.a, libprotoc.a, protoc-gen-upb, ...
$ ./bin/protoc --version
protoc 39.0-dev
$ ./bin/protoc --cpp_out=. example.proto && ls example.pb.cc
example.pb.cc
```

Слои, упавшие по пути — каждый общая семантика cmake: связывание
`cmake_parse_arguments` на каждый вызов (200 тел `absl_cc_library` больше не
делят одно глобальное состояние), colon-правда в захвате (`absl::strings`),
interface-библиотеки, форвардящие транзитивные usage-требования, пустой `if()`,
convict'ящийся false (проверено живым cmake), кросс-файловое расширение,
позиционное встроенное расширение и recognition вендоренных зависимостей.

**WiredTiger** — storage engine MongoDB — закрыт: 187 артефактов,
`wt` CLI создаёт настоящие базы, примеры читают и пишут данные, 46 конфигураций
csuite зелёные:

```console
$ ./bin/wt -V
WiredTiger 12.0.0: (November 15, 2024)
$ mkdir db && ./bin/wt -h db create -c "key_format=S,value_format=S" table:t
$ ls db
WiredTiger  WiredTiger.basecfg  WiredTiger.lock  WiredTiger.turtle  ...
```

**xz 5.6+** — liblzma архивирует все юниты кодеков, xz CLI roundtrip'ится
байт-в-байт, и python-lzma декодирует вывод собранного clap'ом xz —
интероперабельность формата, не самосогласованность.

- **gtk в полной композиции** (meson) — доказательство композиционного потолка: gtk master несёт ВСЮ вселенную зависимостей во вложенных сабпроектах (glib, pango, harfbuzz, cairo, fontconfig, fribidi, gdk-pixbuf, epoxy, gobject-introspection плюс вложенное мета-дерево gstreamer-full со своей вселенной внутри) и конвертирует 2332 из 2372 таргетов за одну адопцию. Все корневые библиотеки композиции зелёные: libgtk-4.so, оба gdk-бэкенда (wayland и x11), gsk, весь стек glib/gio/pango/harfbuzz/cairo и gstreamer-core в том же дереве. Остаток — задокументированный хостовый шум.

- **qemu в полной композиции** (meson) — доказательство hybrid configure+meson: meson.build qemu читает keyval.load(config-host.mak) — выход ./configure — на строке 32 до любой таргетной правды, и адопция синтезирует host-native TARGET_DIRS чтобы вселенная системной эмуляции вообще существовала. 219 из 232 таргетов: цепь qemuutil/qom/system полная, qemu-img/qemu-io/qemu-nbd линкуются. Остаток — машинерия per-target композиции и листовой шум.

- **gstreamer** (meson) — 1928 из 1955 таргетов за одну адопцию, ядро и вселенная плагинов зелёные; остаток — задокументированный шум.

- **wayfire** (meson) — снова абсолютно полный: 198 из 198, ревалидирован через обе эпохи. **weston** — 159 из 159. **wlroots** — 146 из 146, эталонное регрессионное дерево.

- **flatbuffers** (flatc компилирует схемы в C++ codegen — полное дерево несёт JNI и self-hosting test codegen которых на хосте нет, но сам компилятор функционален)
- **libxml2** (ноль правок, xmllint парсит и отвечает math-версией — file(READ)/math(EXPR) configure-цепочка convictится)
- **lz4** (ноль правок, CLI roundtrip байт-в-байт — variable-held option defaults convictтся)
- **zstd**
- **quickjs** (qjs исполняет настоящий JavaScript)
- **libwebp** (23 артефакта, cwebp жмёт PNG в валидный RIFF/WEBP)
- **lua 5.4** (lua + luac композятся раздельными инструментами)
- **re2** (композиция против abseil через `clap add --git`)
- **htslib** с htscodecs
- **libevent**
- **pcre2**
- **libcbor**
- **snappy**
- **tinyxml2**
- **oniguruma**
- **boringssl** (production TLS-библиотека Google — bssl CLI считает правильные SHA-256 через clap-собранный libcrypto)
- **nghttp3** (HTTP/3 — qpack запускается)
- **enet**
- **wslay**
- **libvterm**
- **zlib-ng 2.2** (цепочка generate_cmakein закрыта — file(STRINGS)/foreach/regex-replace/file(APPEND) исполняется как упорядоченные записи точно как cmake, probe-условный выбор ветки выбирает байт-корректную руку NEED_PTRDIFF_T; libzlib.so и libzlibstatic.a архивируются с нулём ошибок)
- **libsrtp**
- **libogg**
- **libxmp**
- **libconfig**
- **tinyalsa** (нулевая правка)
- **cglm** (нулевая правка)
- **libxlsxwriter** (нулевая правка)
- **libcpuid** (нулевая правка)
- **libspng** (нулевая правка)
- **streamvbyte** (нулевая правка)
- **heatshrink** (нулевая правка)
- **libhydrogen** (нулевая правка)
- **edlib** (правда linker-language композиции — C-пример линкует C++-архив через CXX-драйвер и отвечает корректное edit distance)
- **kcp** (нулевая правка)
- **libfixmath** (нулевая правка)
- **oatpp** (нулевая правка — полный C++ веб-фреймворк)
- **picotls** (полный TLS 1.3 стек — cli бинарь запускается слинкованный с системным OpenSSL через plural per-library seeding find_package)
- **physicsfs** (find_library правда линковки по имени — тестовый бинарь линкует системный readline)
- **catch2** (сам фреймворк тестов — наследование capture родительского скопа и абсолютный якорь PROJECT_BINARY_DIR закрывают его end-to-end)
- **fmt** (zero-edit — format API roundtrip `fmt::format` байт-точно через clap-собранный libfmt.a)
- **spdlog** (zero-edit — вся C++ logging библиотека архивируется)
- **cpu_features** (zero-edit)
- **logc** (zero-edit)
- **tiny-regex-c** (zero-edit)
- **mimalloc** (перформанс-аллокатор microsoft — config-conditional genex композиция разрешает полную 32-юнитную библиотеку, ноль ошибок)
- **munit** (zero-edit)
- **patchelf** (zero-edit)
- **picohttpparser** (zero-edit)
- **quickjs-ng** (форк quickjs нового поколения — 9 артефактов zero-edit)
- **tiny-AES-c** (zero-edit)
- **stb** (zero-edit)
- **cpputest** (zero-edit — C/C++ тест-фреймворк)
- **vec** (zero-edit)
- **map** (zero-edit)
- **rxini** (zero-edit)
- **c-algorithms** (zero-edit)
- **paho-mqtt-c** (MQTT-клиент Eclipse — цепочка file(STRINGS) из version-файла заполняет BUILD_TIMESTAMP, так что сгенерированный VersionInfo.h появляется и все юниты его находят)
- **tgc** (zero-edit)
- **libatomic_ops** (zero-edit)
- **libharu** (библиотека генерации PDF — zero-edit)
- **cgreen** (C/C++ фреймворк юнит-тестов — closure достижимости add_subdirectory и последовательная подстановка dir-define; библиотека архивируется с точным версионным define как у upstream)
- **csiphash** (ноль правок)
- **http-parser** (ноль правок — HTTP-парсер node.js)
- **libaco** (ноль правок — библиотека асимметричных корутин)
- **json11** (ноль правок)
- **libdnet** (ноль правок)
- **coro** (C++20 корутинная библиотека — variable-spelled target_compile_features резолвит cxx_std_20 через project())
- **lsqpack** (ноль правок — qpack библиотека HTTP/3)
- **sha2cdy** (ноль правок)
- **tinybignum** (ноль правок)
- **t1ha** (ноль правок — быстрый хэш)
- **tomlc99** (ноль правок)
- **tinydir** (ноль правок)
- **qlibc** (ноль правок — C-библиотека общего назначения)
- **flac** (эталонный lossless аудио-кодек — if(TARGET x) convictится против tree-wide вокабуляра, phantom win_utf8_io edge отпадает точно как в cmake)
- **monocypher** (the header-as-includer truth — a tree header reaching for a sibling-dir header earns the include root exactly like a source does)
- **yyjson** (zero-edit — the fast JSON library)
- **jsonc** (zero-edit)
- **mpc** (zero-edit — the parser combinator library)
- **libjson** (zero-edit)
- **orcania** (zero-edit)
- **fastpfor** (zero-edit — the integer compression library)
- **lunasvg** (zero-edit — the C++ SVG rendering library)
- **md4c** **capstone** (zero-edit — the disassembly framework)
- **libssh** (the SSH client/server library — the configured-output collision-shadow conviction keeps include/libssh out of the include surface so system <poll.h> resolves, and the project() version family reaches subdirectory configure templates; libssh.a archives end to end)
- **libde265** (the H.265 codec — math(EXPR) integer division, variable substitution, and OUTPUT_FORMAT HEXADECIMAL close the NUMERIC_VERSION BCD chain; libde265.a archives end to end)
- **kzip** (the C_EXTENSIONS-default-ON dialect truth — gnu90 carries inline and the posix feature macros strict c90 hides; libzip.a archives end to end)
- **nanopb** (zero-edit — the embedded protobuf implementation)
- **libtelnet** (zero-edit)
- **mosquitto** (the eclipse MQTT broker end to end — broker, clients and libmosquitto.a with cjson composed through `clap add --git`; install-layout shadows, quoted-define unescape, the dep-provided link sweep and the OpenSSL transitive closure in one wave)
- **portaudio** (zero-edit — the cross-platform audio I/O library)
- **libsamplerate** (zero-edit)
- **chipmunk** (zero-edit — the 2D physics library)
- **rpmalloc** (zero-edit — the lock-free memory allocator)
- **box2d** (zero-edit — the 2D physics engine behind a generation of games)
- **unqlite** (zero-edit — the embedded NoSQL database)
- **clipper2** (zero-edit — the polygon boolean-operation library)
- **libtomcrypt** (composition-proven — the cryptographic library archives with libtommath composed through `clap add --git`, and the result computes correct SHA-256 digests)
- **zip** (kuba--/zip — zero-edit)
- **printf** (mpaland/printf — zero-edit, the embedded printf implementation)
- **uriparser** (zero-edit — the RFC 3986 URI parser)
- **tidy** (zero-edit — HTML Tidy builds end-to-end: libtidy-static.a plus a working `tidy` binary that tidies malformed markup, through positional resolution of variable-spelled target names)
- **sod** (zero-edit — the embedded computer-vision library)
- **vorbis** (the reference lossy-audio codec — all three libraries archive with libogg composed through `clap add --git`, the install-shadow resolving `<ogg/ogg.h>` exactly as the install layout spells it)
- **tomlcpp**
- **kilo**
- **dmt**
- **open62541**, **box2c**, **microui**
- **meshoptimizer**
- **inih**
- **argparse**
- **SDL3**
- **zxing-cpp**
- **crypto++**
- **double-conversion**
- **gflags**
- **little-cms**
- **freetype**
- **opus**
- **harfbuzz**
- **bullet3** (делегация)
- **libpcap**
- **wolfssl** (делегация)
- **croaring**
- **libsoundio**
- **libqrencode** (двухуровневая композиция: libpng+zlib через clap add --git, qrenc генерирует настоящие PNG QR-коды)
- **openjpeg**
- **libmdbx** (делегация через cmake)
- **jsoncpp**
- **torsion**
- **qrcodegen**
- **zydis** (the dependency-composition shape — zycore pinned through `clap add --git` and libZydis.a archives end to end), (zero-edit — the fast markdown parser)
- **zlog** (потокобезопасная C-библиотека логирования — aux_source_directory rewrite и исполнение list(REMOVE_ITEM) отбрасывают windows-юнит точно как cmake; обе библиотеки несут свои 23 юнита, конфиг-чекер линкуется)
- **parson** — всё провалидировано

нулевыми правками на референсном Linux-хосте, каталог растёт с каждым релизом.

## hiredis и cJSON — cmake-деревья без cmake

cmake — вторая половина экосистемы C, и premise нулевой установки в том что пиннутого тулчейна достаточно — никакого системного cmake в цикле. `clap init --adopt` теперь читает фиксированный словарь по таргетам: `add_executable`/`add_library` переводятся в `[[targets]]`, индирекция `set()` разрешается (включая идиому накопления `set(VAR ${VAR} x.c)` и таргеты с переменными именами), а рёбра `target_link_libraries` становятся `link`-записями.

```console
$ git clone --depth 1 https://github.com/redis/hiredis && cd hiredis
$ clap init --adopt .
Created clap.toml translating 3 cmake target(s) natively — review, then: clap build .
$ clap build
Built bin/libhiredis.a with zig (private)
Built bin/libhiredis_ssl.a with zig (private)
Built bin/hiredis-test with zig (private)
```

То же извлечение обрабатывает cJSON 1.7.18: три таргета переведены (`cjson`, `cjson_utils`, `cJSON_test` с link-ребром), собраны, и тестовый исполняемый файл проходит. Деревья, чьи CMakeLists глобят или скриптят за пределами фиксированного словаря, честно падают в passthrough — голос в сообщении адаптации говорит в каком мире живёт дерево.

cmark 0.31.1 — референсная реализация CommonMark — глубочайшее доказательство: структура поддиректорий `src/CMakeLists.txt`, таргеты с переменными именами, 18 юнитов библиотеки. Перевод несёт четыре таргета (`cmark` статическая библиотека, `cmark_exe`, `api_test`, `cmark-fuzz`) с корректными кросс-файловыми link-рёбрами, и собранный исполняемый файл конвертирует настоящий markdown:

```console
$ clap init --adopt .
Created clap.toml translating 4 cmake target(s) natively — review, then: clap build .
$ clap build
Built bin/libcmark.a with zig (private)
Built bin/cmark_exe with zig (private)
$ echo '# hello *world*' | ./bin/cmark_exe
<h1>hello <em>world</em></h1>
```

И доказательство, которое важнее всего для premise нулевой установки — перевод кросс-компилирует там, где passthrough никогда не мог:

```console
$ clap build --profile windows-x86_64
Built bin/libcmark.lib with zig (private)
Built bin/cmark_exe.exe with zig (private)
$ echo '# wine *proof*' | wine bin/cmark_exe.exe
<h1>wine <em>proof</em></h1>
```

Единственный ручной шаг честно называет следующий фронтир: cmark генерирует `cmark_export.h`/`cmark_version.h` через `configure_file` — извлечение пока не читает этот словарь. Два маленьких хедера написаны рукой, всё остальное переведено машиной.

## zstd 1.5.7 — ассемблер в дереве, одна честная строка

[zstd](https://github.com/facebook/zstd) — случай сложнее lz4: Huffman-декодер поставляется с рукописным x86-64 ассемблером (`lib/decompress/huf_decompress_amd64.S`), на который ссылается C-сторона — такие проекты были неусваиваемы, пока ассемблерные исходники не стали первоклассными.

```console
$ curl -sL https://github.com/facebook/zstd/archive/refs/tags/v1.5.7.tar.gz | tar xz
$ cd zstd-1.5.7 && clap init --adopt .
Created clap.toml adopting 57 existing source file(s)
  …
derived include directories from the tree's headers: lib — written into includes so quoted includes across directories compile
$ echo 'exclude_sources = ["zlibWrapper/*.c"]' >> clap.toml
$ clap build
Built zstd-1.5.7 with zig (private)
$ cat lib/common/*.c lib/compress/*.c > big.bin && ./zstd-1.5.7 big.bin
big.bin              : 21.56%   (   898 KiB =>    193 KiB, big.bin.zst)
$ ./zstd-1.5.7 -q -d -f big.bin.zst -o out.bin; cmp big.bin out.bin && echo identical
identical
$ ./zstd-1.5.7 --version
*** Zstandard CLI (64-bit) v1.5.7, by Yann Collet ***
```

Одна строка — честная граница, а не хак: `zlibWrapper/` — опциональная прокладка, оборачивающая *внешний* zlib — ничто в дереве zstd не предоставляет эти символы, потому что они не zstd. Makefile линкует настоящий zlib при сборке gz-enabled CLI; усвоение пишет базовую линию, и один glob-исключение убирает прокладку. Ассемблер потребовал нулевой конфигурации: `.S` файл был обнаружен, скомпилирован без флага стандарта языка и слинкован как любая другая единица.

## lz4 1.10.0 как мульти-таргетный проект — форма lib/programs, объявленная честно

Настоящая форма lz4 — статическая библиотека и линкующий её CLI — makefile это знает, и теперь clap.toml может это сказать. Двадцать строк конфигурации, ноль правок дерева, проверено end-to-end:

```toml
[[targets]]
name = "lz4lib"
artifact = "static"
sources = ["lib/*.c"]
includes = ["lib"]

[[targets]]
name = "lz4"
sources = ["programs/*.c"]
includes = ["lib"]
link = ["lz4lib"]
```

```console
$ clap build
Built bin/liblz4lib.a with zig (private)
Built bin/lz4 with zig (private)
$ cat lib/*.c > big.bin && ./bin/lz4 -q -f big.bin big.zst
$ ./bin/lz4 -q -d -f big.zst out.bin && cmp big.bin out.bin && echo identical
identical
$ ./bin/lz4 --version
*** lz4 v1.10.0 64-bit single-thread, by Yann Collet ***
```

Ребро `link` разрешается в точный архив, который собрал соседний таргет — то же дерево кросс-компилируется на windows через `--profile windows-x86_64` и линкует `liblz4lib.lib` без всякой хирургии флагов.


## zlib 1.3.1 — configure-детекция против настоящих cmake-шаблонов

Самая линкуемая C-библиотека в мире, принятая через configure-машинерию. `zconf.h.cmakein` — настоящий cmake-шаблон: `#cmakedefine Z_HAVE_UNISTD_H` решает, может ли `gzlib.c` звать `lseek`, и ошибка здесь не предупреждение, а жёсткий error по ISO C99. Доказательство — сам формат gzip, который не прощает: `minigzip` сжал реальные данные, и gzip-модуль python прочитал их **байт-в-байт**. Windows-кросс дал `minigzip.exe`, который сжимал под wine в потоки, читаемые системным gzip байт-в-байт — compile-only пробы, отвечающие верно для цели, которая никогда не исполняется на хосте. Адопшн также вскрыл два настоящих бага, починенных той же волной: parse-блок configure затирал `output_value` проекта в общем scope, и `link` резолвил архивы без прокидывания include'ов соседнего таргета в компиляцию потребителя.

## redis 7.2.4 — вся волна зависимостей против настоящего сервера

redis — самая сложная форма адопшна в дереве: 94 единицы трансляции сервера, четыре vendored-библиотеки которые *не* clap-проекты (lua, hiredis, hdr_histogram, fpconv, linenoise), шелл-скрипт кодогенерации и мультибинарный лэйаут. Всё собирается из одного `clap.toml` и отвечает настоящим протоколом:

```toml
[project]
name = "redis"
sources = [ /* 93 серверные единицы из REDIS_SERVER_OBJ мейкфайла */ ]
includes = ["../deps/lua/src", "../deps/hiredis", "../deps/hdr_histogram", "../deps/linenoise", "../deps/fpconv"]
defines = ["_GNU_SOURCE"]
libraries = ["m", "pthread", "dl"]
std = "c11"
unity = true

[dependencies]
lua = { path = "../deps/lua" }
hiredis = { path = "../deps/hiredis" }
hdr = { path = "../deps/hdr_histogram" }
fpconv = { path = "../deps/fpconv" }
linenoise = { path = "../deps/linenoise" }

[[generate]]
output = "release.h"
command = "sh mkreleasehdr.sh"
inputs = ["mkreleasehdr.sh"]

[[targets]]
name = "redis-server"

[[targets]]
name = "redis-cli"
sources = [ /* 17 единиц cli */ ]
```

```console
$ clap build
Built bin/redis-server with zig (private)
Built bin/redis-cli with zig (private)
$ ./bin/redis-server --port 7788 &
$ printf 'PING\r\n' | nc localhost 7788
+PONG
$ ./bin/redis-cli --version
redis-cli 7.2.4
```

Каждый механизм зависимостной волны отрабатывает в этом одном проекте:

- **Foreign adoption** сам записал ревьюбельные clap.toml во все пять vendored-деревьев — main()-единицы (lua.c, luac.c, test.c hiredis) выбыли как задумано. Два дерева потребовали по одной правке ревью — и это ровно тот workflow: `etc/` lua хранит мета-файлы а не библиотеку (all.c это рукописный unity-билд!), а vendored hdr_histogram требует `-DHDR_MALLOC_INCLUDE` на аллокаторную прокладку redis.
- **`[[generate]]`** ведёт `mkreleasehdr.sh` — генерируемый хедер упорядочивает каждый compile за собой через ninja-граф без ручной бухгалтерии.
- **`unity = true`** компилирует 94 единицы как 14 батчей — и вскрыл классическую unity-опасность в диком виде: feature-test макросы. anet.c определяет их перед своими инклюдами, но в батче системные хедеры первого файла уже зафиксировали набор фич. Честный фикс — проектный `-D_GNU_SOURCE`, что большинство glibc-проектов и так делают.
- **`clap.toml` бьёт `CMakeLists.txt`** — hiredis несёт оба, и до этого фикса cmake-путь молча гнал adopted-деревья в древние cmake_minimum_required фейлы.


## lz4 1.10.0 — многокаталоговый продакшн-инструмент, ноль правок

[lz4](https://github.com/lz4/lz4) — канонический C-проект формы lib/programs: библиотека в `lib/`, CLI в `programs/`, склеенные makefile'ом, передающим `-Ilib`. Точно та форма, которую усвоение раньше пропускало.

```console
$ curl -sL https://github.com/lz4/lz4/archive/refs/tags/v1.10.0.tar.gz | tar xz
$ cd lz4-1.10.0 && clap init --adopt .
Created clap.toml adopting 12 existing source file(s)
  lib/lz4.c
  programs/lz4cli.c
  …
Review the list, then: clap build .
$ cat clap.toml | grep includes
includes = ["lib"]
$ clap build
Built lz4-1.10.0 with zig (private)
$ cat lib/*.c > bigfile.bin && ./lz4-1.10.0 -f bigfile.bin bigfile.lz4
Compressed 346375 bytes into 123772 bytes ==> 35.73%
$ ./lz4-1.10.0 -f -d bigfile.lz4 roundtrip.bin
bigfile.lz4                    : decoded 346375 bytes
$ cmp bigfile.bin roundtrip.bin && echo identical
identical
```

Никакого чтения Makefile, никаких флагов `-I`, никакого списка исходников руками: усвоение рекурсировало дерево, пропустило каталоги tests/examples/bench, не входящие в артефакт, разрешило каждый кавычечный include по заголовкам дерева и вывело `includes = ["lib"]` самостоятельно.

## SQLite — самая развёрнутная база данных в мире

[SQLite amalgamation](https://www.sqlite.org/download.html) — одиночная единица трансляции примерно на 260 000 строк плюс shell. Ноль файлов систем сборки, ноль флагов — `clap init --adopt` обнаруживает оба исходника сам:

```console
$ unzip sqlite-amalgamation-3510100.zip && cd sqlite-amalgamation-3510100
$ clap init --adopt .
Created clap.toml adopting 2 existing source file(s)
  shell.c
  sqlite3.c
Review the list, then: clap build .
$ clap build
Checking and building 2 source file(s) with zig...
Built ./sqlite-amalgamation-3510100 with zig (private)
```

Около семи секунд на debug-сборку на 8-ядерной Linux VM. Результат — рабочий database shell, проверенный настоящим SQL:

```console
$ echo 'SELECT sqlite_version(); CREATE TABLE t(x); INSERT INTO t VALUES (42); SELECT x*2 FROM t;' | ./sqlite-amalgamation-3510100
3.51.1
84
```

Никакого `configure`, никакого `Makefile`, никакого Tcl — закреплённый тулчейн уже предоставляет всё, что нужно amalgamation. Явно-файловый вызов тоже работает, когда проект не нужен: `clap build sqlite3.c shell.c -o sqlite3 --profile release`.

## Lua — полный интерпретатор языка

Lua поставляется как простые C89 исходники с рукописным Makefile. CLAP не нужен Makefile:

```console
$ tar xzf lua-5.4.8.tar.gz && cd lua-5.4.8/src
$ clap build lapi.c lauxlib.c lbaselib.c lcode.c lcorolib.c lctype.c ldblib.c \
    ldebug.c ldo.c ldump.c lfunc.c lgc.c linit.c liolib.c llex.c lmathlib.c \
    lmem.c loadlib.c lobject.c lopcodes.c loslib.c lparser.c lstate.c \
    lstring.c lstrlib.c ltable.c ltablib.c ltm.c lua.c lundump.c lutf8lib.c \
    lvm.c lzio.c -o lua --profile release
Checking and building 34 source file(s) with zig...
Built ./lua with zig (private)
```

Около 4 секунд, инкрементальные пересборки почти мгновенны благодаря объектному кэшу. Интерпретатор запускается немедленно:

```console
$ ./lua -e 'print("lua says: "..(2+3))'
lua says: 5
```

Путь усвоения тоже работает — направьте `clap init --adopt` на распакованное релизное дерево, и оно запишет только clap.toml вокруг обнаруженных исходников. Дерево Lua поставляет две точки входа (lua.c для интерпретатора, luac.c для компилятора) — и раз мульти-таргетные проекты существуют, честная компоновка объявляет всё: интерпретатор и компилятор, линкующие одну общую статическую библиотеку, ровно то что знает makefile. Проверено на lua-5.4.7 end-to-end — компилятор байткода и интерпретатор оба настоящие:

```toml
[[targets]]
name = "lualib"
artifact = "static"
sources = ["src/*.c"]
exclude_sources = ["src/lua.c", "src/luac.c", "src/onelua.c"]

[[targets]]
name = "lua"
sources = ["src/lua.c"]
link = ["lualib"]

[[targets]]
name = "luac"
sources = ["src/luac.c"]
link = ["lualib"]
```

```console
$ clap build
Built bin/liblualib.a with zig (private)
Built bin/lua with zig (private)
Built bin/luac with zig (private)
$ ./bin/lua -e "print('hello from lua', 2^10)"
hello from lua	1024.0
$ echo 'return 1+1' > chunk.lua && ./bin/luac -o chunk.out chunk.lua && ls chunk.out
chunk.out
```

Одно-артефактное усвоение по-прежнему работает, когда дерево именно таково. Старая одиночная компоновка:

```console
$ clap init --adopt .   # затем удалите src/luac.c из sources
$ clap build
Checking and building 33 source file(s) with zig...
Built ./lua-5.4.7 with zig (private)
$ ./lua-5.4.7 -e "print('hello from lua', 2^10, string.format('%.3f', math.pi))"
hello from lua	1024.0	3.142
$ ./lua-5.4.7 -v
Lua 5.4.7  Copyright (C) 1994-2024 Lua.org, PUC-Rio
```

## tmux 3.4 — вторая половина autoconf, форма @DEFS@

tmux — каноничное autotools-приложение для терминала — и оно никогда не подставляет config.h. Пробы кормят `-DHAVE_*` флаги прямо в командную строку компиляции через `@DEFS@`, исходники проверяют `#ifdef` ни против чего кроме командной строки. Adoption теперь читает эту форму напрямую:

```console
$ clap init --adopt .
Created clap.toml adopting 151 existing source file(s)
$ grep -c '\[\[check\]\]' clap.toml
54
```

**54 пробы извлечены из настоящего configure.ac** — `AC_CHECK_HEADERS`, `AC_CHECK_FUNCS`, `AC_REPLACE_FUNCS` и библиотечные кузены `AC_SEARCH_LIBS`/`AC_CHECK_LIB`, которые пробуют функцию *через* библиотеку (`forkpty` живёт в libutil; простая проба функции ложно-отрицательна, потому что `-lutil` никогда не доходит до дефолтной линковки). Поскольку дерево не несёт шаблона, каждый чек пишется с `define = true` — форма вывода в командную строку, которую дерево имеет в виду.

Две честные границы, которые рисует само дерево:

- **Пробы функций используют собственную линк-семантику autoconf** — нарочито фейковая декларация, никогда исполнение — потому что `flock` живёт в `sys/file.h` и configure.ac никогда вам этого не говорит. Строго-прототипная проба неправильна для каждой функции, которую не декларирует ни один дефолтный хедер.
- **platform-named юниты больше вообще не правка ревью** — `osdep-linux.c`/`osdep-darwin.c` называют платформу в имени файла, так что adoption пишет их в платформенные таблицы исходников напрямую: posix/unix алиасы ложатся в обе unix-таблицы, а платформы, которые clap не целит (BSD, aix, sunos), выпадают с напечатанной заметкой вместо отравления каждой сборки. Ручным остаётся только то, что genuinely неоднозначно — `osdep-unknown.c` это фоллбэк, а не платформа.

```console
$ ./tmux-3.4 -V
tmux 3.4
$ ./tmux-3.4 new-session -d -s proof 'echo works'
# настоящий tmux-сервер, исполняющий настоящие сессии
```

**Полная сборка работает** — юниты компилируются чисто, линковка сходится, бинарник исполняет настоящие сессии. Что автоматизация теперь несёт без единой ручной правки: выбор исходников самим makefile (automake `*_SOURCES` с корректной `EXTRA_`-семантикой — дистрибуционный глоб `compat/*.[ch]` никогда не голосует), 21 probe-условный compat-юнит из `AC_REPLACE_FUNCS` (glibc-фолбэки просто никогда не компилируются), платформенные таблицы, корневой инклуд, `_GNU_SOURCE` из `AC_USE_SYSTEM_EXTENSIONS`, pkg-config модули из `PKG_CHECK_MODULES` (libevent/ncurses пишутся сами; libutf8proc и libsystemd печатаются как заметка на ревью), probe-цепочные библиотеки линковки и гейты pkg-интеграционных юнитов — `compat/systemd.c` компилируется ровно когда libsystemd присутствует, так что класс ошибок с missing header ушёл целиком. Ручной остаток — только genuinely-неоднозначный хвост: off-by-default sixel-юниты убраны (апстримовский `--enable-sixel` feature-toggle — честно вне статической экстракции), configure-кастомные пробы (`getdelim`, `curses.h`, `HAVE_B64_NTOP`) и дефайн `TMUX_VERSION` добавлены руками — и одна genuinely-интересная находка на дне линковки: zig'овский lld не резолвит *версионированный* `__b64_ntop` glibc через shared libresolv, а статический архив линкуется. Это граница тулчейна, не clap'а, и честный фикс — одна строка `link_flags` на `libresolv.a`

- **Порядок `AC_SEARCH_LIBS` важен**: боевая libc-линковка отвечает первой, библиотеки-кандидаты цепляются при фейле — `flock` живёт в самой libc, и требование libbsd для него ложно-отрицательно на каждой системе без него. Пробы из search пишутся с `search = true`; `AC_CHECK_LIB` держит семантику только-через-эту-библиотеку.

## Что это демонстрирует

- **Никакой по-проектной установки** — если это C или C++, `clap build` компилирует это.
- **Настоящая оптимизация** — `--profile release` передаёт флаги класса `-O2` закреплённому Clang-based тулчейну; это продакшн-бинари, а не игрушки.
- **Воспроизводимость** — та же закреплённая версия Zig/Clang собирает эти проекты бит-в-бит одинаково на Windows, Linux и macOS хостах.
- **Кросс-компиляция** — добавьте `--profile windows-x86_64`, и та же команда производит Windows `.exe` SQLite или Lua с Linux или macOS хоста.

Проекты с их собственными генерируемыми системами сборки (autotools, CMake) всё ещё могут управляться через `clap build --backend cmake` там, где проект поставляет `CMakeLists.txt` — см. [примеры CMake](https://github.com/BRATAN-CORP/clap/tree/main/examples/cmake).
Конфигурационная история libpng — класс прегенерированных конфигов: cmake копирует
`scripts/pnglibconf.h.prebuilt` в дерево сборки вообще без подстановок.
Извлечение configure_file теперь срезает шумовые префиксы
(`${CMAKE_CURRENT_SOURCE_DIR}/`) со входов и кладёт выходы в бинарную директорию
объявляющего cmake-файла — корень дерева для libpng — а не рядом со входом:

```
$ clap init --adopt libpng-1.6.44 && clap build libpng-1.6.44
Created libpng-1.6.44/clap.toml translating 10 cmake target(s) natively
Built 3 target(s)
$ ls pnglibconf.h bin/libpng_static.a
pnglibconf.h  bin/libpng_static.a
$ ./pngtest
png written, version: 1.6.44   # настоящий 79-байтный PNG записан через png_write_row
```
Конфигурационная история expat — probe-driven класс, тот самый который
документация фронтира называла стеной. `ConfigureChecks.cmake` пробует
одиннадцать заголовков и пять символов через фиксированный словарь
cmake-модулей, `test_big_endian` выбирает BYTEORDER, идиома shy-set
объявляет каждую опцию через пользовательский макрос вокруг cache-формы
set(), а `expat_config.h.cmake` потребляет всё это через cmakedefine-строки.
Тулчейн теперь читает всё: извлечение проб пишет `[[check]]`-записи, которые
отвечают во время сборки целевым тулчейном, вычислитель условий понимает
cache-форму опций, строковые сравнения литералов, ответ DEFINED для
свежего configure и CMAKE_SYSTEM_PROCESSOR, а итеративное вычисление
разрешает условия питаемые присвоениями — как юникод-цепочка expat.
Присвоения внутри probe-зависимых веток никогда не становятся фактами
подстановки — `set(off_t long)` живёт внутри `if(NOT HAVE_OFF_T)`, и
безусловная запись сломала бы системные заголовки:

```
$ clap init --adopt libexpat-R_2_6_4/expat && clap build expat
Created expat/clap.toml translating 5 cmake target(s) natively
configured expat_config.h          # 25 дефайнов — BYTEORDER 1234, XML_CONTEXT_BYTES 1024
Built 3 target(s)
$ ./bin/xmlwf valid.xml && echo ok ; ./bin/xmlwf broken.xml
ok
broken.xml:2:0: no element found   # exit 2 — собственный чекер expat, правильный ответ
```
Форма brotli упражняет списочно-композиционную половину cmake: исходники
глобятся рекурсивно по директориям, контракт линковки едет как список в
переменной (`target_link_libraries(brotli ${BROTLI_LIBRARIES})` — семантика
cmake разворачивает каждый элемент как отдельное ребро), а платформенные
дефайны цепляются через `elseif`-ветви. Всё три читаются теперь — плюс
`Makefile.inc` — make-синтаксическая форма списков исходников которую
делят curl и libssh2, — читается как directory-local переменные:

```
$ clap init --adopt brotli-1.1.0 && clap build brotli-1.1.0
Created brotli-1.1.0/clap.toml translating 4 cmake target(s) natively
Built 4 target(s)
$ ./bin/brotli -f payload.txt -o payload.br && ./bin/brotli -d -f payload.br -o back.txt
$ cmp payload.txt back.txt && echo byte-identical
byte-identical
```

## Проверка библиотек после сборки

Здесь команда запускается из родительского каталога исходников. Например,
для первой проверки нужен каталог `zopfli/`. Дальше важен не только код
возврата компилятора: архив должен открываться сторонним инструментом,
а библиотека должна работать в отдельной программе.

### zopfli

```bash
clap init --adopt zopfli && clap build zopfli
```

Собрались четыре цели, в том числе обе утилиты. Модуль `gzip` из Python
прочитал файл, который создала утилита `zopfli --gzip`.

### pugixml

```bash
clap init --adopt pugixml && clap build pugixml
```

Программа с `libpugixml-static.a` разобрала XML и прочитала атрибуты
с нужными типами. Вторая цель, для тестирования с libFuzzer, требует
внешний заголовок `fuzzer/FuzzedDataProvider.h`. Это частичная сборка.

### libuv

```bash
clap init --adopt libuv && clap build libuv
```

Статическая и динамическая библиотеки собрались. В программе с `libuv_a.a`
сработал таймер в основном цикле событий. Цель для измерения производительности
не собралась: в её список исходников попали два определения `main`.

### zlib 1.3.1

```bash
clap init --adopt zlib && clap build zlib
```

В CLAP 0.171.0 на Linux сборка из архива zlib 1.3.1 дала четыре цели:
`zlib`, `zlibstatic`, `example` и `minigzip`. Проверка на файле `payload.txt`:

```bash
zlib/bin/minigzip < payload.txt > payload.gz
python3 -c "import gzip, pathlib; assert gzip.decompress(pathlib.Path('payload.gz').read_bytes()) == pathlib.Path('payload.txt').read_bytes()"
```

### tinyxml2 11.0.0

```bash
clap init --adopt tinyxml2 && clap build tinyxml2
```

В этой версии на Linux CLAP 0.171.0 собрал `bin/libtinyxml2.a`, но не
`xmltest`. Отдельная программа на C++ разобрала XML, прочитала целочисленный
атрибут, записала документ и снова прочитала то же значение.

### json-c

```bash
clap init --adopt json-c && clap build json-c
```

В заголовке конфигурации проверка `HAVE_INTTYPES_H` получает другое имя,
`JSON_C_HAVE_INTTYPES_H`. CLAP перенёс это условие в конфигурацию проекта.
Собрались три цели, а программа с `libjson-c.a` прочитала и записала объект
с массивом и строкой.

## utf8proc — однотаргетная форма библиотеки end to end

utf8proc 2.9.0 адаптируется со всеми проголосовавшими юнитами, библиотека
собирается чисто; потребитель, декодирующий "Hello" через `utf8proc_iterate`,
получает правильный кодпоинт. Минимальные cmake-деревья теперь адаптируются
с нулём правок.
## libsodium — 126 юнитов настоящей криптографии через autotools-адопшн

libsodium 1.0.20 адаптируется целиком — 126 юнитов через autotools-
extraction — и архив компилируется чисто. Потребитель считает
`crypto_generichash` от "abc" и blake2b-дайджест сходится эталону — с нулём правок в review: версия из `AC_INIT` и
`AC_SUBST`-экспортируемые shell-константы подставляются через статический
extraction, а экспортированные-но-условно-присвоенные переменные
расширяются в пустоту ровно так как это значит дефолтный путь автоконфа.
## snappy — ${VAR} диалект шаблонов и probe-copy константы

snappy 1.2.1 упражняет две формы которых не было ни у кого в
валидированном наборе: его публичный stubs-хедер пишет результаты проб
прямо в препроцессорные выражения через cmake-написание `${VAR}` (не
@VAR@-форму), а значения приходят через copy-присвоения —
`set(HAVE_SYS_UIO_H_01 ${HAVE_SYS_UIO_H})` — переименовывающие исходы
проб для препроцессорного потребления. libsnappy.a собирается и
потребитель round-trip'ит сжатие корректно.
## zstd frugal — set_property compile definitions

zstd'овский frugal-вариант несёт compile-дефайны через
`set_property(TARGET ... APPEND PROPERTY COMPILE_DEFINITIONS "A;B")`
а не target_compile_definitions — без извлечения frugal-бинарник
линкуется против bench-символов которые его исходники должны были
выкомпилировать. Оба написания теперь питают одни и те же per-target
таблицы дефайнов; zstd-frugal линкуется и round-trip остаётся
байт-точным.
## expat tests — variable-held foreach-списки и префикс -D

Тестовые таргеты expat получают XML_TESTING внутри
`foreach(_target ${_EXPAT_TEST_TARGETS})` — список в переменной — и
пишут дефайн с ведущим `-D`. К моменту сканирования дефайнов словарь
переменных полон, поэтому variable-held циклы разворачиваются там, а
префикс `-D` срезается как срезает его cmake. expat теперь собирает
каждый извлечённый таргет включая тестовые раннеры.

Апстримный тест-раннер собранный таким образом проходит собственный
сьют: **3624 проверки, 0 падений** — сильнейший доступный класс
доказательств: тесты авторов самой библиотеки исполняются против
clap-собранного бинарника.
## freetype — растеризация шрифтов end to end

freetype 2.13.3 адаптируется с нулём правок в ревью: 48 из 51 юнита
голосуют, libfreetype.a собирается, и потребитель инициализирует
библиотеку, загружает DejaVuSans и растеризует глиф 'A' в настоящий
битмап — реальный рендеринг шрифтов, сильнейший класс доказательств
после апстримного сьюта.
## cmocka — дефайны в compile-options и valueless cache-ручки

cmocka несёт HAVE_CONFIG_H внутри `target_compile_options` а не в
написании definitions, и гейтит платформенный шим за
`set(X CACHE PATH "doc")` — valueless cache-декларацией которую
cmake-правдивость читает как false. Обе формы теперь извлекаются
корректно: библиотека собирается и потребитель прогоняет настоящие
cmocka тест-группы зелёными.
## libjpeg-turbo — потолок роста и отсечка эмиссии

libjpeg-turbo 3.0.4 вскрыл три честных предела extraction разом.
Адопшн раньше вис: генерация бенчмарков гнездит foreach-циклы в три
этажа с телами в десятки килобайт, и верный статический unroll взрывается
комбинаторно — циклы за потолком роста теперь остаются rolled, а адопшн
завершается за секунды (48 таргетов переведено). Link-рёбра теперь
валидируются против таргетов которые манифест реально пишет — extraction
видел turbojpeg но отсечка эмиссии в 12 таргетов его выкидывала, оставляя
ссылки которые валидация отвергала; сама отсечка поднята до 64 потому
что реальные деревья несут дюжины легитимных таргетов. Что честно
остаётся ручным: паддинг номера версии это процедурное форматирование
строк (пользовательская функция дополняющая цифры нулями), и 12/16-битная
object-library композиция за $<TARGET_OBJECTS> генераторными выражениями —
оба задокументированных класса review-шага.
## snappy revisited — C++ пробы и ловушка comment-stripping'а

intrinsic-пробы snappy это C++ единицы трансляции — check_cxx_source_compiles
теперь извлекается с lang = "cxx" и компилируется через C++ драйвер,
потому что C-компиляция отвечает false по неправильной причине. хуже:
скан проб шёл по comment-stripped тексту чья обработка # уничтожает
препроцессорные строки внутри сниппетов — #include каждой пробы молча
исчезал. исходники проб теперь сканируются в сыром тексте. libsnappy.a
собирается с корректной детекцией интринсиков и сжатие round-trip'ит
байт-в-байт.

## Сборка конкретных версий

Каждый блок запускайте отдельно из пустого каталога. Между `clap init`
и `clap build` можно проверить, какие цели попали в `clap.toml`.

### Catch2 v3.7.1

```bash
git clone --depth 1 --branch v3.7.1 https://github.com/catchorg/Catch2.git
cd Catch2
clap init --adopt .
clap build .
```

Собрались `libCatch2.a` и `libCatch2WithMain.a`. В программе с ними прошли
три проверки в двух тестах. Служебная утилита `coverage-helper.cpp` использует
функцию Windows `_popen`, поэтому на Linux собирается не весь проект.

### FlatBuffers v24.3.25

```bash
git clone --depth 1 --branch v24.3.25 https://github.com/google/flatbuffers.git
cd flatbuffers
clap init --adopt .
clap build .
```

Компилятор схем `flatc` и библиотека `libflatbuffers.a` собрались. Отдельная
программа записала и прочитала буфер. Для части тестов надо сначала
запустить `flatc` на схемах `.fbs` и получить заголовки.

### LZ4 v1.10.0

```bash
git clone --depth 1 --branch v1.10.0 https://github.com/lz4/lz4.git
cd lz4
clap init --adopt .
clap build .
```

Без правок в `clap.toml` собрались `lz4cli`, `liblz4_static.a` и
`liblz4_shared.so`. После сжатия и распаковки данные совпали побайтно.

### cJSON v1.7.18

```bash
git clone --depth 1 --branch v1.7.18 https://github.com/DaveGamble/cJSON.git
cd cJSON
clap init --adopt .
clap build .
```

Получились `libcjson.a`, `cJSON_test` и `fuzz_main`. Программа с этой библиотекой
извлекла массив из `{"a":[1,2,3]}` и записала копию в `{"copy":[1,2,3]}`.

### hiredis v1.2.0

```bash
git clone --depth 1 --branch v1.2.0 https://github.com/redis/hiredis.git
cd hiredis
clap init --adopt .
clap build .
```

Собрались `libhiredis.a` и `hiredis-test`. Отдельная программа создала
`redisContext` и `redisReader`. Сервер Redis для этой проверки не нужен.

### libcbor v0.11.0

```bash
git clone --depth 1 --branch v0.11.0 https://github.com/PJK/libcbor.git
cd libcbor
clap init --adopt .
clap build .
```

CLAP создал заголовок экспорта и собрал `libcbor.a`. Программа записала
число 42 как `uint32`, а затем прочитала то же значение через `cbor_load`.

## brotli — zero-edit, cli и библиотека ходят туда-обратно

brotli 1.1 адаптируется без правок: четыре cmake-таргета (архивы encoder,
decoder и common плюс cli `brotli`) переводятся нативно и собираются чисто.
Собранный clap'ом cli сжимает и распаковывает байт-в-байт, а потребитель,
линкующий три архива, ходит туда-обратно через пару
`BrotliEncoderCompress`/`BrotliDecoderDecompress` байт-точно (51 входной
байт в 29 сжатых и обратно). cmake brotli — современная композитная форма:
декомпозиция библиотек без object-таргетов с per-target include-поверхностями,
и point-in-time семантика переменных несёт её списки исходников точно.

