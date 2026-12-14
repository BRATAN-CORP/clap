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

## Generated sources

Real projects generate code: version stamps, embedded assets, protocol bindings. `[[generate]]` entries declare it in the build graph instead of a wiki page of manual steps:

```toml
[[generate]]
output = "src/generated/version.c"
command = "python3 tools/genversion.py"
inputs = ["VERSION", "tools/genversion.py"]
```

The output joins the project sources and compiles like a hand-written file — multi-target projects inherit it through the ordinary `[[targets]]` rules. The command runs in the project root exactly when the output is missing or an input is newer; ninja tracks the staleness, so a no-op build stays a no-op. Outputs must stay inside the project and be compilable sources (`.c`/`.cpp`) or headers (`.h`/`.hpp`). A compilable output joins the project sources; a generated **header** joins nothing — it is included, not compiled — but declaring it matters: every compile edge orders behind its generation and rebuilds when it regenerates, so the first build cannot race the generator and a regenerated `version.h` never leaves consumers compiled against yesterday's constants. (Without the declaration the first clean build can fail on the missing header — include resolution alone does not order anything.) Write-on-change generators keep downstream recompiles minimal.

## Multi-target projects

Real projects produce more than one artifact — a server and its client, a library and its tools. Declare every artifact as a `[[targets]]` entry; each inherits the `[project]` defaults and replaces them per key:

```toml
[project]
name = "myproj"
flags = ["-O2"]               # shared by every target

[[targets]]
name = "core"                 # artifact = "static" produces bin/libcore.a
artifact = "static"
sources = ["src/common/*.c"]

[[targets]]
name = "server"               # produces bin/server
sources = ["src/common/*.c", "src/server/*.c"]

[[targets]]
name = "client"               # produces bin/client
sources = ["src/common/*.c", "src/client/*.c"]
defines = ["CLIENT_BUILD"]    # applies to this target only
```

- `clap build` compiles **every** target; `clap build --only server` compiles one.
- `clap run` executes the target when exactly one is an executable, and otherwise asks for `--only` — `clap run --only client`.
- Target keys **replace** the project-level value rather than merging with it — the only semantics you can predict without reading the implementation. Sharing common sources is one glob line away, as above.
- A target that omits `sources` inherits the project-level list.
- Artifacts land in `bin/<name>` by default (static/shared libraries gain the conventional `lib` prefix); set `output` per target to override. `project.output` cannot be combined with `[[targets]]` — one shared path would overwrite itself.
- Each target compiles in its own scoped build directory, so two targets may compile the same source with different flags without ever mixing objects.
- `clap inspect --json` reports the materialized targets under `project.targets`.

Targets link each other's libraries with `link` — the sibling is built first, automatically, in topological order:

```toml
[[targets]]
name = "core"
artifact = "static"
sources = ["src/core/*.c"]

[[targets]]
name = "server"
sources = ["src/server/*.c"]   # note: src/core is NOT compiled here again
link = ["core"]                # bin/server links bin/libcore.a
```

`link` entries name sibling targets; only `static` and `shared` artifacts can be linked. Tests in `tests/` compile every target's non-`main` translation units as support code, so test executables link the code under test exactly like single-artifact projects. Cycles and unknown names are loud errors. `clap build --only server` still builds `core` first — a dependency is not optional just because the selection is narrow. `clap run --only server` builds the library, then builds and runs the executable.
 `clap dist` packs every executable target into the per-platform archives — the release of a multi-target project is the whole toolbox.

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
lto = true                    # link-time optimization: thin by default, "full" for whole-program; zig supports ELF/wasm targets only
unity = true                  # batch translation units into generated unity sources (8 per batch, or set a number)
object_cache = true           # cache object files across builds (integrity-verified)
```

### Optional features — the `AC_ARG_ENABLE` shape

```toml
[features]
sixel = []

