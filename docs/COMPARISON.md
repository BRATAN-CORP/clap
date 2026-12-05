# CLAP compared, honestly

The question every thread asks: why not `gcc main.c`, CMake, Meson, xmake, or just install MSVC? Straight answers.

## vs `gcc main.c` / `clang main.c`

If the compiler is already installed and the project is one file, you do not need CLAP — we say so in the README. The difference appears at the second file, the first test, the first library, the first release binary for another OS, and the first machine that does not have a compiler (every fresh Windows install). CLAP is for everything after `gcc main.c` stops being the whole story.

## vs installing MSVC / MinGW / MSYS2 manually

MSVC is a multi-gigabyte installer with a license workflow. MinGW means picking a distribution and editing PATH. MSYS2 is a whole environment with its own package manager to learn. winlibs is genuinely good — and still leaves you writing flags, makefiles, test runners, dependency pinning and CI yourself. CLAP bootstraps a pinned, hash-verified clang (via zig cc) into your user cache in one command and never touches system state. If you already have a working compiler setup you like, CLAP does not replace it — it can use it.

## vs CMake

CMake is a meta-build-system generator with a language of its own; the learning curve is the complaint that launches threads like ours. CLAP is not a CMake replacement for large existing projects — instead `clap cmake .` *drives* your existing CMake project with the pinned toolchain (cmake, ninja, compiler all provisioned by CLAP, zero host tooling). For new small-to-medium projects, clap.toml is deliberately trivial: name, sources, done. Honest boundary: huge multi-platform monorepos with intricate install/export logic are CMake's home turf.

## vs Meson + Ninja

Meson is the closest philosophical neighbor: sane defaults, fast, python-based. The differences are setup and scope: Meson still needs a compiler installed separately (and ninja, and pkg-config, each per-OS), while CLAP brings the entire toolchain itself, pinned and verified. Meson has no curated one-word dependency registry with hash-verified vendoring, no `run`-immediacy for single files, no cross-run through qemu. Meson's dependency and machine-file machinery is more powerful for complex projects; CLAP deliberately does not compete there.

## vs xmake

xmake is impressive and further along in years: lua-based, its own package manager, wide platform support. The honest differences: xmake is a full build system you adopt, CLAP is a zero-setup frontend you can drop into a directory of loose .c files; xmake's toolchain management exists but its default flow still leans on system compilers, while CLAP's pinned zig-cc bootstrap is the core feature rather than an option; CLAP ships editor integration (native Test Explorer, debugging) and hash-pinned curated dependencies out of the box. xmake is the better answer for large cross-platform projects that want a full build-system language.

## vs Bazel / Buck2

Different universe: correctness-at-scale monorepos, remote caching, correctness-hermetic builds. If you need them you already know. CLAP is the opposite end: zero-setup immediacy for small-to-medium projects and learning environments.

## The one-paragraph version

CLAP is not trying to replace your build system. It is trying to delete the first hour: no compiler install, no flags archaeology, no dependency ritual, no CI yaml archaeology — with an off-ramp to the real tools (CMake interop, compile_commands.json, compiler-of-choice) when the project outgrows the simple path.
