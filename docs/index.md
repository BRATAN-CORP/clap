---
sidebar: false
pageClass: lx-landing
aside: false
outline: false
prev: false
next: false
title: CLAP — a C/C++ compiler that installs itself
description: Compile C and C++ on a clean machine with nothing but pip. No Visual Studio, no MinGW, no Xcode.
---

<div class="tz-hero">
<p class="tz-hero-eyebrow"><span class="u">~</span>/bratan-corp/clap — open source, MIT</p>
<h1>A C/C++ compiler<br/>that installs itself.<span class="cursor">▌</span></h1>
<p class="tz-hero-sub">One pip package downloads a private, checksum-verified toolchain and builds your code with it — <b>the exact same compiler</b> on your machine, your friend's, and CI.</p>
<div class="tz-shell" data-shell>
<div class="tz-shell-bar"><i></i><i></i><i></i><span>guest@clap — this shell is live, type into it</span></div>
<div class="tz-shell-body">
<div class="tz-shell-out" data-shell-out></div>
<div class="tz-shell-echo" data-shell-echo hidden><span class="sh-p">$</span> <span data-shell-typed></span><span class="sh-in-caret"></span></div>
</div>
<div class="tz-shell-hintline">try <b>help</b> — the answers come from real runs of the real tool</div>
<pre data-shell-data hidden>
{
 "hint": "—— the shell is yours now. type 'help' ——",
 "unknown": "command not found",
 "autoplay": [
  {
   "cmd": "pip install clap-compiler"
  },
  {
   "out": "Successfully installed clap-compiler-0.131.0",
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
   "out": "commands worth typing:\n  pip install clap-compiler     the whole install, one line\n  clap play tetris             the arcade in seconds, zero files in your directory\n  clap init hello && cd hello   scaffold a project\n  clap run                      toolchain fetches itself, program runs\n  clap add cjson                pin + vendor a library, hashes verified\n  clap search json              browse the curated registry\n  clap build --profile windows-x86_64   cross-compile, zero setup\n  file hello-windows-x86_64.exe         proof it is a real PE binary\n  clap test                     real assertions out of the box\n  clap dist                     release archives for three platforms\n  clap doctor                   the environment, honestly\n  clap build bug.c --analyze    deep static analysis, zero setup\n  clap run --watch              rebuild + restart on every save\n  clap init snake --template wasm-game    a browser game in pure C\n  ls                            look around\n  clear                         wipe the scrollback",
   "cls": ""
  },
  "pip install clap-compiler": {
   "out": "Collecting clap-compiler\n  Downloading clap_compiler-0.131.0-py3-none-any.whl\nInstalling collected packages: clap-compiler\nSuccessfully installed clap-compiler-0.131.0",
   "cls": "green"
  },
  "clap play tetris": {
   "out": "Checking and building 1 source file(s) with zig...\n  [1/2] compiling game.c\n  [2/2] linking tetris.wasm\nServing tetris/ at http://localhost:8000/index.html \u2014 Ctrl+C to stop\n(the game logic is all in tetris.wasm; the page only blits pixels and reports keys)\n\n\u2014 and the browser is already playing korobeiniki. zero files in your directory \u2014",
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
   "out": "Created snake/game.c, snake/test_game.c, snake/index.html, snake/clap.toml — a playable\nsnake where input, rules and rendering are all C, compiled to ~10 KB\nof freestanding WebAssembly, zero JavaScript game logic.\n`clap run` then serves it and opens the browser — arrows to play.",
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
   "out": "a visitor with good taste in toolchains",
   "cls": "dim"
  }
 }
}
</pre>
</div>
<div class="tz-hero-actions">
<a class="tz-btn tz-btn-primary" href="TUTORIAL.html">Start the tutorial</a>
<a class="tz-btn tz-btn-ghost" href="DEMOS.html">See the proof</a>
<span class="tz-hero-lang"><a href="ru/">Русская версия →</a></span>
</div>
</div>

