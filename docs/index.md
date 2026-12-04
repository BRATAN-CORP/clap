---
sidebar: false
aside: false
outline: false
title: CLAP — zero-setup C/C++ compiler frontend
description: Compile C and C++ on a clean machine with nothing but pip. No MinGW, no Visual Studio, no Xcode.
---

<div class="hero wrap">
<h1>Compile C/C++ with <em>nothing but pip</em></h1>
<p>No MinGW. No Visual Studio. No Xcode. CLAP bootstraps a pinned, hash-verified private toolchain and builds your code on a completely clean machine.</p>
<div class="install"><span class="p">$</span> pip install clap-compiler<br><span class="p">$</span> clap init hello && cd hello<br><span class="p">$</span> clap run<br><span class="c"># → Hello from CLAP</span></div>
<div><video class="demo" src="/assets/clap-demo.mp4" autoplay muted loop playsinline poster="/assets/clap-demo-poster.jpg"></video></div>
<div><a class="btn primary" href="TUTORIAL.html">Get started</a><a class="btn ghost" href="README.html">Documentation</a></div>
<p style="margin-top:22px"><a href="ru/" style="color:var(--dim);font-size:14px">Русская версия →</a></p>
</div>

<section class="wrap">
<div class="split">
<div>
<h3>Zero setup means zero setup</h3>
<p>No compiler installed, empty cache, fresh machine. One command downloads the pinned, SHA-256-verified toolchain into the user cache — no admin rights, no Visual Studio, no MinGW hunting — then builds and runs. Every machine, every time, the same compiler.</p>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-coldstart-poster.jpg" aria-label="Cold start: clap downloads its own toolchain and runs a C program on an empty machine" data-src="/assets/demo-coldstart.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Watch mode: save and it reloads</h3>
<p>Edit your source and CLAP notices, rebuilds incrementally, and restarts the program — no manual loop, no stale binaries.</p>
<pre markdown="0">$ clap run main.c --watch
Watching for changes (1 files)...
v1
Change detected; restarting...
<span class="k">v2 - reloaded</span></pre>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-watch-poster.jpg" aria-label="CLAP watch mode rebuilding on file change" data-src="/assets/demo-watch.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Add a library in one word</h3>
<p>Adopting existing code? <code>clap init --adopt</code> writes only <code>clap.toml</code> around your sources — nothing is scaffolded over them. Then one word adds a library: seventy-four curated pins ship in the CLI itself — from <code>doctest</code>, <code>sqlite</code> and <code>miniaudio</code> to <code>cglm</code> and <code>cgltf</code> (bare <code>clap add</code> lists them all), every download re-verified against the pin before anything is written. No URL hunting, no hash copying, no flags.</p>
<pre markdown="0">$ clap init --adopt .
$ clap add cjson
$ clap run
<span class="k">{"answer":42}</span></pre>
<p class="dim"><a href="CONFIGURATION.html#dependencies">The dependency model →</a></p>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-lifecycle-poster.jpg" aria-label="Full dependency lifecycle: clap add lists the registry, cjson pinned and built zero-flag, then removed cleanly" data-src="/assets/demo-lifecycle.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>When the first build fails</h3>
<p>The moment that decides whether a beginner keeps going: progress lines say <em>what</em> is happening in words, not shell noise — and the compiler error owns the screen, with the caret, the line, and the fix hint. Fix it, re-run, move on. No log archaeology.</p>
<pre markdown="0">$ clap build main.c
<span class="k">[1/2] compiling main.c
main.c:3:26: error: expected ';' after expression
    printf("hello world")
                          ^
                          ;</span></pre>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-firstfail-poster.jpg" aria-label="first build failure: clean error output, then fixed and running" data-src="/assets/demo-firstfail.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Your editor already knows how</h3>
<p>The VS Code extension puts the whole workflow where your hands are: project scaffolding from the Command Palette, doctest cases discovered into the native Test Explorer — click the arrow, watch them go green. Tasks, diagnostics, IntelliSense and F5 debugging included; the extension drives the same <code>clap</code> binary, no parallel implementation.</p>
<pre markdown="0"><span class="c"># inside the editor</span>
CLAP: New Project from Template
CLAP: Watch Run
<span class="k">test_math — 3 passed, 0 failed</span></pre>
<p class="dim"><a href="https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler">VS Code Marketplace →</a>&nbsp;&nbsp;·&nbsp;&nbsp;<a href="IDE_INTEGRATION.html">other editors: clangd, neovim, CLion →</a></p>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-vscode-poster.png" aria-label="VS Code extension: project creation from the palette, doctest cases in the native Test Explorer, all green" data-src="/assets/demo-vscode.mp4"></video>
</div>
</section>

