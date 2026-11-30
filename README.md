# CLAP

CLAP is a small, predictable C/C++ build entry point for Windows, Linux, and macOS. It bootstraps a private, self-contained Zig C/C++ toolchain on first build, so a user does not need to install MinGW, Visual Studio, LLVM, or configure PATH. It builds with an argument list instead of a shell command, preserves source diagnostics, and can return JSON.

The package is a build frontend. It prefers an existing compiler when one is available and otherwise downloads Zig into the per-user CLAP cache. Zig supplies the C/C++ frontend, linker, and standard cross-compilation targets in one portable distribution. This gives students standard C/C++ behavior and lets existing projects compile without rewriting source code.

## Install

```text
python -m pip install clap-compiler
```

On the first build, CLAP downloads the matching Zig archive automatically. The archive is stored in the user cache and reused by later builds. Internet access is only required for that first bootstrap. Use `--offline` when the cache has already been populated.

## Commands

```text
clap doctor
clap doctor --offline
clap init hello
cd hello
clap run main.c
clap build main.cpp -o hello.exe
clap build main.c --json
clap run main.clap
clap build .
clap cmake . --json
```

`--json` is intended for agents. It returns the command, selected toolchain, output path, and diagnostics with file, line, column, severity, and code where the compiler provides them.

## CMake projects

CLAP recognizes a directory containing `CMakeLists.txt` automatically

```text
clap build .
```

It downloads and caches portable CMake and Ninja on the first CMake build when they are not already installed. The project is configured with Ninja and then built in `build/`. The explicit form is useful in scripts

```text
clap cmake path/to/project --build-dir out/build
clap cmake . --target tests
clap cmake . --cmake-arg=-DCMAKE_BUILD_TYPE=Release
clap cmake . --offline
```

`--offline` requires CMake, Ninja, and a compiler to already be installed or present in the CLAP cache. CMake and Ninja are kept outside the Python package so the PyPI wheel stays small.

## Design direction

The initial package deliberately keeps C/C++ source compatible. Future CLAP language work can add an indentation-friendly frontend and target the same build result contract. The stable command interface means agents, classroom worksheets, and editor integrations will not need to change when that frontend arrives.

The first CLAP syntax is intentionally small and explicit

```text
fn main():
    let answer: int = 40 + 2
    if answer == 42:
        print("the answer")
    return 0
```

Save this as `main.clap`. CLAP translates it to C in a temporary directory and invokes the discovered C compiler. Unsupported syntax produces a file and line diagnostic so the language can grow without silently changing the meaning of a program.

For a school or university, distribute only Python and CLAP. The first run provisions the same compiler family for every student, while an administrator can pre-populate the CLAP cache for a network-free classroom.

## Development

```text
python -m pip install -e .
python -m clap_compiler.cli doctor
```

MIT License.
