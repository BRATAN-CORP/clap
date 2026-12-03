# 👏 CLAP

<img src="docs/assets/clap-icon-512.png" alt="CLAP icon" width="96">

**C Like A Python — simple as clap.**

English | [Русский](https://github.com/BRATAN-CORP/clap/blob/main/README.ru.md)

[![CI](https://github.com/BRATAN-CORP/clap/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/BRATAN-CORP/clap/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/BRATAN-CORP/clap/blob/main/LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Platforms](https://img.shields.io/badge/platforms-Windows%20%C2%B7%20Linux%20%C2%B7%20macOS-lightgrey.svg)](#platform-support)
[![PyPI](https://img.shields.io/pypi/v/clap-compiler.svg)](https://pypi.org/project/clap-compiler/)
[![VS Code Marketplace](https://img.shields.io/badge/VS%20Code%20Marketplace-published-007acc?logo=visualstudiocode&logoColor=white)](https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler)
[![Scoop](https://img.shields.io/badge/Scoop-clap--compiler-2ea44f)](https://github.com/BRATAN-CORP/scoop-clap)
[![Chocolatey](https://img.shields.io/badge/Chocolatey-moderation-orange)](https://community.chocolatey.org/packages/clap-compiler)
[![Site](https://img.shields.io/badge/site-demo%20videos%20%C2%B7%20docs-0d1117)](https://bratan-corp.github.io/clap/)

CLAP compiles and runs C/C++ code without making you install a compiler first.

On a fresh machine there is no `gcc` waiting for you — on Windows there never was. CLAP downloads a pinned, checksum-verified compiler into your user cache the first time you build, then stays out of the way. No Visual Studio installer, no MinGW mirrors, no `PATH` editing, no administrator anything. `pip install clap-compiler`, `clap run main.c`, done.

A single file is the party trick, not the point. The point is everything that normally makes people reach for a build system: CLAP gives you a cargo-style workflow for C and C++ — tests that run themselves, libraries you add in one word, watch mode, cross-compilation, static binaries, sanitisers — with zero configuration until you actually want some.

Under the hood CLAP is a thin frontend over real Clang (via the Zig toolchain). It does not try to turn C into Python; it just removes the afternoon of setup that stands between you and a working binary. The mascot logic is equally simple: 👏 for clap, 🐍 for the Python-like lack of ceremony.

![CLAP terminal demo](https://raw.githubusercontent.com/BRATAN-CORP/clap/main/docs/assets/terminal-demo.svg)

![CLAP quickstart — install, init, build, run](docs/assets/demo-quickstart.gif)

![Cold start — no compiler on the machine, CLAP downloads its own pinned toolchain](docs/assets/demo-coldstart.gif)

More recorded demos — watch mode, doctest, coverage, UBSan, cross-compilation, real-world SQLite — on the [project site](https://bratan-corp.github.io/clap/).

## Why not just `gcc main.c`?

Fair question — asked verbatim on Reddit. Honest answers:

**Because there is no gcc on a fresh machine.** Windows never shipped one. The usual answers are MSVC (multi-gigabyte installer, license acceptance, restart), MinGW (pick a distribution, pick a mirror, edit `PATH`, hope), or MSYS2/Cygwin/WSL (a Linux environment to compile for Windows, which is its own learning curve). Each is a fine tool — none of them is a sixty-second setup. CLAP is: one pip install, and the compiler arrives by itself, pinned and verified.

**And because one file is where the real questions start.** `gcc main.c` works — until you want a second file, a test runner, a library, warnings as errors, a static binary for a server, or a Windows build of the thing you wrote on Linux. That is the moment people are told to learn CMake. CLAP's answer: you shouldn't need a build-system education to compile small-to-medium projects. Tests discover and run themselves, dependencies pin by hash and vendor in one command, `clap build --profile x86_64-linux-musl` produces a dependency-free static binary, `clap run main.c --watch` rebuilds as you type.

**If you already have a working setup, keep it.** gcc, clang, MSVC, CMake — CLAP doesn't replace them. It can drive your existing CMake projects with a pinned toolchain, and it falls back to a system compiler when you ask it to. The value is the first hour on a clean machine and the cargo-like ergonomics for projects that don't justify a build system.

## What it does

- compiles C as C and C++ as C++ — a small detail that many “simple” tools still manage to break;
- handles mixed C/C++ projects by compiling each file in the right mode and linking with the C++ driver;
- bootstraps a private toolchain on Windows, Linux, and macOS;
- can cross-compile Windows executables from Linux or macOS;
- builds ordinary CMake projects with pinned `cmake` and `ninja` Python packages;
- prints human output by default and structured JSON for editors, scripts, and agents;
- falls back to a system compiler only when you ask for it or when the private toolchain is unavailable.

## How it compares

CLAP is not a build system replacement and not a new language. It is a thin,
predictable frontend over real compilers — here is the honest positioning:

| | CLAP | raw CMake | Meson / xmake |
|---|---|---|---|
| Windows compiler setup | pinned Zig downloaded and checksum-verified automatically | install MSVC/MinGW yourself | install a compiler yourself |
| Build language | none — compile files directly or drive existing CMake projects | CMake language | their own DSLs |
| First `hello` build | `clap init hello && clap run` | write CMakeLists, configure, build | write build file, setup, compile |
| Mixed C/C++ linking | automatic per-file mode plus C++ driver | correct but manual target setup | manual target setup |
| Reproducible toolchain | pinned version plus SHA-256 verification in the user cache | system-dependent | system-dependent |
| IDE integration | VS Code extension, tasks, diagnostics, compile_commands.json | CMake tools extension | varies |

If you already have a working CMake or Meson setup, keep it — CLAP can drive
CMake projects rather than replace them. The value is the zero-setup first
minute on a clean machine, especially Windows, and structured output for
automation.

## Install

### From PyPI

With [pipx](https://pipx.pypa.io/) or [uv](https://docs.astral.sh/uv/) — recommended for a CLI tool:

```bash
pipx install clap-compiler
# or
uv tool install clap-compiler
```

Or with plain pip:

```bash
python -m pip install clap-compiler
# `python -m clap_compiler` also works after installation
```

The GitHub repository can still be installed directly with `pip install git+https://github.com/BRATAN-CORP/clap.git` when testing unreleased changes.

Python 3.10+ is required. The first private toolchain bootstrap needs internet access; after that `--offline` builds work.

### Other ways to install

| Channel | Status |
| --- | --- |
| Scoop (Windows) | `scoop bucket add clap https://github.com/BRATAN-CORP/scoop-clap && scoop install clap/clap-compiler` |
| Portable zip | self-contained, no Python needed — from [releases](https://github.com/BRATAN-CORP/clap/releases) |
| VS Code extension | [bratan-corp.clap-compiler](https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler) — editor integration, optional |

More channels in progress — Chocolatey (moderation), winget, Homebrew, AUR, npm, Nix. Full status table and packaging notes: [`docs/PUBLISHING.md`](docs/PUBLISHING.md).

## Quick start

```bash
clap init hello
cd hello
clap run

# other starting points:
# clap init app --template cpp
# clap init app --template mixed
# clap init app --template library
# clap init app --template cmake
# clap init app --template cmake-library
# clap init app --ci   # also generate a GitHub Actions CI workflow
# clap init --adopt .  # existing code? write only clap.toml adopting your sources
```

Or compile a file directly:

```bash
clap run main.c
clap run main.cpp
clap build main.c -o hello
clap build main.c util.c -j 8  # compile objects in parallel
clap build src/                  # directories expand recursively; globs work everywhere, even PowerShell
clap run main.c --sanitize undefined  # catch undefined behaviour at runtime
clap run main.c --system --sanitize address  # AddressSanitizer via system GCC/Clang
clap build main.c --coverage       # write compiler coverage instrumentation
clap run main.c --coverage-report  # write .gcov files plus text/JSON summaries
clap build main.c --timing         # print phase and executed-edge timings
clap build main.c --check  # syntax-check without linking
clap build main.c --warnings --warnings-as-errors  # strict warning hygiene
clap build main.c --verbose  # show exact compiler and linker commands
clap build main.c --dry-run  # inspect the build plan without artifacts
clap run main.c -- arguments for the program
```

When no files are passed and no `clap.toml` exists, CLAP conservatively autodiscovers a simple layout: a unique `main.c`/`main.cpp`-style entrypoint plus its sibling source files in the project root or `src/`, or exactly one source file in either location. Ambiguous or recursive multi-directory projects still need explicit files or `clap.toml`; autodiscovery is a zero-config convenience, not a replacement for project configuration.

Useful commands:

```bash
clap doctor       # show compiler, build tools, pkg-config, and cache state
clap doctor --probe  # compile tiny C and C++ health checks
clap bootstrap    # download and verify the private toolchain now
clap bootstrap --warmup  # also precompile the C/C++ runtime cache
clap toolchain list    # show cached toolchains and sizes
clap toolchain info    # show pinned/active toolchain details
clap toolchain verify  # verify cached toolchain markers/executables
clap toolchain prune   # remove stale or incomplete cached toolchains
clap toolchain delete --yes  # remove the current cached toolchain
clap inspect .      # stable JSON project/toolchain/cache metadata for editors and agents
clap vscode         # write VS Code tasks and IntelliSense configuration
clap lock           # record pkg-config dependency versions and flags
clap deps           # check dependency lock, paths, and vcpkg status
clap build        # build without running
clap cmake .      # configure and build a CMake project
clap cmake . -j 8  # parallel CMake build
clap cmake . --release  # CMake Release configuration
clap cmake . --install --prefix out  # build and install into ./out
clap clean --cache  # remove build outputs and cached toolchains
clap completion bash  # print shell completion for the current CLI
```


### Shell completion

CLAP generates completion scripts from the same argparse surface as the running CLI, so new commands and flags do not drift from a hand-written completion file:

```bash
eval "$(clap completion bash)"   # current Bash shell
eval "$(clap completion zsh)"    # current Zsh shell
clap completion fish > ~/.config/fish/completions/clap.fish
```

For persistent Bash installation, write the output as `~/.local/share/bash-completion/completions/clap`. For persistent Zsh installation, write it as `_clap` in a directory listed in `fpath`. Bash completion behavior is regression-tested directly; all three shells are generated from the same parser metadata.

## Examples

Small runnable examples live in [`examples/`](https://github.com/BRATAN-CORP/clap/tree/main/examples):

```bash
clap run examples/hello/main.c
clap run examples/mixed/answer.c examples/mixed/main.cpp
clap cmake examples/cmake
clap test examples/tests/test_arithmetic.c examples/tests/test_boolean.c

(cd examples/zero-config && clap run)       # autodiscover main.c + util.c
(cd examples/library && clap build)          # build libanswer.a / answer.lib
(cd examples/pkg-config-zlib && clap run) # with zlib pkg-config installed
```

The mixed example is the important one: `answer.c` is compiled as C, `main.cpp` as C++, and the final link uses the C++ driver.

Compiler flags go in `--flag`; linker-only flags go in `--link-flag` (use `--link-flag=-lm` for values starting with a dash). Portable `-I`/`--include`, `-D`/`--define`, `--library`, `--library-path`, and pkg-config `--package` options are translated into GCC/Clang or MSVC syntax. In Ninja and mixed-language builds linker-only flags are kept out of per-object compile commands and are added only when linking.

### Build profiles

`--profile` selects a small built-in preset without replacing normal project configuration:

```bash
clap build main.c --profile debug
clap build main.c --profile release
clap build main.c --profile windows-x86_64
clap build main.c --profile windows-arm64
clap build main.c --profile linux-x86_64
clap build main.c --profile linux-arm64
clap build main.c --profile macos-x86_64
clap build main.c --profile macos-arm64
```

`debug` and `release` map to the same portable optimization/debug flags as `--debug` and `--release`. Cross profiles select Zig/Clang target triples (`windows-x86_64` uses `x86_64-windows-gnu`, `linux-x86_64` uses `x86_64-linux-gnu`, `windows-arm64` uses `aarch64-windows-gnu`, `linux-arm64` uses `aarch64-linux-gnu`, and the macOS profiles use the matching macOS triple). The `linux-x86_64-musl`/`linux-arm64-musl` profiles produce fully static Linux binaries with zero runtime dependencies. `clap targets` lists every profile from the CLI. Explicit `--target`, `--release`, `--debug`, or `--output` still wins. Profile builds use separate default output names such as `main-windows-x86_64.exe` so a cross build does not overwrite the host binary.

Repeat `--profile` to matrix-build several targets in a single invocation — each target produces its own profile-suffixed binary:

```bash
clap build main.c --profile windows-x86_64 --profile macos-arm64 --profile linux-arm64
```

Matrix builds apply to `clap build` only; `run`/`test` and explicit `--target` combinations fail fast because executing several cross binaries in one command would be meaningless.

On Linux hosts with qemu-user installed, foreign-architecture Linux binaries are not just built but **executed** — `clap run --profile linux-arm64-musl` prints real output from an ARM64 binary on an x86_64 machine, transparently through binfmt_misc or the qemu binary. Static musl builds are the reliable shape for this; see [the cross-compilation guide](docs/CROSS_COMPILATION.md).




### Watch mode

`--watch` (`-w`) rebuilds and restarts automatically when source files change:

```bash
clap run main.c --watch
clap test --watch
```

The watcher observes every C/C++ source, header, CMake file, and `clap.toml` under the input directories (build output trees excluded) and polls for mtime/size changes — no extra dependencies. While a program is still running, a detected change terminates the whole process tree before the rebuild, matching Ctrl+C interruption semantics. Output files, object caches, and generated Ninja files never trigger restarts. Stop with Ctrl+C.

### Objects and libraries

Executables are the default, but direct builds can also emit the artifacts a compiler frontend is expected to produce:

```bash
clap build util.c --artifact object   # util.o / util.obj
clap build util.c --artifact static   # libutil.a / util.lib
clap build util.c --artifact shared   # libutil.so / util.dll / libutil.dylib
clap build util.c --artifact asm      # util.s assembly (Zig/GCC/Clang backends)
clap build util.c --artifact preprocess  # util.i preprocessed source
```

With several sources, `--artifact object` treats `-o` as a directory and writes one object per source. Static archives use `zig ar`, MSVC `lib.exe`, or the system `ar` depending on the active compiler. These modes compose with `--ninja`, so repeated builds stay incremental. Assembly artifacts are portable too. MSVC emits documented assembler listings with `/FA` and `/Fa`; because MSVC cannot suppress the companion object file, CLAP writes that implementation detail to a hidden `.clap-assembly-objects` directory. Preprocessing uses `/P` and `/Fi` on MSVC and `-E` on Zig/GCC/Clang.

## Windows, minus the setup ritual

On a Windows machine with only Python installed:

```powershell
python -m pip install clap-compiler
clap bootstrap
clap run main.c
```

CLAP downloads a pinned Zig archive, checks its SHA-256 digest and exact size, extracts it into the user cache, and invokes it without touching global system state. Concurrent first-run bootstraps share a cache lock instead of downloading or replacing the same toolchain twice. `clap bootstrap --warmup` additionally compiles minimal C and C++ programs so the first real build does not pay the one-time compiler runtime cache cost.

A Windows executable can also be produced from Linux or macOS:

```bash
clap build main.c --target x86_64-windows-gnu
clap cmake . --target x86_64-windows-gnu  # CMake projects can cross too
```

Windows outputs automatically receive `.exe` when the target is Windows. CMake cross-builds use the pinned Zig/Clang-style target triple, set the matching CMake system name and processor, and avoid running try-compile executables on the host.

For project paths longer than the classic Windows `MAX_PATH`, enable Win32 long-path support and invoke CLAP from a shorter working directory with explicit deep input/output paths, for example `clap build C:\deep\project\main.c -o C:\deep\project\main.exe`. CLAP keeps Ninja compiler child processes in a valid short working directory and can execute deep output binaries. Windows itself does not allow a new process to inherit a current directory longer than `MAX_PATH`, so `cd C:\deep\project` followed by `clap ...` remains an operating-system limitation rather than something a compiler frontend can bypass.

## Testing

For a CMake project, `clap test` builds the project and runs CTest. For a direct source file or a `clap.toml` executable project, it builds the executable and runs it, using the program exit code as the test result. Arguments after `--` go to the test executable:

```bash
clap test . -- --verbose
clap test tests/                 # direct .c/.cpp files in a tests directory
clap test "tests/*.c"              # explicit cross-platform glob expansion
clap test test_math.c test_string.c  # independent test executables
clap test test_math.c test_string.c -j 2  # build/run independent tests in parallel
clap test tests/ --fail-fast            # stop sequential tests at first failure
clap test . --junit-xml build/test-results.xml
```

Explicit glob patterns such as `"tests/*.c"` are expanded deterministically by CLAP, which also makes the same command usable on Windows without shell globbing. When a directory named `test` or `tests` without its own `clap.toml`/`CMakeLists.txt` is passed, CLAP conservatively expands direct child `.c`/`.cpp` files as independent test sources; project directories are unchanged. When multiple source files are passed to `clap test`, CLAP builds each file as its own executable in `.clap-tests/`, runs them sequentially by default or in parallel with `-j/--jobs`, and aggregates pass/fail results. For direct tests, `--fail-fast` stops sequential execution after the first failure and is intentionally rejected for parallel mode because already-running test processes cannot be un-started honestly. For CMake projects it maps to CTest `--stop-on-failure`. This is intended for independent test binaries; shared production code should be linked through a project configuration or represented in CMake.

`--object-cache` (or `object_cache = true`) enables an opt-in content-addressed object cache for direct and CMake GCC/Clang/Zig Ninja builds. Cache entries are keyed by compiler identity/version, language mode, normalized compile flags, source content, and the content of compiler-reported dependencies; changing a header or system header prevents stale reuse. Direct builds use generated Ninja rules; CMake builds use C/C++ compiler launchers while keeping CMake in control of configure/link/test logic. GCC/Clang `.gcno` coverage notes are cached as object sidecars when coverage instrumentation is enabled. Relative project dependencies can hit across moved clean checkouts. The cache is capped at 512 MiB by default (`CLAP_OBJECT_CACHE_MAX_BYTES` overrides that), corrupted entries are ignored, and `clap clean --cache` removes it together with private toolchains. MSVC, dry-run/check, assembly, and preprocessing are outside scope. CMake object caching requires CLAP's default Ninja generator and refuses user compiler or compiler-launcher overrides rather than silently replacing them.

Local maintainer measurements for cold, no-op, incremental, coverage-report, raw-compiler/CMake comparison, and object-cache builds live in [docs/PERFORMANCE.md](docs/PERFORMANCE.md) and can be refreshed with `python scripts/benchmark.py --format markdown --output docs/PERFORMANCE.md`; individual measurements can be iterated with repeatable `--scenario NAME` selection, including `parallel-j1`/`parallel-j4` Ninja scaling measurements.

`--junit-xml` writes a JUnit XML report for CI systems. Direct tests include the executable runtime; CMake tests use CTest’s native per-test JUnit output when available, with a simple fallback report if CTest cannot write the file. `--coverage` enables compiler coverage instrumentation for GCC/Clang direct and CMake builds. `--coverage-report [DIR]` implies it, runs `gcov` (or `llvm-cov gcov` for Clang), and writes `.gcov` files, line/branch `summary.txt`, a self-contained `index.html`, `coverage-summary.json`, and Cobertura-style `coverage.xml` with branch condition coverage when the compiler reports branches; for CMake projects CLAP recursively uses test/run coverage data from the CMake build tree and excludes compiler-probe files. Multiple independent direct test binaries get isolated object directories plus per-test reports and an explicit aggregate summary; shared headers can be counted once per test binary because the aggregate sums instrumented line instances. `--coverage-fail-under` and `--coverage-branch-fail-under` enforce line/branch thresholds from the generated summary and fail CI when coverage regresses; they require `--coverage-report`. `--timing` prints toolchain, compile, run (when applicable), and total phase timings; JSON output exposes the same values under `timing`. For direct Ninja builds it also emits conservative `timing_steps` entries for compile/link/archive edges that actually ran in that invocation, with per-edge millisecond durations and source mapping when the object name can be mapped back to an input. No-op rebuilds therefore report an empty step list rather than pretending cached edges ran again.

### Testing with doctest

Any translation unit that includes `<doctest/doctest.h>` just works — CLAP bootstraps the pinned, SHA-256-verified [doctest](https://github.com/doctest/doctest) single header into the user cache on first use and adds the include path automatically. No submodule, no system package, no manual download:

```cpp
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include <doctest/doctest.h>

TEST_CASE("addition") {
    CHECK(2 + 2 == 4);
}
```

```bash
clap run test_math.cpp   # real assertions out of the box
```

The pinned version is documented in `src/clap_compiler/doctest_dev.py`; in offline mode a missing cache entry fails closed with a clear error instead of a compiler diagnostic.

### CI in one step — the `setup-clap` action

`clap init --ci` generates a three-OS GitHub Actions workflow that uses the composite action shipped in this repository. Use it in your own workflows the same way:

```yaml
- uses: BRATAN-CORP/clap/.github/actions/setup-clap@v0.58.0
  with:
    version: '0.58.0'   # pin both together; empty means latest
- run: clap run test_math.cpp
```

The action installs clap-compiler from PyPI and caches the private zig toolchain between runs — cold CI bootstrap drops to seconds after the first run. The action tag and the release it ships with are the same object: pin them together, bump them together.

### Declared dependencies — `clap add` and `clap sync`

The reproducible way to consume libraries: `clap add` pins a dependency into `clap.toml` and vendors it in one command — it computes the SHA-256 itself, so there is no hash copying. Curated hash-verified pins ship in the CLI for the common cases — bare `clap add` lists all eight (doctest, cjson, sqlite, nlohmann-json, argparse, stb-image, stb-image-write, miniaudio) — no URL hunting at all. Compiled libraries work too: a `sources` key in the dependency table builds `sqlite3.c` or `cJSON.c` directly into your project, zero configuration:

```bash
clap add https://raw.githubusercontent.com/doctest/doctest/v2.4.11/doctest/doctest.h
# pinned doctest in clap.toml + vendored — done
```

```toml
[dependencies.doctest]
url = "https://raw.githubusercontent.com/doctest/doctest/v2.4.11/doctest/doctest.h"
sha256 = "44faa038e9c3f9728efbda143748d01124ea0a27f4bf78f35a15d8fab2e039fb"
```

![The whole dependency lifecycle: bare clap add lists the registry, cjson builds zero-flag, remove cleans up](docs/assets/demo-lifecycle.gif)

`clap sync` downloads, hash-verifies, and extracts every declared dependency into `vendor/<name>/` — on a fresh clone, one command reproduces the exact dependency tree. Builds then add the include roots automatically, so `#include <doctest.h>` compiles with no `-I` at all; a missing or drifted dependency fails the build with the exact remedy instead of a misleading missing-header error. `clap deps` reports the sync status of everything declared, `clap doctor` surfaces drift in the environment check, and `clap remove <name>` unpins and deletes the vendored tree in one step.

### Vendoring single-header libraries

For other header-only dependencies, `clap vendor` downloads a pinned, hash-verified copy into the project — no submodule, no package manager:

```bash
clap vendor https://github.com/nlohmann/json/releases/download/v3.11.3/json.hpp \
  --sha256 9bea4c8066ef4a1c206b2be5a36302f8926f7fdc6087af5d20b417d0cf103ea6
clap run main.cpp -I vendor
```

Verified end-to-end recipes for nlohmann/json, stb_image, cJSON, argparse, doctest and SQLite live in [docs/LIBRARY_RECIPES.md](docs/LIBRARY_RECIPES.md) — each one was downloaded, hash-verified, compiled and run before being documented.

The SHA-256 is mandatory: a hash mismatch refuses to write anything, re-running with the correct hash is idempotent, and an existing differently-hashed file is never overwritten silently. Commit `vendor/` like any other source.

Archives work too — `.zip`, `.tar.gz`, `.tgz`, `.tar.xz`, and `.tar.bz2` downloads are hash-verified as blobs and then extracted into `vendor/<name>/` with path-traversal protection (absolute paths, `..` members, and links are refused rather than written). A `.clap-vendor.json` marker inside the directory makes re-runs idempotent and protects against silent replacement.

```bash
clap vendor https://github.com/nlohmann/json/releases/download/v3.11.3/json.tar.xz \
  --sha256 <release-archive-hash>
clap run main.cpp -I vendor/json/include
```

## CMake projects

If a directory has `CMakeLists.txt`, CLAP can treat it as a project:

```bash
clap build .
clap build . --release
clap cmake . --cmake-target all --cmake-arg -DENABLE_TESTS=OFF
clap test . --debug
clap run .        # build and run a single executable target
clap test .       # build, then run CTest
clap test . -j 8 --ctest-arg=-R --ctest-arg=mytest
clap clean        # remove CLAP build directories
```

The CMake path uses the same compiler selection logic as direct compilation. If a build directory was configured with another compiler or generator, CLAP resets CMake’s cache instead of silently reusing the wrong toolchain. `--release` and `--debug` map to the normal CMake `Release` and `Debug` build types; an exact `--cmake-arg -DCMAKE_BUILD_TYPE=...` can still override them when a project needs another configuration. `cmake` and `ninja` come from pinned Python package dependencies, so CLAP does not download a random “latest” archive in the background.

## Project configuration

`clap.toml` keeps small projects small. Projects created by `clap init` start with a Taplo-compatible `#:schema` comment pointing at the published project schema. Source entries can be exact files or deterministic glob patterns such as `src/**/*.c`. The supported configuration surface is described by the versioned JSON Schema in [`schema/project-v1.json`](schema/project-v1.json), which editors and schema-aware TOML tooling can use for completion/validation. Unknown `[project]` keys, wrong types, unsupported platform tables, and empty string list values are invalid rather than silently ignored. `entry` remains a compatibility alias used only when `sources` is absent; prefer `sources` in new projects.

```toml
[project]
name = "hello"
sources = ["src/**/*.c", "src/util.c"]  # glob patterns are allowed
# exclude_sources = ["src/generated/**", "tests/fixtures/**"]
output = "hello"
flags = ["-Wall"]
includes = ["include"]
defines = ["CONFIG_RELEASE=1"]
libraries = ["m"]
library_paths = ["lib"]
packages = ["zlib"]  # resolved through pkg-config
# vcpkg_root = "vendor/vcpkg"
# vcpkg_triplet = "x64-linux"
link_flags = []
std = "c11"
# artifact = "static"  # exe, object, static, shared, asm, preprocess
# sanitizers = ["address"]
# warnings = true
# warnings_as_errors = false
# compiler = "gcc"   # CLI --compiler overrides this
# ninja = false      # disable automatic incremental Ninja builds
# object_cache = true # reuse compatible direct-build objects across clean builds
# jobs = 4           # parallel compile jobs
# compile_commands = true  # always write editor metadata
# sbom = false             # write SPDX SBOMs for direct builds
# release = true           # optimized project builds by default
# debug = false            # debug info project builds by default
# or separate mixed C/C++ projects:
# c_std = "c11"
# cpp_std = "c++20"

# Platform-specific additions are applied for the host platform,
# or for the selected target when cross-compiling:
# [project.platform.linux]
# includes = ["platform/linux/include"]
# libraries = ["m"]
# packages = ["libudev"]
#
# [project.platform.windows]
# includes = ["platform/windows/include"]
# libraries = ["user32"]
```

Then:

```bash
clap build
clap run
```

Explicit files on the command line still win over config defaults. That is intentional: automation should be able to override a project without editing it.

`[project.platform.windows]`, `[project.platform.linux]`, and `[project.platform.macos]` can add `flags`, `link_flags`, `includes`, `defines`, `libraries`, `library_paths`, and `packages` for one operating system. Host builds use the host platform; cross-builds use the selected target triple. Values are additive after the base project values, so shared configuration stays in `[project]` and only platform-specific pieces move into these tables. Unknown platform names or keys are rejected instead of silently ignored.

vcpkg can be enabled with `vcpkg_root`/`vcpkg_triplet` in `clap.toml`, `--vcpkg-root`/`--vcpkg-triplet`, or `VCPKG_ROOT`. For direct builds CLAP adds `installed/<triplet>/include` to include paths and `installed/<triplet>/lib` (or `debug/lib` for debug builds) to library paths; libraries themselves are still explicit through `libraries`/`--library`. For CMake projects CLAP passes the standard `scripts/buildsystems/vcpkg.cmake` toolchain file and triplet, so `find_package` and vcpkg manifest mode work normally; see `examples/vcpkg-manifest-fmt/`.

`clap lock` records resolved pkg-config versions, compile flags, and linker flags in `clap.lock.json`. `clap deps` reports the declared packages, lock status/version drift, concrete remediation actions, manual include/library paths, and vcpkg triplet state in human output or schema-versioned JSON (`schema/deps-v1.json`). The lock format itself is described by versioned JSON Schema [`schema/lock-v1.json`](schema/lock-v1.json). When that file exists, direct builds use the locked flags by default and verify that the installed `pkg-config --modversion` still matches; a mismatch stops the build until `clap lock` refreshes the file. `--no-lock` (also accepted as `--ignore-lock`) temporarily bypasses the lock. The lock does not make system libraries portable across machines — it makes their resolution explicit and verifiable.

## Machine-readable output

```bash
clap build main.c --json
clap run main.c --json
```

The JSON report includes the primary compiler command, the full `commands` list for multi-step builds, output path, toolchain name/version/source, parsed diagnostics, warnings, stdout/stderr, and the child process result for `run`. It is meant to be useful to editor integrations and coding agents, not just decorative JSON. `clap inspect` follows the versioned schema in [`schema/inspect-v1.json`](https://github.com/BRATAN-CORP/clap/blob/main/schema/inspect-v1.json); schema version 1 is additive-stable, so integrations can rely on the documented fields while ignoring future additions. The report also exposes the configured object-cache setting, cache locations, entry count, byte usage, and cache size limit.

`clap vscode` writes mergeable `.vscode/tasks.json`, `launch.json`, `c_cpp_properties.json`, `extensions.json`, and `settings.json` files. The launch configuration enables F5 debugging of the default `main` binary: gdb or lldb through `cppdbg` where one is installed (no entry is written when no debugger exists), `cppvsdbg` on Windows, with a `CLAP: Build` pre-launch task. Besides the Microsoft C/C++ extension, it recommends Even Better TOML and associates `clap.toml` with the published project schema for completion/validation. The default **CLAP: Build** task generates `${workspaceFolder}/compile_commands.json`, which the recommended Microsoft C/C++ extension uses for IntelliSense. Additional generated tasks cover test execution, JUnit reports, project inspection, dependency status, toolchain information, and cleanup. Existing unrelated VS Code tasks and settings are preserved; CLAP refuses to overwrite malformed existing JSON instead of destroying it.

The VS Code extension in [`editors/vscode`](editors/vscode) is published on the Visual Studio Marketplace as [CLAP Compiler](https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler). It activates for CLAP, CMake, and ordinary C/C++ workspaces; adds Command Palette commands, editor-title Build/Run actions, and native tasks for bootstrap/build/run/test/coverage/dependency/toolchain operations; parses GCC/Clang-style and MSVC-style compiler output into native diagnostics; and provides a Getting Started walkthrough, configure/build/run/test follow-through, cancellable process-tree-aware execution, overlap protection, settings recovery for a missing executable, file-watch status refresh, and a compact project status item that becomes a cancellation action while work is running. The extension is compiled, tested in a real VS Code extension host with fake and real CLAP executables, and packaged as a `.vsix` in CI/publication workflows.

CLAP uses Ninja automatically for CMake projects and direct builds whenever the bundled Ninja dependency is available. `--ninja` remains accepted as an explicit opt-in, while `--no-ninja` keeps the legacy immediate compile/link behavior:

```bash
clap build main.c                     # incremental by default
clap build main.c --ninja             # explicit Ninja opt-in
clap build main.c --no-ninja          # legacy direct commands
```

This writes `.clap-ninja/build.ninja`, compiles each source once, tracks header dependencies, and reuses unchanged object files on later builds. Add `--compile-commands` to write a `compile_commands.json` database beside the output for clangd and other editor tooling, or `--compile-commands-output path/to/db.json` to choose the exact destination. CMake builds export the same database into the CMake build directory automatically. Consumer setup and agent workflows are documented in [docs/COMPILE_COMMANDS.md](docs/COMPILE_COMMANDS.md).

## SPDX SBOMs

CLAP can write an SPDX 2.3 software bill of materials after a successful build:

```bash
clap build main.c --sbom
clap cmake . --sbom
clap cmake . --sbom --sbom-output sbom.spdx.json
```

Direct builds record source files, output checksums, compiler identity, linker libraries, and non-standard includes. CMake builds use the CMake File API, so target names, artifacts, sources, target dependencies, and link-line libraries come from CMake's own model instead of a text scan.

One honest boundary: CLAP can report that a target links `openssl` or `z`, but it cannot magically know which upstream package supplied that library if the project does not say so. Conan/vcpkg/system package provenance still has to come from the project or package manager.

## How the toolchain works

CLAP pins Zig `0.17.1` per platform and verifies every downloaded archive before extraction. Archive entries are checked for path traversal and links are rejected. The toolchain lives in the user cache:

| Platform | Cache location |
| --- | --- |
| Windows | `%LOCALAPPDATA%\CLAP` |
| macOS | `~/Library/Caches/CLAP` |
| Linux | `${XDG_CACHE_HOME:-~/.cache}/clap` |

Set `CLAP_CACHE` to use a different location. Use `--system` to prefer an installed compiler, or `--offline` to forbid downloads.

This design is deliberately unglamorous. A compiler is not the sort of thing that should depend on whatever happened to be in `PATH` today.

## Platform support

| Platform | Native build | Windows cross-build | CMake |
| --- | ---: | ---: | ---: |
| Windows | yes | native `.exe` | yes |
| Linux | yes | yes | yes |
| macOS | yes | yes | yes |

Automatic GitHub CI runs Linux unit, packaging, and Linux-to-Windows smoke checks. Native Windows smoke remains available as a manual workflow, while maintainers use `scripts/ci-local.sh` plus real Windows/macOS validation for platform-sensitive changes. After installing checkout dependencies with `python -m pip install -e .`, `python scripts/validate_platform.py --output report.json` runs a reproducible end-to-end platform smoke covering direct/CMake builds, Unicode paths, process-tree termination, toolchain verification, coverage when GCC/Clang tools exist, and optionally `--deep-path`; `--cold-cache` uses an isolated empty CLAP cache to measure first-run bootstrap behavior. Recorded baseline results and exact semantics live in [docs/PLATFORM_VALIDATION.md](docs/PLATFORM_VALIDATION.md).

## Why CLAP instead of CMake, Meson, or XMake?

CLAP is not trying to replace large build systems inside mature projects. Its narrow job is the first ten minutes: install one Python package, get a verified compiler toolchain, compile or run ordinary C/C++, and optionally drive an existing CMake project with pinned CMake/Ninja. Use CMake/Meson/XMake when you need their full project model; use CLAP when compiler setup itself is the barrier, especially on Windows or in agent/CI environments.

## Honest limitations

CLAP is not a full replacement for Visual Studio or the Windows SDK. Projects that require MSVC-specific extensions, MFC/ATL, proprietary SDK pieces, or exotic linker setups still need those Microsoft components installed. When they are installed, `clap --system` can discover MSVC through `vswhere` and use the correct `vcvars` environment even outside a Developer PowerShell; `--compiler cl` asks for that toolchain explicitly.

CLAP is also not a new programming language. The “Python” part is about the installation experience, not syntax.

## Development

```bash
python -m pip install -e '.[dev]'
python -m ruff check src tests
python -m pytest -q
```

The active engineering plan lives in [docs/ROADMAP.md](docs/ROADMAP.md); local performance measurements live in [docs/PERFORMANCE.md](docs/PERFORMANCE.md); reproduced platform failure modes and fixes live in [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md); coverage CI consumption is documented in [docs/COVERAGE.md](docs/COVERAGE.md). Please keep changes small enough to explain in one commit message. CLAP itself should stay small too. Release notes live in the [changelog](https://github.com/BRATAN-CORP/clap/blob/main/CHANGELOG.md) and on the [releases page](https://github.com/BRATAN-CORP/clap/releases).

## License

[MIT](https://github.com/BRATAN-CORP/clap/blob/main/LICENSE). Use it, teach with it, automate with it, improve it.
