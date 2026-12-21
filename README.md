# 👏 CLAP

<img src="https://raw.githubusercontent.com/BRATAN-CORP/clap/main/docs/public/assets/clap-icon-512.png" alt="CLAP icon" width="96">

**Compile and run C/C++ without installing a compiler.**

English | [Русский](https://github.com/BRATAN-CORP/clap/blob/main/README.ru.md)

[![CI](https://github.com/BRATAN-CORP/clap/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/BRATAN-CORP/clap/actions/workflows/test.yml)
[![PyPI](https://img.shields.io/pypi/v/clap-compiler.svg)](https://pypi.org/project/clap-compiler/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/BRATAN-CORP/clap/blob/main/LICENSE)
[![Site](https://img.shields.io/badge/site-demo%20videos%20%C2%B7%20docs-0d1117)](https://bratan-corp.github.io/clap/)

![CLAP quickstart — install, init, build, run](https://raw.githubusercontent.com/BRATAN-CORP/clap/main/docs/public/assets/demo-quickstart.gif)

One `pip install`, and `clap run main.c` just works — on a fresh Windows box, a bare Linux server, or a new Mac. CLAP downloads a pinned, checksum-verified clang toolchain into your user cache the first time you build, then gets out of the way. No Visual Studio installer, no MinGW mirrors, no `PATH` editing, no administrator anything.

And when the project grows past one file, it grows with you instead of forcing a build system on you: tests that run themselves, libraries added in one word, watch mode, cross-compilation, static binaries.

## 60 seconds

```bash
pip install clap-compiler
clap init hello
clap run hello
```

Or skip the project entirely — the arcade rolls itself up to your browser, zero files in your directory, korobeiniki included:

```bash
clap play tetris
```

Or the rustup-style one-liner — no Python needed on Windows, it brings its own:

```powershell
irm https://bratan-corp.github.io/clap/install.ps1 | iex   # Windows PowerShell
curl -fsSL https://bratan-corp.github.io/clap/install.sh | sh   # Linux/macOS
```

Alternatives: self-contained [portable zip](https://github.com/BRATAN-CORP/clap/releases), `scoop install clap/clap-compiler` ([bucket](https://github.com/BRATAN-CORP/scoop-clap)), and a [VS Code extension](https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler).

## What you get

- **Zero-setup toolchain** — real clang (via zig cc), pinned and SHA-256-verified, living in your user cache
- **`clap run` immediacy** — compile and run in one command; `--watch` rebuilds and restarts as you type
- **Tests out of the box** — doctest bootstraps itself: write `TEST_CASE`, run `clap test`, get filtered/parallel/JUnit runs
- **Libraries in one word** — `clap add sqlite` vendors it hash-pinned, compiled with zero flags — up to raylib, whose eight translation units build from source as part of your project; `clap add owner/repo` pins any GitHub repository at its exact HEAD commit; `clap update` refreshes both as upstreams move
- **Real project shapes** — `[[targets]]` in clap.toml builds the server, its client and their shared library in one command with topological inter-target linking; `core = { path = "../core" }` builds a sibling clap project in place and links it as a library, `{ git = ..., ref = ... }` pins versioned upstreams with reviewable resolutions in `clap.lock.json`
- **Adopts the real ecosystem, not just greenfield** — `clap init --adopt` reads the tree the way the tree reads itself: `configure.ac` probe vocabulary (`AC_CHECK_HEADERS`/`FUNCS`/`REPLACE_FUNCS`/`SEARCH_LIBS`, `PKG_CHECK_MODULES`, `AC_ARG_ENABLE`), the makefile's own source selection (automake `*_SOURCES` with correct `EXTRA_` semantics), platform-named units, pkg-config module gating. tmux 3.4 builds from a zero-edit adoption and runs real terminal sessions; redis 7.2.4 answers PING over real RESP. `[[check]]` probes run in parallel against the target toolchain, `[[configure]]` substitutes answers into config.h templates with restat honesty, probe-selected compat units compile exactly when the platform fails the probe — and `[features]` with `--features` carries the `--enable-foo` shape. `[project.platform.*] sources` selects translation units per target — ninja cross-builds to a windows exe that runs under wine. CMake trees translate natively — add_executable/add_library become [[targets]] with their link edges, no system cmake in the loop — proven end-to-end on the heavily-probed giants: curl answers real HTTP requests, bsdtar writes and reads real tar archives, libzmq links shared and static with exact host-truth platform probes, libjpeg-turbo's own tjunittest passes. Meson trees interpret natively too — the lexer, parser and evaluator run the real meson language with subproject composition, wrap fetching, gnome/wayland module codegen and compile-then-run generators: libwlroots-0.21.so archives at 9.1MB with the whole wayland compositor stack inside one tree, the wayfire compositor converts end-to-end (198 of 198 targets — the binary, every plugin, the nested wlroots/wayland/xkbcommon universe and the wf-json/yyjson cmake-bridged dependency), weston converts 159 of 159, wlroots 146 of 146, pipewire builds 723 of 725 targets, gtk's full composition converts 2332 of 2372 with every core library green (gtk-4 itself, both gdk backends, gsk, glib/gio/pango/harfbuzz/cairo/gstreamer-core inside one tree), and qemu's hybrid configure+meson tree converts the system-emulation universe (qemu-system-x86_64, qemu-img, qemu-io, qemu-nbd — keyval config-host synthesis included), cairo and fribidi convert byte-exact, dav1d converts 15/15 with its whole nasm-assembled simd layer linked (the cli executes), orc converts 38/38 with its compile-then-run orcc chain, libinput converts 41/41 first-try, libsoup converts 50/57 (the remainder is zig-host noise — zig ships no libFuzzer runtime)
- **Cross-compile as a non-event** — Windows `.exe` from Linux, dependency-free static musl binaries, WebAssembly both ways: wasm32-wasi modules that run in wasmtime, and `wasm32-freestanding` browser modules — `clap init game --template wasm-game` scaffolds a playable snake whose input, rules and rendering are all C, zero JavaScript game logic — and the family is a full arcade now — wasm-pong, wasm-breakout, wasm-tetris, wasm-invaders, wasm-asteroids, wasm-synth, wasm-simon, wasm-maze, wasm-racer, wasm-lander, wasm-dungeon, wasm-crossing, wasm-platform and wasm-shmup and wasm-plasma and wasm-missile and wasm-boulder and wasm-lightcycle and wasm-sokoban and wasm-qix and wasm-centipede ship the same contract, twenty-two machines in pure C; `clap dist` packs per-platform release archives + checksums in one command. And it is not a paper claim: all 83 portable pins in the curated registry compile-and-execute-verify for `x86_64-windows` from a Linux host under wine
- **Editor integration** — VS Code extension with native Test Explorer and F5 debugging; `compile_commands.json` written on every project build, dependency includes included — clangd/neovim/CLion understand the project with zero flags
- **Honest output** — human-readable by default, stable `--json` for scripts and agents

## Why not just `gcc main.c`?

Fair question — if gcc is already installed, one file genuinely is that simple, and you don't need CLAP for it. But a fresh machine has no gcc (Windows never shipped one), and one file is where the questions start, not where they end: the second file, the first test, the first library, the static binary for a server. CLAP is for everything after `gcc main.c` stops being the whole story. Already happy with your CMake/Meson setup? Keep it — `clap cmake .` drives existing CMake projects with the pinned toolchain.

![The browser arcade — vector asteroids in freestanding wasm, autopilot hunting](https://raw.githubusercontent.com/BRATAN-CORP/clap/main/docs/public/assets/demo-asteroids.gif)

![First build failure — the compiler error owns the screen](https://raw.githubusercontent.com/BRATAN-CORP/clap/main/docs/public/assets/demo-firstfail.gif)

## Documentation

- **[Tutorial](https://bratan-corp.github.io/clap/TUTORIAL.html)**: build your first program and add tests.
- **[Command reference](https://bratan-corp.github.io/clap/COMMANDS.html)**: commands, flags, templates and profiles.
- **[Documentation index](https://bratan-corp.github.io/clap/README.html)**: all guides and verification reports.
- **[Comparison](https://bratan-corp.github.io/clap/COMPARISON.html)**: when to use CLAP, GCC, CMake, Meson or xmake.
- **[Examples](https://github.com/BRATAN-CORP/clap/tree/main/examples)**: runnable projects from Hello World to a JSON command-line tool.
- **[Project site](https://bratan-corp.github.io/clap/)** · [Video gallery](https://bratan-corp.github.io/clap/DEMOS.html) · [Benchmarks](https://bratan-corp.github.io/clap/PERFORMANCE.html) · [Русская версия](https://bratan-corp.github.io/clap/ru/)
- **Guides:** [library recipes](https://bratan-corp.github.io/clap/LIBRARY_RECIPES.html) · [IDE integration](https://bratan-corp.github.io/clap/IDE_INTEGRATION.html) · [troubleshooting](https://bratan-corp.github.io/clap/TROUBLESHOOTING.html)

## Status

CI runs the unit suite on Linux. A separate smoke test installs a pinned CLAP release through the setup action and runs a C program on Windows, Linux and macOS. See [platform validation](https://bratan-corp.github.io/clap/PLATFORM_VALIDATION.html) for native results.

MIT licensed. To contribute, see [Development](https://bratan-corp.github.io/clap/COMMANDS.html#development).
