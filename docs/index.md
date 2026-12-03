---
layout: landing
title: CLAP — zero-setup C/C++ compiler frontend
description: Compile C and C++ on a clean machine with nothing but pip. No MinGW, no Visual Studio, no Xcode.
---

<div class="hero wrap">
<h1>Compile C/C++ with <em>nothing but pip</em></h1>
<p>No MinGW. No Visual Studio. No Xcode. CLAP bootstraps a pinned, hash-verified private toolchain and builds your code on a completely clean machine.</p>
<div class="install"><span class="p">$</span> pip install clap-compiler<br><span class="p">$</span> clap init hello && cd hello<br><span class="p">$</span> clap run<br><span class="c"># → Hello from CLAP</span></div>
<div><video class="demo" src="assets/clap-demo.mp4" autoplay muted loop playsinline poster="assets/clap-demo-poster.jpg"></video></div>
<div><a class="btn primary" href="https://github.com/BRATAN-CORP/clap#readme">Get started</a><a class="btn ghost" href="README.html">Documentation</a></div>
<p style="margin-top:22px"><a href="ru/" style="color:var(--dim);font-size:14px">Русская версия →</a></p>
</div>

<section class="wrap">
<h2>Everything a toolchain day-one needs</h2>
<div class="grid">
<div class="card"><h3>Zero setup</h3><p>A pinned, SHA-256-verified Zig-based toolchain lives in your user cache. No admin rights, no system pollution, reproducible everywhere.</p></div>
<div class="card"><h3>Real C and C++</h3><p>Not a toy language, not a subset — actual C/C++ through a production compiler, including mixed C/C++ projects linked correctly.</p></div>
<div class="card"><h3>Cross-compile out of the box</h3><p>Build Windows .exe, Linux ARM64, or macOS binaries from any host with one flag. Validated by real artifact inspection.</p></div>
<div class="card"><h3>Tests with real assertions</h3><p>doctest bootstraps itself pinned and verified — write TEST_CASE/CHECK with zero package hunting. Parallel execution, JUnit XML, fail-fast.</p></div>
<div class="card"><h3>Compiler-instrumented coverage</h3><p>gcov/llvm-cov coverage with Cobertura XML, HTML and JSON summaries, and hard CI thresholds — real compiler instrumentation, one flag, no plugins.</p></div>
<div class="card"><h3>UBSan zero-setup</h3><p><code>--sanitize undefined</code> works out of the box with the pinned toolchain — undefined behaviour crashes with a precise diagnostic instead of silently corrupting results.</p></div>
<div class="card"><h3>Matrix builds</h3><p>One command, every target: repeat <code>--profile</code> and ship Windows, macOS, and Linux binaries from a single build invocation.</p></div>
<div class="card"><h3>Watch mode</h3><p><code>clap run --watch</code> rebuilds and restarts on every save — including killing a still-running program's process tree.</p></div>
<div class="card"><h3>VS Code integration</h3><p>Published extension: one-click build/run/test, compiler diagnostics as you type, debugger launch configs, walkthrough onboarding.</p></div>
<div class="card"><h3>CMake projects too</h3><p>Real CMake/Ninja backend when your project outgrows single files — with the same zero-setup toolchain underneath.</p></div>
<div class="card"><h3>Agent-friendly</h3><p>Stable <code>--json</code> output on every command, designed for CI pipelines and AI coding agents alike.</p></div>
<div class="card"><h3>Reproducible dependencies</h3><p><code>clap lock</code> pins pkg-config versions and flags into <code>clap.lock.json</code>; <code>clap vendor URL --sha256</code> fetches hash-verified single-header libraries. Builds fail loudly on drift.</p></div>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Zero setup means zero setup</h3>
<p>No compiler installed, empty cache, fresh machine. One command downloads the pinned, SHA-256-verified toolchain into the user cache — no admin rights, no Visual Studio, no MinGW hunting — then builds and runs. Every machine, every time, the same compiler.</p>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-coldstart-poster.jpg" aria-label="Cold start: clap downloads its own toolchain and runs a C program on an empty machine" data-src="assets/demo-coldstart.mp4"></video>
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
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-watch-poster.jpg" aria-label="CLAP watch mode rebuilding on file change" data-src="assets/demo-watch.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-doctest-poster.jpg" aria-label="doctest assertions running with zero setup" data-src="assets/demo-doctest.mp4"></video>
<div>
<h3>Real test assertions, zero hunting</h3>
<p>Include <code>&lt;doctest/doctest.h&gt;</code> and it just compiles — the pinned, hash-verified single header bootstraps itself into the cache on first use.</p>
<pre markdown="0">[doctest] test cases: 2 | <span class="k">2 passed</span> | 0 failed
[doctest] Status: <span class="k">SUCCESS!</span></pre>
</div>
</div>
</section>

