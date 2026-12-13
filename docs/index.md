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

<script setup>
import QuickStart from './.vitepress/theme/QuickStart.vue'
</script>

<div class="tz-hero">
<div class="tz-hero-intro">
<div class="tz-hero-eyebrow"><span><span class="u">~/</span>bratan-corp/clap · MIT</span><a href="ru/" hreflang="ru">Русский</a></div>
<h1>Run C and C++<br/>on a fresh machine.<span class="cursor" aria-hidden="true">▌</span></h1>
<p class="tz-hero-sub">CLAP downloads Clang via Zig on the first build, checks its SHA-256 and caches it. No Visual Studio, MinGW or Xcode setup.</p>
<QuickStart />
</div>
<div class="tz-shell" data-shell>
<div class="tz-shell-bar"><i></i><i></i><i></i><span>Interactive demo · Linux · CLAP 0.171.0</span></div>
<div class="tz-shell-body" role="group" aria-label="Simulated terminal">
<div class="tz-shell-out" data-shell-out></div>
<div class="tz-shell-echo" data-shell-echo hidden><span class="sh-p">$</span> <span data-shell-typed></span><span class="sh-in-caret"></span></div>
</div>
<div class="tz-shell-hintline">Type <b>help</b> to try a command. Sample output only.</div>
<pre data-shell-data hidden>
{
 "hint": "Type 'help' to see more commands.",
 "unknown": "command not found",
 "autoplay": [
  {
   "cmd": "pip install clap-compiler"
  },
  {
   "out": "Successfully installed clap-compiler-0.171.0",
   "cls": "green",
   "pause": 500
  },
  {
   "cmd": "clap init hello"
  },
  {
   "out": "Created hello/main.c, hello/clap.toml, hello/.gitignore",
   "cls": "dim"
  },
  {
   "cmd": "clap run hello"
  },
  {
   "out": "Checking and building 1 source file(s) with zig...",
   "cls": "dim"
  },
  {
   "out": "Hello from CLAP",
   "cls": "green",
   "pause": 500
  },
  {
   "cmd": "cd hello"
  },
  {
   "cmd": "clap add cjson"
  },
  {
   "out": "pinned cjson in clap.toml (sha256 3aa806844a03…) — vendored",
   "cls": "dim"
  },
  {
   "out": "use it in your code: #include &lt;cJSON.h&gt;",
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
   "out": "commands worth typing:\n  pip install clap-compiler     the whole install, one line\n  clap play tetris             the arcade in seconds, zero files in your directory\n  clap init hello               scaffold a project\n  clap run hello                toolchain fetches itself, program runs\n  clap add cjson                pin + vendor a library, hashes verified\n  clap search json              browse the curated registry\n  clap build --profile windows-x86_64   cross-compile, zero setup\n  file hello-windows-x86_64.exe         proof it is a real PE binary\n  clap test                     real assertions out of the box\n  clap dist                     release archives for three platforms\n  clap doctor                   the environment, honestly\n  clap build bug.c --analyze    deep static analysis, zero setup\n  clap run --watch              rebuild + restart on every save\n  clap init snake --template wasm-game    a browser game in pure C\n  ls                            look around\n  clear                         wipe the scrollback",
   "cls": ""
  },
  "pip install clap-compiler": {
   "out": "Collecting clap-compiler\n  Downloading clap_compiler-0.171.0-py3-none-any.whl\nInstalling collected packages: clap-compiler\nSuccessfully installed clap-compiler-0.171.0",
   "cls": "green"
  },
  "clap play tetris": {
   "out": "Checking and building 1 source file(s) with zig...\n  [1/2] compiling game.c\n  [2/2] linking tetris.wasm\nServing tetris/ at http://localhost:8000/index.html \u2014 Ctrl+C to stop\n(the game logic is all in tetris.wasm; the page only blits pixels and reports keys)\n\n\u2014 and the browser is already playing korobeiniki. zero files in your directory \u2014",
   "cls": "green"
  },
  "clap --version": {
   "out": "clap 0.171.0",
   "cls": ""
  },
  "clap init hello && cd hello": {
   "out": "Created hello/main.c, hello/clap.toml, hello/.gitignore",
   "cls": "dim"
  },
  "clap init hello": {
   "out": "Created hello/main.c, hello/clap.toml, hello/.gitignore",
   "cls": "dim"
  },
  "clap run --watch": {
   "out": "Watching for changes (2 files). Press Ctrl+C to stop.\nChecking and building 1 source file(s) with zig...\n[1/1] compiling main.c\nHello from CLAP!\nChange detected; restarting...\n[1/1] compiling main.c\nHello from CLAP v2!",
   "cls": "green"
  },
  "cd hello": {
   "out": "",
   "cls": ""
  },
  "clap run hello": {
   "out": "Checking and building 1 source file(s) with zig...\nHello from CLAP",
   "cls": "green"
  },
  "clap run": {
   "out": "Checking and building 1 source file(s) with zig...\nHello from CLAP",
   "cls": "green"
  },
  "clap add cjson": {
   "out": "pinned cjson in clap.toml (sha256 3aa806844a03…) — vendored\nuse it in your code: #include &lt;cJSON.h&gt;",
   "cls": "dim"
  },
  "clap search json": {
   "out": "4 curated pins matching 'json' — add one with `clap add &lt;name&gt;`:\n\nserialization:\n  cjson              ultralightweight JSON parser in C (v1.7.18)\n  nlohmann-json      JSON for Modern C++, single header (v3.11.3)\n  parson             lightweight JSON parser in C with a mutation API (kgabis/parson)\n  yyjson             the fastest JSON library for C, verified by reading a real key and writing the...\n\nAnything else on GitHub pins just as easily: clap add owner/repo",
   "cls": ""
  },
  "clap search": {
   "out": "85 curated pins, grouped by category — sqlite, cjson,\nquickjs, raylib, sokol, fmt, mbedtls, stb_image…\nfilter with: clap search &lt;term>",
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
</div>

<section class="tz-section tz-split">
<div data-rise>
<p class="tz-section-tag">registry</p>
<h2>Add a library by name</h2>
<p class="tz-lead">Choose from eighty-five curated pins. Run <code>clap add cjson</code> in your project and include <code>&lt;cJSON.h&gt;</code>. CLAP checks the download and adds the source to the build.</p>
<p><a class="tz-link" href="REGISTRY.html">Browse the registry →</a></p>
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
<div class="tz-frag-bar"><span class="p">$</span> file hello*</div>
<pre class="tz-frag-body">hello-windows-x86_64.exe: <span class="blue">PE32+ executable</span> (console) x86-64, for MS Windows
hello.wasm:               <span class="blue">WebAssembly module</span> — runs in wasmtime
hello-linux-arm64-musl:   <span class="blue">static ELF aarch64</span> — runs through qemu, zero dependencies</pre>
</div>
</section>

<section class="tz-section tz-split">
<div data-rise>
<p class="tz-section-tag">the browser is a target too</p>
<h2>Run C in the browser</h2>
<p class="tz-lead">Try a demo here, then run <code>clap init snake --template wasm-game</code> and <code>clap run snake</code> in your terminal. The game logic lives in <code>game.c</code>. CLAP compiles it to WebAssembly and opens the page in your browser.</p>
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
<h2>Watch a first build</h2>
<p class="tz-lead">The first build needs an internet connection. Watch CLAP download the compiler and run the program. The next build reuses the cached compiler.</p>
<p><a class="tz-link" href="DEMOS.html">More terminal recordings →</a></p>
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
<div class="tz-channel"><span class="tz-channel-name">uv</span><code>uv tool install clap-compiler</code></div>
<div class="tz-channel"><span class="tz-channel-name">portable zip</span><a href="https://github.com/BRATAN-CORP/clap/releases">clap-portable.zip</a><span class="dim"> — no Python needed</span></div>
<div class="tz-channel"><span class="tz-channel-name">scoop</span><code>scoop bucket add clap https://github.com/BRATAN-CORP/scoop-clap<br/>scoop install clap/clap-compiler</code></div>
<div class="tz-channel"><span class="tz-channel-name">vs code</span><a href="https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler">CLAP Compiler extension</a></div>
</div>
<div class="tz-hero-actions" data-rise>
<a class="tz-btn tz-btn-primary" href="TUTORIAL.html">Start the tutorial</a>
</div>
</section>

<footer class="tz-footer">
<p class="sig">MIT · <a href="https://github.com/BRATAN-CORP/clap">github.com/BRATAN-CORP/clap</a> · <a href="PLATFORM_VALIDATION.html">Platform validation</a></p>
</footer>
