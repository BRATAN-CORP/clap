---
sidebar: false
aside: false
outline: false
title: CLAP — фронтенд компилятора C/C++ с нулевой установкой
description: Собирай C и C++ на чистой машине с одним лишь pip. Без MinGW, без Visual Studio, без Xcode.
---

<div class="hero wrap">
<h1>Собирай C/C++ с <em>одним лишь pip</em></h1>
<p>Без MinGW. Без Visual Studio. Без Xcode. CLAP сам поднимает закреплённый, проверенный по хэшу приватный тулчейн и собирает твой код на совершенно чистой машине.</p>
<div class="install"><span class="p">$</span> pip install clap-compiler<br><span class="p">$</span> clap init hello && cd hello<br><span class="p">$</span> clap run<br><span class="c"># → Hello from CLAP</span></div>
<div><video class="demo" src="/assets/clap-demo.mp4" autoplay muted loop playsinline poster="/assets/clap-demo-poster.jpg"></video></div>
<div><a class="btn primary" href="TUTORIAL.html">Начать</a><a class="btn ghost" href="../README.html">Документация</a></div>
<p style="margin-top:22px"><a href="../index.html" style="color:var(--dim);font-size:14px">English version →</a></p>
</div>

<section class="wrap">
<div class="split">
<div>
<h3>Нулевая установка значит нулевая установка</h3>
<p>Ни компилятора, пустой кэш, чистая машина. Одна команда скачивает закреплённый, проверенный по SHA-256 тулчейн в пользовательский кэш — без прав администратора, без Visual Studio, без охоты за MinGW — затем собирает и запускает. Каждая машина, каждый раз, один и тот же компилятор.</p>
</div>
<video muted loop playsinline preload="metadata" poster="/assets/demo-coldstart-poster.jpg" aria-label="Холодный старт: clap скачивает собственный тулчейн и запускает C-программу на пустой машине" data-src="/assets/demo-coldstart.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Библиотека в одно слово</h3>
<p>Подключаешь существующий код? <code>clap init --adopt</code> пишет только clap.toml вокруг твоих исходников — ничего не затирая. Затем одно слово добавляет библиотеку: в CLI встроено семьдесят шесть кураторских пинов — от <code>doctest</code>, <code>sqlite</code> и <code>miniaudio</code> до <code>cglm</code> и <code>cgltf</code> (голый <code>clap add</code> перечисляет все), каждая загрузка перепроверяется по пину перед записью. Без поиска URL, без копирования хэшей, без флагов.</p>
<pre markdown="0">$ clap init --adopt .
$ clap add cjson
$ clap run
<span class="k">{"answer":42}</span></pre>
</div>
<video muted loop playsinline preload="metadata" poster="/assets/demo-lifecycle-poster.jpg" aria-label="clap init --adopt, затем clap add cjson, затем clap run с выводом JSON" data-src="/assets/demo-lifecycle.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Когда первая сборка падает</h3>
<p>Момент, решающий, продолжит ли новичок: строки прогресса говорят, <em>что</em> происходит, словами, а не шелл-шумом — и ошибка компилятора владеет экраном: с кареткой, строкой и подсказкой фикса. Поправил, перезапустил, поехал дальше. Без археологии логов.</p>
<pre markdown="0">$ clap build main.c
<span class="k">[1/2] compiling main.c
main.c:3:26: error: expected ';' after expression
    printf("hello world")
                          ^
                          ;</span></pre>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-firstfail-poster.jpg" aria-label="первая ошибка сборки: чистый вывод, потом исправлено и работает" data-src="/assets/demo-firstfail.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Твой редактор уже умеет</h3>
<p>Расширение для VS Code кладёт весь workflow тебе под руку: создание проекта из палитры команд, doctest-кейсы сами находятся в нативном Test Explorer — жми на стрелку, смотри как зеленеют. Таски, диагностика, IntelliSense и F5-дебаг в комплекте; расширение драйвит тот же бинарь <code>clap</code>, никакой параллельной реализации.</p>
<pre markdown="0"><span class="c"># внутри редактора</span>
CLAP: New Project from Template
CLAP: Watch Run
<span class="k">test_math — 3 passed, 0 failed</span></pre>
<p class="dim"><a href="https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler">VS Code Marketplace →</a>&nbsp;&nbsp;·&nbsp;&nbsp;<a href="../IDE_INTEGRATION.html">другие редакторы: clangd, neovim, CLion →</a></p>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-vscode-poster.png" aria-label="расширение VS Code: создание проекта из палитры, doctest-кейсы в нативном Test Explorer, всё зелёное" data-src="/assets/demo-vscode.mp4"></video>
</div>
</section>

