---
layout: doc
title: CLAP roadmap
---

# CLAP roadmap

This roadmap is a working engineering plan, not a promise of dates. Items are ordered by user value and implementation risk. Completed entries stay visible so the next milestone can be understood from the repository itself.

## Recently completed

- The cmake adoption maturity wave (0.144–0.147): the machinery crossed the last fixed-vocabulary barriers — `foreach` unrolling in all spellings (literal lists, `IN LISTS` variable references, `IN ITEMS`), `$<TARGET_OBJECTS:name>` composition (object libraries extract as static archives keeping their own flags), PUBLIC/INTERFACE compile definitions propagating through link edges with cmake's exact interface semantics, `cmake_parse_arguments` static evaluation (fmt's `add_module_library` fallback extracts exactly), variable-held `configure_file` output paths (`${PROJECT_BINARY_DIR}/${LEVELDB_PORT_CONFIG_DIR}/...`), and probe-driven conditional chains feeding configure substitutions. Multi-target static linking learned the transitive closure — archives do not link, so a tool linking a support library that links a core library needs every archive in post-order. The proof list is now leveldb (database roundtrips put/get), fmt (exact extraction; upstream header hygiene is the compile boundary), libjpeg-turbo (image roundtrip), snappy (full tool chain links), freetype (glyph rasterization), cmocka (test groups green), expat (upstream suite: 3624 checks, 0 failures). libgit2's extraction reaches 252/287 units with all dependency libraries building; its procedural feature-selection modules and object-list composition indirection are documented as the honest frontier. What stays invisible by design: trees scripting beyond the fixed vocabulary.
- The autotools adoption wave (0.134.0): `clap init --adopt` now reads the tree the way the tree reads itself — `configure.ac` probe vocabulary (`AC_CHECK_HEADERS`/`FUNCS`/`REPLACE_FUNCS`/`SEARCH_LIBS`/`CHECK_LIB` with correct chain semantics), `PKG_CHECK_MODULES` with host-resolution honesty, `AC_USE_SYSTEM_EXTENSIONS` defines, `AC_ARG_ENABLE` feature extraction, the makefile's own source selection (automake `*_SOURCES` with correct `EXTRA_` semantics, plain-make object lists), probe-conditional compat units (`[per-file] if/unless`), pkg-integration unit gates, and parallel probes (tmux's 56-probe configure: 2.53s → 0.67s). Proven where it matters: tmux 3.4 builds from a zero-edit adoption and runs real terminal sessions — the manual tail is down to genuinely ambiguous residue, documented line by line.
- Optional features (0.134.0): `[features]` declares opt-in capabilities, `per-file feature =` gates units, `--features` enables at build time with `-DENABLE_<NAME>` on the compile line — the `--enable-foo` shape of the autotools world.
- VS Code launch configurations follow the real artifacts (0.134.0): F5 in a multi-target project debugs `bin/<target>` per executable, never a guessed `main`.

