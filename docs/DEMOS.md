---
title: Proof page — every feature, recorded
description: Every CLAP feature as an unedited recording of a real run. No mockups — inspect the final frames.
---

# Proof on camera

Every claim CLAP makes is backed by an unedited recording of a real run — these are the same recordings embedded across the documentation, collected in one place. They lazy-load as you scroll; each poster frame is the real final frame of its recording. Nothing here is a mockup.

## First hour

The beginning-to-end experience on a machine that has nothing.

<div class="proof-grid">
<div class="card proof-card"><p>Install, init, build, run — the whole first minute in one take.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-quickstart-poster.jpg" aria-label="Install, init, build, run — the whole first minute in one take." data-src="/assets/demo-quickstart.mp4"></video></div>
<div class="card proof-card"><p>A machine with no compiler and a provably empty cache. One command fetches the pinned toolchain, verifies it, builds, runs.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-coldstart-poster.jpg" aria-label="A machine with no compiler and a provably empty cache. One command fetches the pinned toolchain, verifies it, builds, runs." data-src="/assets/demo-coldstart.mp4"></video></div>
<div class="card proof-card"><p>The first build failure: the compiler error owns the screen with the caret and the fix hint — then fixed, then running.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-firstfail-poster.jpg" aria-label="The first build failure: the compiler error owns the screen with the caret and the fix hint — then fixed, then running." data-src="/assets/demo-firstfail.mp4"></video></div>
<div class="card proof-card"><p>Watch mode: save the file and the program rebuilds and restarts by itself.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-watch-poster.jpg" aria-label="Watch mode: save the file and the program rebuilds and restarts by itself." data-src="/assets/demo-watch.mp4"></video></div>
</div>

## Libraries in one word

The dependency workflow, end to end.

<div class="proof-grid">
<div class="card proof-card"><p>clap add cjson — pinned, vendored, canonical include printed. Zero flags.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-add-poster.jpg" aria-label="clap add cjson — pinned, vendored, canonical include printed. Zero flags." data-src="/assets/demo-add.mp4"></video></div>
<div class="card proof-card"><p>clap search json filters eighty curated pins without leaving the terminal, then adds what it found.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-search-poster.jpg" aria-label="clap search json filters eighty curated pins without leaving the terminal, then adds what it found." data-src="/assets/demo-search.mp4"></video></div>
<div class="card proof-card"><p>The full lifecycle: add, build against, remove cleanly.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-lifecycle-poster.jpg" aria-label="The full lifecycle: add, build against, remove cleanly." data-src="/assets/demo-lifecycle.mp4"></video></div>
<div class="card proof-card"><p>clap sync reproduces the exact pinned tree on a fresh checkout — bit for bit.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-sync-poster.jpg" aria-label="clap sync reproduces the exact pinned tree on a fresh checkout — bit for bit." data-src="/assets/demo-sync.mp4"></video></div>
<div class="card proof-card"><p>clap update refreshes stale pins deliberately, never silently.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-update-poster.jpg" aria-label="clap update refreshes stale pins deliberately, never silently." data-src="/assets/demo-update.mp4"></video></div>
<div class="card proof-card"><p>Vendoring a library into the tree — the pin is re-verified before anything is written.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-vendor-poster.jpg" aria-label="Vendoring a library into the tree — the pin is re-verified before anything is written." data-src="/assets/demo-vendor.mp4"></video></div>
<div class="card proof-card"><p>Multi-source dependencies compile through the same zero-flag path.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-compiled-deps-poster.jpg" aria-label="Multi-source dependencies compile through the same zero-flag path." data-src="/assets/demo-compiled-deps.mp4"></video></div>
<div class="card proof-card"><p>clap add owner/repo pins any GitHub repository at its exact HEAD commit.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-shorthand-poster.jpg" aria-label="clap add owner/repo pins any GitHub repository at its exact HEAD commit." data-src="/assets/demo-shorthand.mp4"></video></div>
</div>

## Real software, embedded

Not toy libraries — actual runtimes and servers in a few lines of user code.