<section class="wrap">
<h2 style="margin-bottom:6px">Everything else, also proven on camera</h2>
<p class="dim" style="margin-bottom:18px">Every feature below is a real recording of a real run, not a mockup — they lazy-load as you scroll.</p>
<div class="proof-grid">
<div class="proof-card">
<video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-quickjs-poster.jpg" aria-label="clap add quickjs, then the embedded JavaScript engine answers 42" data-src="/assets/demo-quickjs.mp4"></video>
<p><code>clap add quickjs</code> vendors a full JavaScript engine — ES2023 in five translation units. Six sources build with zero flags and the embedded runtime evaluates the answer: 42.</p>
</div>
<div class="card proof-card"><h4>A web server in one dependency</h4><p><code>clap add mongoose</code> vendors the embedded HTTP library hash-pinned &mdash; and on Windows the pin links <code>ws2_32</code> by itself through the dependency links key. Sixteen lines of C later, curl gets an answer from a server that needed zero setup, zero flags, zero package managers.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-mongoose-poster.jpg" aria-label="clap add mongoose, then a real HTTP server answers curl" data-src="/assets/demo-mongoose.mp4"></video></div>
<div class="card proof-card"><h4>C++ server and client in one binary</h4><p><code>clap add cpp-httplib</code> vendors the most-used C++ HTTP library — one header, hash-pinned, <code>ws2_32</code> linked by the pin on Windows. Twenty lines of modern C++ later the same process serves a request and reads it back as a client: the round-trip answers <code>cpp-answer=42</code> with zero setup, zero flags.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-cpphttplib-poster.jpg" aria-label="clap add cpp-httplib, then a C++ server and client round-trip in one process" data-src="/assets/demo-cpphttplib.mp4"></video></div>
<div class="card proof-card"><h4>Discover the registry without leaving the terminal</h4><p><code>clap search json</code> answers "which JSON library" — seventy-four curated pins filterable by name, description, or category, platform exclusions annotated honestly. Then one word adds what you found: hash-verified, vendored, canonical include printed. The parse answers <code>search-found=42</code>.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-search-poster.jpg" aria-label="clap search filters the registry, then add and run what you found" data-src="/assets/demo-search.mp4"></video></div>
<div class="card proof-card"><h4>Embed a scripting language in twenty lines</h4><p><code>clap add lua</code> vendors the entire Lua runtime hash-pinned — thirty-two sources plus your twenty lines of C compile behind one command, zero flags. The host opens the standard library, executes real Lua, and reads the answer back: <code>lua-score=42</code>. This is what zero-setup means at scale.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-luaembed-poster.jpg" aria-label="clap add lua, then C code embedding the Lua runtime prints lua-score=42" data-src="/assets/demo-luaembed.mp4"></video></div>
<div class="card proof-card"><h4>Test frameworks never reach production</h4><p><code>clap add doctest --dev</code> pins into <code>[dev-dependencies]</code> — grep proves it straight from clap.toml. The scaffolded test runs green, and <code>clap deps</code> annotates the scope as <code>[dev]</code> without any JSON. Production builds cannot even see the header: the dependency is invisible outside test builds by construction.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-devdeps-poster.jpg" aria-label="clap add doctest --dev, tests green, deps annotating the dev scope" data-src="/assets/demo-devdeps.mp4"></video></div>
<div class="card proof-card"><h4>An archiver in sixteen lines</h4><p><code>clap add zip</code> vendors the zip library hash-pinned &mdash; the pin even carries the upstream configuration switch strict toolchains need. Sixteen lines of C later a real archive is written, read back, and byte-verified. Compression utilities without a build system.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-zip-poster.jpg" aria-label="clap add zip, then a tiny archiver round-trips a file" data-src="/assets/demo-zip.mp4"></video></div>
<div class="card proof-card"><h4>Any GitHub repo, one command</h4><p><code>clap add owner/repo</code> resolves the repository&rsquo;s HEAD through git itself and pins exactly that commit &mdash; reproducible forever. It prints the canonical include, and when the library ships compilable sources it tells you the exact line to write into the pin. Then it just builds.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-shorthand-poster.jpg" aria-label="clap add rxi/map pinning a GitHub repository and building against it" data-src="/assets/demo-shorthand.mp4"></video></div>
<div class="card proof-card"><h4>Even assembly in the tree</h4><p>zstd ships hand-written x86-64 asm for its hot path &mdash; adoption discovers the <code>.S</code> file, compiles it like any other unit, derives the includes. One honest exclude line for the optional zlib shim, and the real Zstandard CLI compresses 898&nbsp;KiB into 193&nbsp;KiB, byte-identical on the roundtrip.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-zstd-adopt-poster.jpg" aria-label="zstd adopted with its assembly, built and compressing" data-src="/assets/demo-zstd-adopt.mp4"></video></div>
<div class="card proof-card"><h4>Real trees adopt themselves</h4><p>lz4&rsquo;s canonical lib/programs shape: adoption recurses, skips the bench/tests, derives <code>includes = ["lib"]</code> from the headers on its own. Zero edits &mdash; the binary compresses 346&nbsp;KB to 123&nbsp;KB and roundtrips byte-identical.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-lz4-adopt-poster.jpg" aria-label="lz4 adopted, built and compressing with zero edits" data-src="/assets/demo-lz4-adopt.mp4"></video></div>
<div class="card proof-card"><h4>SQLite in seven seconds</h4><p>The most deployed database in the world — 265,908 lines of amalgamated C — adopts itself with zero flags and builds in seconds. The shell answers real SQL.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-sqlite-adopt-poster.jpg" aria-label="clap adopt building the SQLite amalgamation and answering SQL" data-src="/assets/demo-sqlite-adopt.mp4"></video></div>
<div class="card proof-card"><h4>A real codebase, adopted in seconds</h4><p>Point clap init --adopt at a third-party C project and it just builds — this is Lua 5.4.7: 33 sources, zero flags, correct interpreter binary, no makefile surgery.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-lua-adopt-poster.jpg" aria-label="clap adopt building the real Lua 5.4.7 interpreter" data-src="/assets/demo-lua-adopt.mp4"></video></div>
<div class="card proof-card"><h4>TDD out of the box</h4><p>clap init --template greatest scaffolds real C unit tests — and bare clap test runs them red or green. Tests link your project sources, so they exercise real code, not toys.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-tdd-poster.jpg" aria-label="greatest test going red then green under clap test" data-src="/assets/demo-tdd.mp4"></video></div>
<div class="card proof-card"><h4>Dependencies that stay fresh</h4><p>clap update diffs your pins against the registry and re-pins what drifted — verify-before-write, forks left untouched. The dependency lifecycle is closed: add, sync, remove, update.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-update-poster.jpg" aria-label="clap update re-pinning a stale dependency" data-src="/assets/demo-update.mp4"></video></div>
<div class="card proof-card"><h4>Release engineering in one command</h4><p>clap dist cross-compiles the release matrix and packs per-platform archives with SHA-256 checksums — Windows zip, Linux tarballs, done.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-dist-poster.jpg" aria-label="clap dist packing release archives for three platforms" data-src="/assets/demo-dist.mp4"></video></div>
<div class="card proof-card"><h4>Real test assertions, zero hunting</h4><p>Include &lt;doctest/doctest.h&gt; and it just compiles — the pinned, hash-verified single header bootstraps itself into the cache on first use.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-doctest-poster.jpg" aria-label="doctest assertions running with zero setup" data-src="/assets/demo-doctest.mp4"></video></div>
<div class="card proof-card"><h4>Your editor, already set up</h4><p>The VS Code extension builds and runs with one click, streams output into the integrated terminal, surfaces real compiler diagnostics in Problems, and discovers tests in the native Test Explorer — no…</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/vscode-demo-poster.jpg" aria-label="CLAP VS Code extension demo" data-src="/assets/vscode-demo.mp4"></video></div>
<div class="card proof-card"><h4>Coverage that CI understands</h4><p>One flag produces a Cobertura coverage.xml for CI ingestion, a self-contained HTML summary, and machine-checkable thresholds — real compiler instrumentation, not an approximation.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-coverage-poster.jpg" aria-label="Coverage report generation with gcov" data-src="/assets/demo-coverage.mp4"></video></div>
<div class="card proof-card"><h4>Undefined behaviour, caught</h4><p>A release build prints garbage and moves on. The same binary built with --sanitize undefined aborts on the exact line — and even plain debug builds trap UB out of the box, because the pinned…</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-ubsan-poster.jpg" aria-label="Undefined behaviour caught at runtime with one flag" data-src="/assets/demo-ubsan.mp4"></video></div>
<div class="card proof-card"><h4>One host, every target</h4><p>Cross-compilation profiles turn any machine into a build box for the others — verified end to end on real PE, ELF, and Mach-O artifacts. clap targets lists every preset.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-cross-poster.jpg" aria-label="Cross-compiling Windows and macOS binaries from Linux" data-src="/assets/demo-cross.mp4"></video></div>
<div class="card proof-card"><h4>Static Linux binaries, one command</h4><p>The musl profiles produce executables with zero runtime dependencies — no glibc version roulette, no container base-image gymnastics. Build on any host, copy the single file, run it on any Linux of…</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-static-poster.jpg" aria-label="Building a fully static Linux binary with the musl profile" data-src="/assets/demo-static.mp4"></video></div>
<div class="card proof-card"><h4>C to WebAssembly, same one command</h4><p>--target accepts any zig triple — including wasm32-wasi. The pinned toolchain already carries everything needed: one command turns C into a real wasm module that runs in Node.js, wasmtime, or the…</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-wasm-poster.jpg" aria-label="C compiled to WebAssembly with the wasm32-wasi target and running in Node.js" data-src="/assets/demo-wasm.mp4"></video></div>
<div class="card proof-card"><h4>Your CMake project, zero host tooling</h4><p>Already have a CMake project? Keep it — CLAP drives it with the real CMake/Ninja backend, except the cmake, ninja and compiler are all pinned and provisioned by CLAP itself. A machine with no Visual…</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-cmake-poster.jpg" aria-label="An existing CMake project building and testing through the CLAP-provisioned pinned toolchain" data-src="/assets/demo-cmake.mp4"></video></div>
<div class="card proof-card"><h4>Cross-compile becomes cross-run</h4><p>On a Linux host with qemu-user, foreign-architecture binaries don&rsquo;t just build — they execute. The clip below is an x86_64 machine running a freshly built aarch64 static binary through plain…</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-crossrun-poster.jpg" aria-label="An aarch64 Linux binary executing on an x86_64 host through qemu-user" data-src="/assets/demo-crossrun.mp4"></video></div>
<div class="card proof-card"><h4>Every target, one command</h4><p>Repeat --profile and CLAP matrix-builds each target in a single invocation — release engineering for a multi-platform binary without a CI matrix just to produce artifacts.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-matrix-poster.jpg" aria-label="Matrix build producing Windows, macOS, and Linux binaries in one command" data-src="/assets/demo-matrix.mp4"></video></div>
<div class="card proof-card"><h4>It compiles real software</h4><p>No porting, no build-system files: the SQLite amalgamation — about 260,000 lines in one translation unit — builds in eighteen seconds on a modest VM and answers SQL. Lua 5.4 builds in four. Same…</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-sqlite-poster.jpg" aria-label="SQLite compiled with one clap command and answering a SQL query" data-src="/assets/demo-sqlite.mp4"></video></div>
<div class="card proof-card"><h4>Dependencies, declared once</h4><p>Pin a library in clap.toml and clap sync reproduces it anywhere — SHA-256-verified before a single byte is written. Builds add the include root automatically: no flags, no package manager, no drift.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-sync-poster.jpg" aria-label="Declared dependencies synced and compiled with zero flags" data-src="/assets/demo-sync.mp4"></video></div>
<div class="card proof-card"><h4>…or vendored imperatively</h4><p>One-off dependency? clap vendor downloads a pinned, SHA-256-verified copy of a single header or a whole release archive — extraction is safe against path traversal, --list inventories what you have,…</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-vendor-poster.jpg" aria-label="Vendoring the nlohmann/json release archive with hash verification" data-src="/assets/demo-vendor.mp4"></video></div>
<div class="card proof-card"><h4>Compiled libraries, zero configuration</h4><p>Some libraries are meant to be compiled, not just included — cJSON, SQLite, miniz. Declare their source files once and they build as part of your project: the pin is content-verified, the include…</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-compiled-deps-poster.jpg" aria-label="cJSON declared with compiled sources, synced and running with zero flags" data-src="/assets/demo-compiled-deps.mp4"></video></div>
<div class="card proof-card"><h4>CI in one flag</h4><p>clap init --ci scaffolds the project together with a cross-platform GitHub Actions workflow built on the setup-clap composite action — pinned versions, toolchain caching, no YAML archaeology on day…</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-init-ci-poster.jpg" aria-label="clap init --ci generating a cross-platform CI workflow" data-src="/assets/demo-init-ci.mp4"></video></div>
<div class="card proof-card"><h4>Windows is a first-class citizen</h4><p>Most "works everywhere" claims quietly mean "works everywhere except Windows, where you need Visual Studio first." CLAP needs nothing installed beyond Python — the same pinned Zig toolchain drives…</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/clap-windows-poster.jpg" aria-label="PowerShell on Windows Server: clap init, run, and a watch-mode live rebuild" data-src="/assets/clap-windows-demo.mp4"></video></div>
</div>
</section>