- Precompiled headers: `pch = "src/pch.h"` compiles the heavy prologue once per language and force-includes it into every compile edge — measured 4.3x on template-heavy C++ (0.68s → 0.16s per translation unit). Incremental correctness rides the graph: the gch is an implicit input of every edge of its language, object-cache invalidation follows pch content, per-file-overridden sources opt out (clang validates consuming flags against the pch), and the pch edge spells the language standard explicitly because clang validates that too — the last two bugs surfaced by redis, not fixtures (0.133.0).
- Per-file flag overrides: `[per-file."src/hot.c"] flags = ["-O3"]` — the one special file every real project has gets its flags on exactly one compile edge, visible in the ninja graph; overridden files opt out of unity batching because batching would average the specialty away (0.132.0).
- Link-time optimization: `lto = true` compiles edges to bitcode and optimizes across units at link — with honest guardrails: probing the bundled zig surfaced upstream breakage for windows targets (compiler-rt symbols lost even for empty main) and macos targets (no lld link), both of which now fail loudly naming the boundary instead of dumping cryptic undefined-symbol lines (0.132.0).
- Unity builds: `unity = true` batches translation units into generated `#include` sources — measured 2.7x on a 41-unit heavy-header project — with correctness riding depfile tracking of batch members and no-op builds staying no-op; the benchmark itself surfaced the honest caveat: unity exposes non-idempotent headers, same as cmake documents (0.132.0).
- Interface metadata: `[interface]` in a dependency's own clap.toml declares includes/defines/link — consumption stops guessing by convention, transitive flow verified end to end with a compile-time `#error` guard (0.132.0).
- redis 7.2.4 builds end to end: 94 server units, five foreign-adopted vendored libraries, shell-script codegen, multi-target server+cli — answering PING/SET/GET over the real protocol. The adoption surfaced and fixed two structural bugs: clap.toml now beats CMakeLists.txt in the same tree (foreign adoption writes exactly such trees), and generated headers stay out of multi-target compile sets. Documented in REAL_WORLD_BUILDS (0.133.0).

- `compile_commands.json` on every project build — clangd understands a clap project with zero flags: single-target projects write the database at the root, multi-target merge every target's fragment there, and dependency `include/` flags ride the exact compile lines so clangd resolves dependency headers out of the box (0.131.0).
- `clap add` for project dependencies: `clap add ../core` pins a sibling clap project without hand-edited toml; `clap add --git <url>` resolves the remote HEAD commit when no `--ref` is given — a pin that moves by itself is not a pin — and materializes the clone in the same command (0.131.0).
- Git dependency resolutions record into `clap.lock.json` — upstream movement becomes a reviewable diff line — and transitive git dependencies materialize at the consumer's sync, because nobody runs sync inside a cache (0.131.0).
- Shared dependencies redistributable end to end: `-Wl,-soname` on shared artifacts, `$ORIGIN` rpath plus a copy beside the binary on every platform, dist packing the adjacent dlls/sos — verified by executing relocated linux binaries and clean-room-extracted windows zips under wine (0.131.0).
- Multi-target projects: `[[targets]]` in clap.toml — server plus client plus the library they share in one project, per-key inheritance, isolated ninja directories per target, `link = ["core"]` resolving to direct archive paths in topological order, `--only` narrowing, tests pooling every target's non-main translation units, merged compile_commands.json for clangd, per-target VS Code tasks, the `multi` scaffold template, and dist/install packing or installing every executable target (0.130.0).
- Generated sources in the build graph: `[[generate]]` entries run producing commands as ordinary ninja edges — staleness follows the declared inputs, no-op builds stay no-op, and outputs join every target's sources so overriding layouts cannot silently orphan them (0.130.0).
- `clap embed` — binary assets as compilable C arrays, the only way data reaches targets with no runtime filesystem (0.130.0).
- `clap install` learned libraries: static/shared targets land in `<prefix>/lib`, the project `include/` tree installs into `<prefix>/include`, and a pkg-config entry closes the downstream loop — verified by compiling a consumer against the installed header and archive. `--only` accepts library targets too.
- Path dependencies: `core = { path = "../core" }` — sibling clap projects build in place, incrementally, for the consumer's target, and link as libraries; transitive dependencies flatten, cycles fail loudly, and editing a dependency rebuilds it *and* relinks the consumer because archives are real inputs of the link edge (the same staleness fix covered the multi-target link feature).
- Git dependencies: the versioned answer — `pinned = { git = "https://github.com/example/core", ref = "v1.0.0" }` materializes into the cache at sync time with the ref resolved against the remote itself, immutable between syncs so offline builds and CI are reproducible by construction; updates arrive by re-running `clap sync`, deliberately and visibly.
- Windows cross-compile suffix correctness: explicit targets decide platform-ness — no more `.exe`-suffixed Linux binaries on Windows hosts — found by native Windows validation of 0.130.0, exactly what the validation workflow exists for.