<section class="wrap">
<div class="split">
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/vscode-demo-poster.jpg" aria-label="CLAP VS Code extension demo" data-src="assets/vscode-demo.mp4"></video>
<div>
<h3>Your editor, already set up</h3>
<p>The VS Code extension builds and runs with one click, streams output into the integrated terminal, surfaces real compiler diagnostics in Problems, and discovers tests in the native Test Explorer — no launch.json or tasks.json surgery. And when you do want those files, <code>clap vscode</code> generates them merge-safely, debugger configurations included.</p>
</div>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Coverage that CI understands</h3><p>One flag produces a Cobertura <code>coverage.xml</code> for CI ingestion, a self-contained HTML summary, and machine-checkable thresholds — real compiler instrumentation, not an approximation.</p>
<pre markdown="0">$ clap test test_math.c --system --coverage \
    --coverage-report coverage
<span class="k">Status: SUCCESS</span>
Line coverage:   87.50% (7/8)
Branch coverage: 50.00% (2/4)</pre>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-coverage-poster.jpg" aria-label="Coverage report generation with gcov" data-src="assets/demo-coverage.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-ubsan-poster.jpg" aria-label="Undefined behaviour caught at runtime with one flag" data-src="assets/demo-ubsan.mp4"></video>
<div>
<h3>Undefined behaviour, caught</h3>
<p>A release build prints garbage and moves on. The same binary built with <code>--sanitize undefined</code> aborts on the exact line — and even plain debug builds trap UB out of the box, because the pinned toolchain ships its own runtime. No package hunting, ever.</p>
<pre markdown="0">$ clap run ub.c --profile release
value: 1751155880  <span style="color:#e06c75">← garbage, silently</span>

$ clap run ub.c --profile release --sanitize undefined
<span style="color:#e06c75">panic: index out of bounds</span>
ub.c:5: printf("value: %d\n", values[index]);</pre>
</div>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>One host, every target</h3>
<p>Cross-compilation profiles turn any machine into a build box for the others — verified end to end on real PE, ELF, and Mach-O artifacts. <code>clap targets</code> lists every preset.</p>
<pre markdown="0">$ clap build main.c --profile windows-x86_64
$ file main-windows-x86_64.exe
<span class="k">PE32+ executable (console) x86-64</span></pre>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-cross-poster.jpg" aria-label="Cross-compiling Windows and macOS binaries from Linux" data-src="assets/demo-cross.mp4"></video>
</div>

</section>

<section class="wrap">
<div class="split">
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-static-poster.jpg" aria-label="Building a fully static Linux binary with the musl profile" data-src="assets/demo-static.mp4"></video>
<div>
<h3>Static Linux binaries, one command</h3>
<p>The musl profiles produce executables with zero runtime dependencies — no glibc version roulette, no container base-image gymnastics. Build on any host, copy the single file, run it on any Linux of the same architecture. Verified: the binary above is <code>statically linked</code>, <code>ldd</code> wants nothing, and it runs.</p>
<pre markdown="0">$ clap build main.c --profile linux-x86_64-musl -o app
$ ldd app
<span class="k">not a dynamic executable</span></pre>
<p class="dim"><a href="CROSS_COMPILATION.html">Cross-compilation guide →</a></p>
</div>
</div>

</section>

