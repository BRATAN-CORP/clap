---
title: Страница доказательств — каждая фича записана
description: Каждая фича CLAP как необрезанная запись настоящего запуска. Без макетов — проверь финальные кадры.
---

# Доказательства на камеру

Каждое обещание CLAP подкреплено необрезанной записью настоящего запуска — те же записи встроены по всей документации и собраны здесь в одном месте. Они подгружаются по мере прокрутки; постер каждого — настоящий финальный кадр записи. Здесь нет ни одного макета.

## Первый час

Путь от начала до конца на машине, где нет ничего.

<div class="proof-grid">
<div class="card proof-card"><p>Установка, init, сборка, запуск — вся первая минута одним дублем.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-quickstart-poster.jpg" aria-label="Установка, init, сборка, запуск — вся первая минута одним дублем." data-src="/assets/demo-quickstart.mp4"></video></div>
<div class="card proof-card"><p>Машина без компилятора и с доказуемо пустым кэшем. Одна команда скачивает запиненный тулчейн, проверяет, собирает, запускает.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-coldstart-poster.jpg" aria-label="Машина без компилятора и с доказуемо пустым кэшем. Одна команда скачивает запиненный тулчейн, проверяет, собирает, запускает." data-src="/assets/demo-coldstart.mp4"></video></div>
<div class="card proof-card"><p>Первая ошибка сборки: ошибка компилятора владеет экраном — каретка и подсказка исправления — затем исправлено и запущено.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-firstfail-poster.jpg" aria-label="Первая ошибка сборки: ошибка компилятора владеет экраном — каретка и подсказка исправления — затем исправлено и запущено." data-src="/assets/demo-firstfail.mp4"></video></div>
<div class="card proof-card"><p>Watch-режим: сохранил файл — программа пересобралась и перезапустилась сама.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-watch-poster.jpg" aria-label="Watch-режим: сохранил файл — программа пересобралась и перезапустилась сама." data-src="/assets/demo-watch.mp4"></video></div>
</div>

## Библиотеки одним словом

Весь процесс работы с зависимостями.

<div class="proof-grid">
<div class="card proof-card"><p>clap add cjson — запинено, завендорено, канонический инклюд напечатан. Ноль флагов.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-add-poster.jpg" aria-label="clap add cjson — запинено, завендорено, канонический инклюд напечатан. Ноль флагов." data-src="/assets/demo-add.mp4"></video></div>
<div class="card proof-card"><p>clap search json фильтрует восемьдесят кураторских пинов не выходя из терминала, затем добавляет найденное.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-search-poster.jpg" aria-label="clap search json фильтрует восемьдесят кураторских пинов не выходя из терминала, затем добавляет найденное." data-src="/assets/demo-search.mp4"></video></div>
<div class="card proof-card"><p>Полный цикл: добавить, собрать, удалить начисто.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-lifecycle-poster.jpg" aria-label="Полный цикл: добавить, собрать, удалить начисто." data-src="/assets/demo-lifecycle.mp4"></video></div>
<div class="card proof-card"><p>clap sync воспроизводит точное запиненное дерево на свежем чекауте — бит в бит.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-sync-poster.jpg" aria-label="clap sync воспроизводит точное запиненное дерево на свежем чекауте — бит в бит." data-src="/assets/demo-sync.mp4"></video></div>
<div class="card proof-card"><p>clap update обновляет протухшие пины явно, никогда молча.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-update-poster.jpg" aria-label="clap update обновляет протухшие пины явно, никогда молча." data-src="/assets/demo-update.mp4"></video></div>
<div class="card proof-card"><p>Вендоринг библиотеки в дерево — пин перепроверяется до записи.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-vendor-poster.jpg" aria-label="Вендоринг библиотеки в дерево — пин перепроверяется до записи." data-src="/assets/demo-vendor.mp4"></video></div>
<div class="card proof-card"><p>Многофайловые зависимости компилируются по тому же пути с нулём флагов.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-compiled-deps-poster.jpg" aria-label="Многофайловые зависимости компилируются по тому же пути с нулём флагов." data-src="/assets/demo-compiled-deps.mp4"></video></div>
<div class="card proof-card"><p>clap add owner/repo пинит любой GitHub-репозиторий на точный коммит HEAD.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-shorthand-poster.jpg" aria-label="clap add owner/repo пинит любой GitHub-репозиторий на точный коммит HEAD." data-src="/assets/demo-shorthand.mp4"></video></div>
</div>

## Настоящий софт, встроенный

Не игрушечные библиотеки — настоящие рантаймы и серверы в несколько строк твоего кода.