- Coverage enforceable in ordinary CI: the 3.10 unit leg runs the suite under subprocess-aware measurement (test-spawned CLI processes carry most of the product logic — without them completion.py reads 6% instead of its real 98%) and scripts/coverage-gate.sh fails under a ratcheted floor measured from the real baseline.
- `clap play <machine>`: the instant arcade — one command materializes any of the six wasm machines in the clap cache (zero files in the working directory), compiles once per version and opens the browser; warm launch is sub-second. The browser dev server injects live-reload into served html only (shipped pages stay clean): a `--watch` rebuild bumps the artifact token and the page reloads itself.
- tone(freq, ms) rides the contract as a sixth import shape and the arcade is musical: tetris plays Korobeiniki off a pure-C frequency/duration table through a monophonic sequencer, invaders carries the four-note bass loop whose interval collapses with the same invader count that drives the grid speed (the sound that invented tension), asteroids heartbeats lub-dub as the field clears. Verified with oscillator spies in real chromium, note-for-note against the score.
- The browser arcade is sixteen machines: wasm-tetris, wasm-invaders, wasm-asteroids, wasm-synth, wasm-simon, wasm-maze, wasm-racer, wasm-lander, wasm-dungeon, wasm-crossing, wasm-platform and wasm-shmup and wasm-plasma join snake, pong and breakout — the platform adding the jump lesson (the arc is designed, not derived: coyote time, input buffering, asymmetric gravity) — the plasma adding the demoscene lesson (the framebuffer as canvas: sine LUTs, palette rotation, interference as art) — the shmup adding the scroll lesson (the camera never waits: terrain as function, the kind lie of the small hitbox) — the crossing adding the timing lesson (the world moves without you: lanes as data-driven conveyors, the road kills, the river drowns) — the dungeon adding the procgen lesson (the map is not drawn but grown from the seed) and the memory lesson (the fog of war: sight is bright, memory dim, the rest does not exist). Bare `clap play` opens the arcade hall — every cabinet a doorway, warm ones playing their attract modes live in the gallery, cold ones compiling on first visit — the moving-armada lesson (the grid as one organism, destructible shields, one bullet at a time) and the vector lesson (bresenham lines, inertia, a torus world, rocks that split like 1979) — rotation bitmaps as data, the seven-bag randomizer, scanline clears and an attract autopilot evaluating placements in pure C. print(ptr, len) rides the contract as a fifth import shape and the page is the console: prints linger in a corner overlay. `clap run --host lan` prints a scan-to-play qr code — the encoder in-tree pure python, zero dependencies, verified against a real decoder.
- Incremental Ninja direct builds with dependency-file tracking.
- `clap bootstrap --warmup` for cold-start preparation.
- Build profiles, `pkg-config` support, `clap.lock.json` dependency locking, and `clap deps` introspection.
- `clap inspect` with an additive-stable JSON schema and `schema/project-v1.json` for `clap.toml` validation.
- JUnit XML output for direct tests and native per-test CTest JUnit output for CMake tests.
- Conservative zero-config source autodiscovery.
- Windows Unicode paths, deep project paths, and process-tree interruption hardening.
- `vcpkg` integration and mergeable VS Code configuration generation.
- Build timing diagnostics, including conservative per-edge `timing_steps` for direct Ninja builds.
- Cached toolchain lifecycle/integrity commands.
- Direct, aggregate multi-test, and CMake GCC/Clang coverage reports with branch-aware Cobertura XML.
- Reproducible local benchmark measurements for cold, no-op, incremental, coverage-report, object-cache, raw-compiler, and raw-CMake comparison builds.
- Opt-in content-addressed object cache for direct and CMake GCC/Clang/Zig Ninja builds.
- A lightweight automatic GitHub CI gate plus `scripts/ci-local.sh` for maintainer-side validation.
- A reproducible cross-platform validation script with recorded Linux, macOS, and Windows evidence.
- A source-built VS Code extension scaffold with compile/tests/local `.vsix` packaging and explicit non-Marketplace positioning.
- Bash, Zsh, and Fish completion generation from live CLI parser metadata, with Bash/Fish runtime and zsh syntax validation where shells exist.
- Coverage threshold gates and self-contained HTML coverage summaries.
- Versioned dependency lock schema plus concrete dependency remediation actions in `clap deps`.
- Parallel-scaling benchmark scenarios and refreshed measured performance evidence.
- Real VS Code extension-host validation.
- Homebrew packaging validated natively on macOS while remaining unpublished; the Scoop package is validated natively and published in the existing public bucket.
- Direct static-library project scaffolding.
- Manifest-mode vcpkg validation with explicit `pkg-config`/MSVC prerequisite guidance in `clap deps`.
- ARM64 Linux/Windows cross-build profiles validated through real AArch64 artifact inspection.
- Transparent npm and Chocolatey packaging drafts, local npm wrapper validation, and an honest winget design note.
- VS Code native compiler diagnostics and task-provider discovery validated in a real extension host.
- Direct-test glob selection, opt-in parallel execution, sequential/CTest fail-fast behavior, aggregate JUnit output, and a generated test-project template.
- `clap doctor` dependency/cache diagnostics covering pkg-config and object-cache usage.
- Dependency-lock package-set staleness diagnostics with declared/locked counts and fail-closed `clap deps` behavior.
- Release verification guidance covering exact hashes, post-install consistency, attestations, and maintainer checks.
- End-to-end Chocolatey validation on real Windows Chocolatey plus Docker-based Arch/AUR and Nix build/install/compile validation.
- Native Windows/macOS validation of the published PyPI 0.42.0 artifact.
- VS Code zero-config activation, cancellable process-tree-aware commands, file-watch status refresh, native task metadata, MSVC-style diagnostic parsing, multi-root workspace-aware command/task resolution, and real-CLAP extension-host validation.
- VS Code Marketplace publication through GitHub OIDC Trusted Publishing, ordinary-emoji icon/attribution, project-template creation, Marketplace-ready README/one-click editor actions, Getting Started walkthrough, configure/build follow-through, and running-state status cancellation.
- Watch mode (`--watch`/`-w`) for build/run/test with dependency-free polling and process-tree-aware restarts.
- VS Code debugger launch configuration generation in `clap vscode` (gdb/lldb/cppvsdbg, merge-safe).
- Interactive integrated-terminal execution validated natively on Windows PowerShell and macOS, including focus/reuse fixes in extension 0.2.6.
- Truthful Windows portable artifact (embedded CPython + pinned CMake/Ninja + native launcher) validated on stripped-PATH Windows, attached to the 0.44.0 release, with a winget manifest draft; Snap package built in managed core24 LXD and validated end to end.
- Declarative vendored dependencies: `[dependencies]` pins in clap.toml, `clap sync` hash-verified vendoring with drift repair, `clap add` one-command pinning, compiled-library `sources` linking with zero flags — validated end-to-end against real cJSON and the full SQLite amalgamation on Windows and macOS (0.52–0.53).
- Curated dependency registry: `clap add doctest/cjson/sqlite/nlohmann-json` with pins verified against real downloads before shipping and re-verified at add time (0.55).
- `clap init --adopt` for existing codebases: writes only clap.toml around discovered sources (recursive src/ trees in 0.56), refusal messages teaching the remedy in place (0.55–0.56).
- qemu-user cross-execution: cross-compile becomes cross-run on Linux hosts, transparently through binfmt_misc or the qemu binary, with honest refusals elsewhere (0.54).
- `setup-clap` composite GitHub Action with toolchain caching, validated in CI on all three operating systems; `clap init --ci` generates workflows that use it (0.54).
- wasm32-wasi as a documented working zig target — C compiles to WebAssembly and executes in Node.js WASI, verified live (0.54).
- VS Code Test Explorer integration, watch-run command, sync/add commands, curated-profile selection, Adopt Existing Sources command (extension 0.2.7–0.2.16).
- Automated portable-zip release pipeline, docs-only CI gating, community-health files (SECURITY.md, issue forms), russian landing page, and the montage/demo evidence pipeline with frame-level verification.
- GitHub Pages project site published from `docs/` with a landing page and documentation index.
- Zero-setup doctest support with pinned SHA-256-verified single-header bootstrap, plus `clap init --template doctest`.
- Bare `clap test` autodiscovery: a scaffolded `--template test` project runs its whole tests/ tree with zero arguments; test binaries execute as independent programs (0.62).
- `clap dist` release engineering: cross-compiled target matrix (Linux musl x86_64/aarch64 + Windows) with per-target archives and SHA-256 checksums in one command, verified against real foreign-architecture artifacts (0.64).
- `clap init --ci` release automation: generated workflows build the dist matrix on tag push and attach archives to the GitHub release — validated end to end in a real repository after catching and fixing a structural dead trigger (0.65, fixed 0.69.1).
- `clap install` for user-local release installs (0.66).
- `clap update`: stale curated pins surface and refresh in one command, with verify-before-write and fork protection (0.69).
- zig debug-mode signed-overflow traps neutralized with `-fwrapv` by default — correct hash/noise library code (FastNoiseLite class) no longer aborts in debug builds, matching every other toolchain's semantics (0.69).
- Curated registry grown to 22 pins spanning JSON, SQLite, testing, noise, math, hashing, lexing, audio, images, fonts, compression-adjacent utilities — every pin compile-and-link verified end to end by `scripts/verify_registry.py` (0.67–0.72).
- `clap add` include hints: the exact `#include` line derived from the real vendored layout, in human output and as `include_hint` in `--json` for agent consumption; namespaced pins (nlohmann/json.hpp, argparse/argparse.hpp) preserve their idiomatic layout via `file_path` (0.71).
- Fuzzy curated-name suggestions (`clap add json` points at cjson/nlohmann-json) (0.69.2).
- Directory-positional dependency-sources fix: `clap run .` and `clap build .` now compile dependency library sources exactly like the bare form — the documented invocation was silently dropping them (0.71.1).
- Release-gated registry verification: every release must compile-and-link all curated pins on real zig before it can pass (release workflow).
- Honest comparison documentation (`docs/COMPARISON.md`) with verified claims about where gcc/CMake/Meson/xmake/MSVC each win.
- Zero-setup `--sanitize undefined` through the pinned Zig toolchain's native undefined-behaviour runtime.
- VS Code Test Explorer integration in extension 0.2.7 with discovery by layout/naming and per-test execution.
- Recorded terminal demos: real pexpect/ANSI capture pipeline producing quickstart, watch, doctest, coverage, UBSan, and cross-compilation GIFs plus a montaged narrated-structure mp4 embedded in the site hero.
- Rich dark landing site with feature grid, per-feature demo sections, click-to-copy install commands, favicon, OpenGraph card, and compressed looping video segments.
- Release automation building and attaching the Windows portable zip from the freshly built release wheel in the same workflow that publishes it.
- `clap init --ci` generating a cross-platform GitHub Actions workflow for new projects.
- Pinned-by-SHA GitHub Actions with grouped Dependabot updates and lazy-import startup reduction (~35% faster module import).
- Multi-profile matrix builds: one `clap build` invocation producing a profile-suffixed binary per target, plus `clap vendor URL --sha256` for hash-verified single-header dependencies.
- Static musl cross profiles producing zero-dependency Linux binaries, validated end-to-end on macOS and Linux, plus the `clap targets` profile discovery command.
- Declarative vendored dependencies: `[dependencies]` pins in clap.toml, `clap sync` verified vendoring, automatic zero-flag include roots, compiled dependency sources (cJSON/SQLite verified end-to-end on Windows, macOS, Linux), `clap add` one-step pinning, single-file drift self-repair found by macOS validation.
- qemu-user cross-execution: foreign-architecture Linux binaries execute transparently on Linux hosts for both direct and CMake paths, validated live on x86_64 with aarch64 artifacts and continuously in the CI cross-run smoke.
- The `setup-clap` composite GitHub Action with per-OS toolchain caching; `clap init --ci` generates pinned workflows on it; the action itself is smoke-tested on Linux/Windows/macOS runners in CI.
- wasm32-wasi verified as a working `--target`: C compiles to WebAssembly and executes in Node.js WASI, validated on Linux and macOS.
- VS Code dependency commands (Sync/Add/Watch Run) in extension 0.2.15, Test Explorer test-case navigation in 0.2.12.
- Windows platform validation recorded on video: init/run/watch on a machine with no Visual Studio or MinGW, embedded in the site.
- Per-doctest-case VS Code Test Explorer granularity (extension 0.2.9) with assertion-level failure details; Test Results no longer exposes raw doctest XML (0.2.10).
- Object-cache population without per-translation-unit Python wrappers — misses compile directly and are stored once per build in-process, with validate-only hits avoiding pointless relinks.
- Deep static analysis without extra installs: `--analyze` through the pinned toolchain's clang analyzer / gcc -fanalyzer / MSVC analyze, structured findings in the JSON contract, vendored dependency sources excluded like system headers (0.117–0.118).
- The game-development arc: raylib/opengl/imgui pins and templates compiling whole libraries from source as part of the project, glfw as the first per-platform-source-set pin, zero-setup Vulkan through volk companions, a playable paddle game template replacing the bouncing-ball scaffolder (0.115–0.118).
- The browser as a compilation target: `wasm32-freestanding` browser modules, the wasm-game template (a playable snake whose input, rules and rendering are all C), `clap run` serving and opening the browser, sound/touch/persistence riding the import contract, live reload closing the edit loop in the tab, and `clap dist` packing upload-as-is web zips (0.120–0.121).
- Registry growth to 84 curated pins, all execution-verified: 84/84 native, 82/82 portable pins through wine, with the sweeps re-run on every growth.
- Native platform validation at suite scale: full pytest green on native macOS aarch64 and the first full-suite native Windows pass with real product fixes shipped out of its triage (0.118–0.121).
- Terminal UX: per-file compile progress streaming in both ninja and fallback paths, PowerShell completion joining bash/zsh/fish, did-you-mean suggestions for misspelled flags, missing-file errors reported before any progress output (0.114–0.119).
- The wasm-game polish wave: entropy riding the import contract so food placement differs per session, attract mode (the snake plays itself until the first keypress grabs the machine — permanently), WASD alongside arrows, input sampled per frame so sub-tick taps register, edge-triggered pause, speed curves with live score, gamepad support with zero new imports, per-project namespaced best-score persistence, and juice — the apple sprite breathing on a pulse, eating blooming white (0.122–0.123).
- The browser arcade: two more browser-game templates completing the three foundational lessons of game programming — wasm-pong as continuous fixed-point physics (paddle english, a beatable AI, symmetric hot-join for two players on one keyboard, drag-and-hold touch for two thumbs on one touchscreen) and wasm-breakout as the tile map as data. Juice as a teaching artifact across the whole arcade, each machine in its own paradigm: snake apple pulse plus the death crumble eroding cell by cell, pong phosphor persistence with distinct voices, breakout destruction debris raining in fixed-point gravity. The landing page became a cabinet switcher — snake, pong or breakout, each the real template artifact behind scanlines (0.124).
- Browser-test determinism: the headless-chromium harness moved off virtual-time guesswork onto a verdict-postback channel, proven green under 6-way parallel CPU-burn stress; browser tests emit junit+xml and the same json contract as native tests, with `print(ptr,len)` as a harness import so wasm tests can say what they saw (0.122).
- `clap test` in browser-wasm projects compiles `test_*.c` into a test variant of the module and drives every exported `test_*` entry point in real headless chromium — the named roadmap gap closed (0.122).
- Windows native validation: first fully green full-suite pass (490 tests, zero failures) with the toolchain cache making iterations 27-minute affairs; the suite now runs 4-way parallel on free runners (0.122–0.123).

