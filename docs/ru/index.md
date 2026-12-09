---
sidebar: false
pageClass: lx-landing
aside: false
outline: false
prev: false
next: false
title: CLAP — компилятор C/C++, который устанавливает себя сам
description: Компилируйте C и C++ на чистой машине, имея только pip. Без Visual Studio, без MinGW, без Xcode.
---

<div class="tz-hero">
<p class="tz-hero-eyebrow"><span class="u">~</span>/bratan-corp/clap — открытый код, MIT</p>
<h1>Компилятор C/C++,<br/>который ставится сам.<span class="cursor">▌</span></h1>
<p class="tz-hero-sub">Один pip-пакет скачивает приватный, проверенный по контрольной сумме тулчейн и собирает им ваш код — <b>ровно тот же компилятор</b> на вашей машине, у коллеги и в CI.</p>
<div class="tz-shell" data-shell>
<div class="tz-shell-bar"><i></i><i></i><i></i><span>guest@clap — этот шелл живой, печатайте в него</span></div>
<div class="tz-shell-body">
<div class="tz-shell-out" data-shell-out></div>
<div class="tz-shell-echo" data-shell-echo hidden><span class="sh-p">$</span> <span data-shell-typed></span><span class="sh-in-caret"></span></div>
</div>
<div class="tz-shell-hintline">наберите <b>help</b> — ответы взяты из настоящих прогонов настоящего инструмента</div>
<pre data-shell-data hidden>
{
 "hint": "—— шелл ваш. наберите 'help' ——",
 "unknown": "команда не найдена",
 "autoplay": [
  {
   "cmd": "pip install clap-compiler"
  },
  {
   "out": "Successfully installed clap-compiler-0.128.0",
   "cls": "green",
   "pause": 500
  },
  {
   "cmd": "clap init hello && cd hello"
  },
  {
   "out": "Created hello/main.c, hello/clap.toml",
   "cls": "dim"
  },
  {
   "cmd": "clap run"
  },
  {
   "out": "Fetching the pinned toolchain — once, sha256-verified",
   "cls": "dim"
  },
  {
   "out": "Hello from CLAP",
   "cls": "green",
   "pause": 500
  },
  {
   "cmd": "clap add cjson"
  },
  {
   "out": "pinned cjson in clap.toml (sha256 b7a8e4…) — vendored",
   "cls": "dim"
  },
  {
   "out": "use it in your code: #include &lt;cjson/cJSON.h&gt;",
   "cls": "dim",
   "pause": 420
  },
  {
   "cmd": "clap build --profile windows-x86_64"
  },
  {
   "out": "[1/3] compiling main.c",
   "cls": "dim"
  },
  {
   "out": "[2/3] compiling cJSON.c",
   "cls": "dim"
  },
  {
   "out": "[3/3] linking hello-windows-x86_64.exe",
   "cls": "dim"
  },
  {
   "out": "Built hello-windows-x86_64.exe",
   "cls": "green",
   "pause": 600
  }
 ],
 "answers": {
  "help": {
   "out": "команды, которые стоит попробовать:\n  pip install clap-compiler     вся установка, одна строка\n  clap play tetris             аркада за секунды, ноль файлов в твоём каталоге\n  clap init hello && cd hello   скаффолд проекта\n  clap run                      тулчейн скачивается сам, программа работает\n  clap add cjson                пин + вендор библиотеки, хэши проверены\n  clap search json              просмотр кураторского реестра\n  clap build --profile windows-x86_64   кросс-компиляция, ноль настройки\n  file hello-windows-x86_64.exe         доказательство настоящего PE-бинаря\n  clap test                     настоящие ассерты из коробки\n  clap dist                     релизные архивы для трёх платформ\n  clap doctor                   окружение, честно\n  clap build bug.c --analyze    глубокий статический анализ, ноль настройки\n  clap run --watch              пересборка и перезапуск при каждом сохранении\n  clap init snake --template wasm-game    браузерная игра на чистом C\n  ls                            осмотреться\n  clear                         очистить скроллбэк",
   "cls": ""
  },
  "pip install clap-compiler": {
   "out": "Collecting clap-compiler\n  Downloading clap_compiler-0.128.0-py3-none-any.whl\nInstalling collected packages: clap-compiler\nSuccessfully installed clap-compiler-0.128.0",
   "cls": "green"
  },
  "clap play tetris": {
   "out": "Checking and building 1 source file(s) with zig...\n  [1/2] compiling game.c\n  [2/2] linking tetris.wasm\nServing tetris/ at http://localhost:8000/index.html — Ctrl+C to stop\n(the game logic is all in tetris.wasm; the page only blits pixels and reports keys)\n\n— а браузер уже играет «Коробейники». ноль файлов в твоём каталоге —",
   "cls": "green"
  },
  "clap init hello && cd hello": {
   "out": "Created hello/main.c, hello/clap.toml",
   "cls": "dim"
  },
  "clap init hello": {
   "out": "Created hello/main.c, hello/clap.toml",
   "cls": "dim"
  },
  "clap run --watch": {
   "out": "Watching for changes (2 files). Press Ctrl+C to stop.\nChecking and building 1 source file(s) with zig...\n[1/1] compiling main.c\nHello from CLAP!\nChange detected; restarting...\n[1/1] compiling main.c\nHello from CLAP v2!",
   "cls": "green"
  },
  "clap run": {
   "out": "Fetching the pinned toolchain — once, sha256-verified\nHello from CLAP",
   "cls": "green"
  },
  "clap add cjson": {
   "out": "pinned cjson in clap.toml (sha256 b7a8e4…) — vendored\nuse it in your code: #include &lt;cjson/cJSON.h&gt;",
   "cls": "dim"
  },
  "clap search json": {
   "out": "4 curated pins matching 'json' — add one with `clap add &lt;name&gt;`:\n\nserialization:\n  cjson              ultralightweight JSON parser in C (v1.7.18)\n  nlohmann-json      JSON for Modern C++, single header (v3.11.3)\n  parson             lightweight JSON parser in C with a mutation API (kgabis/parson)\n  yyjson             the fastest JSON library for C, verified by reading a real key and writing the...\n\nAnything else on GitHub pins just as easily: clap add owner/repo",
   "cls": ""
  },
  "clap search": {
   "out": "84 curated pins, grouped by category — sqlite, cjson,\nquickjs, raylib, sokol, fmt, mbedtls, stb_image…\nfilter with: clap search &lt;term>",
   "cls": ""
  },
  "clap build --profile windows-x86_64": {
   "out": "[1/3] compiling main.c\n[2/3] compiling cJSON.c\n[3/3] linking hello-windows-x86_64.exe\nBuilt hello-windows-x86_64.exe",
   "cls": "green"
  },
  "file hello-windows-x86_64.exe": {
   "out": "hello-windows-x86_64.exe: PE32+ executable (console) x86-64,\nfor MS Windows — built on this machine, no Windows anywhere",
   "cls": "blue"
  },
  "clap test": {
   "out": "test_math.cpp: 4 assertions in 2 test cases\nall tests passed",
   "cls": "green"
  },
  "clap dist": {
   "out": "dist/hello-0.1.0-linux-x86_64-musl.tar.gz\ndist/hello-0.1.0-linux-arm64-musl.tar.gz\ndist/hello-0.1.0-windows-x86_64.zip\ndist/checksums.txt",
   "cls": "green"
  },
  "clap build bug.c --analyze": {
   "out": "bug.c:1:28: warning: Dereference of null pointer (loaded from variable 'p') [core.NullDereference]\n    1 | int read(char *p) { return *p; }\n      |                            ^~\nstatic analysis found 1 issue(s) — exit 1, exactly the CI contract",
   "cls": ""
  },
  "clap init gfx --template opengl-app": {
   "out": "Created gfx/main.c, gfx/clap.toml — a complete glfw+OpenGL\nwindow app: vendored deps, render loop, keyboard input.\nclap build --profile windows-x86_64 cross-compiles it, zero setup.",
   "cls": "green"
  },
  "clap init ui --template imgui-app": {
   "out": "Created ui/main.cpp, ui/clap.toml — the canonical desktop UI stack:\nglfw + Dear ImGui core + both official backends, all compiled\nfrom vendored source in one scaffolded command.",
   "cls": "green"
  },
  "clap add volk": {
   "out": "pinned volk in clap.toml (sha256 1547d8…) — with vulkan-headers,\nrequired to compile. the driver loads at runtime — no SDK anywhere.",
   "cls": "dim"
  },
  "clap init snake --template wasm-game": {
   "out": "Created snake/game.c, snake/test_game.c, snake/index.html, snake/clap.toml — играбельная\nзмейка, где ввод, правила и рендеринг — весь на C, компилируется в ~10 КБ\nfreestanding WebAssembly, ноль игровой логики на JavaScript.\n`clap run` затем отдаёт его и открывает браузер — стрелки играют.",
   "cls": "green"
  },
  "clap run --sanitize undefined": {
   "out": "main.c:5: runtime panic: signed integer overflow\n— caught exactly where it happened, zero extra installs",
   "cls": ""
  },
  "clap doctor": {
   "out": "toolchain   zig 0.17.1 (private, sha256-verified)\ncross-run   qemu-user yes · wasmtime yes · wine yes (API emulation)\ncache       1 toolchain, 0 object entries\nall checks passed",
   "cls": "green"
  },
  "ls": {
   "out": "main.c  clap.toml  vendor/  hello-windows-x86_64.exe",
   "cls": "blue"
  },
  "whoami": {
   "out": "посетитель с хорошим вкусом на тулчейны",
   "cls": "dim"
  }
 }
}
</pre>
</div>
<div class="tz-hero-actions">
<a class="tz-btn tz-btn-primary" href="TUTORIAL.html">Начать туториал</a>
<a class="tz-btn tz-btn-ghost" href="DEMOS.html">Смотреть доказательства</a>
<span class="tz-hero-lang"><a href="../">English version →</a></span>
</div>
</div>