<section class="wrap">
<h2 style="margin-bottom:6px">Всё остальное — тоже доказано записью</h2>
<p class="dim" style="margin-bottom:18px">Каждая фича ниже — живая запись настоящего прогона, а не иллюстрация. Подгружаются по скроллу.</p>
<div class="proof-grid">
<div class="proof-card">
<video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-quickjs-poster.jpg" aria-label="clap add quickjs, и встроенный JavaScript-движок отвечает 42" data-src="/assets/demo-quickjs.mp4"></video>
<p><code>clap add quickjs</code> вендорит полноценный JavaScript-движок — ES2023 в пяти единицах трансляции. Шесть исходников собираются без единого флага, и встроенный рантайм вычисляет ответ: 42.</p>
</div>
<div class="card proof-card"><h4>Веб-сервер в одной зависимости</h4><p><code>clap add mongoose</code> вендорит embedded HTTP-библиотеку с хэш-пином — а на Windows пин сам линкует <code>ws2_32</code> через ключ links зависимости. Шестнадцать строк на C — и curl получает ответ от сервера, которому не понадобилось ни установки, ни флагов, ни пакетных менеджеров.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-mongoose-poster.jpg" aria-label="clap add mongoose и настоящий HTTP-сервер отвечает curl" data-src="/assets/demo-mongoose.mp4"></video></div>
<div class="card proof-card"><h4>C++ сервер и клиент в одном бинарнике</h4><p><code>clap add cpp-httplib</code> вендорит самую используемую C++ HTTP-библиотеку — один хедер, хэш-пин, <code>ws2_32</code> линкуется пином на Windows. Двадцать строк современного C++ — и тот же процесс отдаёт ответ сервером и читает его клиентом: раундтрип отвечает <code>cpp-answer=42</code> без единой настройки и флага.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-cpphttplib-poster.jpg" aria-label="clap add cpp-httplib, затем C++ сервер и клиент делают раундтрип в одном процессе" data-src="/assets/demo-cpphttplib.mp4"></video></div>
<div class="card proof-card"><h4>Реестр находится не выходя из терминала</h4><p><code>clap search json</code> отвечает «какая JSON-библиотека» — семьдесят шесть кураторских пинов с фильтрацией по имени, описанию и категории, платформенные исключения помечены честно. Затем одно слово добавляет найденное: хэш проверен, завендорено, канонический инклюд напечатан. Парсинг отвечает <code>search-found=42</code>.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-search-poster.jpg" aria-label="clap search фильтрует реестр, затем добавление и запуск найденного" data-src="/assets/demo-search.mp4"></video></div>
<div class="card proof-card"><h4>Скриптовый язык в двадцать строк</h4><p><code>clap add lua</code> вендорит весь рантайм Lua с проверкой хэша — тридцать два исходника плюс твои двадцать строк C собираются одной командой без единого флага. Хост открывает стандартную библиотеку, исполняет настоящий Lua и читает ответ обратно: <code>lua-score=42</code>. Вот что значит zero-setup в масштабе.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-luaembed-poster.jpg" aria-label="clap add lua, затем C-код со встроенным рантаймом Lua печатает lua-score=42" data-src="/assets/demo-luaembed.mp4"></video></div>
<div class="card proof-card"><h4>Тестовые фреймворки не попадают в продакшн</h4><p><code>clap add doctest --dev</code> закрепляет пин в <code>[dev-dependencies]</code> — grep доказывает это прямо из clap.toml. Скаффолднутый тест проходит, а <code>clap deps</code> помечает скоуп как <code>[dev]</code> без всякого JSON. Продакшн-сборки вообще не видят заголовок: зависимость невидима вне тестов по построению.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-devdeps-poster.jpg" aria-label="clap add doctest --dev, тесты зелёные, deps помечает dev-скоуп" data-src="/assets/demo-devdeps.mp4"></video></div>
<div class="card proof-card"><h4>Архиватор в шестнадцать строк</h4><p><code>clap add zip</code> вендорит zip-библиотеку с хэш-пином &mdash; пин даже несёт конфигурационный макрос, нужный строгим тулчейнам. Шестнадцать строк C &mdash; и настоящий архив записан, прочитан обратно и проверен побайтово. Утилиты сжатия без системы сборки.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-zip-poster.jpg" aria-label="clap add zip, затем маленький архиватор читает файл обратно" data-src="/assets/demo-zip.mp4"></video></div>
<div class="card proof-card"><h4>Любой GitHub-репозиторий одной командой</h4><p><code>clap add owner/repo</code> резолвит HEAD репозитория через сам git и закрепляет именно этот коммит — воспроизводимо навсегда. Печатает канонический инклюд, а если библиотека несёт компилируемые исходники — говорит точную строку, которую дописать в пин. Дальше просто собирается.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-shorthand-poster.jpg" aria-label="clap add rxi/map закрепляет GitHub-репозиторий и собирает с ним" data-src="/assets/demo-shorthand.mp4"></video></div>
<div class="card proof-card"><h4>Даже ассемблер в дереве</h4><p>zstd несёт hand-written x86-64 asm для горячего пути — принятие само находит <code>.S</code>-файл, компилирует его как все, выводит includes. Одна честная строка исключения для опционального zlib-шима — и настоящий Zstandard CLI жмёт 898&nbsp;КиБ в 193&nbsp;КиБ, бит-в-бит на раундтрипе.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-zstd-adopt-poster.jpg" aria-label="zstd принят с ассемблером, собран и жмёт" data-src="/assets/demo-zstd-adopt.mp4"></video></div>
<div class="card proof-card"><h4>Настоящие деревья принимаются сами</h4><p>Каноническая форма lz4 — lib/programs: принятие обходит дерево рекурсивно, пропускает bench/tests, само выводит <code>includes = ["lib"]</code> из заголовков. Ноль правок — бинарь жмёт 346&nbsp;КБ в 123&nbsp;КБ и распаковывает бит-в-бит.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-lz4-adopt-poster.jpg" aria-label="lz4 принят, собран и жмёт без единой правки" data-src="/assets/demo-lz4-adopt.mp4"></video></div>
<div class="card proof-card"><h4>SQLite за семь секунд</h4><p>Самая развёртываемая база данных в мире — 265 908 строк амалгамированного C — подхватывается без единого флага и собирается за секунды. Шелл отвечает на настоящий SQL.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-sqlite-adopt-poster.jpg" aria-label="clap adopt собирает амалгамацию SQLite и отвечает на SQL" data-src="/assets/demo-sqlite-adopt.mp4"></video></div>
<div class="card proof-card"><h4>TDD из коробки</h4><p>clap init --template greatest раскатывает настоящие юнит-тесты для C — а голый clap test гоняет их в красное и зелёное. Тесты линкуются с исходниками проекта и проверяют реальный код, а не игрушки.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-tdd-poster.jpg" aria-label="greatest-тест краснеет и зеленеет под clap test" data-src="/assets/demo-tdd.mp4"></video></div>
<div class="card proof-card"><h4>Настоящая кодовая база за секунды</h4><p>Направь clap init --adopt на сторонний C-проект — и он просто собирается. Здесь Lua 5.4.7: 33 исходника, ноль флагов, корректный бинарь интерпретатора без хирургии makefile.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-lua-adopt-poster.jpg" aria-label="clap adopt собирает настоящий интерпретатор Lua 5.4.7" data-src="/assets/demo-lua-adopt.mp4"></video></div>
<div class="card proof-card"><h4>Зависимости не стареют</h4><p>clap update сравнивает пины с реестром и обновляет отставшие — verify-before-write, форки не трогает. Жизненный цикл замкнут: add, sync, remove, update.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-update-poster.jpg" aria-label="clap update обновляет устаревший пин" data-src="/assets/demo-update.mp4"></video></div>
<div class="card proof-card"><h4>Релизная инженерия одной командой</h4><p>clap dist кросс-компилирует релизную матрицу и пакует архивы под каждую платформу с SHA-256 суммами — zip для Windows, тарболы для Linux, готово.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-dist-poster.jpg" aria-label="clap dist пакует релизные архивы под три платформы" data-src="/assets/demo-dist.mp4"></video></div>
<div class="card proof-card"><h4>Компилируемые библиотеки с нулевой конфигурацией</h4><p>Некоторые библиотеки надо компилировать, а не просто включать — cJSON, SQLite, miniz. Объяви их исходники один раз, и они собираются как часть проекта: пин проверен по содержимому, include-путь…</p><video muted loop playsinline preload="metadata" poster="/assets/demo-compiled-deps-poster.jpg" aria-label="cJSON как декларативная зависимость, синхронизирована и запущена с нулём флагов" data-src="/assets/demo-compiled-deps.mp4"></video></div>
<div class="card proof-card"><h4>Кросс-компиляция становится кросс-запуском</h4><p>На Linux с qemu-user чужие архитектуры реально выполняются: собрал aarch64-бинарь на x86_64 — и сразу увидел его вывод. Без qemu честный отказ называет точную команду установки вместо молчаливого…</p><video muted loop playsinline preload="metadata" poster="/assets/demo-crossrun-poster.jpg" aria-label="Запуск aarch64-бинаря на x86_64-машине" data-src="/assets/demo-crossrun.mp4"></video></div>
<div class="card proof-card"><h4>C в WebAssembly — та же одна команда</h4><p>--target wasm32-wasi собирает твой C в настоящий WebAssembly, исполняемый в Node.js WASI — без emscripten и многогигабайтных SDK. Произвольные таргеты zig работают как есть.</p><video muted loop playsinline preload="metadata" poster="/assets/demo-wasm-poster.jpg" aria-label="C собирается в wasm и исполняется в Node.js" data-src="/assets/demo-wasm.mp4"></video></div>
<div class="card proof-card"><h4>Твой CMake-проект без хостового тулинга</h4><p>clap cmake . гоняет существующий CMakeLists с приватным тулчейном — без установленных cmake/ninja в системе. Проверено на реальных проектах.</p><video muted loop playsinline preload="metadata" poster="/assets/demo-cmake-poster.jpg" aria-label="Существующий CMake-проект собирается через clap" data-src="/assets/demo-cmake.mp4"></video></div>
<div class="card proof-card"><h4>Windows — первоклассный гражданин</h4><p>Настоящий PowerShell на Windows Server: init, run, watch-пересборка. Без Visual Studio, без MinGW — только Python и pip.</p><video muted loop playsinline preload="metadata" poster="/assets/clap-windows-poster.jpg" aria-label="Живой PowerShell на Windows Server" data-src="/assets/clap-windows-demo.mp4"></video></div>
</div>
</section>