[per-file."image-sixel.c"]
feature = "sixel"
```

Real projects carry opt-in capabilities — tmux's sixel, every `--enable-foo` in the autotools world. Declare the feature in `[features]`, gate units on it with `per-file feature =`, and enable at build time:

```
clap build --features sixel
clap test --features sixel,debug
```

Every enabled feature also rides the compile line as `-DENABLE_<NAME>` — the preprocessor contract autoconf trees write their `#ifdef`s against. Unknown feature names fail the build loud with the declared list — a typo must never read as "feature absent". Ungated units compile either way; featureless projects see no difference.

Adoption extracts `AC_ARG_ENABLE` into the table — opt-in by construction, because default-on versus default-off is buried in shell action scripts and admits no static truth: a feature that was really default-on is a one-line review edit, never a wrong silent default. Units whose stem matches the feature (`sixel.c` outright, `image-sixel.c` by suffix) gate themselves in the written manifest.

### Per-file flag overrides

Real projects always have one file that is special — third-party code that needs warnings off, a hot loop that needs `-O3`. Overrides ride exactly one compile edge:

```toml
[per-file."src/third_party.c"]
flags = ["-w"]

[per-file."src/hot.c"]
flags = ["-O3", "-ffast-math"]
```

A file with overrides opts out of unity batching automatically — batching it would average the specialty away.

### Precompiled headers

Heavy prologues — standard library, platform headers, the project's stable core — cost the same parse in every translation unit. `pch` compiles the header once and force-includes it everywhere:

[project]
pch = "src/pch.h"

Measured on template-heavy C++ (vector/iostream/map/algorithm/memory prologue): 0.68s → 0.16s per translation unit. Editing the header recompiles everything that consumed it — the pch output is an implicit input of every compile edge, so incremental correctness comes from the graph, not from hope. Requires ninja.

## Declared dependencies

The top-level `[dependencies]` table pins vendored libraries declaratively — the reproducible form of `clap vendor`:

```toml
[dependencies.json]
url = "https://github.com/nlohmann/json/releases/download/v3.11.3/json.tar.xz"
sha256 = "d6c65aca6b1ed68e7a182f4757257b107ae403032760ed6ef121c9d55e81757d"
```

Each key is the dependency name and becomes its directory under `vendor/`. `url` must use `https`, `sha256` must be the 64-character lowercase hex digest of the download, and `include` optionally overrides the include root inside the extracted tree (conventional `include/`/`single_include/` layouts are auto-detected otherwise). `sources` optionally lists files inside the dependency tree that must be compiled and linked into the project — this is how compiled (non-header-only) libraries like cJSON or the SQLite amalgamation are consumed: Archives (`.zip`, `.tar.gz`, `.tgz`, `.tar.xz`, `.tar.bz2`) extract into `vendor/<name>/`; anything else is treated as a single file downloaded into `vendor/<name>/`.

`clap add` is the one-command way to write this table. `clap add` also writes the project-dependency forms in one command: `clap add ../core` pins a sibling clap project as a path dependency (the pin is the path itself — nothing vendors), and `clap add --git <url> [--ref <ref>]` pins a git dependency, resolving the remote's current HEAD commit when no ref is given because a pin that moves by itself is not a pin, then cloning it into the cache immediately. For archives: `clap add <url>` downloads the file, computes the SHA-256 pin itself, appends the `[dependencies]` entry, and vendors it immediately; `clap add <name>` uses the curated registry of hash-verified pins — `doctest`, `cjson`, `sqlite`, `nlohmann-json` — where the downloaded bytes are re-verified against the pin before anything is written (the registry is a convenience, never a trust root). Compiled entries in the registry (cjson, sqlite) carry their `sources` so the library links with zero flags. Editing the table by hand works exactly the same. `clap sync` downloads and verifies every declared dependency into `vendor/`. It is idempotent — entries already matching the pin report `up to date` — and it repairs drift: if `vendor/` contents no longer match the pin in `clap.toml`, the configuration wins because it is the source of truth. The download is always hash-verified before any existing tree is touched.

```toml
[dependencies.cjson]
url = "https://github.com/DaveGamble/cJSON/archive/refs/tags/v1.7.18.tar.gz"
sha256 = "3aa806844a03442c00769b83e99970be70fbef03735ff898f4811dd03b9f5ee5"
sources = ["cJSON.c"]
```