<section class="tz-moment">
<p class="tz-moment-lines" data-rise><span class="no">Без</span> Visual Studio.<br/><span class="no">Без</span> MinGW.<br/><span class="no">Без</span> Xcode.</p>
<p class="tz-moment-copy" data-rise>Первый час C на чистой машине — это день инсталляторов, не имеющих отношения к программированию. CLAP стирает этот день — ничего общесистемного, ничего настраивать, ничего удалять.</p>
</section>

<section class="tz-section tz-split">
<div data-rise>
<p class="tz-section-tag">реестр</p>
<h2>Восемьдесят четыре библиотеки, по одной команде на каждую</h2>
<p class="tz-lead">sqlite, cJSON, quickjs, raylib, sokol, fmt — восемьдесят четыре кураторских пина встроено в инструмент, хэши проверены по настоящим загрузкам. <code>clap add</code> скачивает одну, проверяет байты ещё раз и подключает к сборке. Никаких флагов учить.</p>
<p><a class="tz-link" href="REGISTRY.html">Смотреть реестр →</a></p>
<div class="tz-stats">
<div class="tz-stat"><div class="tz-stat-n">84</div><div class="tz-stat-l">кураторских пинов<br/>в реестре</div></div>
<div class="tz-stat"><div class="tz-stat-n">84/84</div><div class="tz-stat-l">контрактов проходят<br/>исполнением</div></div>
<div class="tz-stat"><div class="tz-stat-n">82/82</div><div class="tz-stat-l">кросс-компилируются<br/>в Windows</div></div>
</div>
</div>
<div class="tz-frag" data-rise>
<div class="tz-frag-bar"><span class="p">$</span> clap search json</div>
<pre class="tz-frag-body"><span class="dim">4 curated pins matching 'json' — add one with `clap add &lt;name&gt;`:</span>
<!-- -->
serialization:
  <b>cjson</b>              ultralightweight JSON parser in C (v1.7.18)
  <b>nlohmann-json</b>      JSON for Modern C++, single header (v3.11.3)
  <b>parson</b>             lightweight JSON parser in C with a mutation API (kgabis/parson)
  <b>yyjson</b>             the fastest JSON library for C, verified by reading a real key and writing the...
