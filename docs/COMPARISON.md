# CLAP compared, honestly

The question every thread asks: why not `gcc main.c`, CMake, Meson, xmake, or just install MSVC? Straight answers.

## vs `gcc main.c` / `clang main.c`

If the compiler is already installed and the project is one file, you do not need CLAP — we say so in the README. The difference appears at the second file, the first test, the first library, the first release binary for another OS, and the first machine that does not have a compiler (every fresh Windows install). CLAP is for everything after `gcc main.c` stops being the whole story.

## vs installing MSVC / MinGW / MSYS2 manually

MSVC is a multi-gigabyte installer with a license workflow. MinGW means picking a distribution and editing PATH. MSYS2 is a whole environment with its own package manager to learn. winlibs is genuinely good — and still leaves you writing flags, makefiles, test runners, dependency pinning and CI yourself. CLAP bootstraps a pinned, hash-verified clang (via zig cc) into your user cache in one command and never touches system state. If you already have a working compiler setup you like, CLAP does not replace it — it can use it.

## vs CMake

CMake is a meta-build-system generator with a language of its own; the learning curve is the complaint that launches threads like ours. CLAP is not a CMake replacement for large existing projects — instead `clap cmake .` *drives* your existing CMake project with the pinned toolchain (cmake, ninja, compiler all provisioned by CLAP, zero host tooling). For new small-to-medium projects, clap.toml is deliberately trivial: name, sources, done. Honest boundary: huge multi-platform monorepos with intricate install/export logic are CMake's home turf.

## vs Meson + Ninja

Meson is the closest philosophical neighbor: sane defaults, fast, python-based. The differences are setup and scope: Meson still needs a compiler installed separately (and ninja, and pkg-config, each per-OS), while CLAP brings the entire toolchain itself, pinned and verified. Meson has no curated one-word dependency registry with hash-verified vendoring, no `run`-immediacy for single files, no cross-run through qemu. And where the tree already speaks meson, `clap init --adopt` interprets it natively — the real meson language with subproject composition, wrap fetching, gnome/wayland module codegen and compile-then-run generators, no meson or ninja install in the loop: wlroots converts 136/136 targets with libwlroots-0.21.so archiving inside its own dependency composition, pipewire builds 676 of 680, cairo and fribidi convert byte-exact. Meson's machine-file and cross-file machinery still covers ground CLAP does not; for a single-machine native build the adoption path is the zero-setup one.

## vs xmake

xmake is impressive and further along in years: lua-based, its own package manager, wide platform support. The honest differences: xmake is a full build system you adopt, CLAP is a zero-setup frontend you can drop into a directory of loose .c files; xmake's toolchain management exists but its default flow still leans on system compilers, while CLAP's pinned zig-cc bootstrap is the core feature rather than an option; CLAP ships editor integration (native Test Explorer, debugging) and hash-pinned curated dependencies out of the box. xmake is the better answer for large cross-platform projects that want a full build-system language.

## vs Bazel / Buck2

Different universe: correctness-at-scale monorepos, remote caching, correctness-hermetic builds. If you need them you already know. CLAP is the opposite end: zero-setup immediacy for small-to-medium projects and learning environments.

## vs emscripten

emscripten is the serious tool for porting existing C/C++ software to the web: a full SDK with its own clang, a libc and POSIX emulation layer, SDL/OpenGL ports — hundreds of megabytes of toolchain you install and activate, and in return large real codebases (games, engines, whole desktop applications) can cross over. CLAP's browser target is the opposite trade: zero setup beyond the pip install you already have, output measured in kilobytes — but freestanding, no libc, no POSIX. You write against a small explicit import contract (the page provides key state, sound, persistence; the module provides the game), which is exactly the right shape for a small new game or an interactive page module, and exactly the wrong shape for porting a large existing codebase. If you are porting, use emscripten. If you are writing something new and small, `clap init snake --template wasm-game` is one command and the first frame is already playable.

## The one-paragraph version

CLAP is not trying to replace your build system. It is trying to delete the first hour: no compiler install, no flags archaeology, no dependency ritual, no CI yaml archaeology — with an off-ramp to the real tools (CMake interop, compile_commands.json, compiler-of-choice) when the project outgrows the simple path.