<div class="proof-grid">
<div class="card proof-card"><p>clap add quickjs вендорит целый движок JavaScript ES2023; встроенный рантайм вычисляет ответ.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-quickjs-poster.jpg" aria-label="clap add quickjs вендорит целый движок JavaScript ES2023; встроенный рантайм вычисляет ответ." data-src="/assets/demo-quickjs.mp4"></video></div>
<div class="card proof-card"><p>clap add lua вендорит весь рантайм Lua — 32 исходника плюс двадцать строк C, одна команда, ноль флагов.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-luaembed-poster.jpg" aria-label="clap add lua вендорит весь рантайм Lua — 32 исходника плюс двадцать строк C, одна команда, ноль флагов." data-src="/assets/demo-luaembed.mp4"></video></div>
<div class="card proof-card"><p>clap add termbox2 и тридцать строк на C: полноэкранный терминальный UI, настоящий цвет, ноль установки.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-termui-poster.jpg" aria-label="clap add termbox2 и тридцать строк на C: полноэкранный терминальный UI, настоящий цвет, ноль установки." data-src="/assets/demo-termui.mp4"></video></div>
<div class="card proof-card"><p>Веб-сервер в одной зависимости: mongoose завендорен с проверкой хэша, curl получает настоящий ответ.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-mongoose-poster.jpg" aria-label="Веб-сервер в одной зависимости: mongoose завендорен с проверкой хэша, curl получает настоящий ответ." data-src="/assets/demo-mongoose.mp4"></video></div>
<div class="card proof-card"><p>C++ сервер и клиент в одном бинаре через cpp-httplib — раундтрип отвечает сам себе.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-cpphttplib-poster.jpg" aria-label="C++ сервер и клиент в одном бинаре через cpp-httplib — раундтрип отвечает сам себе." data-src="/assets/demo-cpphttplib.mp4"></video></div>
<div class="card proof-card"><p>Амалгамация SQLite — четверть миллиона строк настоящего C — завендорена и опрошена.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-sqlite-poster.jpg" aria-label="Амалгамация SQLite — четверть миллиона строк настоящего C — завендорена и опрошена." data-src="/assets/demo-sqlite.mp4"></video></div>
<div class="card proof-card"><p>Zip-архивы записываются и читаются обратно однофайловой библиотекой.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-zip-poster.jpg" aria-label="Zip-архивы записываются и читаются обратно однофайловой библиотекой." data-src="/assets/demo-zip.mp4"></video></div>
</div>

## Подключение существующего кода

clap init --adopt пишет только clap.toml вокруг настоящих кодовых баз — ничего не затирая.

<div class="proof-grid">
<div class="card proof-card"><p>Adopt дерева исходников самого SQLite.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-sqlite-adopt-poster.jpg" aria-label="Adopt дерева исходников самого SQLite." data-src="/assets/demo-sqlite-adopt.mp4"></video></div>
<div class="card proof-card"><p>Adopt дерева интерпретатора Lua — несколько main разрешены честно.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-lua-adopt-poster.jpg" aria-label="Adopt дерева интерпретатора Lua — несколько main разрешены честно." data-src="/assets/demo-lua-adopt.mp4"></video></div>
<div class="card proof-card"><p>Adopt LZ4.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-lz4-adopt-poster.jpg" aria-label="Adopt LZ4." data-src="/assets/demo-lz4-adopt.mp4"></video></div>
<div class="card proof-card"><p>Adopt zstd.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-zstd-adopt-poster.jpg" aria-label="Adopt zstd." data-src="/assets/demo-zstd-adopt.mp4"></video></div>
</div>

## Тестирование

Тесты, которые бегут сами, с правильными скоупами.

<div class="proof-grid">
<div class="card proof-card"><p>Тесты doctest находятся и зеленеют.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-doctest-poster.jpg" aria-label="Тесты doctest находятся и зеленеют." data-src="/assets/demo-doctest.mp4"></video></div>
<div class="card proof-card"><p>Цикл red-green-refactor на скорости watch-режима.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-tdd-poster.jpg" aria-label="Цикл red-green-refactor на скорости watch-режима." data-src="/assets/demo-tdd.mp4"></video></div>
<div class="card proof-card"><p>clap add doctest --dev — фреймворк никогда не попадает в боевые сборки, доказано прямо из конфига.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-devdeps-poster.jpg" aria-label="clap add doctest --dev — фреймворк никогда не попадает в боевые сборки, доказано прямо из конфига." data-src="/assets/demo-devdeps.mp4"></video></div>
<div class="card proof-card"><p>Отчёты покрытия — HTML, JSON, Cobertura для гейтов CI.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-coverage-poster.jpg" aria-label="Отчёты покрытия — HTML, JSON, Cobertura для гейтов CI." data-src="/assets/demo-coverage.mp4"></video></div>
<div class="card proof-card"><p>Глубокий статический анализатор ловит то, что компилятор пропускает, — разыменование null на одной из веток, без запуска программы; ноль лишних установок, находки структурированы для CI.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-analyze-poster.jpg" aria-label="Статический анализатор ловит разыменование null без запуска программы" data-src="/assets/demo-analyze.mp4"></video></div>
<div class="card proof-card"><p>Санитайзеры ловят настоящее неопределённое поведение.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-ubsan-poster.jpg" aria-label="Санитайзеры ловят настоящее неопределённое поведение." data-src="/assets/demo-ubsan.mp4"></video></div>
</div>