<!-- -->
<span class="dim">Anything else on GitHub pins just as easily: clap add owner/repo</span></pre>
</div>
</section>

<section class="tz-section">
<div data-rise>
<p class="tz-section-tag">кросс-компиляция</p>
<h2>Windows-исполняемые файлы из Linux-шелла</h2>
<p class="tz-lead">Кросс-компиляция — флаг, а не проект. Чужие бинарники исполняются на месте — qemu-user для других архитектур, wasmtime для WebAssembly, wine для smoke-теста Windows.</p>
</div>
<div class="tz-frag" data-rise>
<div class="tz-frag-bar"><span class="p">$</span> file hello-* — что хост реально произвёл</div>
<pre class="tz-frag-body">hello-windows-x86_64.exe: <span class="blue">PE32+ executable</span> (console) x86-64, for MS Windows
hello.wasm:               <span class="blue">WebAssembly module</span> — runs in wasmtime
hello-linux-arm64-musl:   <span class="blue">static ELF aarch64</span> — runs through qemu, zero dependencies</pre>
</div>
</section>

<section class="tz-section tz-split">
<div data-rise>
<p class="tz-section-tag">браузер — тоже цель</p>
<h2>Играбельная игра в нескольких килобайтах wasm</h2>
<p class="tz-lead"><code>clap init snake --template wasm-game</code> скаффолдит полную браузерную игру — ввод, правила и рендеринг целиком на C, скомпилированные в freestanding WebAssembly. Понг едет на том же контракте в непрерывной физике фиксированной точки — подрезка ракеткой, обыгрываемый ИИ, симметричное подключение двух игроков на одной клавиатуре. Брэйкаут достраивает тайловую ветвь — тетрис с битмапами поворотов и семимешковым рандомайзером, инвейдерс с разрушаемыми щитами, астероидс с инерцией на торе в векторных линиях, синт — клавиатура сама инструмент, равномерная темперация как двенадцать целочисленных отношений — саймон, где последовательность тонов и ЕСТЬ игра — лабиринт, где враг не система, а четыре личности в сорок строк — рейсер, третье измерение через одну точковую камеру — и лендер, гравитация и тяга в фиксированной точке, где счёт это буквально несожжённое топливо — и подземелье, где карта не нарисована а генерируется, а туман войны и есть память — и переправа, где мир движется без тебя, а тайминг это чтение системы которой нет дела — тринадцать автоматов, весь код на чистом C. Ни игровой логики на JavaScript, ни движка, ни бандлера. Звук, управление свайпом и геймпадом и хранение рекорда едут на том же контракте импортов — игра решает когда, страница решает как. Сохрани game.c в watch-режиме — и вкладка браузера перезагрузится сама примерно через секунду. <code>clap run</code> собирает, отдаёт и открывает браузер; <code>clap dist</code> пакует zip для загрузки на itch.io.</p>
<p><a class="tz-link" href="CROSS_COMPILATION.html">Контракт freestanding →</a></p>
</div>
<div class="tz-video-wrap tz-snake-wrap" data-rise>
<p class="tz-snake-tag">это не видео — она уже играет сама. перехвати управление: стрелки или wasd, свайп или геймпад</p>
<div class="tz-arcade-switch"><button type="button" class="tz-arcade-active" data-arcade-pick="/snake/index.html">snake</button><button type="button" data-arcade-pick="/pong/index.html">pong</button><button type="button" data-arcade-pick="/breakout/index.html">breakout</button><button type="button" data-arcade-pick="/tetris/index.html">tetris</button><button type="button" data-arcade-pick="/invaders/index.html">invaders</button><button type="button" data-arcade-pick="/asteroids/index.html">asteroids</button><button type="button" data-arcade-pick="/synth/index.html">synth</button><button type="button" data-arcade-pick="/simon/index.html">simon</button><button type="button" data-arcade-pick="/maze/index.html">maze</button><button type="button" data-arcade-pick="/racer/index.html">racer</button><button type="button" data-arcade-pick="/lander/index.html">lander</button><button type="button" data-arcade-pick="/dungeon/index.html">dungeon</button><button type="button" data-arcade-pick="/crossing/index.html">crossing</button><button type="button" data-arcade-pick="/platform/index.html">platform</button><button type="button" data-arcade-pick="/shmup/index.html">shmup</button><button type="button" data-arcade-pick="/plasma/index.html">plasma</button><button type="button" data-arcade-pick="/missile/index.html">missile</button><button type="button" data-arcade-pick="/boulder/index.html">boulder</button><button type="button" data-arcade-pick="/lightcycle/index.html">lightcycle</button><button type="button" data-arcade-pick="/sokoban/index.html">sokoban</button><button type="button" data-arcade-pick="/qix/index.html">qix</button><button type="button" data-arcade-pick="/centipede/index.html">centipede</button><button type="button" class="tz-arcade-fs" data-arcade-fullscreen>во весь экран</button></div>
<iframe class="tz-snake-frame" data-snake-src="/snake/index.html" title="Играбельная змейка, собранная из чистого C в WebAssembly компилятором clap" loading="lazy"></iframe>
</div>
</section>

