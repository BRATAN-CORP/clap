# I got tired of "install MinGW first" — so C/C++ now builds with nothing but pip

Editorial draft for dev.to. Prepared with AI assistance. Review the text and every example by hand before publishing under your name.

---

## The ritual everyone knows

Ask anyone what it takes to compile a hello-world in C++ on a clean machine. Windows: install Visual Studio (gigabytes) or MinGW (pick the right build, edit PATH, pray). macOS: Xcode command line tools, license prompt, waiting. Linux is easier, but "no compiler found" is still the standard first experience.

The compiler is infrastructure tax you pay before writing a single line. CLAP removes the tax entirely:

```
pip install clap-compiler
clap init hello && cd hello
clap run
# → Hello from CLAP
```

On a machine with no compiler at all. No admin rights. No PATH editing.

## How

CLAP is not a compiler — it's an honest frontend. Underneath is real clang (via zig cc, which is clang with cross-compilation built in). The difference is delivery: CLAP downloads a pinned toolchain into your user cache, SHA-256-verified, and never touches your system. First run downloads; every run after starts instantly. After the first download, everything works offline except dependency fetching.

Verified in a sterile docker container (ubuntu:24.04, nothing but python3+pip): pip install, clap init hello, clap run — 36 to 42 seconds to Hello across repeated sterile runs, almost all of it the toolchain download, narrated by honest heartbeat messages instead of hanging silence. Warm runs after that are fractions of a second.

This is not a toy wrapper: real C and C++, mixed projects, CMake projects, tests, coverage, sanitizers.

## Dependencies without the pain

The part I'm most happy about landed in 0.55.0. Say you have a main.c using cJSON. Before: find the release URL, download, verify the hash, extract, wire include paths, remember to compile cJSON.c itself. Now:

```
clap init --adopt .    # existing sources? adopted as-is
clap add cjson         # one word — pinned and vendored
clap run
# → {"answer":42}
```

`clap add cjson` isn't network magic: the CLI ships a registry of hash-verified pins — over seventy libraries as of publication (doctest/greatest/utest for tests, cjson/parson/yyjson for JSON, fmt and quickjs, sqlite, flecs, cpp-httplib and mongoose, monocypher and mbedtls, lz4/zstd, the useful stb family, cglm and HandmadeMath, cgltf, nuklear, sokol and more). Every pin was verified against the real download before inclusion, downloads are re-verified at add time, and after adding, clap prints the exact `#include` line for the real vendored layout — no guessing whether it's cJSON.h or json.hpp. The registry is a convenience, never a trust root. For anything else, `clap add <https-url>` computes the hash itself. And there is a middle ground now: `clap add owner/repo` understands GitHub shorthand — it resolves the repository HEAD through `git ls-remote` (no API rate limits) and pins the tarball of exactly that commit, so the pin is reproducible forever. If the vendored tree ships compilable `.c` files the pin does not cover, clap prints the exact `sources = [...]` line to write into the dependency block. And so the registry is visible without reading source — there is `clap search json` / `clap search audio`: categories, honest descriptions and platform caveats, all without leaving the terminal. And `clap update` does not abandon those pins either: it re-resolves the upstream HEAD, reports repositories that moved ahead, and `--apply` re-pins to the latest commit.

The verification story deserves its own paragraph, because it's the best part. A pin is not "downloaded once, hash matched". `scripts/verify_registry.py` exercises every library end to end by semantic contract: fresh project, `clap add`, and a program that uses the library for real. sqlite runs CREATE+INSERT+SELECT in memory and reads the answer back. qoi encodes pixels and decodes them bit-for-bit. stb-image decodes a real embedded PNG and checks pixel values. cjson parses, tiny-regex matches, cglm computes, uthash round-trips. A bare include would prove nothing — this proves everything. And the punchline: this verification is part of the release gate. A broken pin can never ride a release — the pipeline simply won't pass. The verifier's very first full sweep caught a lie in my own registry: stb_vorbis has no `STB_VORBIS_IMPLEMENTATION` macro (unlike the rest of the stb family), and the description sent users hunting for it. It now states the real contract.

Then the gate did something better — it caught me on a live release. I had added a tinycthread pin: green locally, verifier green, thread semantics exercised for real. The release-time run on the CI runner went red: on systems with current glibc development headers the library collides with the system's own once_flag machinery. My machine simply lacked the multiarch glibc bits, so the local "verification" was a green lie. The conflict turned out structural, upstream unmaintained, no define workaround — so the pin was honestly removed that same evening and a hotfix shipped within the hour. A pin that breaks on the most common platform has no business in the registry. That is the difference between "we have CI" and "CI actually protects users": the gate cost me a pin, and that is the best price it could have exacted.