## Каждая платформа

Кросс-компиляция и упаковка релизов как флаги, а не проекты.

<div class="proof-grid">
<div class="card proof-card"><p>Windows .exe скомпилирован с Linux одним флагом.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-cross-poster.jpg" aria-label="Windows .exe скомпилирован с Linux одним флагом." data-src="/assets/demo-cross.mp4"></video></div>
<div class="card proof-card"><p>Бинарники чужой архитектуры прозрачно исполняются под qemu.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-crossrun-poster.jpg" aria-label="Бинарники чужой архитектуры прозрачно исполняются под qemu." data-src="/assets/demo-crossrun.mp4"></video></div>
<div class="card proof-card"><p>Шаблон opengl-app поднимает полноценное оконное приложение на glfw + OpenGL — зависимости в вендоре, цикл рендера, ввод с клавиатуры — и кросс-компилирует его в настоящий Windows-исполняемый файл, без единой установки.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-openglapp-poster.jpg" aria-label="Шаблон opengl-app поднимает оконное OpenGL-приложение и кросс-компилирует его в Windows-исполняемый файл." data-src="/assets/demo-openglapp.mp4"></video></div>
<div class="card proof-card"><p>Шаблон imgui-app собирает канонический стек десктопного UI — glfw, ядро Dear ImGui, оба официальных бэкенда — из завендоренных исходников одной командой.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-imguiapp-poster.jpg" aria-label="Шаблон imgui-app собирает канонический стек Dear ImGui из завендоренных исходников одной командой." data-src="/assets/demo-imguiapp.mp4"></video></div>
<div class="card proof-card"><p>Vulkan без установки: clap add volk пинит мета-загрузчик и заголовки Khronos одной атомарной правкой — драйвер подгружается в рантайме, никакого SDK.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-volk-poster.jpg" aria-label="Vulkan без установки: clap add volk пинит мета-загрузчик и заголовки Khronos одной атомарной правкой." data-src="/assets/demo-volk.mp4"></video></div>
<div class="card proof-card"><p>Шаблон raylib-game компилирует всю игровую библиотеку из исходников — девять translation units — и кросс-компилирует результат в настоящий Windows-исполняемый файл без единой настройки.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-raylib-poster.jpg" aria-label="Шаблон raylib-game компилирует всю игровую библиотеку из исходников — девять translation units — и кросс-компилирует результат в настоящий Windows-исполняемый файл без единой настройки." data-src="/assets/demo-raylib.mp4"></video></div>
<div class="card proof-card"><p>Шаблон game скаффолдит настоящее оконное sokol-приложение — одна команда до графического проекта, который кросс-компилируется в Windows-исполняемый файл с нулём настройки.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-game-poster.jpg" aria-label="Шаблон game скаффолдит настоящее оконное sokol-приложение — одна команда до графического проекта, который кросс-компилируется в Windows-исполняемый файл с нулём настройки." data-src="/assets/demo-game.mp4"></video></div>
<div class="card proof-card"><p>Windows PE-бинарники исполняются прозрачно через wine — сборка и smoke-test одной командой.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-winecross-poster.jpg" aria-label="Windows PE-бинарники исполняются прозрачно через wine — сборка и smoke-test одной командой." data-src="/assets/demo-winecross.mp4"></video></div>
<div class="card proof-card"><p>Санитайзеры ловят тихую порчу памяти — один флаг превращает молчаливый мусор в точное падение на конкретной строке.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-sanitize-poster.jpg" aria-label="Санитайзеры ловят тихую порчу памяти — один флаг превращает молчаливый мусор в точное падение на конкретной строке." data-src="/assets/demo-sanitize.mp4"></video></div>
<div class="card proof-card"><p>Статические musl-бинарники без зависимостей для серверов.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-static-poster.jpg" aria-label="Статические musl-бинарники без зависимостей для серверов." data-src="/assets/demo-static.mp4"></video></div>
<div class="card proof-card"><p>Одна команда компилирует C в WebAssembly и исполняет в wasmtime.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-wasm-poster.jpg" aria-label="Одна команда компилирует C в WebAssembly и исполняет в wasmtime." data-src="/assets/demo-wasm.mp4"></video></div>
<div class="card proof-card"><p>Шаблон wasm-game скаффолдит полную браузерную игру — ввод, правила, рендеринг целиком на C, скомпилированном в несколько килобайт freestanding WebAssembly, ноль игровой логики на JavaScript.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-wasmgame-poster.jpg" aria-label="Шаблон wasm-game скаффолдит полную браузерную игру на C, скомпилированном в freestanding WebAssembly." data-src="/assets/demo-wasmgame.mp4"></video></div>
<div class="card proof-card"><p>Настоящий геймплей в настоящем Chromium: зажатые стрелки ведут змейку через wasm-контракт импортов — записано, а не заявлено.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-wasmgame-play-poster.jpg" aria-label="Настоящий геймплей в настоящем Chromium: стрелки ведут змейку через wasm-контракт импортов." data-src="/assets/demo-wasmgame-play.mp4"></video></div>
<div class="card proof-card"><p>Не запись — сама игра, точный артефакт, который скаффолдит <code>clap init</code>. Нажми и играй: стрелки, свайп или геймпад; тап перезапускает.</p><iframe class="tz-snake-frame" data-snake-src="/snake/index.html" title="Играбельная змейка, собранная из чистого C в WebAssembly компилятором clap" loading="lazy" style="width:100%;max-width:480px;aspect-ratio:480/520;border:1px solid #1f4428;border-radius:10px;background:#0b0f0c;display:block"></iframe></div>
<div class="card proof-card"><p>Шаблон wasm-pong: непрерывная fixed-point физика, английская подача, побеждаемый ИИ — и аттракт-режим, играющий сам в себя точно как в 1972, записано вживую в Chromium.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-pong-poster.jpg" aria-label="Понг в freestanding WebAssembly играет сам в себя в аттракт-режиме." data-src="/assets/demo-pong.mp4"></video></div>
<div class="card proof-card"><p>Сок как учебный артефакт: змейка играет сама в аттракт-режиме, яблоко дышит пульсом — игровое ощущение написано на том же C, ноль JavaScript.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-snakejuice-poster.jpg" aria-label="Змейка играет сама в аттракт-режиме, яблоко пульсирует." data-src="/assets/demo-snakejuice.mp4"></video></div>
<div class="card proof-card"><p>Тестирование браузерных модулей: <code>clap test</code> компилирует test_*.c в тестовый вариант модуля и прогоняет каждый экспортированный тест в настоящем headless Chromium — через тот же контракт, что и игра, ноль установленных рантаймов.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-wasmtest-poster.jpg" aria-label="clap test прогоняет тесты wasm-модуля в настоящем headless Chromium." data-src="/assets/demo-wasmtest.mp4"></video></div>
<div class="card proof-card"><p>Несколько целей в одной матричной сборке.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-matrix-poster.jpg" aria-label="Несколько целей в одной матричной сборке." data-src="/assets/demo-matrix.mp4"></video></div>
<div class="card proof-card"><p>clap dist — релизные архивы под каждую платформу плюс контрольные суммы одной командой.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-dist-poster.jpg" aria-label="clap dist — релизные архивы под каждую платформу плюс контрольные суммы одной командой." data-src="/assets/demo-dist.mp4"></video></div>
<div class="card proof-card"><p>Нативный Windows, PowerShell: init, run, watch-режим с живой пересборкой — и нигде никакой Visual Studio.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/clap-windows-poster.jpg" aria-label="Нативный Windows, PowerShell: init, run, watch-режим с живой пересборкой — и нигде никакой Visual Studio." data-src="/assets/clap-windows-demo.mp4"></video></div>
</div>

## Инструментарий

Редакторы и CI.

<div class="proof-grid">
<div class="card proof-card"><p>Расширение VS Code: создание проектов, тесты в нативном Test Explorer.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-vscode-poster.png" aria-label="Расширение VS Code: создание проектов, тесты в нативном Test Explorer." data-src="/assets/demo-vscode.mp4"></video></div>
<div class="card proof-card"><p>clap init --ci создаёт проект вместе с рабочим кросс-платформенным workflow GitHub Actions.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-init-ci-poster.jpg" aria-label="clap init --ci создаёт проект вместе с рабочим кросс-платформенным workflow GitHub Actions." data-src="/assets/demo-init-ci.mp4"></video></div>
<div class="card proof-card"><p>clap cmake гоняет существующий CMake-проект приватным тулчейном — хостовый cmake не нужен.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-cmake-poster.jpg" aria-label="clap cmake гоняет существующий CMake-проект приватным тулчейном — хостовый cmake не нужен." data-src="/assets/demo-cmake.mp4"></video></div>
</div>