<div class="proof-grid">
<div class="card proof-card"><p>clap add quickjs vendors an entire ES2023 JavaScript engine; the embedded runtime evaluates the answer.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-quickjs-poster.jpg" aria-label="clap add quickjs vendors an entire ES2023 JavaScript engine; the embedded runtime evaluates the answer." data-src="/assets/demo-quickjs.mp4"></video></div>
<div class="card proof-card"><p>clap add termbox2 and thirty lines of C: a full-screen terminal UI, true color, zero setup.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-termui-poster.jpg" aria-label="clap add termbox2 and thirty lines of C: a full-screen terminal UI, true color, zero setup." data-src="/assets/demo-termui.mp4"></video></div>
<div class="card proof-card"><p>clap add lua vendors the whole Lua runtime — 32 sources plus twenty lines of C, one command, zero flags.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-luaembed-poster.jpg" aria-label="clap add lua vendors the whole Lua runtime — 32 sources plus twenty lines of C, one command, zero flags." data-src="/assets/demo-luaembed.mp4"></video></div>
<div class="card proof-card"><p>A web server in one dependency: mongoose vendored hash-pinned, curl gets a real answer.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-mongoose-poster.jpg" aria-label="A web server in one dependency: mongoose vendored hash-pinned, curl gets a real answer." data-src="/assets/demo-mongoose.mp4"></video></div>
<div class="card proof-card"><p>C++ server and client in one binary through cpp-httplib — the round-trip answers itself.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-cpphttplib-poster.jpg" aria-label="C++ server and client in one binary through cpp-httplib — the round-trip answers itself." data-src="/assets/demo-cpphttplib.mp4"></video></div>
<div class="card proof-card"><p>SQLite amalgamation — a quarter million lines of real C — vendored and queried.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-sqlite-poster.jpg" aria-label="SQLite amalgamation — a quarter million lines of real C — vendored and queried." data-src="/assets/demo-sqlite.mp4"></video></div>
<div class="card proof-card"><p>Zip archives written and read back through the single-file zip library.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-zip-poster.jpg" aria-label="Zip archives written and read back through the single-file zip library." data-src="/assets/demo-zip.mp4"></video></div>
</div>

## Adopting existing code

clap init --adopt writes only clap.toml around real codebases — nothing scaffolded over them.

<div class="proof-grid">
<div class="card proof-card"><p>Adopting the SQLite source tree itself.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-sqlite-adopt-poster.jpg" aria-label="Adopting the SQLite source tree itself." data-src="/assets/demo-sqlite-adopt.mp4"></video></div>
<div class="card proof-card"><p>Adopting the Lua interpreter tree — multiple mains resolved honestly.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-lua-adopt-poster.jpg" aria-label="Adopting the Lua interpreter tree — multiple mains resolved honestly." data-src="/assets/demo-lua-adopt.mp4"></video></div>
<div class="card proof-card"><p>Adopting LZ4.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-lz4-adopt-poster.jpg" aria-label="Adopting LZ4." data-src="/assets/demo-lz4-adopt.mp4"></video></div>
<div class="card proof-card"><p>Adopting zstd.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-zstd-adopt-poster.jpg" aria-label="Adopting zstd." data-src="/assets/demo-zstd-adopt.mp4"></video></div>
</div>

## Testing

Tests that run themselves, scoped correctly.

<div class="proof-grid">
<div class="card proof-card"><p>doctest cases discovered and run green.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-doctest-poster.jpg" aria-label="doctest cases discovered and run green." data-src="/assets/demo-doctest.mp4"></video></div>
<div class="card proof-card"><p>A red-green-refactor loop at watch-mode speed.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-tdd-poster.jpg" aria-label="A red-green-refactor loop at watch-mode speed." data-src="/assets/demo-tdd.mp4"></video></div>
<div class="card proof-card"><p>clap add doctest --dev — the framework never reaches production builds, proven from the config itself.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-devdeps-poster.jpg" aria-label="clap add doctest --dev — the framework never reaches production builds, proven from the config itself." data-src="/assets/demo-devdeps.mp4"></video></div>
<div class="card proof-card"><p>Coverage reports — HTML, JSON, Cobertura for CI gates.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-coverage-poster.jpg" aria-label="Coverage reports — HTML, JSON, Cobertura for CI gates." data-src="/assets/demo-coverage.mp4"></video></div>
<div class="card proof-card"><p>Sanitizers catching real undefined behavior.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-ubsan-poster.jpg" aria-label="Sanitizers catching real undefined behavior." data-src="/assets/demo-ubsan.mp4"></video></div>
</div>