<section class="tz-moment">
<p class="tz-moment-lines" data-rise><span class="no">No</span> Visual Studio.<br/><span class="no">No</span> MinGW.<br/><span class="no">No</span> Xcode.</p>
<p class="tz-moment-copy" data-rise>The first hour of C on a fresh machine is an afternoon of installers that has nothing to do with programming. CLAP deletes that afternoon — nothing system-wide, nothing to configure, nothing to uninstall.</p>
</section>

<section class="tz-section tz-split">
<div data-rise>
<p class="tz-section-tag">registry</p>
<h2>Eighty-four libraries, one command each</h2>
<p class="tz-lead">sqlite, cJSON, quickjs, raylib, sokol, fmt — eighty-four curated pins ship inside the tool, hashes verified against the real downloads. <code>clap add</code> fetches one, verifies the bytes again, and wires it into your build. No flags to learn.</p>
<p><a class="tz-link" href="REGISTRY.html">Browse the registry →</a></p>
<div class="tz-stats">
<div class="tz-stat"><div class="tz-stat-n">84</div><div class="tz-stat-l">curated pins<br/>in the registry</div></div>
<div class="tz-stat"><div class="tz-stat-n">84/84</div><div class="tz-stat-l">contracts pass<br/>by execution</div></div>
<div class="tz-stat"><div class="tz-stat-n">82/82</div><div class="tz-stat-l">cross-compile<br/>to Windows</div></div>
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
<p class="tz-section-tag">cross-compilation</p>
<h2>Windows executables from a Linux shell</h2>
<p class="tz-lead">Cross-compilation is a flag, not a project. Foreign binaries run in place — qemu-user for other architectures, wasmtime for WebAssembly, wine for a Windows smoke test.</p>
</div>
<div class="tz-frag" data-rise>
<div class="tz-frag-bar"><span class="p">$</span> file hello-* — what the host actually produced</div>
<pre class="tz-frag-body">hello-windows-x86_64.exe: <span class="blue">PE32+ executable</span> (console) x86-64, for MS Windows
hello.wasm:               <span class="blue">WebAssembly module</span> — runs in wasmtime
hello-linux-arm64-musl:   <span class="blue">static ELF aarch64</span> — runs through qemu, zero dependencies</pre>
</div>
</section>

<section class="tz-section tz-split">
<div data-rise>
<p class="tz-section-tag">the browser is a target too</p>
<h2>A playable game in a few kilobytes of wasm</h2>
<p class="tz-lead"><code>clap init snake --template wasm-game</code> scaffolds a complete browser game — input, rules and rendering all in C, compiled to freestanding WebAssembly. Pong rides the same contract in continuous fixed-point physics — paddle english, a beatable AI, symmetric hot-join for two players on one keyboard. Breakout completes the tile-map arm: brick collision, lives and score as data in the same few kilobytes — tetris rotation bitmaps and a seven-bag randomizer, invaders destructible shields, asteroids inertia on a torus drawn in vector lines, the synth — the keyboard as the instrument itself, equal temperament as twelve integer ratios — simon, where the tone sequence IS the game — the maze, where the enemy is not a system but four personalities in forty lines — the racer, the third dimension projected through one pinhole — and the lander, gravity and thrust in fixed point where the score is the fuel you did not burn — and the dungeon, where the map is not drawn but generated and the fog of war is memory itself — and the crossing, where the world moves without you and timing is reading a system that does not care — thirteen machines, all pure C. No JavaScript game logic, no engine, no bundler. Sound, swipe and gamepad controls and high-score persistence ride the same import contract — the game decides when, the page decides how. Save game.c in watch mode and the browser tab reloads itself in about a second. <code>clap run</code> builds, serves and opens the browser; <code>clap dist</code> packs the zip you upload to itch.io.</p>
<p><a class="tz-link" href="CROSS_COMPILATION.html">The freestanding contract →</a></p>
</div>
<div class="tz-video-wrap tz-snake-wrap" data-rise>
<p class="tz-snake-tag">this is not a video — it is already playing itself. grab the machine: arrow keys or wasd, swipe, or a gamepad</p>
<div class="tz-arcade-switch"><button type="button" class="tz-arcade-active" data-arcade-pick="/snake/index.html">snake</button><button type="button" data-arcade-pick="/pong/index.html">pong</button><button type="button" data-arcade-pick="/breakout/index.html">breakout</button><button type="button" data-arcade-pick="/tetris/index.html">tetris</button><button type="button" data-arcade-pick="/invaders/index.html">invaders</button><button type="button" data-arcade-pick="/asteroids/index.html">asteroids</button><button type="button" data-arcade-pick="/synth/index.html">synth</button><button type="button" data-arcade-pick="/simon/index.html">simon</button><button type="button" data-arcade-pick="/maze/index.html">maze</button><button type="button" data-arcade-pick="/racer/index.html">racer</button><button type="button" data-arcade-pick="/lander/index.html">lander</button><button type="button" data-arcade-pick="/dungeon/index.html">dungeon</button><button type="button" data-arcade-pick="/crossing/index.html">crossing</button><button type="button" data-arcade-pick="/platform/index.html">platform</button><button type="button" data-arcade-pick="/shmup/index.html">shmup</button><button type="button" data-arcade-pick="/plasma/index.html">plasma</button><button type="button" data-arcade-pick="/missile/index.html">missile</button><button type="button" data-arcade-pick="/boulder/index.html">boulder</button><button type="button" data-arcade-pick="/lightcycle/index.html">lightcycle</button><button type="button" data-arcade-pick="/sokoban/index.html">sokoban</button><button type="button" data-arcade-pick="/qix/index.html">qix</button><button type="button" data-arcade-pick="/centipede/index.html">centipede</button><button type="button" class="tz-arcade-fs" data-arcade-fullscreen>fullscreen</button></div>
<iframe class="tz-snake-frame" data-snake-src="/snake/index.html" title="Playable snake, compiled from pure C to WebAssembly by clap" loading="lazy"></iframe>
</div>
</section>