<section class="wrap">
<h2>Built for humans and agents</h2>
<div class="split">
<div>
<h3>Every command speaks JSON</h3>
<p>CI pipelines and AI coding agents get the same stable interface: <code>--json</code> on build, run, test, inspect, doctor, deps and coverage — structured diagnostics with file, line and column instead of scraped console text. The site serves a machine-readable summary at <a href="llms.txt">llms.txt</a> so agents can check capabilities before writing a single command.</p>
</div>
<pre markdown="0">$ clap build main.c --json
{
  "success": true,
  "output": "/home/demo/main",
  "diagnostics": [],
  "toolchain": {
    "name": "zig",
    "version": "0.17.1",
    "source": "private"
  },
  "timing": {"compile": 0.09, "total": 0.10}
}
$ clap doctor --json   # versions, paths,
                       # cache state — all structured</pre>
</div>
</section>

<section class="wrap">
<h2>Honest positioning</h2>
<p>CLAP is not a build system replacement and not a new language — it is a thin, predictable frontend over real compilers:</p>
<div class="tablewrap"><table>
<tr><th></th><th>CLAP</th><th>raw CMake</th><th>Meson / xmake</th></tr>
<tr><td>Windows compiler setup</td><td>pinned Zig downloaded and checksum-verified automatically</td><td>install MSVC/MinGW yourself</td><td>install a compiler yourself</td></tr>
<tr><td>Build language</td><td>none — compile files directly or drive existing CMake projects</td><td>CMake language</td><td>their own DSLs</td></tr>
<tr><td>First <code>hello</code> build</td><td><code>clap init hello && clap run</code></td><td>write CMakeLists, configure, build</td><td>write build file, setup, compile</td></tr>
<tr><td>Reproducible toolchain</td><td>pinned version plus SHA-256 verification in the user cache</td><td>system-dependent</td><td>system-dependent</td></tr>
<tr><td>IDE integration</td><td>VS Code extension, tasks, diagnostics, compile_commands.json</td><td>CMake tools extension</td><td>varies</td></tr>
</table></div>
<p>If you already have a working CMake or Meson setup, keep it — CLAP drives CMake projects rather than replacing them.</p>
</section>