<section class="wrap" id="benchmarks">
<h2 style="margin-bottom:8px">Измерено, а не обещано</h2>
<p class="lede" style="margin-bottom:18px">Цифры с обычной Linux-машины. Каждая воспроизводится командами с этой страницы.</p>
<div class="grid" style="margin-bottom:42px">
<div class="card"><h3>0.22с — hello world</h3><p>Холодная компиляция+линковка свежего <code>clap init</code> скелета, тулчейн уже в кэше. Проверка без изменений — 0.11с; пересборка с object-cache — 0.14с.</p></div>
<div class="card"><h3>~40с — первый запуск</h3><p>Самый первый запуск на чистой машине: тулчейн скачивается, проверяется по хэшу и распаковывается один раз. Всё после этого работает офлайн — смотри в видео cold-start выше.</p></div>
<div class="card"><h3>18с — SQLite, 4.1с — Lua</h3><p>Настоящий амальгамированный C: sqlite3.c — ~250 тысяч строк за 18с вхолодную; весь интерпретатор Lua — 4.1с. Объектники зависимостей кэшируются как всё остальное.</p></div>
<div class="card"><h3>Честные накладные расходы: ~120мс</h3><p>CLAP написан на Python, поэтому тривиальная сборка платит ~120мс фиксированного старта сверх прямого вызова компилятора (60мс напрямую против 180мс тёплой сборки игрушечного файла). На чём-то реальном это шум — 0.7% от сборки SQLite. Мы измерили это, потому что вы бы измерили.</p></div>
<div class="card"><h3>Та же скорость для любого таргета</h3><p>Кросс-компиляция — это кодогенерация, а не эмуляция: сборка под windows-x86_64 или aarch64-linux-musl стоит столько же, сколько нативная. Чужие бинарники стоят дороже только когда их <em>запускают</em> под qemu.</p></div>
</div>
</section>

