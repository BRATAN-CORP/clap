---
layout: doc
title: Cross-compilation
---

# Cross-compilation

CLAP cross-compiles out of the box because the pinned Zig toolchain carries every target in one install — no separate cross-GCC, no sysroot hunting, no per-target toolchain packages.

## Documented profiles

`clap targets` prints the current list:

| Profile | Target triple |
| --- | --- |
| `windows-x86_64` | `x86_64-windows-gnu` |
| `windows-arm64` | `aarch64-windows-gnu` |
| `linux-x86_64` | `x86_64-linux-gnu` |
| `linux-arm64` | `aarch64-linux-gnu` |
| `linux-x86_64-musl` | `x86_64-linux-musl` (static) |
| `linux-arm64-musl` | `aarch64-linux-musl` (static) |
| `macos-x86_64` | `x86_64-macos` |
| `macos-arm64` | `aarch64-macos` |

```bash
clap build main.c --profile windows-x86_64
# or the same thing explicitly:
clap build main.c --target x86_64-windows-gnu
```

Any Zig/Clang target triple works with `--target`, not just the presets.

## What the artifacts look like — verified

Every row below was produced on an x86-64 Linux host with CLAP 0.49.x and inspected with `file`:

| Command | Artifact |
| --- | --- |
| `--target x86_64-windows-gnu` | `PE32+ executable (console) x86-64` plus a `.pdb` debug database |
| `--target aarch64-linux-gnu` | `ELF 64-bit ARM aarch64, dynamically linked, interpreter /lib/ld-linux-aarch64.so.1` |
| `--target aarch64-macos` | `Mach-O 64-bit arm64 executable` |
| `--target x86_64-linux-musl` | `ELF 64-bit x86-64, statically linked` |

The musl row is the distribution trick worth knowing: **Linux musl targets produce fully static binaries with no runtime dependencies at all.** The x86-64 musl build above was executed directly on the build host and printed its output — a genuinely portable Linux binary in one command:

```bash
clap build main.c --profile linux-x86_64-musl
# or equivalently: clap build main.c --target x86_64-linux-musl
```

## Honest caveats

- **gnu triples are dynamic.** An `aarch64-linux-gnu` binary expects aarch64 glibc on the target machine (`/lib/ld-linux-aarch64.so.1` must exist). For dependency-free Linux artifacts use the musl triples.
- **macOS artifacts are unsigned.** The Mach-O is real and correctly formed, but running it on a Mac involves the usual Gatekeeper dance for unsigned binaries; distribution to macOS users is a signing/notarization question, not a compilation one.
- **Cross-building is not cross-testing — except Linux-on-Linux, and Windows-through-wine.** macOS artifacts never execute on a foreign host. But on a Linux host with qemu-user installed (`sudo apt install qemu-user`), `clap run`/`clap test` execute foreign-architecture Linux binaries transparently: either directly through binfmt_misc when it is registered, or through the `qemu-<arch>` binary when only that is present. Verified end-to-end: an `aarch64-linux-musl` binary built on x86_64 prints its output through `clap run` with zero extra flags. Static musl builds are the reliable shape — dynamic gnu binaries may miss their loader inside qemu. Without qemu-user the honest refusal stands, now with the install hint.
- **Windows PE binaries execute transparently through wine when it is installed** (`sudo apt install wine64`): `clap run --profile windows-x86_64` and `clap test` run the exact PE artifact a Windows user receives, linked against the real mingw runtime. Be honest with yourself about what this proves: wine is API *emulation*, not real Windows — a passing smoke test under wine is evidence the binary is well-formed and the mingw runtime works, not that the program behaves correctly on actual Windows. `clap doctor` reports the capability on its own cross-run line labeled as emulation, and without wine the honest refusal stands with the install hint.
- Windows artifacts (`.exe` + `.pdb`) have additionally been executed on real Windows machines as part of platform validation; PE output is not merely well-formed but runnable.

## WebAssembly: the wasm profile

`--profile wasm` targets wasm32-wasi and names the artifact `.wasm` — verified end-to-end beyond compilation: modules built through the profile execute in wasmtime and produce their computed output (see PLATFORM_VALIDATION). When wasmtime is installed, `clap run --profile wasm` and `clap test --profile wasm` execute transparently, the same contract qemu-user provides for foreign Linux architectures; `clap doctor` reports the runtime's availability on the cross-run lines. Any WASI runtime (wasmtime, wasmer, Node.js `WASI` API) runs the module — C to the browser edge with the same one-command install. Transparent execution preopens the working directory (`wasmtime --dir .`): WASI's default sandbox denies all filesystem access, so programs reading their own data files would otherwise fail for reasons invisible in the source — the grant matches what native execution already means.

## Browser WebAssembly: freestanding wasm and the wasm-game template

The `wasm` profile targets wasm32-wasi — sandboxed system interfaces for server and CLI runtimes. Browsers are a different target: `wasm32-freestanding` — no libc, no WASI, the module is a bare compute kernel the page wires to the DOM itself. `clap init game --template wasm-game` scaffolds the complete contract: `game.c` is the whole game (input, rules, rendering — a playable snake), compiled to a few kilobytes of WebAssembly with zero JavaScript game logic; `index.html` is about thirty lines of glue that copies the framebuffer onto a canvas and reports which keys are held. Build and serve statically:

```bash
clap init game --template wasm-game && cd game
clap run   # builds <name>.wasm, serves the project statically, opens the browser
```

`clap run` means something specific for a browser module: there is no WASI and no entrypoint a runtime could call — the page *is* the runtime — so run is exactly what you would type next anyway: a local static server plus your browser. `clap test` on a freestanding project fails honestly instead of dumping wasmtime's raw import error: browser modules cannot execute outside a page, test the logic with a native build.

The mechanism is plain wasm attributes, no frameworks: C declares `__attribute__((import_module("env"), import_name("key_state")))` for functions the page provides, and `__attribute__((export_name("step")))` for functions the page calls — memory is exported automatically, so the page reads the framebuffer straight out of the module's linear memory. Verified end-to-end in a real browser: keyboard input drives the game, the framebuffer animates, wall collisions end the round exactly as the C rules say (see PLATFORM_VALIDATION). The same shape extends to sound (one import calling WebAudio), persistence (one import calling localStorage), gamepads — each a small addition on the JavaScript side of the contract.

## Beyond the presets: other zig targets

The profiles are conveniences — `--target` accepts any zig target triple. Targets zig cannot fully support (missing libc pieces) fail with zig's own diagnostics; the honest boundary is zig's target support matrix, not CLAP's.

## Multi-target matrix builds

`--profile` repeats, so a release matrix is one command:

```bash
clap build main.c --profile windows-x86_64 --profile linux-arm64 --profile macos-arm64
```

Each artifact lands next to the sources as `<stem>-<profile>[.exe]`.