<section class="wrap">
<h2>Install</h2>
<div class="tablewrap"><table>
<tr><th>Channel</th><th>Command</th><th>Status</th></tr>
<tr><td><strong>One-liner installer</strong></td><td><code>irm https://bratan-corp.github.io/clap/install.ps1 | iex</code> (Windows) · <code>curl -fsSL https://bratan-corp.github.io/clap/install.sh | sh</code> (Linux/macOS)</td><td>rustup-style — Windows brings its own Python, validated end-to-end in a sterile container</td></tr>
<tr><td>PyPI</td><td><code>pip install clap-compiler</code></td><td>published, validated on Windows/macOS/Linux</td></tr>
<tr><td>uv / pipx</td><td><code>uv tool install clap-compiler</code></td><td>same PyPI artifact, validated end to end</td></tr>
<tr><td>Scoop</td><td><code>scoop bucket add clap https://github.com/BRATAN-CORP/scoop-clap</code></td><td>published, validated end to end</td></tr>
<tr><td>Portable zip</td><td><code>clap-portable.zip</code> from releases</td><td>fully self-contained — no Python needed, validated on stripped-PATH Windows</td></tr>
<tr><td>VS Code</td><td><a href="https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler">CLAP Compiler extension</a></td><td>published on the Marketplace</td></tr>
<tr><td>Snap / winget / Chocolatey</td><td colspan="2">artifacts built and validated — store submission in progress</td></tr>
</table></div>
</section>

