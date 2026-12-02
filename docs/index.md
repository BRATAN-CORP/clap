---
layout: default
title: CLAP — zero-setup C/C++ compiler frontend
---

# CLAP Compiler

**Compile C and C++ on a clean machine with nothing but `pip`.** No MinGW, no Visual Studio, no Xcode, no manual toolchain setup.

```bash
pip install clap-compiler
clap init hello && cd hello
clap run
# → Hello from CLAP
```

## Why

Onboarding a C/C++ environment usually means installing a compiler, a build system, a generator, and making them find each other — differently on every OS. CLAP collapses that to one command: it bootstraps a pinned, SHA-256-verified private Zig toolchain into your user cache and wires CMake/Ninja in automatically. Your system stays clean; your builds stay reproducible.

## What you get

- **Zero setup** — private pinned toolchain, verified by hash, no admin rights needed
- **C and C++** — mixed projects link correctly with the C++ driver
- **Direct and CMake modes** — single-file quick runs or real CMake/Ninja projects
- **Tests and coverage** — parallel test execution, HTML/JSON/Cobertura coverage, line/branch gates
- **Dependency metadata** — pkg-config integration with lock files and actionable diagnostics
- **Cross-platform** — validated natively on Windows, macOS, and Linux
- **IDE integration** — VS Code extension with one-click build/run/test, diagnostics, walkthrough
- **Agent-friendly** — stable `--json` output for CI and AI tooling

## Install

| Channel | Command |
| --- | --- |
| PyPI | `pip install clap-compiler` |
| Scoop | `scoop bucket add clap https://github.com/BRATAN-CORP/scoop-clap` + `scoop install clap` |
| Portable zip | `clap-portable.zip` from [releases](https://github.com/BRATAN-CORP/clap/releases) — fully self-contained, no Python needed |
| VS Code | [CLAP Compiler on the Marketplace](https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler) |

## Documentation

- [README and quickstart](https://github.com/BRATAN-CORP/clap#readme) · [на русском](https://github.com/BRATAN-CORP/clap/blob/main/README.ru.md)
- [Documentation index](README.md)
- [Troubleshooting](TROUBLESHOOTING.md)
- [Coverage guide](COVERAGE.md)
- [Performance measurements](PERFORMANCE.md)
- [Platform validation evidence](PLATFORM_VALIDATION.md)
- [Roadmap](ROADMAP.md)

## Status

MIT-licensed open source. [Changelog](https://github.com/BRATAN-CORP/clap/blob/main/CHANGELOG.md) · [Issues](https://github.com/BRATAN-CORP/clap/issues) · [Releases](https://github.com/BRATAN-CORP/clap/releases)
