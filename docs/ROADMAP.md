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
- Bash, Zsh, and Fish completion generation from live CLI parser metadata.

## Active engineering priorities

### 1. Coverage and CI quality gates

Goal: make coverage enforceable in ordinary CI, not only visible after the fact.

- Add line/branch coverage threshold options with clear failure output for direct, aggregate multi-test, and CMake reports.
- Validate coverage reports on Windows when a real GCC/Clang-compatible coverage toolchain is available; keep the pinned-Zig limitation explicit.
- Consider a small self-contained HTML coverage report only if it adds value beyond `.gcov` plus Cobertura XML without requiring a large JavaScript toolchain.

### 2. Dependency workflows

Goal: make non-trivial C/C++ projects reproducible without turning CLAP into another package manager.

- Add a versioned schema for `clap.lock.json` and validate lock files in tests.
- Improve drift/error output so users can tell whether to refresh a lock, fix `PKG_CONFIG_PATH`, or install a system package.
- Validate a manifest-mode vcpkg example end-to-end where vcpkg is already installed; do not bootstrap or vendor vcpkg implicitly.

### 3. Build performance and cache behavior

Goal: reduce repeated compile cost beyond Ninja's per-project incremental behavior and make regressions visible.

- Investigate lower-overhead object-cache execution for many small translation units.
- Add benchmark coverage for parallel compile scaling and repeated no-op timing stability.
- Keep per-edge timing semantics conservative: cache hits and no-op edges must not be presented as fresh compiler work.

### 4. IDE integration

Goal: make editor setup close to zero while remaining honest about what is generated.

- Validate the VS Code extension scaffold in a real extension host before considering Marketplace publication; publication requires a real publisher account and must not be implied beforehand.
- Integrate the `clap.toml` schema into editor workflows where schema-aware TOML tooling supports external schema references.
- Keep `clap vscode` merge behavior conservative and covered by regression tests.

### 5. Distribution and installation

Goal: meet users in the package managers they already use.

- Keep PyPI as the primary install path.
- Prepare and locally validate Homebrew, winget, Scoop, npm wrapper, AUR, and Nix packaging drafts where their formats can honestly represent a Python application.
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

## Explicit non-goals

- CLAP is not a new C-like or Python-like programming language.
- CLAP is not a reimplementation of a C/C++ compiler.
- CLAP does not vendor or re-sign third-party package-manager artifacts as if they were first-party releases.
- CLAP does not claim coverage, sanitizer, or platform support that the pinned toolchain cannot provide.