Entries are relative paths inside `vendor/<name>/`; a missing file fails the build with the exact remedy. Verified end-to-end: the cJSON recipe compiles `cJSON.c` into the project and `#include <cJSON.h>` resolves with zero flags.

Single-file pins (a URL pointing at one header rather than an archive) treat the payload itself as the source of truth: the live file hash is what drift detection verifies, and the `.clap-vendor-*.json` marker is provenance metadata only. A missing or tampered marker therefore does not block the build — the pin is still exactly what you declared — and `clap sync` rewrites the provenance in place instead of re-downloading.

For CI, `clap deps` is the gate: it exits non-zero when any declared dependency is missing or drifted and zero when everything is synced — no build required, so the check costs seconds before the real matrix starts.

Once synced, builds add the include root of every declared dependency automatically — `#include <nlohmann/json.hpp>` compiles with no `-I` flag at all. A dependency that is declared but missing, or whose vendored pin drifted, fails the build with the exact `clap sync` remedy instead of a misleading missing-header error.

## Path dependencies — sibling clap projects

A dependency entry can name a **path** instead of a url: another clap project next door, built in place and linked as a library. This is the monorepo and sibling-checkout shape real C projects have — nothing is vendored, copied or downloaded; the tree is the source of truth.

```toml
[dependencies]
core = { path = "../core" }
```

The dependency must produce a **static or shared library**. Most foreign C libraries are not clap projects — a tree with no clap.toml is **adopted automatically**: clap writes the file around discovered sources (every `main()`-carrying unit drops out, since a dependency exists to be linked not run; `include/` and the root become the include path) and prints what it assumed, so depending on upstream repositories takes zero preparation. The written clap.toml is the reviewable artifact — pin the layout by editing it when the guess needs correction (`clap init --adopt` writes the same file by hand).: a single-target library project works as-is; a multi-target project with exactly one library target is picked automatically; several library targets must be narrowed with `target = "<name>"` in the entry. Depending on an executable project is refused with the reason.

What the consumer's build does with it:

