---
layout: doc
title: CLAP roadmap
---

# CLAP roadmap

This roadmap is a working engineering plan, not a promise of dates. Items are ordered by user value and implementation risk. Completed entries stay visible so the next milestone can be understood from the repository itself.

## Recently completed

- Incremental Ninja direct builds with dependency-file tracking.
- `clap bootstrap --warmup` for cold-start preparation.
- Build profiles, `pkg-config` support, `clap.lock.json` dependency locking, and `clap deps` introspection.
- `clap inspect` with an additive-stable JSON schema and `schema/project-v1.json` for `clap.toml` validation.
- JUnit XML output for direct tests and native per-test CTest JUnit output for CMake tests.
- Conservative zero-config source autodiscovery.
- Windows Unicode paths, deep project paths, and process-tree interruption hardening.
- `vcpkg` integration and mergeable VS Code configuration generation.
- Build timing diagnostics, including conservative per-edge `timing_steps` for direct Ninja builds.
- Cached toolchain lifecycle/integrity commands.
- Direct, aggregate multi-test, and CMake GCC/Clang coverage reports with branch-aware Cobertura XML.
- Reproducible local benchmark measurements for cold, no-op, incremental, coverage-report, object-cache, raw-compiler, and raw-CMake comparison builds.
- Opt-in content-addressed object cache for direct and CMake GCC/Clang/Zig Ninja builds.
- A lightweight automatic GitHub CI gate plus `scripts/ci-local.sh` for maintainer-side validation.
- A reproducible cross-platform validation script with recorded Linux, macOS, and Windows evidence.
- A source-built VS Code extension scaffold with compile/tests/local `.vsix` packaging and explicit non-Marketplace positioning.
- Bash, Zsh, and Fish completion generation from live CLI parser metadata, with Bash/Fish runtime and zsh syntax validation where shells exist.
- Coverage threshold gates and self-contained HTML coverage summaries.
- Versioned dependency lock schema plus concrete dependency remediation actions in `clap deps`.
- Parallel-scaling benchmark scenarios and refreshed measured performance evidence.
- Real VS Code extension-host validation.
- Homebrew packaging validated natively on macOS while remaining unpublished; the Scoop package is validated natively and published in the existing public bucket.
- Direct static-library project scaffolding.
- Manifest-mode vcpkg validation with explicit `pkg-config`/MSVC prerequisite guidance in `clap deps`.
- ARM64 Linux/Windows cross-build profiles validated through real AArch64 artifact inspection.
- Transparent npm and Chocolatey packaging drafts, local npm wrapper validation, and an honest winget design note.
- VS Code native compiler diagnostics and task-provider discovery validated in a real extension host.
- Direct-test glob selection, opt-in parallel execution, sequential/CTest fail-fast behavior, aggregate JUnit output, and a generated test-project template.
- `clap doctor` dependency/cache diagnostics covering pkg-config and object-cache usage.
- Dependency-lock package-set staleness diagnostics with declared/locked counts and fail-closed `clap deps` behavior.
- Release verification guidance covering exact hashes, post-install consistency, attestations, and maintainer checks.
- End-to-end Chocolatey validation on real Windows Chocolatey plus Docker-based Arch/AUR and Nix build/install/compile validation.
- Native Windows/macOS validation of the published PyPI 0.42.0 artifact.
- VS Code zero-config activation, cancellable process-tree-aware commands, file-watch status refresh, native task metadata, MSVC-style diagnostic parsing, multi-root workspace-aware command/task resolution, and real-CLAP extension-host validation.
- VS Code Marketplace publication through GitHub OIDC Trusted Publishing, ordinary-emoji icon/attribution, project-template creation, Marketplace-ready README/one-click editor actions, Getting Started walkthrough, configure/build follow-through, and running-state status cancellation.
- Watch mode (`--watch`/`-w`) for build/run/test with dependency-free polling and process-tree-aware restarts.
- VS Code debugger launch configuration generation in `clap vscode` (gdb/lldb/cppvsdbg, merge-safe).
- Interactive integrated-terminal execution validated natively on Windows PowerShell and macOS, including focus/reuse fixes in extension 0.2.6.
- Truthful Windows portable artifact (embedded CPython + pinned CMake/Ninja + native launcher) validated on stripped-PATH Windows, attached to the 0.44.0 release, with a winget manifest draft; Snap package built in managed core24 LXD and validated end to end.
- GitHub Pages project site published from `docs/` with a landing page and documentation index.
- Pinned-by-SHA GitHub Actions with grouped Dependabot updates and lazy-import startup reduction (~35% faster module import).