- The adoption wave: platform-specific source selection (`[project.platform.windows] sources`/`exclude_sources`, chosen by target not host — proven by cross-building ninja itself and running it under wine), configure-time feature detection (`[[check]]` compile-only probes against the target toolchain, `[[configure]]` template substitution in both cmake and autoconf dialects, content-keyed caching with restat semantics), zero-edit adoption of foreign trees (template detection, check derivation from vendor-prefixed macro names, conditional-main analysis so library trees adopt as libraries), and per-target pch/unity opt-outs — every step validated against real upstreams: zlib 1.3.1 byte-identical gzip roundtrips, redis 7.2.4 server+cli answering RESP, ninja 1.12.1 cross-compiled and executed (0.133).

## Active engineering priorities

### 1. Dependency workflows

Goal: make non-trivial C/C++ projects reproducible without turning CLAP into another package manager.

- Validate more real pkg-config dependency shapes on Windows/macOS without implying that vcpkg or system package installation is automatic.
- Path and git dependencies, interface metadata, foreign-tree adoption, the lockfile, and the entire autotools extraction wave all landed (0.130–0.134); the proof list is zlib, lz4, redis, lua, ninja and tmux. The frontier is the cmake half of the world: `cmake_parse` already reads the fixed vocabulary for dependency adoption, and native adoption of cmake trees landed (0.135): `add_executable`/`add_library` translate per-target into `[[targets]]` with `target_link_libraries` edges — proven on cJSON, three targets built and executed with no system cmake in the loop. Subdirectory recursion and cross-file link edges landed within the same wave — the canonical lib/+src/ layout translates end to end. The probe-driven frontier fell in the next wave: probe-driven configuration — the ConfigureChecks idiom — now extracts into build-time probes, the conditional evaluator speaks cache-form options, literal string comparisons, fresh-configure DEFINED, test_big_endian and CMAKE_SYSTEM_PROCESSOR, and iterative evaluation resolves assignment-fed chains. expat 2.6.4 adopts and builds with its probe-generated config header (xmlwf validates XML correctly). check_c_source_compiles with verbatim units and check_type_size (compile-only width answers through the array-bound trick) both landed in 0.141+; what remains honestly invisible is probe-iteration in the questions themselves — curl's RECV_TYPE_ARG family iterates type candidates inside probe logic — and trees whose configure logic is genuinely procedural. Earlier waves (0.135–0.138) landed conditional branch evaluation for the host, `file(GLOB)` expansion, directory-scope inheritance, user-defined function inlining (googletest's `cxx_library` was the canonical macro wall) and the small-vocabulary tail all landed. The native proof list is now cmark, cJSON, hiredis, tinyxml2, libuv, zstd, yaml-cpp, googletest, mbedtls and pugixml. What stays honest passthrough: trees that script beyond the fixed vocabulary — fmt's `cmake_parse_arguments` composition fell in 0.146 and curl's probing largely reads since 0.150 (socket probes answer correctly; the type-iteration family is the named remainder). libgit2's object composition resolves but its procedural feature selection is the same class. The deeper honest question stands: where does extraction stop paying, and when is a vendored pregenerated config.h the right answer.
- Validate more real pkg-config dependency shapes on Windows/macOS without implying that vcpkg or system package installation is automatic.