Compiled libraries (cjson, sqlite) link with zero flags: their `.c` files compile in the same compiler invocation as yours. And then I went for the most deployed database in the world: the SQLite 3.51.1 amalgamation is 265,908 lines of C in a single translation unit plus a shell. `clap init --adopt .` found both sources on its own, `clap build` compiled the entire database in about seven seconds of debug compilation — no configure, no Makefile, no Tcl — and the shell answered real SQL: version 3.51.1, insert-then-select arithmetic. Both verifications are documented in REAL_WORLD_BUILDS.md with verbatim commands and output. Third proof, the most telling one: lz4 — the canonical real-world C shape, library in `lib/`, CLI in `programs/`, glued by a makefile passing `-Ilib`. Adoption now recurses the tree (skipping tests/examples/bench — not part of the artifact), resolves every quoted include against the tree's headers, and writes `includes = ["lib"]` on its own. lz4 1.10.0 with zero edits: 12 sources, zig build, the binary compresses 346 KB into 123 KB and roundtrips byte-identical. Nobody read the Makefile for you — the structure is derived from the code itself. Then zstd — the honesty check: hand-written x86-64 assembly in the tree (the Huffman decoder) plus a zlibWrapper directory that wraps *external* zlib by design. Assembly sources became first-class and adoption finds them on its own; the wrapper takes one honest line — `exclude_sources = ["zlibWrapper/*.c"]` — because zlib is not in the tree and should not be. zstd 1.5.7 builds with zig, compresses 898 KiB into 193 KiB, roundtrips byte-identical, real Zstandard banner. The boundary matters: zero-config does not mean guessing optional integration shims — it means never reading somebody else's Makefile.

## The shortest path to graphics: one command to a windowed app

A separate story worth trying even if you already have a compiler: `clap init mygame --template game` scaffolds a real windowed graphics application on sokol — a window, an animated render loop, the pin already wired into clap.toml with all its defines and system library links. `clap sync && clap run` and a window opens. And `clap build --profile windows-x86_64` cross-compiles the same project into a Windows executable with zero additional setup — the mingw headers and d3d11 import libraries ride inside the toolchain. Not a compile-only promise: the windowed render loop was execution-verified on both platform families (GL natively, D3D11 through wine), evidence in PLATFORM_VALIDATION. The first external feature request in the project tracker was exactly sokol — the story closed from issue to template in one week. And the registry has since proven it carries more than single headers: `clap add raylib` compiles the entire game library — eight translation units including the bundled glfw — from source with zero flags, verified executing on native and Windows-cross alike; `--template raylib-game` scaffolds not a screensaver but a playable paddle game in one command — arrows move the paddle, hit position steers the bounce, lives and restart included. Then graphics stopped being the exception altogether: `clap add glfw` compiles the windowing library's real per-platform backends (win32 and X11 are disjoint translation units — the pin model learned `windows:`/`linux:` source prefixes), `--template opengl-app` scaffolds a rotating OpenGL 3.3 core-profile shader triangle **with no loader library at all** — the entry points resolve through glfwGetProcAddress, which is literally what glfw exists for — and `--template imgui-app` raises the canonical Dear ImGui desktop stack in one command. And Vulkan — historically the most painful install story in graphics — has no SDK and no link-time libvulkan anywhere: `clap add volk` pins the runtime meta-loader plus the official Khronos headers in the same atomic edit, because the pin knows it cannot compile without them. The contract binary executed against a real Vulkan driver natively and as a PE32+ under wine. Metal stays honestly impossible — licensing, not engineering: the Apple SDK can neither be redistributed nor downloaded without an Apple account, so every graphics pin is annotated linux+windows and the generated CI excludes macOS instead of failing out of the box.

## Cross-compile becomes cross-run

zig cc cross-compiles out of the box, and CLAP hands it to you as one flag:

```
clap build main.c --profile windows-x86_64    # real PE32+ exe
clap build main.c --profile linux-arm64-musl  # fully static ELF
```

The musl profiles produce binaries with literally zero dependencies — copy the file to any Linux of the same architecture and it runs. Validated on real Windows and macOS machines.

On Linux with qemu-user installed, foreign architectures actually execute: build an aarch64 binary on x86_64 and see its output immediately. Honest caveats included: you can't run a Windows binary on Linux, and CLAP says so instead of pretending.

