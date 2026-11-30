# Changelog

## 0.3.0

The first public-shaped release: CLAP is now explicitly a zero-setup C/C++ compiler frontend, not a language experiment.

### Added

- pinned Zig 0.17.1 bootstrap with SHA-256 and exact-size verification;
- safe archive extraction with path traversal checks;
- direct C, C++, and mixed C/C++ builds;
- `clap.toml` project configuration;
- `doctor`, `bootstrap`, and `init` commands;
- CMake project support through pinned Python `cmake` and `ninja` packages;
- structured `--json` output for editors and automation;
- Windows, Linux, and macOS CI, including Windows native and cross-compile smoke tests;
- bilingual documentation, runnable examples, and release packaging workflow.

### Fixed

- C sources are no longer compiled as C++ when a system compiler is used;
- relative executables now run correctly on Linux and macOS;
- Windows outputs receive `.exe` where appropriate;
- Windows fallback prefers GNU compilers before a potentially mismatched Clang/MSVC installation.

## Before 0.3.0

The repository contained a very small proof of concept and a short-lived `.clap` syntax experiment. That direction was removed: CLAP is a compiler frontend, not another programming language.