## Active engineering priorities

### 1. Coverage and CI quality gates

Goal: make coverage enforceable in ordinary CI, not only visible after the fact.

- Keep Windows GCC/MinGW coverage expectations visible in docs and revalidate after changes to report generation; the pinned-Zig limitation remains explicit.

### 2. Dependency workflows

Goal: make non-trivial C/C++ projects reproducible without turning CLAP into another package manager.

- Validate more real pkg-config dependency shapes on Windows/macOS without implying that vcpkg or system package installation is automatic.

### 3. Build performance and cache behavior

Goal: reduce repeated compile cost beyond Ninja's per-project incremental behavior and make regressions visible.

- Reduce the fixed overhead visible in object-cache hits for many small translation units; measurements now distinguish fixed startup/restore/link cost from compile scaling.
- Keep per-edge timing semantics conservative: cache hits and no-op edges must not be presented as fresh compiler work.

### 4. IDE integration

Goal: make editor setup close to zero while remaining honest about what is generated.

- Native VS Code Test Explorer integration so direct/CTest tests appear in the standard testing UI instead of only behind commands.
- Continue measuring real VS Code extension usability in ordinary editing sessions beyond the validated command/task/cancellation/status/multi-root/terminal basics.
- Keep `clap vscode` merge behavior conservative and covered by regression tests.

### 5. Distribution and installation

Goal: meet users in the package managers they already use.

- Keep PyPI as the primary install path.
- npm, Homebrew, Chocolatey, AUR, and Nix drafts now have validation evidence, Scoop is published, Chocolatey is submitted for moderation, the Snap package is built/validated and the winget portable artifact plus manifest draft exist; both are attached to/drafted against the 0.44.0 release. Store submissions remain maintainer-credential-gated.
- Publish externally only when the required accounts and credentials exist; drafts must never be represented as published packages.

### 6. Cross-platform validation

Goal: keep Windows and macOS behavior real instead of assumed.

- Use existing Windows/macOS validation sessions for user-visible platform changes.
- Keep hosted GitHub CI lightweight and run expensive platform validation locally or on maintainers' machines where possible.
- Re-run cross-platform validation after changes that affect process spawning, path handling, toolchain discovery, coverage, or object caching.

### 7. Repository evidence and documentation

Goal: make the project easy to evaluate without marketing claims.

- Add terminal screenshots or lightweight SVG demos for important workflows when they communicate something README text cannot.
- Keep README, README.ru, examples, schemas, shell completions, and changelog synchronized with real behavior.
- Add troubleshooting entries only after reproducing the underlying problem.

### 8. Developer-experience features

Goal: grow the core workflows that make CLAP feel like a complete toolchain rather than a bootstrapper.

- Bootstrap a single-header test framework (doctest) into the toolchain cache so `clap test` supports real assertions/matchers out of the box, pinned and hash-verified like the Zig toolchain.
- Release automation that rebuilds and attaches the Windows portable zip and Snap artifact during the release workflow instead of manual maintainer steps.
- Lightweight terminal demos (SVG/GIF) for the init/run/watch/coverage workflows in the README and project site.

## Explicit non-goals

- CLAP is not a new C-like or Python-like programming language.
- CLAP is not a reimplementation of a C/C++ compiler.
- CLAP does not vendor or re-sign third-party package-manager artifacts as if they were first-party releases.
- CLAP does not claim coverage, sanitizer, or platform support that the pinned toolchain cannot provide.