<section class="wrap">
<div class="split">
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-wasm-poster.jpg" aria-label="C compiled to WebAssembly with the wasm32-wasi target and running in Node.js" data-src="assets/demo-wasm.mp4"></video>
<div>
<h3>C to WebAssembly, same one command</h3>
<p><code>--target</code> accepts any zig triple — including <code>wasm32-wasi</code>. The pinned toolchain already carries everything needed: one command turns C into a real wasm module that runs in Node.js, wasmtime, or the browser edge. No emscripten SDK, no docker image, no activation scripts.</p>
<pre markdown="0">$ clap build main.c --target wasm32-wasi -o fib.wasm
<span class="k">Built fib.wasm with zig (private)</span>
$ node run.js
<span class="k">fib(20) = 6765</span></pre>
</div>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Your CMake project, zero host tooling</h3>
<p>Already have a CMake project? Keep it — CLAP drives it with the real CMake/Ninja backend, except the cmake, ninja <em>and compiler</em> are all pinned and provisioned by CLAP itself. A machine with no Visual Studio, no MinGW, no cmake installed builds your existing project on first contact.</p>
<pre markdown="0">$ clap cmake .
<span class="k">Built CMake project in …/build with zig (private)</span>
$ clap test
<span class="k">Tests passed in …/build</span></pre>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-cmake-poster.jpg" aria-label="An existing CMake project building and testing through the CLAP-provisioned pinned toolchain" data-src="assets/demo-cmake.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Cross-compile becomes cross-run</h3>
<p>On a Linux host with qemu-user, foreign-architecture binaries don&rsquo;t just build — they <em>execute</em>. The clip below is an x86_64 machine running a freshly built aarch64 static binary through plain <code>clap run</code>: transparent binfmt or qemu invocation, no extra flags, no manual emulation setup.</p>
<pre markdown="0">$ uname -m
<span class="k">x86_64</span>
$ clap run main.c --profile linux-arm64-musl
<span class="k">hello from an aarch64 binary</span></pre>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-crossrun-poster.jpg" aria-label="An aarch64 Linux binary executing on an x86_64 host through qemu-user" data-src="assets/demo-crossrun.mp4"></video>
</div>

</section>

<section class="wrap">
<div class="split">
<div>
<h3>Every target, one command</h3>
<p>Repeat <code>--profile</code> and CLAP matrix-builds each target in a single invocation — release engineering for a multi-platform binary without a CI matrix just to produce artifacts.</p>
<pre markdown="0">$ clap build main.c \
    --profile windows-x86_64 \
    --profile macos-arm64 \
    --profile linux-arm64
<span class="k">Built main-windows-x86_64.exe</span>
<span class="k">Built main-macos-arm64</span>
<span class="k">Built main-linux-arm64</span></pre>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-matrix-poster.jpg" aria-label="Matrix build producing Windows, macOS, and Linux binaries in one command" data-src="assets/demo-matrix.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>It compiles real software</h3>
<p>No porting, no build-system files: the SQLite amalgamation — about 260,000 lines in one translation unit — builds in eighteen seconds on a modest VM and answers SQL. Lua 5.4 builds in four. Same command, any host OS.</p>
<pre markdown="0">$ clap build sqlite3.c shell.c -o sqlite3 --profile release
<span class="k">Built ./sqlite3 with zig (private)</span>
$ echo 'SELECT 40+2;' | ./sqlite3
<span class="k">42</span></pre>
<p class="dim"><a href="REAL_WORLD_BUILDS.html">Real-world build notes →</a></p>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-sqlite-poster.jpg" aria-label="SQLite compiled with one clap command and answering a SQL query" data-src="assets/demo-sqlite.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-sync-poster.jpg" aria-label="Declared dependencies synced and compiled with zero flags" data-src="assets/demo-sync.mp4"></video>
<div>
<h3>Dependencies, declared once</h3>
<p>Pin a library in <code>clap.toml</code> and <code>clap sync</code> reproduces it anywhere — SHA-256-verified before a single byte is written. Builds add the include root automatically: no flags, no package manager, no drift.</p>
<pre markdown="0">[dependencies.doctest]
url = "https://…/doctest.h"
sha256 = "44faa038…"