<section class="wrap" id="faq">
<h2 style="margin-bottom:18px">Честные ответы</h2>
<details class="faq"><summary>CLAP — это компилятор?</summary><p>Нет — CLAP это <em>фронтенд</em> компилятора. Он скачивает, проверяет и драйвит приватный zig-тулчейн (zig cc/c++ — под капотом clang), чтобы ты ничего не ставил и не настраивал. Компилятор — настоящий clang; нулевая установка — заслуга CLAP.</p></details>
<details class="faq"><summary>Что буквально значит «нулевая установка»?</summary><p>Машина, на которой есть только Python: <code>pip install clap-compiler</code>, пишешь hello.c, <code>clap run hello.c</code>. При первом запуске CLAP скачивает закреплённый тулчейн в свой кэш с проверкой хэша. Без Visual Studio, без MinGW, без предложений Xcode, без редактирования PATH.</p></details>
<details class="faq"><summary>Работает ли офлайн?</summary><p>После первого скачивания тулчейна — да: сборки, тесты, watch-режим, кросс-компиляция работают офлайн. Скачивание зависимостей, понятно, требует сети один раз; дальше завендоренное дерево локально и закреплено.</p></details>
<details class="faq"><summary>Это пакетный менеджер?</summary><p>Нет, и не притворяется. Библиотеки, распространяемые архивами исходников (single-header, амальгамы, малые библиотеки типа cJSON), вендорятся с хэш-пинами и нулевой конфигурацией. Библиотеки с собственными системами сборки — curl, openssl — подключаются честным путём: pkg-config с <code>clap lock</code>/<code>clap deps</code> или их собственный CMake. Граница задокументирована, а не замята.</p></details>
<details class="faq"><summary>Чем не устраивает CMake + системный компилятор?</summary><p>Тем, что «установи системный компилятор» — это и есть шаг, съедающий вечер, особенно на Windows. Ставка CLAP: тулчейн должен быть деталью, а не квестом. Если у тебя уже всё настроено, CLAP всё равно даёт кросс-компиляцию одной командой, хэш-пины зависимостей и одинаковую сборку на каждой машине, включая CI.</p></details>
<details class="faq"><summary>А чем плох <code>gcc main.c -o hello</code>?</summary><p>Ничем — если gcc уже стоит, один файл действительно так прост, и CLAP для этого не нужен. Два честных «но». Первое: на чистой машине gcc нет — на Windows его не было никогда, и стандартные ответы (инсталлер MSVC, зеркала MinGW, MSYS2) — это вечер, а не минута. Второе: один файл — это где начинаются вопросы, а не где они кончаются: второй файл, первый тест, первая библиотека, статический бинарь для сервера. CLAP существует для всего, что идёт после того, как <code>gcc main.c</code> перестаёт быть всей историей — и для первого часа, когда gcc ещё просто не существует.</p></details>
<details class="faq"><summary>Я не хочу ставить Python ради C-инструмента.</summary><p>Понятно — бери <a href="https://github.com/BRATAN-CORP/clap/releases">portable zip</a> из релизов: самодостаточный, Python внутри, ничего не ставится в систему, удаляется стиранием папки. Python — это транспорт и клей CLAP, а не зависимость, о которой надо думать; сам компилятор — настоящий clang и в рантайме Python не касается.</p></details>
<details class="faq"><summary>Разве <code>clap</code> — не Rust-крейт?</summary><p>Да — Rust-крейт был первым, коллизия настоящая. Здесь CLAP — это «C Like A Python», пакет и бинарь называются <code>clap-compiler</code>/<code>clap</code> в другой экосистеме. Если проект перерастёт шутку, переименование обсуждается — трекается в <a href="https://github.com/BRATAN-CORP/clap/issues/414">issue #414</a>.</p></details>
<details class="faq"><summary>Он звонит домой или требует аккаунты?</summary><p>Ни аккаунтов, ни телеметрии, ни активации. Единственный сетевой трафик — скачивание тулчейна и библиотек по твоему запросу, каждое закреплено и проверено по хэшу. <code>--offline</code> отключает даже это.</p></details>
<details class="faq"><summary>Тулчейн безопасен?</summary><p>Каждое скачивание закреплено за точной версией и проверяется по SHA-256 из дерева исходников. Объектный кэш тоже с проверкой целостности — повреждение самолечится перекомпиляцией вместо непрозрачного падения.</p></details>
<details class="faq"><summary>Кто проверяет все эти заявления?</summary><p>Каждая фича поставляется с её проверкой: живые записи на этой странице (последние кадры инспектированы), нативная валидация на Windows/macOS/Linux и тест-сьют в CI на всех трёх ОС. Там, где что-то не работает — например, запуск Windows-бинаря на Linux — в документации сказано прямо.</p></details>
</section>

<section class="wrap">
<h2>Установка</h2>
<div class="install" style="margin-top:0"><span class="p">$</span> pip install clap-compiler<br><span class="c"># Windows/macOS/Linux — нужен только Python 3.10+</span></div>
<div class="install"><span class="p">PS&gt;</span> irm https://bratan-corp.github.io/clap/install.ps1 | iex<br><span class="p">$</span> curl -fsSL https://bratan-corp.github.io/clap/install.sh | sh<br><span class="c"># one-liner в стиле rustup — на Windows Python не нужен, инсталлер привозит свой</span></div>
<p style="margin-top:20px;color:var(--dim)">Полная документация — в <a href="https://github.com/BRATAN-CORP/clap/blob/main/README.ru.md">README на русском</a> и <a href="../README.html">английской документации</a>.</p>
</section>