- builds the dependency **in place, incrementally, for the consumer's target** — cross-compiling the consumer cross-compiles the dependency; repeat resolution is a fast no-op because the dependency's own ninja graph decides
- adds the dependency's `include/` directory to the compile — the same convention `clap install` consumes, so a project is consumable both ways
- links the produced archive **directly by path** — and the archive is a real input of the consumer's link edge: editing the dependency's sources rebuilds it *and* relinks the consumer on the next build (static archives never embed — when the dependency itself has path dependencies, their archives flatten into the consumer's link transitively)

### Declaring the interface — `[interface]` in the dependency

The convention guesses `include/` because most libraries grow that shape — but a library whose public headers live in `src/`, or that needs consumers compiled with a define, or that requires a system library at link time, is unguessable. The dependency author knows the surface; `[interface]` is where they declare it:

```toml
# in the DEPENDENCY's clap.toml
[interface]
includes = ["src", "include/public"]   # replaces the include/ convention entirely
defines = ["CORE_THREADSAFE"]          # compile defines every consumer receives
link = ["m", "pthread"]                # system libraries every consumer links
```

A declared `includes` **replaces** the convention guess — not extends it — because partial metadata is worse than none. Paths must stay inside the dependency project. Defines and link entries propagate verbatim into every consumer, transitively through dependency chains. When the table is absent the convention behaves exactly as before.

Cycles are impossible to build and fail loudly naming the cycle. `clap sync` verifies the tree is a clap project without vendoring anything; `clap deps` reports path dependencies with their scope. `path` cannot combine with `url`/`sha256` — one dependency, one source of truth.

## Git dependencies — versioned clap projects

The versioned answer to path dependencies: pin a clap project by clone URL and ref, let `clap sync` materialize it into the cache, and consume it with exactly the in-place semantics of path dependencies.

```toml
[dependencies]
pinned = { git = "https://github.com/example/core", ref = "v1.0.0" }
```

`ref` is required and means whatever upstream says it means: a tag, a branch, or a commit sha. At sync time the ref resolves against the remote itself (branches move, tags can be re-pushed — `ls-remote` answers honestly), the checkout lands detached in the cache keyed by the URL, and the resolved sha is reported. **Between syncs the checkout is immutable — builds never fetch**, so offline builds and CI are reproducible by construction. A 40-hex sha pin is immutable even across syncs. Re-running `clap sync` after upstream movement is how updates arrive: deliberately, visibly, and reproducibly. Every sync records the resolved shas in `clap.lock.json` — commit it, and upstream movement becomes a reviewable diff line instead of an invisible one; the lock merges into the same file the pkg-config workflow uses and preserves everything already recorded. `clap update` previews the movement before anything lands — resolving each ref read-only against the remote and reporting drift against the locked sha — and `clap update --apply` re-materializes through the sync machinery.

Everything else is the path-dependency contract because the mechanism is the same: the dependency must be a clap project producing a static/shared library, it builds in place for the consumer's target, `include/` flows into the compile, the archive links directly and inputs the link edge, transitive dependencies flatten, cycles fail loudly. `target = "<name>"` narrows multi-target dependency projects. `git` cannot combine with `url`/`sha256`/`path` — one dependency, one source of truth.

## Configure-time feature detection

Real C projects gate code on what the target platform provides — `HAVE_PTHREAD_H`, `HAVE_STRLCPY`, the config.h shape autoconf and cmake both converged on. `[[check]]` entries probe the TARGET toolchain with compile-only tests (never execution — a cross-compiled probe cannot run on the host, and the answer must be true for the target), and `[[configure]]` substitutes the results into a template:

```toml
[[configure]]
input = "config.h.in"
output = "config.h"

[configure.vars]
VERSION = "3.1"

[[check]]
include = "pthread.h"

[[check]]
function = "strlcpy"

[[check]]
symbol = "EPOLLIN"
headers = ["sys/epoll.h"]
var = "HAVE_EPOLL"
```

The template dialect is cmake's: `@VAR@` substitutes values, `#cmakedefine VAR` becomes `#define` or `/* #undef VAR */`, `#cmakedefine01 VAR` becomes `0` or `1`. Probes cache keyed by probe content plus compiler plus flags — a no-op build re-probes nothing, and a changed toolchain or flag set re-probes honestly. Compile failures mean `0`: glibc genuinely has no strlcpy, and a probe that lied would break every downstream `#ifdef`. Because the probes run against the cross toolchain, `EPOLLIN` correctly answers absent when targeting windows — the answers follow the target, not the host.

### Makefile-informed source selection

Hand-written makes carry upstream's own source selection in object-list variables (`REDIS_SERVER_OBJ = adlist.o quicklist.o …` is the canonical shape), and globbing every `.c` in the tree pulls units the project never compiles — benchmark tools, test harnesses, alternative implementations. Adoption parses the fixed vocabulary — simple `VAR = obj.o` assignments, backslash continuations, `$(VAR)` indirection — and every object stem votes for its source; units no list votes for drop out with a printed review note. When the makefile carries no extraction vocabulary (pattern rules, recursive invocations), the glob stands: a wrong guess is worse than an honest extra unit.

### Probe-conditional sources — the compat-unit shape

Autoconf's `AC_REPLACE_FUNCS` means "the tree ships a fallback — compile it exactly when the platform lacks the function". clap expresses the same wiring directly on the unit:

```toml
[[check]]
function = "strlcpy"
var = "HAVE_STRLCPY"

[per-file."compat/strlcpy.c"]
unless = "HAVE_STRLCPY"
```

`unless` drops the unit when the probe answers true; `if` inverts the sense. A conditional naming a probe no `[[check]]` declares fails the build loud — a typo must never silently compile the fallback forever. Adoption writes these entries itself: when `configure.ac` carries `AC_REPLACE_FUNCS` and the tree ships `compat/<func>.c`, the conditional wiring lands in the written manifest, reviewable like everything else adoption writes.

### Package probes — `[[check]] package`

```toml
[[check]]
package = "libsystemd"
var = "HAVE_LIBSYSTEMD"
```

A package probe asks `pkg-config --exists` whether the build machine resolves the module. This is honestly a **host truth**: it answers what the machine you build on can see, and cross-compile sysroots are outside the probe vocabulary — zig cross targets do not link host system libraries anyway. The var substitutes into `[[configure]]` templates and gates `[per-file]` conditionals exactly like compile probes.

Adoption emits one per module `PKG_CHECK_MODULES` names — including modules the host cannot resolve right now, because the probe answers at build time and a false answer is exactly the truth a gated unit needs. Integration units whose stem matches the module name minus its `lib` prefix (`compat/systemd.c` ↔ `libsystemd`) gain `if` gates automatically: they are the integration, compiled when the library IS present — the inverse shape of an `AC_REPLACE_FUNCS` fallback.

### Source and type-size probes

Two probe kinds answer questions boolean header/function probes cannot. A **source probe** carries its translation unit verbatim — the compile itself is the question, which is exactly what cmake's `check_c_source_compiles` means; adoption extracts those with the snippet intact:

```toml
[[check]]
source = """
int main(void) { unsigned long v; __sync_add_and_fetch(&v, 1); return 0; }
"""
var = "HAVE_SYNC_BUILTINS"
```

A **type-size probe** answers a *value* question — the width of a type — without ever executing target code: the compile-time array trick compiles exactly one candidate width, so the probe stays cross-safe where a run-probe is impossible by construction. The answer substitutes into templates as the width itself and emits `VAR=value` on the compile line when the tree consumes widths without a config header:

```toml
[[check]]
type_size = "size_t"
var = "SIZEOF_SIZE_T"
```

Adoption extracts both from `check_c_source_compiles` and `check_type_size` in cmake trees.

### Probes write the link contract

For a function check, CLAP links a test program without running it. By default, all libraries in `link` must work together. Set `search = true` to try the function without extra libraries first, then try each candidate separately in order. Only the first successful candidate is added to the final link. If libc already provides the function, none is added.

With GCC, Clang or Zig, the check also searches directories specified by `library_paths` or `--library-path`.

For example, `AC_SEARCH_LIBS([forkpty], [util bsd])` becomes:

```toml
[[check]]
function = "forkpty"
link = ["util", "bsd"]
search = true
```

### Compile-line defines — the `@DEFS@` shape

Not every autoconf tree substitutes a config.h. tmux's shape is the other half of the vocabulary: probes feed `-DHAVE_*` flags straight onto the compile line through `@DEFS@`, and the sources test `#ifdef` against nothing but the command line. `define = true` on a check selects exactly that output shape:

```toml
[[check]]
function = "forkpty"
link = ["util"]       # AC_CHECK_LIB's shape: resolvable THROUGH the library
define = true          # emit -DHAVE_FORKPTY when the probe links, nothing when not
```

Absent probes emit nothing — undefined means no, the autoconf semantic exactly. `link` probes the function through the named libraries: `forkpty` lives in libutil and a plain function probe false-negatives because `-lutil` never reaches the default link.

### Adoption reads `configure.ac`

`clap init --adopt` parses the fixed-vocabulary autoconf macros — `AC_CHECK_HEADERS`, `AC_CHECK_FUNCS`, `AC_REPLACE_FUNCS`, `AC_SEARCH_LIBS`, `AC_CHECK_LIB` — and writes the probe set into the manifest. Function probes without explicit headers use autoconf's own link semantics (a deliberate fake declaration, so the question is whether the linker resolves the symbol — never execution). When the tree ships no config.h template, the checks write with `define = true` since that is the shape the tree means. The extraction is deliberately literal: custom shell logic, per-probe actions, and pkg-config probing stay in the review step — the written clap.toml is the artifact you edit, which is what review is for.

### Adoption reads `CMakeLists.txt` natively

Compile definitions ride the translation: `target_compile_definitions(t PRIVATE FOO=1)` writes into the target's `defines`, `add_definitions(-DFOO)` applies to the directory's targets as cmake intends. Generator expressions and configuration-qualified entries stay invisible — a define that might be wrong is worse than one that is missing.

`string(APPEND)` concatenation and cmake's empty-string truth for undefined variables resolve target names built through prefixes (mbedtls's `MBEDTLS_TARGET_PREFIX` shape), the `CACHE` form's type-and-docstring tail is not the value, and interface forwarders — a zero-source target whose only vocabulary is one link edge — rewrite consumer edges onto the real variant. Validated on mbedtls 3.6.2: the three crypto libraries build and SHA-256("abc") hashes correctly through the clap-built archive; pugixml answers 42 for a parsed attribute. Manifest writing escapes TOML — quotes inside define values are part of the value.