## Every platform

Cross-compilation and release packing as flags, not projects.

<div class="proof-grid">
<div class="card proof-card"><p>A Windows .exe compiled from Linux in one flag.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-cross-poster.jpg" aria-label="A Windows .exe compiled from Linux in one flag." data-src="/assets/demo-cross.mp4"></video></div>
<div class="card proof-card"><p>Foreign-architecture binaries executed transparently under qemu.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-crossrun-poster.jpg" aria-label="Foreign-architecture binaries executed transparently under qemu." data-src="/assets/demo-crossrun.mp4"></video></div>
<div class="card proof-card"><p>The opengl-app template scaffolds a complete glfw + OpenGL window application — vendored dependencies, render loop, keyboard input — and cross-compiles it to a real Windows executable, zero setup.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-openglapp-poster.jpg" aria-label="The opengl-app template scaffolds a complete OpenGL window application and cross-compiles it to a real Windows executable." data-src="/assets/demo-openglapp.mp4"></video></div>
<div class="card proof-card"><p>The imgui-app template compiles the canonical desktop UI stack — glfw windowing, Dear ImGui core, both official backends — from vendored source in one scaffolded command.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-imguiapp-poster.jpg" aria-label="The imgui-app template compiles the canonical Dear ImGui desktop UI stack from vendored source in one command." data-src="/assets/demo-imguiapp.mp4"></video></div>
<div class="card proof-card"><p>Zero-setup Vulkan: clap add volk pins the meta-loader and the Khronos headers in one atomic edit — the driver loads at runtime, no SDK installation anywhere.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-volk-poster.jpg" aria-label="Zero-setup Vulkan: clap add volk pins the meta-loader and the Khronos headers in one atomic edit." data-src="/assets/demo-volk.mp4"></video></div>
<div class="card proof-card"><p>The raylib-game template compiles the entire game library from source — nine translation units — and cross-compiles the result to a real Windows executable with zero setup.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-raylib-poster.jpg" aria-label="The raylib-game template compiles the entire game library from source — nine translation units — and cross-compiles the result to a real Windows executable with zero setup." data-src="/assets/demo-raylib.mp4"></video></div>
<div class="card proof-card"><p>The game template scaffolds a real windowed sokol app — one command to a graphics project that cross-compiles to a Windows executable with zero setup.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-game-poster.jpg" aria-label="The game template scaffolds a real windowed sokol app — one command to a graphics project that cross-compiles to a Windows executable with zero setup." data-src="/assets/demo-game.mp4"></video></div>
<div class="card proof-card"><p>Windows PE binaries executed transparently under wine — build and smoke-test in one command.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-winecross-poster.jpg" aria-label="Windows PE binaries executed transparently under wine — build and smoke-test in one command." data-src="/assets/demo-winecross.mp4"></video></div>
<div class="card proof-card"><p>The deep static analyzer catches what compilers miss — a null dereference on one path, no runtime needed; zero extra installs, findings structured for CI.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-analyze-poster.jpg" aria-label="The static analyzer catches a null dereference without running the program" data-src="/assets/demo-analyze.mp4"></video></div>
<div class="card proof-card"><p>Sanitizers catch silent memory corruption — one flag turns silent garbage into a precise crash at the exact line.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-sanitize-poster.jpg" aria-label="Sanitizers catch silent memory corruption — one flag turns silent garbage into a precise crash at the exact line." data-src="/assets/demo-sanitize.mp4"></video></div>
<div class="card proof-card"><p>Dependency-free static musl binaries for servers.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-static-poster.jpg" aria-label="Dependency-free static musl binaries for servers." data-src="/assets/demo-static.mp4"></video></div>
<div class="card proof-card"><p>One command compiles C to WebAssembly and runs it in wasmtime.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-wasm-poster.jpg" aria-label="One command compiles C to WebAssembly and runs it in wasmtime." data-src="/assets/demo-wasm.mp4"></video></div>
<div class="card proof-card"><p>The wasm-game template scaffolds a complete browser game — input, rules, rendering all in C compiled to a few kilobytes of freestanding WebAssembly, zero JavaScript game logic.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-wasmgame-poster.jpg" aria-label="The wasm-game template scaffolds a complete browser game in C compiled to freestanding WebAssembly." data-src="/assets/demo-wasmgame.mp4"></video></div>
<div class="card proof-card"><p>Real gameplay in real Chromium: held arrow keys steer the snake through the wasm import contract — recorded, not asserted.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-wasmgame-play-poster.jpg" aria-label="Real gameplay in real Chromium: arrow keys steer the snake through the wasm import contract." data-src="/assets/demo-wasmgame-play.mp4"></video></div>
<div class="card proof-card"><p>Not a recording — the game itself, the exact artifact <code>clap init</code> scaffolds. Click it and play: arrows, swipe, or a gamepad; a tap restarts.</p><iframe class="tz-snake-frame" data-snake-src="/snake/index.html" title="Playable snake, compiled from pure C to WebAssembly by clap" loading="lazy" style="width:100%;max-width:480px;aspect-ratio:480/520;border:1px solid #1f4428;border-radius:10px;background:#0b0f0c;display:block"></iframe></div>
<div class="card proof-card"><p>The wasm-pong template: continuous fixed-point physics, paddle english, a beatable AI — and attract mode playing itself exactly like 1972, recorded live in Chromium.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-pong-poster.jpg" aria-label="Pong in freestanding WebAssembly playing itself in attract mode." data-src="/assets/demo-pong.mp4"></video></div>
<div class="card proof-card"><p>Juice as a teaching artifact: the snake plays itself in attract mode while the apple breathes on a pulse — game feel written in the same C, zero JavaScript.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-snakejuice-poster.jpg" aria-label="The snake playing itself in attract mode, apple pulsing." data-src="/assets/demo-snakejuice.mp4"></video></div>
<div class="card proof-card"><p>Browser-module testing: <code>clap test</code> compiles test_*.c into a test variant of the module and runs every exported test in real headless Chromium — the same contract the page plays through, zero installed runtimes.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-wasmtest-poster.jpg" aria-label="clap test runs wasm module tests in real headless Chromium." data-src="/assets/demo-wasmtest.mp4"></video></div>
<div class="card proof-card"><p>Multiple targets in one matrix build.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-matrix-poster.jpg" aria-label="Multiple targets in one matrix build." data-src="/assets/demo-matrix.mp4"></video></div>
<div class="card proof-card"><p>clap dist — per-platform release archives plus checksums in one command.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-dist-poster.jpg" aria-label="clap dist — per-platform release archives plus checksums in one command." data-src="/assets/demo-dist.mp4"></video></div>
<div class="card proof-card"><p>Native Windows, PowerShell: init, run, watch-mode live rebuild — no Visual Studio anywhere.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/clap-windows-poster.jpg" aria-label="Native Windows, PowerShell: init, run, watch-mode live rebuild — no Visual Studio anywhere." data-src="/assets/clap-windows-demo.mp4"></video></div>
</div>

## Tooling

Editors and CI.

<div class="proof-grid">
<div class="card proof-card"><p>The VS Code extension: project scaffolding, tests in the native Test Explorer.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-vscode-poster.png" aria-label="The VS Code extension: project scaffolding, tests in the native Test Explorer." data-src="/assets/demo-vscode.mp4"></video></div>
<div class="card proof-card"><p>clap init --ci scaffolds the project with a working cross-platform GitHub Actions workflow.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-init-ci-poster.jpg" aria-label="clap init --ci scaffolds the project with a working cross-platform GitHub Actions workflow." data-src="/assets/demo-init-ci.mp4"></video></div>
<div class="card proof-card"><p>clap cmake drives an existing CMake project with the private toolchain — no host cmake needed.</p><video class="lazy-video proof-video" muted loop playsinline preload="metadata" poster="/assets/demo-cmake-poster.jpg" aria-label="clap cmake drives an existing CMake project with the private toolchain — no host cmake needed." data-src="/assets/demo-cmake.mp4"></video></div>
</div>