### 2. Build performance and cache behavior

Goal: reduce repeated compile cost beyond Ninja's per-project incremental behavior and make regressions visible.

- Unity builds, precompiled headers and LTO landed with target-level opt-outs (0.131–0.132); redis 7.2.4 cold-builds in about two seconds. The remaining frontier is honest measurement infrastructure — zig cc is a caching compiler, so naive wall-clock comparisons lie, and benchmark methodology needs the cache-aware rigor the pch measurements established.
- Coverage already ships for GCC/Clang toolchains (line/branch reports, Cobertura XML, enforceable thresholds); the honest gap is the **zig toolchain**, which ships no profiling runtime — neither gcov-style `--coverage` nor clang source-based coverage links under zig cc. Closing it means vendoring compiler-rt's profile runtime or implementing sancov callbacks plus debug-info line mapping, both large enough that the project should name the cost rather than silently leave zero-setup users without coverage.
- Keep per-edge timing semantics conservative: cache hits and no-op edges must not be presented as fresh compiler work.

### 3. IDE integration

Goal: make editor setup close to zero while remaining honest about what is generated.

- Continue measuring real VS Code extension usability in ordinary editing sessions beyond the validated command/task/cancellation/status/multi-root/terminal basics.
- Keep `clap vscode` merge behavior conservative and covered by regression tests.

