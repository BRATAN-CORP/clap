# CLAP

CLAP is a zero-setup C/C++ compiler frontend for Windows, Linux, and macOS. It is designed for students, small projects, and automation that need `clap build` to work without first installing MinGW, Visual Studio Build Tools, Xcode Command Line Tools, or configuring `PATH`.

CLAP is not a new compiler implementation and it is not a Python-like programming language. It is a predictable build entry point. On first use it installs a pinned, checksum-verified Zig toolchain into the user cache and invokes `zig cc` or `zig c++`. Zig supplies the Clang frontend, linker, C/C++ runtimes, and cross-compilation machinery. If the private toolchain is unavailable, CLAP can fall back to an installed system compiler.

## Install

From this repository:

```text
python -m pip install git+https://github.com/BRATAN-CORP/clap.git
```

After the package is published to PyPI, the intended command is:

```text
python -m pip install clap-compiler
```

Python 3.9 or newer is required. Internet access is required once for the automatic toolchain download unless the cache is pre-populated.

## Quick start

```text
clap doctor
clap init hello
cd hello
clap run
```

Explicit files also work:

```text
clap build main.c -o hello
clap run main.c
clap run main.c -- argument-for-the-program
clap build main.cpp --release
```

Machine-readable output for editors and agents:

```text
clap build main.c --json
clap run main.c --json
```

The JSON result contains the command, output path, toolchain identity, compiler diagnostics, stdout/stderr, and the child program result for `run`.

## Windows without a preinstalled compiler

On a Windows machine with only Python installed:

```text
python -m pip install git+https://github.com/BRATAN-CORP/clap.git
clap bootstrap
clap run main.c
```

`clap bootstrap` downloads the pinned Zig distribution for the current Windows architecture. After that, builds work offline:

```text
clap build main.c --offline
```

CLAP can also cross-compile a Windows executable from Linux or macOS:

```text
clap build main.c --target x86_64-windows-gnu
```

The default output name receives an `.exe` suffix for Windows targets.

## CMake projects

A directory containing `CMakeLists.txt` can be built directly:

```text
clap build .
clap cmake .
clap cmake . --cmake-target tests
clap cmake . --cmake-arg=-DCMAKE_BUILD_TYPE=Release
clap cmake . --build-dir out/build
```

CLAP uses pinned pip-provided CMake 4.4.5 and Ninja 1.13.2 binaries, so CMake projects do not require a separate manual tool installation. `clap run` does not infer which CMake target is the executable; build the project first and run the produced binary explicitly.


## Project configuration

`clap init` creates a small `clap.toml`:

```toml
[project]
name = "hello-clap"
sources = ["main.c"]
flags = ["-Wall", "-Wextra"]
```

Optional fields:

```toml
std = "c17"
target = "x86_64-windows-gnu"
output = "bin/hello"
```

CLAP searches upward from the current directory for `clap.toml`. Relative source and output paths are resolved from the project root. Command-line files, output, flags, `--std`, and `--target` override or extend project defaults.

## Compiler selection

The selection order is intentionally reproducible:

1. `--compiler NAME_OR_PATH`, when explicitly supplied.
2. The pinned private Zig toolchain in the CLAP cache.
3. A freshly downloaded pinned Zig toolchain, unless `--offline` is set.
4. A system compiler as a fallback when Zig cannot be installed.
5. With `--system`, installed compilers are preferred before the private toolchain.

C sources are compiled with a C driver and C++ sources with a C++ driver. Mixed C/C++ projects are compiled one source at a time in the correct language mode, then linked with the C++ linker driver.

## Toolchain cache and verification

The pinned toolchain is currently Zig 0.17.1. CLAP verifies the archive size and SHA-256 before extraction and extracts archives defensively. The cache is stored in:

- Windows: `%LOCALAPPDATA%\CLAP`
- macOS: `~/Library/Caches/CLAP`
- Linux: `${XDG_CACHE_HOME:-~/.cache}/clap`

Set `CLAP_CACHE` to override the cache root, for example in a classroom image or CI job. `clap doctor` reports the cache and selected compiler without downloading anything.

## Scope and limitations

CLAP removes manual compiler installation for ordinary C and C++ programs. It does not reproduce the entire Visual Studio ecosystem. Projects that require the official Windows SDK exactly as installed by Visual Studio, MSVC-specific ABI details, MFC, ATL, or vendor build systems may still need Visual Studio Build Tools or another project-specific setup.

CLAP is also not a replacement for a large build system. It deliberately handles direct compile-and-link invocations for small projects, education, generated code, and agent workflows.

## Development

```text
python -m pip install -e '.[dev]'
python -m pytest -q
clap doctor --json
```

MIT License.