<section class="tz-section tz-split">
<div data-rise>
<p class="tz-section-tag">evidence</p>
<h2>Every claim is recorded</h2>
<p class="tz-lead">Features ship with unedited terminal recordings, and the registry is verified by execution, not compilation — all 84 contracts run green natively, 82 of 82 portable ones through wine. Where something does not work, the documentation says so plainly.</p>
<p><a class="tz-link" href="DEMOS.html">Watch the recordings →</a></p>
</div>
<div class="tz-video-wrap" data-rise>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-coldstart-poster.jpg" aria-label="Cold start: clap downloads its own toolchain and runs a C program on an empty machine" data-src="/assets/demo-coldstart.mp4"></video>
</div>
</section>

<section class="tz-section">
<div data-rise>
<p class="tz-section-tag">install</p>
<h2>Pick your channel</h2>
</div>
<div class="tz-channels" data-rise>
<div class="tz-channel"><span class="tz-channel-name">pip</span><code>pip install clap-compiler</code></div>
<div class="tz-channel"><span class="tz-channel-name">uv / pipx</span><code>uv tool install clap-compiler</code></div>
<div class="tz-channel"><span class="tz-channel-name">portable zip</span><a href="https://github.com/BRATAN-CORP/clap/releases">clap-portable.zip</a><span class="dim"> — no Python needed</span></div>
<div class="tz-channel"><span class="tz-channel-name">scoop</span><code>scoop bucket add clap https://github.com/BRATAN-CORP/scoop-clap</code></div>
<div class="tz-channel"><span class="tz-channel-name">vs code</span><a href="https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler">CLAP Compiler extension</a></div>
</div>
<div class="tz-hero-actions" data-rise>
<a class="tz-btn tz-btn-primary" href="TUTORIAL.html">Start the tutorial</a>
</div>
</section>

<footer class="tz-footer">
<p class="sig">CLAP is open source under MIT — <a href="https://github.com/BRATAN-CORP/clap">github.com/BRATAN-CORP/clap</a>. The honest boundaries live in <a href="PLATFORM_VALIDATION.html">platform validation</a>; every recording on the proof page is unedited. The shell above is a simulation fed by real output — the real one is one pip install away.</p>
</footer>