User-defined functions inline: `function()`/`macro()` definitions collect across the whole tree including `*.cmake` includes, call sites substitute positional parameters and `ARGN`, nested calls resolve — googletest's `cxx_library` is the canonical shape that hid every target behind the macro wall. `project(name)` defines `<name>_SOURCE_DIR`, `include_directories()` through variables resolves, and the extraction understands unity-include trees: a unit another unit `#include`s by name is not an independent compilation unit and does not count against coverage. Validated end to end on googletest 1.15: all four libraries build and a test binary compiled against `libgtest.a` passes its assertions. A dropped `add_subdirectory` only excludes its directory when nothing else in the tree references it — googletest enters the build through googlemock's variable-indirect subdirectory edge, and dropping live targets silently is worse than scanning dead ones.

`target_sources()` appends after creation — modern cmake declares a zero-source target and attaches the real units afterwards (yaml-cpp's shape), so a zero-source `add_library` registers the target for attachment. cmake variable names admit dashes (`src-pattern` is yaml-cpp's own spelling). Validated on yaml-cpp 0.8.0: 29 C++ units compile, the parse binary round-trips YAML.

`file(GLOB)` expands at adoption time — the tree on disk is the truth the pattern matches, and zstd composes its entire library this way. Parent-scope variables flow into `add_subdirectory` children (the `LIBRARY_DIR` shape), embedded `${VAR}/path` tokens resolve through the anchor constants, and the capture is one ordered pass because cmake is imperative — a glob at line 36 participates in the self-referential `set()` at line 43. Variable-indirect link edges resolve (`target_link_libraries(zstd ${PROGRAMS_ZSTD_LINK_TARGET})`). cmake presence is a tree property, not a root property — zstd canonically ships its entire cmake build at `build/cmake` with no root CMakeLists, and build-output directories are recognized by their `CMakeCache.txt` rather than their name. Validated end to end on zstd 1.5.6: three targets translate, the CLI compresses and decompresses byte-identical.

