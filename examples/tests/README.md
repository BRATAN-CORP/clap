# Independent direct tests

This directory contains two self-contained C test executables. Run them sequentially:

```bash
clap test examples/tests
```

Or explicitly select them with a cross-platform glob and run independent binaries in parallel:

```bash
clap test "examples/tests/*.c" -j 2 --junit-xml build/test-results.xml
```

Directory expansion is intentionally conservative: only direct `.c`/`.cpp` children of a directory named `test` or `tests` are selected, and only when that directory is not itself a CLAP or CMake project. Use explicit glob patterns for recursive or narrower selections. Parallel execution is opt-in because independently built tests can still share files, ports, or other external resources.