<section class="tz-section tz-split">
<div data-rise>
<p class="tz-section-tag">доказательства</p>
<h2>Каждое утверждение записано</h2>
<p class="tz-lead">Фичи выходят с несмонтированными записями терминала, а реестр верифицируется исполнением, а не компиляцией — 84 из 84 контрактов зелёные нативно, 82 из 82 портируемых через wine. Где что-то не работает, документация говорит это прямо.</p>
<p><a class="tz-link" href="DEMOS.html">Смотреть записи →</a></p>
</div>
<div class="tz-video-wrap" data-rise>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-coldstart-poster.jpg" aria-label="Cold start: clap downloads its own toolchain and runs a C program on an empty machine" data-src="/assets/demo-coldstart.mp4"></video>
</div>
</section>

<section class="tz-section">
<div data-rise>
<p class="tz-section-tag">установка</p>
<h2>Выберите канал</h2>
</div>
<div class="tz-channels" data-rise>
<div class="tz-channel"><span class="tz-channel-name">pip</span><code>pip install clap-compiler</code></div>
<div class="tz-channel"><span class="tz-channel-name">uv / pipx</span><code>uv tool install clap-compiler</code></div>
<div class="tz-channel"><span class="tz-channel-name">portable zip</span><a href="https://github.com/BRATAN-CORP/clap/releases">clap-portable.zip</a><span class="dim"> — Python не нужен</span></div>
<div class="tz-channel"><span class="tz-channel-name">scoop</span><code>scoop bucket add clap https://github.com/BRATAN-CORP/scoop-clap</code></div>
<div class="tz-channel"><span class="tz-channel-name">vs code</span><a href="https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler">CLAP Compiler extension</a></div>
</div>
<div class="tz-hero-actions" data-rise>
<a class="tz-btn tz-btn-primary" href="TUTORIAL.html">Начать туториал</a>
</div>
</section>

<footer class="tz-footer">
<p class="sig">CLAP — открытый код под MIT — <a href="https://github.com/BRATAN-CORP/clap">github.com/BRATAN-CORP/clap</a>. Честные границы живут в <a href="../PLATFORM_VALIDATION.html">валидации платформ</a>; каждая запись на странице доказательств несмонтированная. Шелл выше — симуляция, накормленная настоящим выводом, — настоящий в одном pip install от вас.</p>
</footer>