Platform conditionals evaluate for the host — adoption is a host-local operation: `if(WIN32)`/`if(UNIX)`/`if(APPLE)`, compound `OR`/`AND` forms, and `CMAKE_SYSTEM_NAME STREQUAL`/`MATCHES` comparisons resolve against the host truth, so win32 and unix units no longer compile together into nothing. Cross-compilation adaptation belongs to the review step — the same honesty the pkg-config resolution documents. `list(APPEND)` composition resolves (libuv's exact shape), variable-referenced defines and system libraries (`${uv_defines}`/`${uv_libraries}`) ride through it, and `target_include_directories` is authoritative over header derivation — the derivation must never add a directory whose headers shadow system ones. Validated end to end on libuv 1.49: the static library builds natively with correct defines and platform units.

`option()` declarations evaluate statically: `if(ENABLE_X)` blocks gated on them include or drop their targets exactly as the default build does — `if(CMARK_LIB_FUZZER) add_subdirectory(fuzz)` excludes the whole subtree. Platform conditions (`WIN32`/`UNIX`) and computed expressions stay unevaluated honestly — both branches keep voting, and the dedupe layer compensates. Validated on cmark: the manifest carries exactly the default-build targets, the fuzz harness correctly absent.

`configure_file()` extraction covers the template half of cmake's configure step: `project(x VERSION a.b.c)` decomposes into the `PROJECT_VERSION_*` family, static `set()` scalars participate, and entries write only when every `@VAR@` the template references is statically known — cmark's version header generates in the build now. Templates referencing computed variables print their names and stay manual honestly.

`clap init --adopt` in a cmake tree translates `add_executable`/`add_library` per target into `[[targets]]`: `set()` indirection resolves (including variable-named targets — cmake trees canonically name targets through constants), `target_link_libraries` edges between extracted targets become inter-target `link` entries, and static/shared variant pairs dedupe to one target. The translation is written when the extraction accounts for at least half the discovered units — the vote is printed in the adoption message. The pinned toolchain builds the result with no system cmake in the loop, and the translation cross-compiles where the passthrough never could. Every CMakeLists.txt in the tree votes — `add_subdirectory` structure is followed, each file's source paths resolving against its own directory; paths escaping the project root stay invisible honestly. Trees whose CMakeLists glob or script beyond the fixed vocabulary (conditionals the extraction cannot evaluate, generated source lists) fall back to the cmake passthrough honestly. Proven on cJSON 1.7.18 (three targets translated, built and executed) and hiredis 1.x (the accumulation idiom `set(VAR ${VAR} x.c)` resolves — libhiredis + libhiredis_ssl + the test binary build natively).

## Dev-dependencies

`[dev-dependencies]` is a second dependency table with exactly the same shape and rules as `[dependencies]` — url, sha256, include, sources, file_path, defines, links, platforms all behave identically, `clap sync` vendors both tables into `vendor/`, `clap deps` reports both with their scope, `clap remove` finds either, and `clap update` refreshes dev pins in the table they live in. The difference is scope, and scope is the whole point: **test builds see both tables, production builds see only `[dependencies]`**. A production source that includes a dev-dependency header fails to compile — test harnesses cannot leak into shipped binaries. `clap add --dev doctest` pins into the dev table in one command. Declaring the same name in both tables is a configuration error: a name means one thing.

```toml
[dev-dependencies.doctest]
url = "https://raw.githubusercontent.com/doctest/doctest/v2.4.11/doctest/doctest.h"
sha256 = "44faa038e9c3f9728efbda143748d01124ea0a27f4bf78f35a15d8fab2e039fb"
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

The override tables are exactly `windows`, `linux`, and `macos` — matched from the target triple — and only list-valued keys are accepted inside them: `flags`, `link_flags`, `includes`, `defines`, `libraries`, `library_paths`, `packages`, `sources`, `exclude_sources`. Override values append to the base lists rather than replacing them — with one deliberate exception: `exclude_sources` **subtracts** the expanded units from the merged source list, so a platform can drop units that mean nothing there:

```toml
[project]
sources = ["src/**/*.c"]      # includes src/win32/platform.c and src/posix/platform.c

[project.platform.windows]
exclude_sources = ["src/posix/**"]

[project.platform.linux]
exclude_sources = ["src/win32/**"]
```

The selection is by **target**, not host — cross-compiling `--target x86_64-windows-msvc` on a Linux host picks up the windows units, which is the only semantics cross-compilation can mean. `sources` inside a platform table append units the base tree does not even glob (platform-specific directories outside `src/`).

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
probe-driven configuration is the deepest class the extraction reads: the
ConfigureChecks idiom — `check_include_file`/`check_function_exists`/
`check_symbol_exists`/`check_library_exists` in included `.cmake` modules —
emits `[[check]]` probes that answer at build time against the target
toolchain, and `configure_file` templates consuming them through
`#cmakedefine` lines substitute probe outcomes directly. the conditional
evaluator understands cache-form options (`set(X OFF CACHE BOOL)`),
string comparisons of literal words, the fresh-configure answer of
`if(DEFINED X)`, `test_big_endian` (every target clap cross-compiles to
today is little-endian), and `CMAKE_SYSTEM_PROCESSOR` alongside the
system name. evaluation is iterative: assignments inside branches that
evaluate true become facts enabling further branch resolution, which is
how expat's unicode chain resolves. assignments inside probe-dependent
branches never become substitution values — a compat shim is not the
default-build truth.