$ clap sync
<span class="k">dependencies are in sync with clap.toml</span>
$ clap run
<span class="k">test cases: 1 | 1 passed — zero flags</span></pre>
<p class="dim"><a href="LIBRARY_RECIPES.html">Library recipes →</a></p>
</div>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>…or vendored imperatively</h3>
<p>One-off dependency? <code>clap vendor</code> downloads a pinned, SHA-256-verified copy of a single header or a whole release archive — extraction is safe against path traversal, <code>--list</code> inventories what you have, <code>--force</code> upgrades a pin with verify-before-write.</p>
<pre markdown="0">$ clap vendor .../json.tar.xz --sha256 d6c65…
<span class="k">vendored 53 files, sha256 verified</span>
$ clap vendor --list
<span class="k">vendor/json (53 files, sha256 d6c65…) from https://…</span></pre>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-vendor-poster.jpg" aria-label="Vendoring the nlohmann/json release archive with hash verification" data-src="assets/demo-vendor.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Add a library in one word</h3>
<p>Adopting existing code? <code>clap init --adopt</code> writes only <code>clap.toml</code> around your sources — nothing is scaffolded over them. Then one word adds a library: eight curated pins ship in the CLI itself — <code>doctest</code>, <code>cjson</code>, <code>sqlite</code>, <code>nlohmann-json</code>, <code>argparse</code>, <code>stb-image</code>, <code>stb-image-write</code>, <code>miniaudio</code> (bare <code>clap add</code> lists them), every download re-verified against the pin before anything is written. No URL hunting, no hash copying, no flags.</p>
<pre markdown="0">$ clap init --adopt .
$ clap add cjson
$ clap run
<span class="k">{"answer":42}</span></pre>
<p class="dim"><a href="CONFIGURATION.html#dependencies">The dependency model →</a></p>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-lifecycle-poster.jpg" aria-label="Full dependency lifecycle: clap add lists the registry, cjson pinned and built zero-flag, then removed cleanly" data-src="assets/demo-lifecycle.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Compiled libraries, zero configuration</h3>
<p>Some libraries are meant to be <em>compiled</em>, not just included — cJSON, SQLite, miniz. Declare their source files once and they build as part of your project: the pin is content-verified, the include path is automatic, <code>sqlite3.c</code> compiles in the same zig invocation as your own sources. No submodules, no ExternalProject, no nested build systems.</p>
<pre markdown="0">[dependencies.cjson]
url = "https://…/v1.7.18.tar.gz"
sha256 = "3aa80684…"
sources = ["cJSON.c"]

$ clap sync && clap run
<span class="k">{"answer":42}</span></pre>
<p class="dim"><a href="LIBRARY_RECIPES.html#sqlite--the-extreme-case-as-a-declared-dependency">SQLite as a dependency →</a></p>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-compiled-deps-poster.jpg" aria-label="cJSON declared with compiled sources, synced and running with zero flags" data-src="assets/demo-compiled-deps.mp4"></video>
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
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-firstfail-poster.jpg" aria-label="first build failure: clean error output, then fixed and running" data-src="assets/demo-firstfail.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>CI in one flag</h3>
<p><code>clap init --ci</code> scaffolds the project together with a cross-platform GitHub Actions workflow built on the <code>setup-clap</code> composite action — pinned versions, toolchain caching, no YAML archaeology on day one.</p>
<pre markdown="0">$ clap init --template doctest --ci myapp
$ cat myapp/.github/workflows/ci.yml
<span class="k">uses: BRATAN-CORP/clap/.github/actions/setup-clap@v…
runs-on: [ubuntu, windows, macos]</span>
$ cd myapp && clap run test_math.cpp
<span class="k">test cases: 2 | 2 passed</span></pre>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-init-ci-poster.jpg" aria-label="clap init --ci generating a cross-platform CI workflow" data-src="assets/demo-init-ci.mp4"></video>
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
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/demo-vscode-poster.png" aria-label="VS Code extension: project creation from the palette, doctest cases in the native Test Explorer, all green" data-src="assets/demo-vscode.mp4"></video>
</div>
</section>

<section class="wrap">
<div class="split">
<div>
<h3>Windows is a first-class citizen</h3>
<p>Most "works everywhere" claims quietly mean "works everywhere except Windows, where you need Visual Studio first." CLAP needs nothing installed beyond Python — the same pinned Zig toolchain drives MSVC-compatible compilation on every host. This recording is a real PowerShell window on Windows Server 2022: install, init, run, and a live watch rebuild with zero setup.</p>
<pre markdown="0">PS&gt; clap run
<span class="k">Hello from CLAP</span></pre>
<p class="dim">Recorded on Windows Server 2022, clap 0.48.1 from PyPI, no Visual Studio, no MinGW, no MSYS2.</p>
</div>
<video class="lazy-video" muted loop playsinline preload="metadata" poster="assets/clap-windows-poster.jpg" aria-label="PowerShell on Windows Server: clap init, run, and a watch-mode live rebuild" data-src="assets/clap-windows-demo.mp4"></video>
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
<tr><td>PyPI</td><td><code>pip install clap-compiler</code></td><td>published, validated on Windows/macOS/Linux</td></tr>
<tr><td>uv / pipx</td><td><code>uv tool install clap-compiler</code></td><td>same PyPI artifact, validated end to end</td></tr>
<tr><td>Scoop</td><td><code>scoop bucket add clap https://github.com/BRATAN-CORP/scoop-clap</code></td><td>published, validated end to end</td></tr>
<tr><td>Portable zip</td><td><code>clap-portable.zip</code> from releases</td><td>fully self-contained — no Python needed, validated on stripped-PATH Windows</td></tr>
<tr><td>VS Code</td><td><a href="https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler">CLAP Compiler extension</a></td><td>published on the Marketplace</td></tr>
<tr><td>Snap / winget / Chocolatey</td><td colspan="2">artifacts built and validated — store submission in progress</td></tr>
</table></div>
</section>