<section class="wrap">
<h2>Documentation</h2>
<div class="grid">
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="TUTORIAL.html">Tutorial</a></h3><p>Your first ten minutes: zero to a tested project — every command verified before it was written.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="COMMANDS.html">Command reference</a></h3><p>Every command, flag, template, profile, and dependency feature in one page.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="https://github.com/BRATAN-CORP/clap#readme">README</a></h3><p>The sixty-second introduction. <a href="https://github.com/BRATAN-CORP/clap/blob/main/README.ru.md">На русском</a>.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="CONFIGURATION.html">Configuration</a></h3><p>Every clap.toml key in one reference — unknown keys fail fast instead of being silently ignored.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="CROSS_COMPILATION.html">Cross-compilation</a></h3><p>Every target from one install — verified artifact shapes, static musl binaries, honest caveats.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="LIBRARY_RECIPES.html">Library recipes</a></h3><p>Copy-paste vendoring recipes for nlohmann/json, stb, cJSON and more — every one executed before documenting.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="TROUBLESHOOTING.html">Troubleshooting</a></h3><p>Real problems with real fixes — every entry reproduced before documenting.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="IDE_INTEGRATION.html">IDE integration</a></h3><p>Real clangd IntelliSense from your actual build flags — VS Code, neovim, CLion. No custom language server, just the standard compilation database.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="COVERAGE.html">Coverage</a></h3><p>HTML/JSON/Cobertura reports and CI threshold gates.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="PERFORMANCE.html">Performance</a></h3><p>Measured cold/no-op/incremental/parallel benchmark evidence.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="PLATFORM_VALIDATION.html">Platform validation</a></h3><p>Native Windows/macOS/Linux evidence, not assumptions.</p></div>
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="ROADMAP.html">Roadmap</a></h3><p>Where the project is heading, with completed milestones visible.</p></div>
</div>
</section>

