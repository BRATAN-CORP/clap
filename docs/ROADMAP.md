# CLAP roadmap

This roadmap is a working engineering plan, not a promise of dates. Items are ordered by user value and implementation risk. Completed entries stay visible so the next milestone can be understood from the repository itself.

## Recently completed

- Incremental Ninja direct builds with dependency-file tracking.
- `clap bootstrap --warmup` for cold-start preparation.
- Build profiles, `pkg-config` support, and `clap.lock.json` dependency locking.
- `clap inspect` with an additive-stable JSON schema.
- JUnit XML output for direct tests and native per-test CTest JUnit output for CMake tests.
- Conservative zero-config source autodiscovery.
- Windows Unicode paths, deep project paths, and process-tree interruption hardening.
- `vcpkg` integration and mergeable VS Code configuration generation.
- Build timing diagnostics and cached toolchain lifecycle/integrity commands.
- Direct GCC/Clang coverage report generation.
- `clap deps` dependency, lock, manual-path, and vcpkg status introspection.
- Reproducible local benchmark measurements for cold, no-op, incremental, coverage-report, and object-cache builds.
- Opt-in content-addressed object cache for direct GCC/Clang/Zig Ninja builds.
- Runnable `pkg-config` zlib and `vcpkg` fmt dependency examples with explicit prerequisites.
- Aggregate coverage reports for multiple independent direct test binaries.
- GCC/Clang CMake coverage reports from CTest or executable runs, with compiler-probe files excluded.
- Cobertura-style `coverage.xml` output for direct, multi-test, and CMake coverage reports.
- A lightweight automatic GitHub CI gate plus `scripts/ci-local.sh` for maintainer-side validation.
- A reproducible cross-platform validation script covering direct/CMake builds, Unicode paths, process-tree termination, toolchain verification, coverage, optional deep paths, and cold-cache runs.

## Active engineering priorities

### 1. Dependency workflows

Goal: make non-trivial C/C++ projects reproducible without turning CLAP into another package manager.

- Validate locked dependencies before building and explain version drift.
- Support project-level dependency metadata for include paths, library paths, libraries, and platform constraints.

### 2. Build performance and cache behavior

Goal: reduce repeated compile cost beyond Ninja's per-project incremental behavior.

- Extend `--timing` measurements with Windows and macOS examples from the existing validation sessions.
- Measure cold, warm, no-op, and cache-hit builds across platforms.
- Investigate lower-overhead cache execution for many small translation units.

### 3. Coverage and test reporting

Goal: make coverage useful in ordinary CI instead of only producing instrumentation files.

- Validate direct coverage reports on Windows and macOS agents.
- Add documented examples for `gcov` and `llvm-cov` output consumption in CI.

### 4. IDE integration

Goal: make editor setup close to zero while remaining honest about what is generated.

- Improve `clap vscode` with clearer merge behavior and schema-backed settings where possible.
- Evaluate a real VS Code extension only after the CLI surface is stable.
- Add documentation for `compile_commands.json` consumers and agent workflows.

### 5. Distribution and installation

Goal: meet users in the package managers they already use.

- Keep PyPI as the primary install path.
- Prepare and validate Homebrew, winget, Scoop, npm wrapper, AUR, and Nix packaging drafts locally.
- Publish externally only when the required accounts and credentials exist; drafts must never be represented as published packages.

### 6. Cross-platform validation

Goal: keep Windows and macOS behavior real instead of assumed.

- Use existing Windows/macOS validation sessions for user-visible platform changes.
- Keep hosted GitHub CI lightweight and run expensive platform validation locally or on maintainers' machines where possible.

### 7. Repository evidence and documentation

Goal: make the project easy to evaluate without marketing claims.

- Add measured comparisons between direct `zig cc`, raw CMake invocation, and CLAP workflows.
- Add terminal screenshots or lightweight SVG demos for important workflows.
- Keep README, README.ru, examples, and changelog synchronized with real behavior.
- Add troubleshooting entries only after reproducing the underlying problem.

## Explicit non-goals

- CLAP is not a new C-like or Python-like programming language.
- CLAP is not a reimplementation of a C/C++ compiler.
- CLAP does not vendor or re-sign third-party package-manager artifacts as if they were first-party releases.
- CLAP does not claim coverage, sanitizer, or platform support that the pinned toolchain cannot provide.