Bonus: WebAssembly is a first-class target, not an experiment. `--profile wasm` builds your C into a real wasm32-wasi module — and with wasmtime installed, `clap run --profile wasm` executes it transparently, the same contract qemu-user provides for foreign architectures: compile and run in one command. This is not a compile-only promise: sqlite ran a full SQL roundtrip inside a wasmtime-executed module, and scaffolded greatest tests pass through `clap test --profile wasm` — a complete TDD loop in WebAssembly with zero setup. The honest boundaries are built in too — and they are verified by execution, not compilation: registry contracts encode correctness in their exit codes, and the sweep actually runs them on every target family — 84/84 native, 80/84 musl on both architectures (all four exceptions are the windowing/Vulkan pins, for which static linking is impossible by their very nature), 82/82 windows under wine. Under wasm, 60 of 61 compatible libraries execute — and the sixty-first is a story of its own: tinydir compiled for wasm without a single error, but its directory iteration silently broke in the WASI runtime. Compile-verify could not see that for months; the first execution run caught it, and the pin now refuses honestly before the build, with the reason named. `clap search --platform wasm` answers "what can my project use" in one command.

## Distribution: one command releases

Wrote a CLI tool? The tedious part is shipping binaries for every platform — usually a CI matrix, artifacts, packaging scripts. In CLAP it is one command:

```
clap dist
```

```
dist/
  mytool-1.0.0-linux-x86_64-musl.tar.gz   # static musl — runs on any Linux
  mytool-1.0.0-linux-arm64-musl.tar.gz
  mytool-1.0.0-windows-x86_64.zip         # mytool.exe inside
  checksums.txt                           # sha256 of every archive
```

Everything builds on one machine via cross-compilation — no three CI runners. LICENSE/README ride along automatically. A failing target does not block the rest. `clap install` is the other side: the release build copied into `~/.local/bin` with a PATH hint. And `clap init --ci` generates a workflow where pushing a `v*` tag builds the matrix and attaches the archives to the GitHub release — release engineering from the first commit.

## Field story two: grown-up code, no porting

The honesty check for the whole construction is a real mature project. I took the Lua 5.4.7 interpreter: 34 files of plain C89, a hand-written Makefile, no cmake. Unpacked the tarball, `clap init --adopt .` — and clap.toml was written around the existing sources without touching anything. The tree ships two entry points (lua.c for the interpreter, luac.c for the compiler), and one project links one executable — adopt keeps the likely primary entry point on its own and excludes the rest with exact swap instructions, because mature projects bundling several tools in one tree are the norm, not the exception. Zero manual edits. Then `clap build`: 33 files, zero flags, zero configure — and the binary prints a genuine `hello from lua 1024.0 3.142` with the real Lua 5.4.7 banner. SQLite builds the same way as a declarative dependency — both validations documented in REAL_WORLD_BUILDS.md with exact commands.

## A field story: what a frontend is actually for

While curating the registry I hit something no tool warns you about. zig is not just a compiler — it is a clang distribution with its own runtime, and in unoptimized builds it enables undefined-behavior traps. Neither gcc, clang nor MSVC do that. The practical consequence: libraries that hash through intentional signed overflow — which is most of the noise-generation and hash-table world: FastNoiseLite, stb, half the single-header ecosystem — are correct by the de-facto standard, yet abort on their very first call with a zig runtime panic. The program is correct. The compiler is formally right. The user is somehow guilty of nothing they can name.

In 0.69.0 clap compiles with `-fwrapv` by default: wrapping overflow semantics like everywhere else, while zig's other checks (bounds, alignment) keep working. That, in one paragraph, is what a frontend is for: a single place where ecosystem reality gets absorbed once, instead of in every project separately.

## The static analyzer you never have to install

Every C++ developer has the same relationship with static analyzers: the clang analyzer is powerful, but the path to it runs through installing LLVM, scan-build, and the right environment variables — so nobody uses it. In CLAP the analyzer is already inside: `clap build --analyze` runs clang's path-sensitive analysis (or GCC's `-fanalyzer`, MSVC's `/analyze` — whatever is present) with zero additional installation. It catches what warnings cannot: null dereferences, uninitialized reads, use-after-free — with the exact checker and line, `core.NullDereference` instead of "crashes sometimes". And one decision makes it useful on real projects: vendored dependencies are excluded from analysis, the same way compilers stay silent about system headers — a finding in pinned third-party code cannot be fixed, only upgraded. On an imgui project that is the difference between twenty un-actionable findings and a clean signal. JSON mode emits findings as structured data, so a CI gate never has to parse text.

