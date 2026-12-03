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
- **Cross-building is not cross-testing.** `clap build`/`clap run` cross-compile, but `run` executes the artifact on the host — so `run` only makes sense for the host target. `clap test` for a non-host target builds but does not execute the test binary.
- Windows artifacts (`.exe` + `.pdb`) have been executed on real Windows machines as part of platform validation; PE output is not merely well-formed but runnable.

## Multi-target matrix builds

`--profile` repeats, so a release matrix is one command:

```bash
clap build main.c --profile windows-x86_64 --profile linux-arm64 --profile macos-arm64
```

Each artifact lands next to the sources as `<stem>-<profile>[.exe]`.