<section class="wrap" id="benchmarks">
<h2 style="margin-bottom:8px">Measured, not promised</h2>
<p class="lede" style="margin-bottom:18px">Numbers from an ordinary Linux VM. Every one reproducible with the commands on this page.</p>
<div class="grid" style="margin-bottom:42px">
<div class="card"><h3>0.22s — hello world</h3><p>Cold compile+link of a fresh <code>clap init</code> scaffold, toolchain already cached. A no-change check costs 0.11s; object-cache rebuild 0.14s.</p></div>
<div class="card"><h3>~40s — one-time bootstrap</h3><p>First run on a clean machine: the pinned toolchain downloads, hash-verifies, extracts once. Everything after is offline-capable — watch it in the cold-start video above.</p></div>
<div class="card"><h3>18s — SQLite, 4.1s — Lua</h3><p>Real amalgamated C: sqlite3.c is ~250k lines in 18s cold; the whole Lua interpreter 4.1s. Dependency objects cache like everything else.</p></div>
<div class="card"><h3>The honest overhead: ~120ms</h3><p>CLAP is Python, so a trivial build pays ~120ms of fixed startup over invoking the compiler directly (60ms raw vs 180ms warm for a toy file). On anything real it is noise — 0.7% of the SQLite build. We measured it because you would.</p></div>
<div class="card"><h3>Same speed, any target</h3><p>Cross-compiling is codegen, not emulation — building for windows-x86_64 or aarch64-linux-musl costs the same as native. Foreign binaries only cost extra when you <em>run</em> them under qemu.</p></div>
</div>
</section>

