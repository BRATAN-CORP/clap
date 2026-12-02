# Testing the first C/C++ build separately from the second

Draft for Linux Magazine, prepared with AI assistance. The walkthrough was exercised on Ubuntu 26.04 under WSL.

An incremental build can be fast even when the first build is difficult to reproduce. The second run already has a compiler, CMake’s configuration and Ninja’s dependency records. To find the cost of starting from scratch, measure toolchain setup, the first build and an unchanged rebuild separately.

## Start with an isolated environment

This walkthrough uses the `clap-compiler` Python package as a frontend to CMake and Ninja. The CMake template creates a small C example. The CLI can provision a pinned Zig toolchain and verify the downloaded archive before extracting it. On a Linux system with Python and its `venv` module available, create a scratch directory and separate the experiment from your regular user cache.

```sh
work=$(mktemp -d)
cd "$work"
python3 -m venv .venv
. .venv/bin/activate
export XDG_CACHE_HOME="$work/cache"
python -m pip install 'clap-compiler==0.44.0'
clap --version
clap init hello --template cmake
cd hello
```

Record the operating system, CPU architecture and Python version. From this point, start each measurement in the same terminal so the build sees the same Python environment and cache directory.

## Measure setup, build and rebuild

```sh
time clap bootstrap
time clap cmake .
time clap cmake .
find . -name compile_commands.json
```

The bootstrap measurement shows how long toolchain preparation takes in this environment. It depends on network conditions and the state of the cache. The first build includes the work needed to configure the project and compile it. The unchanged rebuild tests what CMake and Ninja can reuse. Keep the three measurements separate when comparing machines. Report any preinstalled tools and the compiler actually selected.

On Ubuntu 26.04 under WSL (x86-64, Python 3.14.4, CLAP 0.44.0), the completed bootstrap installed Zig 0.17.1 in 19.84 seconds. An earlier bootstrap attempt in the same scratch directory had reached a 55-second session timeout, so 19.84 seconds cannot be treated as an independent cold-download measurement. The first CMake build took 38.52 seconds and an unchanged rebuild took 0.35 seconds. Both used private Zig, and the build directory contained `build.ninja` and `compile_commands.json`. These timings describe one tiny sample project on one machine.

Next, change a line in one source file and rebuild. Compare that output with the unchanged rebuild to see which commands Ninja reruns. If you want to test cold configuration again, use another fresh project directory. If you also want to measure toolchain setup again, use another empty cache directory.

## Compare the compiler settings with CI

Open the `compile_commands.json` in the CMake build directory. Compare a translation unit against the equivalent database generated in CI. Start with the target, language standard, include paths and macro definitions. Working directories and absolute paths can legitimately differ across machines, so compare their purpose instead of treating every textual difference as a failure.

The database describes compilation commands. It does not record every input needed to reproduce a build, such as the contents of the headers or libraries available on the machine. Record those dependencies separately when they affect the experiment.

Once the setup is repeatable, a useful regression check is to run both cold and warm builds after changing the toolchain or build preset. Inspect the compiler settings and the build outputs alongside the elapsed times. That lets you tell a cache improvement from a change in what the project actually built.

- [CLAP source and build instructions](https://github.com/BRATAN-CORP/clap)
- [Compilation database documentation](https://github.com/BRATAN-CORP/clap/blob/main/docs/COMPILE_COMMANDS.md)