### 4. Distribution and installation

Goal: meet users in the package managers they already use.

- Keep PyPI as the primary install path.
- npm, Homebrew, Chocolatey, AUR, and Nix drafts now have validation evidence, Scoop is published, Chocolatey is submitted for moderation, the Snap package is built/validated and the winget portable artifact plus manifest draft exist; both are attached to/drafted against the 0.44.0 release. Store submissions remain maintainer-credential-gated.
- Publish externally only when the required accounts and credentials exist; drafts must never be represented as published packages.

### 5. Cross-platform validation

Goal: keep Windows and macOS behavior real instead of assumed.

- Use existing Windows/macOS validation sessions for user-visible platform changes.
- Keep hosted GitHub CI lightweight and run expensive platform validation locally or on maintainers' machines where possible.
- Re-run cross-platform validation after changes that affect process spawning, path handling, toolchain discovery, coverage, or object caching.

### 6. Repository evidence and documentation

Goal: make the project easy to evaluate without marketing claims.

- Keep the demo pipeline (`scripts/record_demo.py`, `scripts/montage_demo.py`) reproducible as workflows evolve; re-record segments when UX changes.
- Keep README, README.ru, examples, schemas, shell completions, and changelog synchronized with real behavior.
- Add troubleshooting entries only after reproducing the underlying problem.

