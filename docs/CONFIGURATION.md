---
layout: doc
title: Configuration reference
---

# clap.toml configuration reference

Everything in `clap.toml` lives under one `[project]` table. Unknown keys are rejected with an error rather than silently ignored — a typo never silently disables a flag. CLI arguments override the file for the invocation.

## Sources and output

```toml
[project]
name = "myapp"                # default output name (default: "main")
sources = ["src/**/*.c"]      # glob patterns expand recursively
exclude_sources = ["src/generated/**"]  # removed from the expanded sources
entry = "src/main.c"          # the translation unit with main(), when ambiguous
output = "bin/myapp"          # explicit output path; default derives from name/target
artifact = "exe"              # exe | object | static | shared | asm | preprocess
```

## Compilation

```toml
flags = ["-Wall", "-Wextra"]  # extra compile flags, order preserved
link_flags = ["-lm"]          # linker-only flags
includes = ["include", "vendor/json/include"]  # -I search paths
defines = ["NDEBUG", "APP_VERSION=2"]          # -D preprocessor defines
std = "c17"                   # shared C/C++ standard shortcut
c_std = "c17"                 # C standard specifically
cpp_std = "c++20"             # C++ standard specifically
warnings = true               # enable the compiler warning set
warnings_as_errors = true     # promote warnings to errors
sanitizers = ["address", "undefined"]  # where the zig toolchain supports them
release = true                # optimized build, no debug info
debug = true                  # force debug build (the default)
```

## Libraries and packages

```toml
libraries = ["sqlite3"]       # -l link libraries
library_paths = ["lib"]       # -L search paths
packages = ["openssl", "libpng"]  # pkg-config packages — cflags/libs resolve automatically
vcpkg_root = "C:/vcpkg"       # opt into vcpkg manifest mode
vcpkg_triplet = "x64-windows" # defaults to project config, VCPKG_DEFAULT_TRIPLET, or host
```

`packages` is the zero-friction path for system dependencies — see `clap lock`, `clap deps`, and the dependency documentation for the locking workflow.

## Build behavior

```toml
target = "x86_64-windows-gnu" # cross-compilation triple; CLI --target/--profile override
compiler = "zig"              # toolchain preference; default resolves the pinned zig
ninja = true                  # force ninja on/off (default: on when available)
jobs = 8                      # parallel compile jobs
compile_commands = true       # always emit compile_commands.json for editor tooling
sbom = true                   # emit a software bill of materials with each build
object_cache = true           # cache object files across builds (integrity-verified)
```

## Platform overrides

Per-target additions merge on top of the base configuration when the build target matches:

```toml
[project]
libraries = []

[project.platform.windows]
libraries = ["ws2_32"]        # winsock only where it exists

[project.platform.linux]
libraries = ["pthread"]
```

The override tables are exactly `windows`, `linux`, and `macos` — matched from the target triple — and only list-valued keys are accepted inside them: `flags`, `link_flags`, `includes`, `defines`, `libraries`, `library_paths`, `packages`. Override values append to the base lists rather than replacing them.

## Discovery rules

`clap` walks up from the working directory looking for `clap.toml`, so any subdirectory of the project behaves like the root. With no configuration file at all, the unambiguous `main.c`/`main.cpp` convention applies — configuration is opt-in, not required.

## Minimal example

```toml
[project]
name = "hello"
sources = ["src/**/*.c"]
warnings = true

[project.platform.windows]
libraries = ["ws2_32"]
```

The keys above are the complete accepted set as of CLAP 0.50 — anything else in `[project]` fails fast with `unknown [project] keys`, which is the reference working as intended.
