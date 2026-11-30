# CLAP

CLAP is a small, predictable C/C++ build entry point for Windows, Linux, and macOS. Its first release removes the setup guessing that makes C and C++ difficult for an AI agent or a beginner. It finds an installed compiler, builds with an argument list instead of a shell command, preserves source diagnostics, and can return JSON.

The package is a build frontend. It uses a real C/C++ toolchain such as LLVM/Clang, MinGW, Visual Studio Build Tools, or Zig. This gives students standard C/C++ behavior and lets existing projects compile without rewriting source code.

## Install

```text
python -m pip install clap-compiler
```

On Windows, install one compiler once. LLVM is a good classroom default. Visual Studio Build Tools and MinGW are also supported. Zig can act as a portable C/C++ toolchain.

## Commands

```text
clap doctor
clap init hello
cd hello
clap run main.c
clap build main.cpp -o hello.exe
clap build main.c --json
clap run main.clap
```

`--json` is intended for agents. It returns the command, selected toolchain, output path, and diagnostics with file, line, column, severity, and code where the compiler provides them.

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

For a school or university, distribute a pinned Python environment and one approved toolchain image or installer. Lessons can then use the same `clap init`, `clap build`, and `clap run` commands on every supported operating system.

## Development

```text
python -m pip install -e .
python -m clap_compiler.cli doctor
```

MIT License.
