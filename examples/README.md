# CLAP examples

| Example | What it demonstrates |
| --- | --- |
| [`horizon/`](horizon/) | A sunrise in 96 terminal frames from one C file. Pass program arguments with `--`, or cross-build a Windows executable |
| `hello/` | Minimal configured direct executable |
| `zero-config/` | Conservative autodiscovery without `clap.toml` |
| `mixed/` | C and C++ sources compiled with the right drivers and linked as C++ |
| `library/` | Static library artifact generation, verified by tests linking the library sources |
| `cmake/` | Existing CMake project integration |
| `deps-doctest/` | Declared dependencies: doctest pinned in clap.toml, vendored by `clap sync`, tested by zero-argument `clap test` |
| `tests/` | Multiple independent direct test binaries, including directory/glob selection and opt-in parallel execution |
| `pkg-config-zlib/` | Reproducible system dependency resolution through pkg-config and dependency locking |
| `vcpkg-fmt/` | Direct-build wiring for an existing vcpkg installation |
| `vcpkg-manifest-fmt/` | CMake manifest-mode `fmt` project using an existing vcpkg installation |
| `synth/` | Two pins composing: hexwave synthesis rendered to a real WAV file through dr-wav |
| `zcat/` | A working gzip decompressor in fifteen lines on the zlib pin — the dependency-defines feature's reason to exist |
| `jsontool/` | A real CLI utility composing three pins — argparse-c for the command line, cjson for the document, tests linking both dependency sources |
| `asciiart/` | Image-to-ASCII converter on the stb-image pin — load any JPEG/PNG, render it in characters |
| `devcontainer/` | Zero-setup development container definition |

Dependency examples have external prerequisites documented beside them; they are intentionally not represented as self-contained or automatically installed dependencies.