<section class="wrap" id="faq">
<h2 style="margin-bottom:18px">Honest answers</h2>
<details class="faq"><summary>Is CLAP a compiler?</summary><p>No — CLAP is a compiler <em>frontend</em>. It downloads, verifies, and drives a private zig toolchain (zig cc/c++ — clang underneath) so you never install or configure anything. The compiler is real clang; the zero-setup part is CLAP.</p></details>
<details class="faq"><summary>What does "zero setup" literally mean?</summary><p>A machine with nothing but Python: <code>pip install clap-compiler</code>, write hello.c, <code>clap run hello.c</code>. On first use CLAP downloads the pinned toolchain into its own cache, hash-verified. No Visual Studio, no MinGW, no Xcode command line tools prompt, no PATH editing. The cold-start recording on this page is exactly that, cache provably absent.</p></details>
<details class="faq"><summary>Does it work offline?</summary><p>After the first toolchain download, yes — builds, tests, watch mode, cross-compilation all run offline. Downloading dependencies obviously needs the network once; afterwards the vendored tree is local and pinned.</p></details>
<details class="faq"><summary>Is this a package manager?</summary><p>No, and it does not pretend to be one. Libraries shipped as source archives (single-header libraries, amalgamations, cJSON-style small libs) vendor with hash pins and zero configuration. Libraries with real build systems of their own — curl, openssl — integrate through the honest path: pkg-config with <code>clap lock</code>/<code>clap deps</code>, or their own CMake build. The boundary is documented, not papered over.</p></details>
<details class="faq"><summary>Why not just use CMake + a system compiler?</summary><p>Because "install a system compiler" is exactly the step that eats the afternoon — on Windows especially. CLAP's bet: the toolchain should be a detail, not a quest. If you already have a working setup, CLAP still gives you one-command cross-compilation, hash-pinned dependencies, and the same build on every machine including CI.</p></details>
<details class="faq"><summary>What about my existing CMake project?</summary><p><code>clap cmake .</code> drives it with the private toolchain — no host cmake or ninja installation needed. Verified on real projects; see the recording above.</p></details>
<details class="faq"><summary>How fast is it?</summary><p>Full evidence in <a href="PERFORMANCE.html">the benchmark page</a>: no-op rebuilds in tens of milliseconds thanks to the ninja backend, parallel compilation, and an object cache with integrity self-healing. Numbers are measured, not estimated.</p></details>
<details class="faq"><summary>What is wrong with just <code>gcc main.c -o hello</code>?</summary><p>Nothing — if gcc is already on your machine, one file is genuinely that simple, and CLAP is not needed for it. Two honest buts. First: a fresh machine has no gcc — on Windows there never was one, and the usual answers (MSVC installer, MinGW mirrors, MSYS2) are afternoons, not minutes. Second: one file is where the real questions start, not where they end — the second file, the first test, the first library, the static binary for a server. CLAP exists for everything after <code>gcc main.c</code> stops being the whole story, and for the first hour before gcc exists at all.</p></details>
<details class="faq"><summary>I refuse to install Python for a C tool.</summary><p>Understandable — use the <a href="https://github.com/BRATAN-CORP/clap/releases">portable zip</a> from releases: self-contained, Python included, nothing to install system-wide, delete the folder to uninstall. Python is CLAP's delivery vehicle and glue, not a dependency you have to care about; the compiler itself is real clang and never touches Python at runtime.</p></details>
<details class="faq"><summary>Isn't <code>clap</code> already the Rust argument parser?</summary><p>Yes — the Rust crate came first and the collision is real. Here it is CLAP as in "C Like A Python", and the PyPI package and binary are <code>clap-compiler</code>/<code>clap</code> in a different ecosystem's namespace. If the project ever outgrows the joke, renaming is on the table — tracked in <a href="https://github.com/BRATAN-CORP/clap/issues/414">issue #414</a>.</p></details>
<details class="faq"><summary>Does it phone home or need accounts?</summary><p>No accounts, no telemetry, no activation. The only network traffic is the toolchain and library downloads you ask for, each pinned and hash-verified. <code>--offline</code> disables even that.</p></details>
<details class="faq"><summary>Is the toolchain safe?</summary><p>Every download is pinned to an exact version and verified against a SHA-256 that lives in the source tree. Object-cache entries are integrity-checked too — corruption self-heals by recompiling instead of failing opaquely.</p></details>
<details class="faq"><summary>Who verifies all these claims?</summary><p>Every feature ships with its verification: real recordings on this page (inspect the final frames), native Windows/macOS/Linux validation in <a href="PLATFORM_VALIDATION.html">platform validation</a>, and a test suite that runs in CI on all three operating systems. Where something doesn't work — cross-running a Windows binary on Linux, for example — the docs say so plainly.</p></details>
</section>

