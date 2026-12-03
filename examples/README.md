# CLAP examples

| Example | What it demonstrates |
| --- | --- |
| `hello/` | Minimal configured direct executable |
| `zero-config/` | Conservative autodiscovery without `clap.toml` |
| `mixed/` | C and C++ sources compiled with the right drivers and linked as C++ |
| `library/` | Static library artifact generation |
| `cmake/` | Existing CMake project integration |
| `deps-doctest/` | Declared dependencies: doctest pinned in clap.toml, vendored by `clap sync`, tested by zero-argument `clap test` |
| `tests/` | Multiple independent direct test binaries, including directory/glob selection and opt-in parallel execution |
| `pkg-config-zlib/` | Reproducible system dependency resolution through pkg-config and dependency locking |
| `vcpkg-fmt/` | Direct-build wiring for an existing vcpkg installation |
| `vcpkg-manifest-fmt/` | CMake manifest-mode `fmt` project using an existing vcpkg installation |

Dependency examples have external prerequisites documented beside them; they are intentionally not represented as self-contained or automatically installed dependencies.