<section class="wrap">
<h2>Questions people actually ask</h2>
<div class="grid">
<div class="card"><h3>Is CLAP a compiler?</h3><p>No. It is a frontend that bootstraps and drives a real production compiler — a pinned Zig/Clang toolchain, SHA-256-verified on download. Your code is compiled by Clang, not interpreted or translated.</p></div>
<div class="card"><h3>Does it phone home or need accounts?</h3><p>No accounts, no telemetry, no activation. The only network traffic is the toolchain and library downloads you ask for, each pinned and hash-verified. <code>--offline</code> disables even that.</p></div>
<div class="card"><h3>What if I already use CMake?</h3><p>Keep it. CLAP drives existing CMake projects with the same zero-setup toolchain — <code>clap cmake .</code> configures, builds, tests. CLAP replaces the toolchain setup pain, not your build files.</p></div>
<div class="card"><h3>Is the toolchain safe?</h3><p>Every download is pinned to an exact version and verified against a SHA-256 that lives in the source tree. Object-cache entries are integrity-checked too — corruption self-heals by recompiling instead of failing opaquely.</p></div>
<div class="card"><h3>Does it work offline?</h3><p>Once the toolchain is cached, yes — fully. First use needs one download per machine. Corporate mirrors: point the cache at a pre-populated directory.</p></div>
<div class="card"><h3>Why not just install gcc?</h3><p>On Linux you can (<code>--system</code> uses it). On Windows "just install a compiler" is exactly the afternoon CLAP deletes — no MinGW mirrors, no Visual Studio gigabytes, no PATH surgery, same compiler on every machine.</p></div>
</div>
</section>

<section class="wrap">
<h2>Documentation</h2>
<div class="grid">
<div class="card"><h3><a style="color:var(--text);text-decoration:none" href="https://github.com/BRATAN-CORP/clap#readme">README</a></h3><p>Full guide, examples, project configuration. <a href="https://github.com/BRATAN-CORP/clap/blob/main/README.ru.md">На русском</a>.</p></div>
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
<details class="faq"><summary>Who verifies all these claims?</summary><p>Every feature ships with its verification: real recordings on this page (inspect the final frames), native Windows/macOS/Linux validation in <a href="PLATFORM_VALIDATION.html">platform validation</a>, and a test suite that runs in CI on all three operating systems. Where something doesn't work — cross-running a Windows binary on Linux, for example — the docs say so plainly.</p></details>
</section>

<script>
// Progressive enhancement: below-fold demo videos only download when near the viewport.
// Without JS the posters still render and the page is fully readable.
(function () {
  var videos = document.querySelectorAll("video[data-src]");
  if (!videos.length || !("IntersectionObserver" in window)) {
    videos.forEach(function (v) { v.src = v.dataset.src; v.autoplay = true; });
    return;
  }
  var observer = new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      if (!entry.isIntersecting) return;
      var v = entry.target;
      v.src = v.dataset.src;
      v.autoplay = true;
      v.muted = true;
      v.play().catch(function () {});
      observer.unobserve(v);
    });
  }, { rootMargin: "400px" });
  videos.forEach(function (v) { observer.observe(v); });
})();

// Click-to-copy on every pre block — install commands should be one click.
document.querySelectorAll("pre").forEach(function (pre) {
  if (pre.querySelector(".copy-btn")) return;
  var btn = document.createElement("button");
  btn.className = "copy-btn";
  btn.type = "button";
  btn.textContent = "copy";
  btn.addEventListener("click", function () {
    var clone = pre.cloneNode(true); var b = clone.querySelector(".copy-btn"); if (b) b.remove(); var text = clone.innerText;
    var done = function () {
      btn.textContent = "copied";
      btn.classList.add("copied");
      setTimeout(function () { btn.textContent = "copy"; btn.classList.remove("copied"); }, 1400);
    };
    var legacy = function () {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand("copy"); done(); } catch (e) {}
      ta.remove();
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, legacy);
    } else {
      legacy();
    }
  });
  pre.appendChild(btn);
});
</script>
