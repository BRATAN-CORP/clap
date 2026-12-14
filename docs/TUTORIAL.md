---
layout: doc
title: Your first ten minutes with CLAP
---

# Your first ten minutes with CLAP

Start in an empty folder and keep the same terminal open. You'll create three
projects side by side: a C program (`hello`), two C tests (`lab`) and a C++
test (`calc`). The recordings are optional. Press play to follow along.

## 1. Install

With Python 3.10 or later and pip:

```bash
pip install clap-compiler
clap --version
```

On Windows without Python, download `clap-portable.zip` from
[Releases](https://github.com/BRATAN-CORP/clap/releases) and extract it.
The commands below assume `clap` is on your PATH. In PowerShell you can use
`& 'C:\path to CLAP\clap.exe'` instead of `clap`, replacing the path with yours.

## 2. Run a C program

```bash
clap init hello
cd hello
clap run
```

The first build downloads a pinned Zig toolchain and checks its SHA-256
digest. Allow time for the download. Later builds reuse the cached compiler.
Look for this line at the end:

```text
Hello from CLAP
```

Open `hello/main.c` in your editor. The project also has `clap.toml` for
build settings and `.gitignore` for generated files.

::: details Video: First build and run (0:12)
<video controls playsinline preload="none" width="884" height="542" poster="/assets/demo-quickstart-poster.jpg" aria-label="First build and run" src="/assets/demo-quickstart.mp4" style="width:100%;height:auto;border-radius:8px"></video>
:::

## 3. Read a compiler error

Still in `hello`, remove the semicolon from `puts("Hello from CLAP");` and
save `main.c`. Then build without running the program:

```bash
clap build
```

Look for `error:` in the output. With the generated file and the default
compiler, the diagnostic looks like this (path shortened):

```text
main.c:4:28: error: expected ';' after expression
    4 |     puts("Hello from CLAP")
      |                            ^
```

`4:28` means line 4, column 28. Put the semicolon back after `)`, save,
and repeat `clap build`. To see the compiler commands, use `clap build --verbose`.

::: details Video: Fix a compiler error (0:23)
<video controls playsinline preload="none" width="884" height="542" poster="/assets/demo-firstfail-poster.jpg" aria-label="Fix a compiler error" src="/assets/demo-firstfail.mp4" style="width:100%;height:auto;border-radius:8px"></video>
:::

## 4. Rebuild on save

```bash
clap run --watch
```

Change the greeting to `Hello again` and save. CLAP runs the program
again and prints your new greeting. Press **Ctrl+C** to stop watching
before continuing.

::: details Video: Rebuild on save (0:09)
<video controls playsinline preload="none" width="884" height="542" poster="/assets/demo-watch-poster.jpg" aria-label="Rebuild on save" src="/assets/demo-watch.mp4" style="width:100%;height:auto;border-radius:8px"></video>
:::

## 5. Run tests

### Two C tests, no framework

Go up one level from `hello`. The test template creates two independent
programs in `lab/tests/`. You don't need a `clap.toml` for this layout.

```bash
cd ..
clap init lab --template test
cd lab
clap test
```

Look for `PASS test_arithmetic`, `PASS test_boolean` and this summary:

```text
2 tests: 2 passed, 0 failed
```

### Write a C++ test with doctest

Go up one level from `lab` and create the third project:

```bash
cd ..
clap init calc --template cpp
cd calc
clap add doctest --dev
```

`clap add` downloads and verifies the header. The `--dev` flag records it in
`[dev-dependencies.doctest]` in `calc/clap.toml`, so test builds can use it
without adding a dependency to normal builds.

Create `test_calc.cpp` next to `main.cpp` in `calc`:

```cpp
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include <doctest.h>

int add(int a, int b) { return a + b; }

TEST_CASE("addition works") {
    CHECK(add(2, 2) == 4);
    CHECK(add(-1, 1) == 0);
}
```

```bash
clap test test_calc.cpp
```

```text
[doctest] assertions: 2 | 2 passed | 0 failed |
[doctest] Status: SUCCESS!
```

::: details Video: Run doctest cases (0:14)
<video controls playsinline preload="none" width="884" height="542" poster="/assets/demo-doctest-poster.jpg" aria-label="Run doctest cases" src="/assets/demo-doctest.mp4" style="width:100%;height:auto;border-radius:8px"></video>
:::

### Check for updates

Stay in `calc`. The version check reads the dependencies in `clap.toml`
without changing them:

```bash
clap update
```

A fresh project should report `up to date: doctest`. Only if an update
is available and you want to apply it, refresh the pin and rerun the test:

```bash
clap update --apply
clap sync
clap test test_calc.cpp
```

::: details Video: Update a dependency (0:32)
<video controls playsinline preload="none" width="884" height="542" poster="/assets/demo-update-poster.jpg" aria-label="Update a dependency" src="/assets/demo-update.mp4" style="width:100%;height:auto;border-radius:8px"></video>
:::

### Optional: start from existing sources

Open a separate terminal in the root of an existing C or C++ project that
doesn't already have `clap.toml`. Ask CLAP to create a manifest:

```bash
clap init --adopt .
```

Check the source files and include directories in `clap.toml` before
building. If several files define `main()`, make sure the selected one is
the entry point you want.

::: details Video: Adopt the LZ4 sources (0:43)
<video controls playsinline preload="none" width="884" height="542" poster="/assets/demo-lz4-adopt-poster.jpg" aria-label="Adopt the LZ4 sources" src="/assets/demo-lz4-adopt.mp4" style="width:100%;height:auto;border-radius:8px"></video>
:::

Then it's the same loop: `clap build`, `clap run`, `clap test`. See
[REAL_WORLD_BUILDS.md](REAL_WORLD_BUILDS.md) for verbatim proof on SQLite,
lua and lz4 — none of them needed a single edit.

## 6. Where to go next

- **[COMMANDS.md](COMMANDS.md)** — the full reference: cross-compilation to
  Windows/macOS/Linux-aarch64 in one `--target` flag, fully static musl
  binaries, sanitizers, coverage, CMake projects, pkg-config dependencies
- **Ship it when it is ready** — `clap dist` packs release archives for
  Linux (static musl, x86+ARM) and Windows with checksums in one command;
  `clap install` puts the binary into `~/.local/bin`; `clap init --ci`
  projects already release themselves on tag pushes
- **[GAME_TUTORIAL.md](GAME_TUTORIAL.md)** — your first game in fifteen
  minutes: a raylib window, keyboard control, a Windows .exe for a friend
- **[LIBRARY_RECIPES.md](LIBRARY_RECIPES.md)** — verified copy-paste recipes
  for popular libraries
- **[TROUBLESHOOTING.md](TROUBLESHOOTING.md)** — when something does go wrong

Stuck in the editor? The [VS Code extension](https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler)
runs everything above from the sidebar and the Test Explorer.
