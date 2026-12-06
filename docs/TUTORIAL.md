---
layout: doc
title: Your first ten minutes with CLAP
---

# Your first ten minutes with CLAP

A zero-to-tested-project walkthrough. Every command below is copy-pasteable
and was run exactly as written before this page was published. No compiler
installation, no admin rights, no PATH editing — if you have Python (or even
less on Windows), you are ready.

## 1. Install

```bash
pip install clap-compiler
```

Or the one-liner that needs no Python at all on Windows:

```powershell
irm https://bratan-corp.github.io/clap/install.ps1 | iex   # Windows PowerShell
curl -fsSL https://bratan-corp.github.io/clap/install.sh | sh   # Linux/macOS
```

## 2. Your first program (one minute)

<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-quickstart-poster.jpg" aria-label="Install, init, build, run — the whole first minute in one take" data-src="/assets/demo-quickstart.mp4" style="width:100%;border-radius:8px"></video>

```bash
clap init hello
cd hello
clap run
```

The first run downloads the pinned, hash-verified compiler into your user
cache — about a minute, with honest progress messages instead of silence.
Everything after that is instant:

```
Hello from CLAP
```

Look at what was created: `main.c` (or `.cpp`), a small `clap.toml`, and a
`.gitignore` that already excludes build artifacts and vendored dependencies.

## 3. Break it — and read your first error (two minutes)

<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-firstfail-poster.jpg" aria-label="The first build failure: the compiler error owns the screen, then fixed, then running" data-src="/assets/demo-firstfail.mp4" style="width:100%;border-radius:8px"></video>

Open `main.c` and delete a semicolon. Run `clap build`:

```
[1/2] compiling main.c
main.c:4:5: error: expected ';' after expression
```

The compiler's own diagnostic — with the caret pointing at the line — owns the
screen. No wall of build-system noise around it. Fix the semicolon, rebuild,
it passes. (`clap build --verbose` shows the exact compiler commands when you
actually want them.)

## 4. Watch mode: the edit-run loop disappears (one minute)

<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-watch-poster.jpg" aria-label="Watch mode rebuilding and restarting on save" data-src="/assets/demo-watch.mp4" style="width:100%;border-radius:8px"></video>

```bash
clap run --watch
```

Now edit the greeting in `main.c` and save. CLAP rebuilds incrementally and
restarts the program — you never type the build command again. Ctrl-C stops it.

## 5. Your first real test (three minutes)

<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-doctest-poster.jpg" aria-label="doctest cases discovered and run green" data-src="/assets/demo-doctest.mp4" style="width:100%;border-radius:8px"></video>

C++ projects get the doctest framework in one word:

```bash
clap init calc --template cpp
cd calc
clap add doctest --dev
```

The `--dev` matters: doctest is a test framework, so it belongs in
`[dev-dependencies]` — visible to test builds, invisible to production ones.
Without it the pin lands in production dependencies and compiles into the
binary you ship. `clap add` downloads the header, verifies it against the
pinned hash, writes the pin into `clap.toml` and vendors it —
`#include <doctest.h>` now compiles in tests with zero flags. Write `test_calc.cpp`:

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

```
[doctest] assertions: 2 | 2 passed | 0 failed |
[doctest] Status: SUCCESS!
```

For plain-C classroom-style tests (each file a standalone program), there is a
ready-made layout:

```bash
clap init lab --template test
cd lab
clap test        # tests/ is discovered automatically — no arguments needed
```

```
PASS test_arithmetic in 0.001s
PASS test_boolean in 0.001s
2 tests: 2 passed, 0 failed
```

## 5b. Keeping pins fresh (ten seconds)

<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-update-poster.jpg" aria-label="clap update refreshing stale pins deliberately" data-src="/assets/demo-update.mp4" style="width:100%;border-radius:8px"></video>

Curated pins move as the registry verifies newer upstream releases. See what
aged, and refresh in one step:

```bash
clap update           # report only — nothing changes
clap update --apply   # re-pin the stale ones
```

Every pin is re-verified byte-for-byte on the next `clap sync`, so an update
can never silently change what you build against.

## 5c. Adopting existing code (two minutes)

<video class="lazy-video" muted loop playsinline preload="metadata" poster="/assets/demo-lz4-adopt-poster.jpg" aria-label="clap init --adopt writing clap.toml around the LZ4 tree" data-src="/assets/demo-lz4-adopt.mp4" style="width:100%;border-radius:8px"></video>

Already have sources? Don't scaffold over them — adopt them:

```bash
cd your-project
clap init --adopt .
```

Adoption writes only `clap.toml` around what's there. It recurses the tree
(skipping tests/examples/bench — not part of the artifact), resolves every
quoted `#include` against the tree's headers and derives the include
directories itself — the lib/programs shape that real C projects use just
works. Several `main()` carriers in one tree (the lua/luac case)? The likely
primary entry point is kept, the rest excluded with instructions to swap.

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