## Tests that outgrew the toy stage

An honest dogfooding story. While the test model was "every test is a self-contained executable", everything looked cute in demos. Then I wrote a test for a real project — and it failed the link with undefined symbols, because the test did not link against the project code. Tests that cannot call the code under test are not tests.

Now `clap test` in a project works properly: every test in tests/ links all project sources except the ones carrying main() — the test supplies the only entry point. Write library code, write tests that exercise it, run bare `clap test`. Works in parallel `-j` mode and with explicit `clap test tests` alike. The bare command also stopped impersonating `clap run`: in a project with tests/ it used to build and run main as the "test". And for plain-C folks there is now greatest in the registry — real assertions and suites in a single header; `clap init --template greatest` scaffolds a project where `clap sync && clap test` is a green run with zero arguments.


And right there lay a quiet trap I had set myself. While only the `[dependencies]` table existed, `clap add doctest` pinned the test framework as a production library: it vendored alongside everything else, landed in the production include paths and compiled into the binary you ship to users. Test infrastructure has no business in a shipped artifact — not by weight, not by attack surface, not by common sense. So a second table arrived: `[dev-dependencies]`. Same shape, same rules, ironclad scope contract: production builds see only `[dependencies]` — code including a dev header outside tests simply does not compile — while test builds see both tables. `clap add --dev doctest` writes the pin into the right table directly, `clap deps` shows every dependency's scope, `clap update` re-pins in whichever table the pin lives. And the tool nudges you toward the right call: `clap add doctest` without `--dev` politely notes that test frameworks belong in dev-dependencies. Both templates — greatest and doctest — scaffold projects with the correct scope already, so the right path needs no guessing: it is paved by default.

## What else is in there

- **Real test assertions**: `#include <doctest/doctest.h>` just builds — the pinned single header bootstraps itself, hash-verified.
- **Watch mode**: `clap run --watch` rebuilds on save and kills the hung process tree.
- **Test timeouts**: a test stuck in an infinite loop is a failed test, not a CI job hanging forever — every test binary runs under a wall-clock budget (300s default, `--timeout`/`CLAP_TEST_TIMEOUT`), enforced tree-wide so the qemu/wine cross launchers cannot hide grandchildren.
- **Coverage**: compiler-instrumented, Cobertura XML for CI, HTML reports, hard thresholds.
- **UBSan out of the box**: `--sanitize undefined` crashes UB with the exact line.
- **CMake projects**: `clap cmake .` drives your existing CMakeLists with zero host tooling.
- **VS Code**: published extension — one-click build/run/test, Test Explorer, debugger configs.
- **compile_commands.json** for clangd, one flag.
- **The inverse operation**: `clap remove cjson` unpins and deletes the vendored tree in one step.
- **Diagnostics**: `clap doctor` surfaces dependency drift by name, not just toolchain health.
- **Honest gitignore**: `clap init` scaffolds one, vendor/ excluded with the reason written in the file — `clap sync` reproduces the tree from pins.

## Honest boundaries

CLAP is not a package manager and doesn't pretend to be one. Libraries with their own build systems (curl, openssl) integrate through the honest path: pkg-config with `clap lock`/`clap deps`, or their own CMake build. Where things don't work, the docs say so plainly — e.g. cross-build is not cross-test, except Linux-on-Linux with qemu.

## Try it

```
pip install clap-compiler
```

Or the rustup-style one-liner — Windows needs no Python at all, the installer brings its own:

```powershell
irm https://bratan-corp.github.io/clap/install.ps1 | iex   # Windows PowerShell
curl -fsSL https://bratan-corp.github.io/clap/install.sh | sh   # Linux/macOS
```

New here? The [ten-minute tutorial](https://bratan-corp.github.io/clap/TUTORIAL.html) walks zero-to-tested — every command in it was executed before it was printed.

The project site has live terminal recordings of everything claimed here (real sessions, final frames verified): https://bratan-corp.github.io/clap/

Repository: https://github.com/BRATAN-CORP/clap — MIT, issues and PRs open.

---

## Pre-publication checklist (for the human)

- [ ] Run every command in the article by hand on a clean machine
- [ ] Refresh version numbers if a newer release is out
- [ ] Tags suggestion: c, cpp, programming, opensource
- [ ] Cover image: screenshot of the site hero or terminal