### 7. Developer-experience features

Goal: grow the core workflows that make CLAP feel like a complete toolchain rather than a bootstrapper.

- Snap artifact attachment in the release workflow was evaluated and deferred: managed LXD snap builds are too slow and fragile for the tag-triggered release path; the validated local build flow in `packaging/snap/` remains the supported way to produce the artifact.
- Browser-module testing landed: `clap test` in a freestanding project compiles `test_*.c` files into a test variant of the module and runs every exported `int test_*()` in headless chromium, gating on a locally present browser rather than bundling one — the install stays zero-setup. Tests speak through `env.print(ptr, len)` and their output rides every report format.
- The wasm-game scaffold is now a real small game rather than a tech demo: sprites decoded in C from bit-packed data with the scaffold's own tests covering the decode, a bit-packed font rendering the final score in the framebuffer itself, entropy through the contract so food stops being deterministic, gamepad and swipe input riding the same key contract, attract mode that plays itself until a human grabs the machine, and pause. Generated CI deploys the game to GitHub Pages on every push to main and `clap run --host lan` makes phone playtesting one flag away.

## Explicit non-goals

- CLAP is not a new C-like or Python-like programming language.
- CLAP is not a reimplementation of a C/C++ compiler.
- CLAP does not vendor or re-sign third-party package-manager artifacts as if they were first-party releases.
- CLAP does not claim coverage, sanitizer, or platform support that the pinned toolchain cannot provide.
