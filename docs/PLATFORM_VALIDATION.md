---
layout: doc
title: Platform validation evidence
---

# Platform validation evidence

`scripts/validate_platform.py` is the repeatable end-to-end validation harness for platform-sensitive behavior. It exercises direct and CMake builds, a Unicode path containing spaces, incremental rebuilds, cached toolchain verification, doctor metadata, coverage reports when host GCC/Clang coverage tools exist, process-tree termination, and optional deep paths.

Run it from a source checkout after installing the declared runtime dependencies:

```bash
python -m pip install -e .
python scripts/validate_platform.py --cold-cache --deep-path --timeout 300 --output report.json
```

`--cold-cache` gives the run separate empty CLAP, Zig global and Zig local
caches. The first direct build must use CLAP's private toolchain. A fallback to
a system compiler does not count as a successful first download. To check a
machine that's already set up, use `--offline` instead of `--cold-cache`.

The harness checks that each JSON command emits a single result object. The
direct-run, deep-path and coverage examples must also run the built program
and print `42`. An exit code alone is not enough.

`--deep-path` creates a project path longer than 270 characters. If Windows
cannot create the path, the report marks the scenario as skipped. Otherwise,
the command runs from a short working directory with deep source and output
paths.

## First full-suite validation on native Windows: 485/486 green, zero product defects (2026-12-07)

The entire pytest suite ran on a real `windows-latest` GitHub runner (windows-server, python 3.11) against main — the first time the project's complete behavior was machine-verified on the platform the zero-setup promise matters most for. Result: **486 tests collected, 485 passed or skipped as designed, exactly 1 failure** — and the failure was not a product defect: `test_init_doctest_template_scaffolds_and_runs` expired its 300-second subprocess budget because the first `clap sync`+`test` cycle on a cold runner downloads and extracts the pinned zig toolchain (~57 MB) inside the timed command. Real first-use on Windows genuinely takes minutes; the test budget was the artifact, and windows test subprocesses now budget 600 seconds while linux/macOS keep the tight 300. The 37 skips are the documented platform-honest kind (linux-only qemu cross-execution, windowing pins without a display, and similar). Evidence artifact: `windows-junit` of workflow run 47920251241, reproducible any time via the `windows-native-validation` dispatch workflow. The iteration series that got here shipped real product fixes out of its triage: `clap init --adopt` writing invalid TOML escapes on Windows paths, the console codepage mangling unicode diagnostics, and `clap install` omitting the `.exe` suffix Windows requires to execute a binary at all.

## Native Windows fully green at suite scale: 490 tests, zero failures (2026-12-08)

The second full-suite native Windows run — same dispatch workflow, same windows-server runner — completed **entirely green: 490 tests collected, 0 failures, 0 errors, 37 skipped**, in 27 minutes of pytest wall time. The skips are the documented platform-honest kind. Two infrastructure facts make this run notable beyond the greenness: it is the first run whose toolchain came from the workflow cache (restore 1s, save 2s — the cache had never saved before because the path used backslashes, which the cache action's glob silently does not match), and the pass came at `-n auto` parallelism on the runner's four cores. Evidence artifact: `windows-junit` of the run dispatched 2026-12-08, reproducible any time via the `windows-native-validation` dispatch workflow. Combined with the macOS aarch64 suite green on the same main, the full behavior matrix is now machine-verified on all three desktop platforms.

## The browser input harness covers the round lifecycle in the attract era: self-play, takeover, tap restart (2026-12-08)

`scripts/verify_browser_wasm.py` proves the round lifecycle end-to-end in real Chromium with zero physical hardware, rewritten for the attract-mode reality: **the machine plays itself** — with zero input the head moves across a full second, driven by the autopilot in C — then the harness grabs the machine with a direction key wherever the autopilot had it, and the descending snake hits the bottom wall inside two seconds, making the death window deterministic. From the fresh restart it asserts keyboard steering geometry (the head descends tile-exact, x pixel-frozen after the turn), gamepad steering through a fake standard-mapping pad, the tap restart snapping the head back to spawn, localStorage persistence across death, and exactly-one-oscillator per beep. The same harness verified the juiced template: pulse and bloom change nothing about input truth. Evidence of the production reality: the embedded snake on the live project site plays itself — verified on the deployed page in Chromium, frame signatures 78959→80600 with zero input.

## Full-registry execution sweeps on 84 pins: native Linux 84/84, Windows target 82/82 through wine (2026-12-07)

The continuous registry sweep (`scripts/verify_registry.py` harness driving every curated pin's contract binary) ran end to end against the grown 84-pin registry on a Linux host. Natively, **84 of 84 pins compiled and their contract binaries executed green** — including the heavy multi-translation-unit pins (raylib, imgui, glfw) and the platform-gated graphics pins. The same sweep targeting `x86_64-windows-gnu` produced **82 of 82 portable pins compiled and executed green under wine**; the only two pins not in that count are platform-exclusive by upstream design (a linux/macos-only terminal library and its kin), not failures. The landing and README numbers track these sweeps — when the registry grows, the numbers move with the evidence or not at all.


## The dist web zip plays as-shipped: unzip, static-serve, full game loop (2026-12-07)

The `clap dist` output for a freestanding wasm project was verified the way an itch.io player receives it: the zip was unpacked into an empty directory, served with a bare static file server (no clap involvement, no build step, no configuration), and the game played end-to-end in Chromium — snake steered by arrow keys, death on wall contact, and the best length persisted into localStorage and visible in the page chrome after reload. The artifact that ships is the artifact that plays: index.html at the zip root next to the wasm, exactly the static-host shape. The persistence and sound contracts are machine-verified separately by `scripts/verify_browser_wasm.py`, which now asserts all three shapes in one run — steering geometry, localStorage state after death, and exactly-one-oscillator at the death beep.


## Browser WebAssembly verified in real Chrome: the wasm-game template plays snake end-to-end (0.119.0-dev)

`clap init game --template wasm-game` scaffolded and built through stock clap produces a freestanding wasm32 binary (~10 KB). Verified in the browser engine people actually use — Chromium driven through Playwright, evidence captured during development on this machine: the module instantiates with zero errors, `init`/`step` execute per animation frame, the framebuffer animates continuously (snake head tracked moving across the canvas at the game tick rate), held arrow keys steer the snake — after ArrowDown the head's x position froze while y climbed exactly one cell per game tick until the bottom wall ended the round. `clap run` itself was verified the same way end-to-end: it builds, serves the project on an ephemeral localhost port, and the served page plays identically (the server answers both index.html and the .wasm with 200). No libc, no WASI imports, no JavaScript game logic — the browser is purely a blitter and a keyboard. Structural import/export verification runs in CI (`test_wasm_game_template_wasm_binary_carries_the_contract`); browser execution evidence is recorded here because CI runners cannot meaningfully assert rendered gameplay.

## Game template input verified end-to-end through XTest injection (2026-12-07)

A surviving render loop proves a window opened — it says nothing about input, and input is what makes a game template a game. The playable raylib paddle game was verified with real keyboard events on a virtual display: `scripts/verify_game_input.py` launches the binary under Xvfb, focuses the window through raw Xlib (Xvfb runs no window manager, so EWMH activation cannot exist), injects XTest key presses, and measures the paddle's centroid displacement in actual screenshots of the display. The measured physics match the template's constants: a one-second Right hold displaced the paddle 345px against a theoretical ~360px (6 px/frame at 60 fps), and Escape — raylib's default exit key — closed the window. The probe also mapped the failure shape honestly for the record: an idle game reaches game-over within seconds and then intentionally ignores movement keys (only Enter restarts), which initially masqueraded as broken input; and GLFW ignores XSendEvent synthetics, so only XTest injection is meaningful evidence. The script is the repeatable harness — run it against any future template build before claiming interactivity.

## Full test suite green on native macOS aarch64 (2026-12-06)

The manual-dispatch `macos` workflow ran the complete pytest suite on a `macos-26` runner (Apple silicon, aarch64): **437 passed, 12 skipped in 17 minutes** — the skips are the same host-capability skips Linux shows (wine, qemu-user and similar Linux-specific tooling honestly absent on the runner). This is the first native non-Linux execution of the full suite in project history, and it earned its place immediately: the single initial failure was not a product defect but the assembly fixture test feeding x86-64 AT&T syntax to an aarch64 assembler — the fixture now selects instructions by host architecture and applies the mach-o underscore prefix, which is exactly the class of platform assumption a suite that only ever ran on Linux cannot catch. The workflow is dispatch-only by design: macOS runner minutes are the most expensive in the fleet, so the suite runs on deliberate validation passes rather than every push, and the timeout was raised to 40 minutes after the first run was killed mid-pytest by its own 15-minute ceiling. A second full-suite dispatch on 2026-12-07 (run 47821940234, main after the 0.117.0 wave) passed green again, confirming the green is sustained rather than a one-off alignment.

## Transparent Windows cross-run through wine: clap run/test execute PE binaries on Linux (0.106.0)

On 2026-12-06 the cross-run matrix closed its last cell: with wine64 installed, `clap run --target x86_64-windows-gnu` and `clap test` execute the exact PE artifact a Windows user receives — verified live with a real build printing its output through the transparent path, and `clap test` passing a Windows-target test binary through wine. The presentation is honest about the evidence value everywhere it appears: the doctor cross-run line reads `wine at … (API emulation, smoke-test only)`, the failure hint names wine64 as a smoke-test install rather than a validation substitute, and the cross-compilation guide spells out that a passing wine run proves a well-formed binary and a working mingw runtime — not correct behavior on actual Windows. Native Windows validation remains the authority; wine execution is the smoke test you can run before you have access to one.

## x86_64-windows-gnu execution sweep: 76/76 contracts executed under wine, cwalk contract defect found and fixed (0.104.0)

On 2026-12-06 the verify_registry harness gained Windows execution coverage: mingw-target console binaries run under wine64, which is API emulation rather than real Windows — but the binary under test is the exact PE artifact a Windows user receives, exercising the real mingw-linked runtime end to end. The full sweep executed every contract: **76 of 76 compile-passing pins also pass executed** (linenoise and termbox2 remain honest POSIX-only skips), every one running its semantic contract inside the Windows binary rather than merely linking it.

The sweep's first run caught one failure, and execution-verification proved its value again — the defect was in the contract, not the library:

- **cwalk** — the contract asserted the join result with POSIX forward slashes verbatim, but cwalk normalizes to the platform separator by design: the genuine Windows behavior is `var\log\answer.txt` with backslashes, correct for the platform. The contract now encodes platform-aware expectations (`#ifdef _WIN32`) and passes compiled+executed on both Windows and native. A second, quieter lesson sits in the fix itself: the first attempt embedded single backslashes in the C literal — `\a` is the bell escape, not a backslash — so the corrected expectation compared against a string cwalk never produces. Only running the binary and reading its actual output settled what the honest expectation was; this is exactly why contracts must execute.

This sweep does not replace native Windows validation — wine emulates the API and cannot surface genuine Windows-only behavior differences — but it raises the Windows evidence floor from "links" to "runs the contract correctly" for the entire compatible registry.

## musl execution sweeps: 77/78 contracts executed on both x86_64 and aarch64, quickjs debug-only zig-instrumentation panic root-caused (0.104.0)

On 2026-12-06 the verify_registry harness gained musl execution coverage. A static musl x86_64 ELF runs directly on any x86_64 Linux host with the exact libc under test linked in — no emulator involved. The aarch64 shape executes through qemu-user (binfmt_misc direct execution where registered, the `qemu-aarch64` binary otherwise — mirroring clap's own cross-run logic), and static musl is the reliable shape for that: no loader lookup inside qemu. Both full sweeps then executed every contract: **77 of 78 pins pass compiled+executed under x86_64-linux-musl, and the same 77 of 78 under aarch64-linux-musl** — every one genuinely running its semantic contract on the target libc, the aarch64 ones on the target architecture as well.

The single failure is identical on both architectures and was reproduced and root-caused:

- **quickjs** — crashes in *debug* musl builds with zig's runtime safety panic `member access within null pointer of type 'JSGCObjectHeader'` inside `free_zero_refcount` (SIGABRT under x86_64, the same abort surfaced through qemu on aarch64). quickjs uses the intrusive-list `list_entry`/`container_of` idiom universal in systems C, which technically forms out-of-bounds intermediate pointers; zig's debug-mode safety instrumentation for musl targets detects the pattern and aborts. The identical contract built with `--release` executes correctly under musl (`js-answer=42` for a real `19 + 23` eval roundtrip through the embedded runtime), and quickjs passes compiled+executed natively under gnu in both debug and release. The cross-architecture consistency confirms this is neither a pin defect nor a platform incompatibility — it is an interaction between zig's debug safety checks (stricter than the C idioms quickjs is written in) and one optimization level of the musl targets. The pin initially carried a compact caveat — but the root cause invited a real fix: the trap is the same class as the pointer-overflow trap clap already disables (correct-in-practice library code, no signal over what hardware already catches), so zig builds now pass `-fno-sanitize=null` alongside it, and quickjs debug-musl passes its eval roundtrip through clap itself on both architectures. The caveat is removed; what this entry preserves is the reasoning chain, because the next library broken by zig's debug instrumentation should be evaluated against the same test: does the trap catch anything the machine would not, and does it abort idiomatic systems C the user did not write.

## post-sokol sweeps: 79/79 native executed, 77/77 windows executed (0.110.0)

On 2026-12-06 the full execution-verification sweeps ran with the sokol pin included: **79/79 compiled+executed native** and **77/77 compiled+executed for x86_64-windows-gnu through wine** (two POSIX-only pins skip honestly). sokol itself passes compiled+executed on both targets — the contract forces resolution of every windowing symbol at link time, then executes a sokol_time measurement. The Linux native run used zig's native mode against system X11/GL/ALSA dev packages, matching exactly what the pin description tells users. One honest boundary verified rather than assumed: sokol **cannot** build for musl targets — the failure is a loud compile error (`GL/gl.h` not found) because zig's self-contained musl mode carries no system windowing libraries and none can be linked statically by design. This is inherent to windowing libraries, not a pin defect: static binaries have no windowing system to link against. The pin description carries the constraint.

## real-world cmake validation: fmtlib builds end-to-end (0.108.0)

On 2026-12-05 the real fmtlib repository — not the registry contract, the actual upstream project — was cloned at 12.2.1 and built through `clap cmake --release` from the sterile PyPI package: full configure+build with the private zig toolchain, producing libfmt.a with zero project modification and zero manual flags. The same probe against Catch2 v3.8.1 — a major real-world CMake C++ project with a multi-library layout — builds end-to-end as well, producing libCatch2.a and libCatch2Main.a. These are the kind of projects clap users actually depend on; the cmake path is validated against real upstream layouts, not synthetic fixtures. The probe initially cloned 11.2.0, which fails — not a clap defect: fmt before 12.x uses unqualified `malloc`/`free` without including `<stdlib.h>`, a latent upstream bug invisible under libstdc++ (which hoists C symbols into the global namespace) but fatal under zig's libc++. fmt fixed it in 12.x — the exact version family the curated registry pin carries. The incident validates the curation model from both directions: the pinned version is the one that builds cleanly under clap's toolchain, and a user pinning current fmt upstream lands on the fixed code.

## wasm execution sweep: 60/62 contracts executed in wasmtime, two honest failures triaged (0.104.0)

On 2026-12-05 the execution-capable verify_registry harness (merged in the same wave) ran the full wasm32-wasi sweep end-to-end: every contract that compiles for wasm was additionally *executed* inside wasmtime 48.0.11 with the working directory preopened. 60 of the 62 wasm-compatible pins pass compiled+executed — each pinned contract encodes its expected value as an exit code (`return got == 42 ? 0 : 1`), so passing means the library genuinely produced the right answer inside WebAssembly, not merely that it linked.

The two failures were reproduced, root-caused, and resolved honestly rather than annotated away or hidden:

- **yyjson** — wasmtime rejects the *debug* module at validation time: `function[142]::yyjson_read_opts` exceeds the WebAssembly locals limit. This is an artifact of zig's unoptimized codegen, not pin incompatibility: the same contract built with `--release` compiles, validates, executes inside wasmtime, and prints the correct answer (`yy=42` for a real parse roundtrip). yyjson therefore carries no platform restriction; users hitting the limit in debug builds can use `-O` builds, and the failure mode is a loud validation error rather than silent misbehavior.
- **tinydir** — compiles fine for wasm, but its core function fails *at runtime* under WASI: a reproduction scanning a directory with 8 entries reads one entry and then errors (native: entries=8; wasmtime: read failure after the first entry), because tinydir's iteration logic is incompatible with wasi-libc readdir continuation semantics. A directory-reading library whose iteration does not work is useless on the target, so tinydir is now annotated `platforms: linux, macos, windows` — `clap build --profile wasm` fails fast with the honest reason, and the pin's own description carries the evidence. This failure class is exactly what execution-verification exists to catch: compile-verify had marked it green for months.

The sweep evidence was also reflected into the registry annotations themselves: `clap search --platform wasm` now reports 61 pins (62 sweep-compatible minus tinydir), and the regression test locks that count to this entry's evidence.

## One-liner installer validation (0.60.0)

On 2026-12-03 the rustup-style Windows installer was validated end-to-end on a bare Windows Server 2022 AMD64 machine by the native platform agent, with any pre-existing pip-installed clap copies removed first so nothing could mask the result:

- `irm https://bratan-corp.github.io/clap/install.ps1 | iex` downloaded the release portable zip, extracted it to `%LOCALAPPDATA%\Programs\clap` (layout `clap.exe` + `python\` verified), wrote the user PATH entry in the registry, and printed `clap 0.60.0` — all without touching system Python, because there is none in the zip's world.
- In a fresh shell with PATH rebuilt exactly as a new terminal would see it, `Get-Command clap` resolved to the portable copy, `clap init hello` plus `clap run` printed `Hello from CLAP` with no Visual Studio or MinGW anywhere on the machine.
- The curated registry worked from the portable install: `clap add doctest` pinned sha256 `44faa038e9c3…` and vendored, `clap add stb-truetype` pinned sha256 `428cfe93520f…` — the newer registry entries included.

The same round independently confirmed the `clap init --template test` discovery papercut on Windows (bare `clap test` could not see `tests/`), which drove the 0.61.0 error hint and the 0.62.0 auto-discovery fix. The POSIX installer (`install.sh`) was validated end-to-end in sterile ubuntu:24.04 containers on both supported paths (pipx-present and pip-only), each run finishing at a working `clap run` hello-world.

## macOS pkg-config dependency shapes

On macOS arm64 with CLAP 0.48.1 and a temporary `pkgconf 3.0.11` install, three dependency shapes passed end to end (`clap lock`, `clap deps`, `clap build`, `clap run` all exit 0; pkgconf was removed afterwards):

| Shape | Version | Program output |
| --- | --- | --- |
| openssl | 4.0.3 | `OpenSSL 4.0.3 29 Sep 2026` |
| sqlite3 | 3.51.0 | `sqlite 3.51.0` |
| libpng | 1.6.59 | `libpng 1.6.59` |

`clap deps` reported each shape as `ok` with the resolved version; pkg-config cflags/libs flowed through to the compile and link lines without manual flags.

## PyPI 0.48.0 release validation

Published `clap-compiler==0.48.0` was validated on 2026-12-03 by the Windows and macOS platform agents against the live PyPI artifact.

On Windows Server 2022 AMD64 all five checks passed: fresh-venv install with `clap --version` printing `clap 0.48.0`, `clap init` plus `clap run` printing `Hello from CLAP`, doctest success, atomic vendor archive extraction of the nlohmann tarball (`vendored 53 files`, sha256 verified) with a compile against the vendored include tree, and a `clap run --watch` rebuild smoke. The CI-built portable zip — the first one produced and attached automatically by the release workflow — passed on a stripped PATH without system Python: `clap.exe --version` printed `clap 0.48.0` and a fresh project ran end to end (zip 54.2 MB, layout `clap.exe` + `python\` + `ninja.exe` correct).

On macOS arm64 all five checks passed with the same shape. This round also caught a real user-facing defect in the vendor success hint (the printed `-I` flag pointed at the extraction root, which cannot satisfy includes for real archive layouts) — fixed in 0.48.1 by scanning the extracted tree for conventional include roots, proving the validation loop finds bugs rather than rubber-stamping releases.

## PyPI 0.47.0 release validation

Published `clap-compiler==0.47.0` was installed with `pip --no-cache-dir` in clean virtual environments on 2026-12-03. The release workflow verified exact GitHub/PyPI artifact hashes before publication.

On Windows Server 2022 AMD64, install passed, `clap --version` printed `clap 0.47.0`, fresh `clap init` plus `clap run` printed `Hello from CLAP`. The archive vendoring workflow passed end to end: `clap vendor …/json.tar.xz --sha256 d6c65aca…` printed `vendored 53 files into …\vendor\json (110988 bytes downloaded, sha256 verified)`, and a `main.cpp` using `#include <nlohmann/json.hpp>` with `j = {{"answer", 42}}` compiled and printed `json answer: 42` via `clap run main.cpp -I vendor/json/single_include`. The release portable zip (54.2 MB) passed on a stripped PATH without system Python: `clap.exe --version` printed `clap 0.47.0` and a demo project printed `Hello from CLAP`. The doctest template passed: `clap init --template doctest` plus `clap test` ran 2/2 test cases with the pinned header from cache, `[doctest] Status: SUCCESS!`.

On macOS arm64, install passed in 41.8s including the one-time private Zig bootstrap. Archive vendoring passed in 0.83s with the identical verified output, the nlohmann compile printed `json answer: 42` in 12.4s, the doctest template passed 2/2, and a `clap run --watch` smoke test rebuilt and restarted within 1.3s of a source edit, printing `Change detected; restarting...`; SIGINT stopped the watch cleanly with no leftover processes.

On Linux x86_64 the maintainer VM install passed with the same `clap 0.47.0`/`Hello from CLAP` flow. No defects were found on any platform.

## PyPI 0.43.0 release validation

Published `clap-compiler==0.43.0` was installed with `pip --no-cache-dir` in clean virtual environments on 2026-12-02. The release workflow had already verified exact GitHub/PyPI artifact hashes.

On Windows Server 2022 AMD64 with Python 3.13.12, install passed in 7.2s, `clap --version` printed `clap 0.43.0`, fresh `clap init` plus `clap run --offline` printed `Hello from CLAP` in 4.02s wall time, and `clap test tests -j 2` passed 2/2 in 0.658s. A default-Ninja syntax-error build printed the real compiler diagnostics with source/caret output rather than only `Build failed`; no orphaned compiler processes remained. An isolated-cache first-run approximation passed in 53.57s, including 28.93s of pinned toolchain download/verification and 24.48s of cold compilation. This was the existing validation VM, not an independent fresh VM.

On macOS arm64 with Python 3.9.6, install passed in 22.477s, `clap --version` printed `clap 0.43.0`, `clap run --offline` printed `Hello from CLAP` in 8.373s, and `clap test tests -j 2` passed 2/2. Human and JSON modes printed/exposed the real compiler diagnostic for a syntax error. Controlled toolchain checks showed consistent labels: empty-cache offline mode selected system clang in both modes, while a populated private cache selected Zig in both modes; the earlier one-off mismatch did not reproduce and its exact cause is undetermined. No defects were found in 0.43.0.

The restored `scripts/clean-machine-demo.ps1` itself was run on the existing Windows VM from the `clap-clean-machine-demo` branch and exited 0 end to end after creating a temporary venv, installing 0.43.0, using isolated empty CLAP/Zig caches, bootstrapping pinned Zig, and running the demo projects.

## PyPI 0.42.0 release validation

Published `clap-compiler==0.42.0` was installed with `pip --no-cache-dir` in clean virtual environments on 2026-12-02. The release workflow had already verified exact GitHub/PyPI artifact hashes.

On Windows Server 2022 AMD64 with Python 3.13.12, install passed in 11.263s, `clap --version` printed `clap 0.42.0` in 0.143s, `clap init` passed in 0.119s, and `clap run --json` printed `Hello from CLAP` in 5.433s wall time (JSON total 5.306s). The new direct-test directory mode passed with `-j 2`: two independent executables passed in 0.967s wall time.

On macOS arm64 with Python 3.9.6, install passed, `clap --version` printed `clap 0.42.0` in 0.146s, `clap init` passed in 0.081s, and an offline Apple Clang run printed `Hello from CLAP` in 1.271s wall time. `clap test tests -j 2` passed both tests; the first run took 12.169s while a warm repeat in JSON mode took 0.287s. No defects were found on either platform.

## Parallel direct-test validation


Parallel direct tests were validated locally on Linux x86_64 on 2026-12-02 with two independent C test binaries that each slept for one second. `clap test test_one.c test_two.c --offline --system --json -j 2` completed in about 1.13 seconds wall time, demonstrating overlap rather than sequential two-second execution, and both test cases retained deterministic source order in the JSON report. The feature is explicitly opt-in because independent test binaries may still share external files or resources.

## pkg-config zlib validation

The `examples/pkg-config-zlib` direct dependency workflow was validated on 2026-12-02 against the main-branch content that is now tagged `v0.44.0` (pre-rewrite commit references were invalidated by the history cleanup; the validated content is unchanged).

On Windows Server 2022 with Python 3.13.12, a machine without `pkg-config` failed fast in `clap lock`/`clap run`. After a non-destructive Scoop `pkg-config` installation plus a locally built pkg-config-visible zlib 1.3.1, `clap lock` wrote exact cflags/libs, `clap run` printed `zlib 1.3.1 roundtrip: 24 -> 32 bytes`, `clap deps` reported ok, and a deliberately mismatched `zlib.pc` version produced the exact lock mismatch error until restored. The validation exposed missing-executable error/action wording gaps rather than flag-resolution defects.

On macOS arm64, `pkg-config` was initially absent; `clap lock`, `clap build`, and `clap run` failed fast while `clap deps` reported zlib unavailable. With Homebrew `pkgconf` temporarily installed, the macOS SDK's system zlib 1.2.12 pkg-config file was visible. Lock, build, run (`zlib 1.2.12 roundtrip: 24 -> 32 bytes`), deps, deliberate lock mismatch detection, and lock refresh all passed; pkgconf was removed afterward. The validation exposed the same missing-executable guidance gap and an overstated no-op progress label.

## npm wrapper validation


The unpublished npm packaging draft was packed locally with Node 24/npm 11 on 2026-12-02. The maintainer-side preparation step downloaded the pinned PyPI wheel and verified SHA-256 `9e2c5d146732253bf0644f5444d3298233ec5ee337c7cad5314930a993b77df1`. The generated tarball contained the wheel, installed successfully into a fresh npm project, extracted the wheel during postinstall, printed `clap 0.41.0`, and compiled a smoke `main.c` successfully with `--system --offline`. This validates the wrapper mechanics only; the package has not been published to npm.

## ARM64 cross-profile validation


The `linux-arm64` and `windows-arm64` profiles were validated locally on Linux x86_64 with the pinned Zig 0.17.1 toolchain on 2026-12-02. Both profiles compiled successfully offline. `file` identified the outputs as an ELF 64-bit ARM aarch64 executable and a PE32+ Aarch64 Windows executable respectively. These are compile/link validation results, not runtime execution results on ARM64 hosts.

## vcpkg manifest-mode validation


The `examples/vcpkg-manifest-fmt` project was validated end-to-end on 2026-12-02. On macOS arm64 the first run exposed the external vcpkg prerequisite that `pkg-config` was missing; after temporarily installing `pkgconf`, the exact `clap test . --vcpkg-root ... --vcpkg-triplet arm64-osx --json` flow passed in about 11 seconds. vcpkg installed `fmt:arm64-osx` into `build/vcpkg_installed`, CLAP injected the vcpkg CMake toolchain and used private Zig as the outer CMake compiler, CTest passed 1/1, and the binary printed `fmt manifest example: 42`.

On Windows Server 2022 the same manifest flow correctly entered vcpkg manifest mode but stopped with vcpkg’s exact error that triplet `x64-windows` requires a valid Visual Studio instance. This is an external vcpkg/MSVC prerequisite rather than a hidden CLAP failure; the error was propagated clearly in structured output. Consequently the example documentation and `clap deps` guidance now state these prerequisites explicitly instead of implying that vcpkg manifest mode is zero-setup on every platform.

## AUR package validation

The AUR draft was validated in a clean `archlinux:latest` Docker container on 2026-12-02. After installing Arch build/runtime dependencies, `makepkg -f --nodeps` built the pinned 0.42.0 source archive, `pacman -U` installed the resulting package, `clap --version` printed `clap 0.42.0`, and an offline system-GCC compile/run printed `aur-ok` in about 0.22s of measured CLAP time. This validates the draft in Arch tooling; it is still not submitted to or published in the AUR. The 0.43.0 pin update was revalidated in the same clean container flow after the validation harness was corrected to install the declared Python build backend dependencies explicitly.

## Snap packaging validation status

The Snap draft has static version/hash consistency coverage, but no claimed native Snapcraft validation yet. Current Snapcraft for `core24` is distributed primarily as a snap and requires a working snapd-capable host; the legacy Ubuntu 22.04 `snapcraft` apt package is too old for the draft. Docker on this maintainer VM does not provide snapd semantics by itself. Until a suitable Snapcraft environment is validated, `packaging/snap/snapcraft.yaml` remains an unvalidated draft rather than evidence of a working Snap package.

## Nix package validation


The Nix draft was validated in a clean `nixos/nix:latest` Docker container on 2026-12-02. Initial validation exposed two real draft defects: top-level CMake/Ninja `buildInputs` activated an irrelevant CMake configure phase, and the Python runtime dependency checker could not reconcile exact pip helper-wheel pins with distro CMake/Ninja packaging. After correction, `nix-build` completed, `clap --version` printed `clap 0.42.0`, doctor output contained Nix store paths for CMake and Ninja, and a private-Zig compile/run smoke printed `nix-ok`. This validates the draft in real Nix tooling; it is still not submitted to or published in nixpkgs. The 0.43.0 pin update was revalidated in the same clean container flow after the harness was corrected to pass the expected version from the host because the minimal Nix image lacks `sed`.

## Chocolatey draft validation



The Chocolatey package was validated on Windows Server 2022 with real Chocolatey 2.7.5 on 2026-12-02. The initial manual-shim version installed successfully with all dependencies, passed hash verification, `clap --version`, a private-Zig hello-world compile in 3.9s, doctor detection of Chocolatey CMake/Ninja, and uninstall. Review of that run led to a cleaner implementation using `Install-BinFile`/`Uninstall-BinFile` plus `tools\clap.cmd`. The corrected package was then packed and installed end-to-end: the generated `clap.exe` shim resolved the payload correctly, `clap --version` printed `clap 0.42.0`, a compile smoke printed `choco194-ok`, and uninstall removed the shim artifact. Tagged-release publication is automated through `.github/workflows/release.yml` once the `CHOCOLATEY_API_KEY` Actions environment secret is configured.

## Scoop manifest validation



The initial Scoop draft was validated on Windows Server 2022 with Scoop 0.6.0 on 2026-12-02. Installation, hash verification, launcher generation, shim creation, `clap --version`, a warm-cache direct hello-world build, and uninstall all passed. Native validation also exposed a real packaging defect: extracting the wheel bypasses pip dependency installation, so CMake and Ninja were absent. The corrected draft declares Scoop `cmake` and `ninja` dependencies instead of relying on missing pip-installed Python wheels. Revalidation passed install, version, doctor detection of CMake/Ninja, a CMake+CTest scenario in 1.38s, and uninstall cleanup. The 0.43.0 wheel-based manifest was then validated both as a direct manifest and end-to-end through the live public bucket: `scoop bucket add claptest https://github.com/BRATAN-CORP/scoop-clap`, `scoop install claptest/clap-compiler`, `clap --version` (`clap 0.43.0`), a cold-cache hello-world compile, uninstall, and bucket cleanup all passed. The public bucket is therefore current-release coverage, not merely a local draft.

## Windows GCC/MinGW coverage validation

Windows coverage reporting was validated on 2026-12-02 against the main-branch content now tagged `v0.44.0` on Windows Server 2022 with Python 3.13.12, MinGW-Builds GCC 16.2.0, and gcov 16.2.0. `clap test branchy.c --system --compiler gcc --coverage-report coverage-out --coverage-fail-under 1 --json` exited 0 in 0.254s; the report contained `.gcov`, `coverage-summary.json`, `coverage.xml`, `index.html`, and text output with line rate 0.8889 and branch rate 0.75 on the branch fixture. The pinned-Zig control still failed fast in 0.218s with the explicit unsupported-toolchain error. During validation, the Chocolatey `mingw` package reported success but did not deploy usable compiler binaries on that VM; the successful toolchain came from Scoop's winlibs MinGW package. This is packaging-environment evidence, not a CLAP defect.

## Homebrew formula validation



The Homebrew draft was validated on macOS arm64 with Homebrew 7 on 2026-12-02. Initial validation exposed real draft defects: the formula missed `include Language::Python::Virtualenv`, used deprecated formula lookup style, and manually invoked a `pip` executable that is absent because Homebrew creates virtualenvs with `--without-pip`. After correction, the exact draft passed `ruby -c`, `brew audit --strict`, `brew install --build-from-source`, `brew test`, and manual smoke checks: `clap --version` printed `clap 0.41.0` and `clap completion bash` emitted the expected bash completion. The temporary tap and installed dependencies were removed afterward. This validates the local draft behavior; it is still not submitted to or published by Homebrew.

## PyPI 0.41.0 release smoke validation


These release-validation runs were performed on 2026-12-02 against the published PyPI artifact in clean virtual environments, using `pip --no-cache-dir install clap-compiler==0.41.0`. They validate the exact artifact users install rather than only a source checkout.

| Check | macOS arm64, Python 3.9 | Windows Server 2022, Python 3.13 |
| --- | ---: | ---: |
| `clap --version` | `clap 0.41.0` in 0.367s | `clap 0.41.0` in 0.13s |
| fresh `clap init` | passed in 0.067s | passed in 0.12s |
| fresh `clap run` | passed in 21.956s isolated cold cache | passed in 3.95s with warm Zig runtime cache |
| completion generation | bash/zsh/fish passed | bash/zsh/fish passed |
| coverage behavior | Clang coverage passed in 0.984s; `index.html`, XML, JSON, text, and `.gcov` written | pinned-Zig coverage failed fast in 0.19s with the documented unsupported-toolchain error |
| leftover compiler processes | none reported | zero orphaned `zig`/`ninja`/`clang` processes |

The macOS cold run decomposes into toolchain preparation 15.414s, compile 6.467s, run 0.003s, total 21.884s in structured timing. The macOS coverage summary reported line rate 1.0 and branch rate 0.5 on the small branch fixture. These are single-machine smoke results, not performance guarantees.

## Baseline single-run results

These are single validation runs recorded on 2026-12-02 with the platform-validation harness as of the `v0.44.0` tag. They are evidence of real platform behavior, not performance guarantees or statistically rigorous benchmarks.

| Scenario | Linux x86_64, Python 3.10 | macOS arm64, Python 3.9 | Windows Server 2022, Python 3.13 |
| --- | ---: | ---: | ---: |
| cold-cache direct run | 16.871s | 13.841s | 55.560s |
| incremental no-op build | 0.116s | 0.185s | 0.210s |
| toolchain verify | 0.398s | 0.336s | 1.240s |
| CMake + CTest | 0.627s | 0.796s | 1.100s |
| coverage report | 0.249s | 0.169s | skipped: no GCC/gcov |
| deep-path direct run | 0.137s warm-cache run | 0.306s | skipped: OS long paths disabled |
| process-tree termination | passed | passed | passed |

All non-skipped scenarios passed in these runs. The Windows cold-cache direct time includes both the pinned Zig download and first cold compile; subsequent no-op builds are subsecond because the runtime and project caches are warm.

## Phase-level warm-cache timings

The harness also preserves the structured `timing` object emitted by CLAP for successful direct and CMake scenarios. The following single-run phase timings were recorded with `--offline --deep-path` as of the `v0.44.0` tag; unlike the cold-cache table above, these runs used already installed toolchains. Wall-clock elapsed time additionally includes Python startup, JSON rendering, and harness process management.

| Scenario / phase | Linux x86_64, GCC | macOS arm64, Apple Clang | Windows Server 2022, Zig |
| --- | ---: | ---: | ---: |
| direct toolchain selection | 0.008s | 0.016s | 0.059s |
| direct compile+link | 0.052s | 0.077s | 0.198s |
| direct executable run | 0.001s | 0.003s | 0.018s |
| no-op direct compile check | 0.005s | 0.005s | 0.007s |
| CMake toolchain selection | 0.007s | 0.015s | 0.058s |
| CMake configure | 0.314s | 0.269s | 0.573s |
| CMake build | 0.049s | 0.076s | 0.205s |
| CTest run | 0.005s | 0.013s | 0.046s |

These numbers are regression signals, not benchmarks. Large changes in `compile` on the no-op scenario, unexpected growth in configure time, or a persistent gap between phase time and wall-clock time are the useful signals.

## Generated release automation — end-to-end proof (2026-12-03)

`clap init --ci` output validated in vivo in a scratch org repository: project scaffolded with `--template cpp --ci` (which pins setup-clap@v0.69.0), pushed, tagged. First run exposed a structural bug — the generated workflow triggered on `push: branches: [main]` only, so the tag-gated release job could never fire (zero release runs on the v0.1.0 tag push). After the template fix (`tags: ['v*']`), the v0.2.0 tag push ran the release job green: cross-compiled `linux-x86_64-musl.tar.gz`, `linux-arm64-musl.tar.gz`, `windows-x86_64.zip` plus `checksums.txt` attached to the GitHub release automatically. Artifact-level verification: the windows zip contains a single `demo.exe` with valid PE magic. Evidence repo: BRATAN-CORP/clap-ci-proof (private).


## 2026-12-04 — full-registry Windows cross-compile sweep (48/48) + aarch64-linux runtime proof

After `verify_registry.py` learned `CLAP_REGISTRY_TARGET` (see the registry validation section), the entire curated registry was swept against `x86_64-windows` on Linux x86_64 with the pinned Zig toolchain:

```
48/48 pins compile-verify (target x86_64-windows) (1 skipped)
```

Every one of the 48 portable pins — including mbedtls (111 objects, needs `windows:bcrypt` in addition to `ws2_32`, a defect this sweep caught and the pin now carries), sqlite amalgamation, mongoose (ws2_32), zip, zlib, all stb libraries — compiles and links for Windows from a Linux host. The single skip is linenoise, which honestly declares `platforms = ["linux", "macos"]` because termios.h does not exist on Windows; the sweep reports it as skipped rather than a failure. Contracts requiring POSIX runtime execution are compile-only in this mode; the library semantics remain validated natively.

The same day, aarch64-linux runtime execution was proven end-to-end (not just compile/link): `--target aarch64-linux` built a hello-world binary with the pinned zig toolchain on x86_64 Linux and `clap run` executed it transparently through qemu-aarch64-user, printing the program's output on the host. aarch64-windows and aarch64-macos targets also compile and link (execution not claimable — no Windows/macOS host here).

## 2026-12-04 — full-registry sweep at 61 pins

Every portable pin compile-verified for `x86_64-windows` from this Linux host after the cpp-httplib/tinyxml2 wave: **60/60 pass**, one honest skip (linenoise is POSIX-only and says so itself through the `platforms` key). Native: **61/61 pass**. The cpp-httplib entry in the verifier is a real in-process HTTP round-trip, not a compile check — networking pins are proven by traffic, not by linking alone.

## 2026-12-05 — semantic contracts verified cross-platform

The six pins that gained real verifier contracts (sqlite, cjson, parson, tiny-regex, cglm, uthash) were re-run against `x86_64-windows` from this Linux host: **6/6 pass** — the in-memory SQL round-trip, both JSON parses, the regex match, the vector math, and the hash round-trip all compile and link for Windows, not just natively.

## 2026-12-05 — full-registry sweep at 65 pins, semantic contracts included

First sweep after the semantic-contract wave: every contract — the sqlite SQL round-trip, the qoi lossless round-trip, the hand-crafted WAV parse, the embedded-PNG decode, the collision tests — runs as part of the verification, not just compilation. Native: **65/65 pass**. Windows cross-compile from this Linux host: **64/64 pass**, one honest skip (linenoise, POSIX-only by its own `platforms` key).

## 2026-12-04 — full-registry sweep at 71 pins, semantic contracts included

Sweep after the 0.96.0 wave (fast-obj, par-shapes, tomlplusplus, handmademath). Native on this Linux x86_64 host: **71/71 pass** — every contract executes real library semantics (the fast-obj OBJ round-trip, the par_shapes sphere tessellation, the toml++ document parse, the HandmadeMath vector math) rather than compiling an empty main. Windows cross-compile from the same host: **70/70 pass**, one honest skip (linenoise declares `platforms = ["linux", "macos"]` because termios.h does not exist on Windows).

## 2026-12-05 — the sweep now executes contracts, and immediately caught what compilation never could

The registry contracts encoded correctness in their exit codes from the start — `return got == 42 ? 0 : 1` — but the harness only ever compiled them. Compile-verify proves the API exists with the right shape; it says nothing about behavior. The harness now executes every contract it can: native targets directly, wasm through wasmtime, everything else honestly annotated compile-only. The first execution sweep passed 76/78 — and the two failures were both contract bugs that months of green compile-verification had masked: tinyxml2's contract fed the parser malformed XML (the root element was never closed — the contract could never have passed), and stb-c-lexer's contract passed a non-NULL end pointer under the default stdlib config, which the library's own documentation says yields parse errors forever — the contract hung infinitely. Both fixed and re-verified compiled+executed; the full registry now passes execution-verification natively. Same-day matrix completion: the aarch64-linux-musl cross sweep compile-verifies 78/78 with zero skips.

## 2026-12-05 — registry compatibility sweep for x86_64-macos cross: 76/78 pins compile

The platform annotations claim macOS support for most of the registry — a claim that was never sweep-verified. The cross sweep with CLAP_REGISTRY_TARGET=x86_64-macos compile-verifies 76 of 78 pins with zero skips. The two failures are not pin defects but the honest boundary of cross-compiling to a vendor-locked platform: miniaudio needs the CoreAudio framework headers, which zig's macOS target does not ship because Apple SDK frameworks are not redistributable — the pin works on native macOS where the SDK exists; termbox2 needs cfmakeraw, absent from zig's bundled macOS libc. Both pins keep their macOS annotations because the annotation means the platform is supported, and the distinction that matters — pin platform support versus cross-toolchain vendor-SDK availability — is exactly what this entry records. Notable passes: linenoise, mongoose, sqlite, lua-free-but-everything-else including all the C++ pins that fail on wasm (fmt, spdlog, tomlplusplus compile fine for macOS — exceptions and threads exist there).

## 2026-12-05 — registry compatibility sweep for wasm32-wasi: 62/78 pins compile

First honest map of which curated pins work on wasm. Method: the standard registry sweep with CLAP_REGISTRY_TARGET=wasm32-wasi — semantic contracts compiled and linked, not empty mains. 62 of 78 pins compile-verify. The sixteen failures are honest platform boundaries, not pin defects: signals do not exist in WASI (cpp-httplib, doctest, flecs, lua), zig's wasm target lacks C++ exception runtime symbols (fmt, tinyobjloader, tomlplusplus), wasi has no threads (spdlog), and the rest are platform-coupled by design — terminal control (linenoise, termbox2), audio devices (miniaudio), OS entropy (mbedtls), sockets (mongoose), filesystem truncation (zip), executable-path discovery (whereami), signal-based test isolation (utest). Two pins already self-report their platform support correctly. The implication for users: wasm is a first-class build target, and the honest library subset is large but not the whole registry — per-pin platform annotations follow from this sweep. Transparent execution semantics: the wasmtime launcher preopens the working directory, because WASI's default sandbox denies all filesystem access and programs reading their own data files would fail for reasons invisible in the source. Verified end to end beyond unit proofs: the jsontool example — argparse parsing real command-line flags plus cjson reading a real JSON file — prints its answer inside wasm through `clap run --profile wasm`, and the greatest-scaffolded test template passes through `clap test --profile wasm`, a full test-driven loop executing in wasmtime with zero setup. Execution proof beyond compilation for the compatible set: a project pinning cjson was run through `clap run --profile wasm` — cJSON parsed a document inside the wasmtime-executed module and the program printed wasm-cjson=42, a value existing only if the library actually ran inside WebAssembly. The flagship proof: sqlite — a compiled library an order of magnitude larger — ran a full CREATE+INSERT+SELECT roundtrip inside the wasmtime-executed module through the same transparent path, the query result reading back wasm-sqlite=42.

## 2026-12-05 — WebAssembly end-to-end: compiled through clap, executed in wasmtime

The landing promised WebAssembly, which turned out to be an accidental capability — zig's generic target passthrough produced valid modules, but nothing tested, named, or documented it. The wasm profile (wasm32-wasi) is now a first-class target with `.wasm` artifact naming. Evidence beyond compilation: a program computing a checksum over a string at runtime was built with `clap build main.c --profile wasm` on this Linux host and executed in wasmtime 39 through the Python embedding — the captured stdout reads exactly `wasm-evidence=35`, a value that only exists if the module actually ran. Compile-only regression coverage runs in CI; the runtime execution evidence is recorded here because wasmtime is not a CI dependency.

## 2026-12-05 — full-registry sweep at 78 pins, native and Windows

Sweep after the argparse-c wave — 78 curated pins, 76 windows-portable. Native on this Linux x86_64 host: **78/78 pass** with the semantic contracts live (the lua contract executes real Lua, spdlog exercises level filtering through `should_log`, argparse-c parses real boolean/integer/string options and checks all three values). Windows cross-compile from the same host: **76/76 pass**, two honest skips (linenoise and termbox2 both declare POSIX-only through their `platforms` keys — termios.h and pseudo-terminals do not exist on Windows). Process note: the first windows run of the night accidentally verified the native target — the harness reads `CLAP_REGISTRY_TARGET`, and the run was repeated correctly; the numbers above are the correct-target sweep.

## 2026-12-05 — full-registry sweep at 75 pins, native and Windows

Sweep after the 0.98.0 wave (wyhash, libyaml, lua, spdlog — 75 curated pins, 74 portable). Native on this Linux x86_64 host: **75/75 pass** (the lua contract executes real Lua in-process, the libyaml contract parses a real document through the event API, the spdlog contract exercises level filtering through the real `should_log` path). Windows cross-compile from the same host: **74/74 pass**, one honest skip (linenoise declares `platforms = ["linux", "macos"]` because termios.h does not exist on Windows).

## 2026-12-06 — game template end-to-end: windowed sokol app scaffolded, cross-compiled, executed on both targets

The `clap init <name> --template game` scaffold — added this wave — was verified beyond compilation of its pieces: the scaffolded project itself was taken through the real user path. `clap sync` vendored the sokol pin, `clap build` produced the native binary, and `clap build --profile windows-x86_64` produced the Windows executable with zero additional setup. Execution proof on both targets: the native binary ran its windowed GL frame loop for the full observation window under xvfb (timeout kill after survival — a crash would have exited early and nonzero), and the Windows executable did the same through wine under xvfb, its D3D11 window genuinely initializing (wine's own dxgi fixme lines are API-emulation noise, not failures). This is the first evidence of a real graphics window — not a headless link-probe — running end-to-end from a scaffolded clap project on both platform families. Linux host as elsewhere in this file; wine remains API emulation rather than real Windows validation.

## 2026-12-06 — raylib pin: the full game library compiled from source

The eightieth pin is the largest proof the registry model carries: raylib 5.5 —
not a single header but eight translation units including the glfw-in-one-file
wrapper — compiles from source through `clap add raylib` with zero user flags.

Verified end-to-end on this host (x86_64-linux):

- **native**: `clap run` compiles all eight TUs plus the user program, links
  against the system X11/GL stack, executes — stdout `raylib=42 len=6`, exit 0.
- **x86_64-windows-gnu cross**: real PE32+ executable built on the Linux host
  with nothing but the pinned zig toolchain, executed under wine — same stdout,
  exit 0 (wine is API emulation, a smoke test, not real Windows validation).
- **registry contract**: `verify_registry.py raylib` reports compiled+executed
  on both the native target and `CLAP_REGISTRY_TARGET=x86_64-windows-gnu` —
  the link step itself is the proof because all windowing symbols must resolve.

Linux system requirements are honest and documented in the pin description: the
X11/GL dev packages plus the extension headers (libxrandr-dev libxinerama-dev
libxcursor-dev libxi-dev). musl static linking is impossible for the same reason
as sokol — windowing libraries are the system's own. macOS is honestly excluded:
its AppKit/Metal frameworks are Apple SDK territory zig does not carry.

The pin required a real model extension: `extra_includes` — raylib needs both
`src` (raylib.h) and `src/external/glfw/include` (glfw3.h) on the include path,
and the registry previously allowed exactly one include root per dependency.
The key flows through clap.toml validation, `clap add` serialization, scaffold
rendering, and build include resolution.

## 2026-12-06 — raylib-game template: windowed game in one command, both targets

`clap init <name> --template raylib-game` scaffolds a playable paddle-game raylib app
whose clap.toml carries the full pin. Verified on this host before release:

- scaffold → `clap sync` → `clap build` compiles all eight raylib translation
  units plus the game with zero flags;
- **native windowed**: the built binary ran its render loop under xvfb for the
  full 12-second observation window (exit 124 — timeout killed a living loop;
  a crash would have exited earlier);
- **windows cross**: `clap build --profile windows-x86_64` produced a real
  PE32+ which ran its windowed render loop under wine+xvfb for the full
  25-second observation window (same survival methodology — wine is API
  emulation, a smoke test, not real Windows validation).

The generated CI is honest in the same way the sokol game template's is: the
matrix drops macOS and the ubuntu step installs the X11/GL/ALSA dev packages
including the extension headers raylib's glfw requires (libxrandr-dev,
libxinerama-dev).

## 2026-12-07 — post-0.118.0 musl execution sweeps: 80/84 on both x86_64 and aarch64, all four failures inherent to windowing/Vulkan

With the graphics wave merged the full execution sweeps re-ran against the 84-pin registry. Result identical across architectures: **80 of 84 pins pass compiled+executed under x86_64-linux-musl, and the same 80 of 84 under aarch64-linux-musl** (the aarch64 contracts executing through qemu-user, so the target architecture genuinely runs them). The four failures are the same set on both architectures and each is inherent rather than a defect:

- **glfw, raylib, sokol** — `GL/gl.h` / `X11/Xlib.h` not found: zig's self-contained musl mode carries no system windowing libraries and none can be linked statically by design. Static binaries have no windowing system to link against; the pin descriptions carry this constraint.
- **volk** — compiles cleanly but the contract exits 2 at runtime: Vulkan discovery is `dlopen` of the driver at runtime, and a fully static binary has no dynamic loader. Vulkan on musl requires dynamic linking, same as Vulkan anywhere.

Every other pin — including sqlite, quickjs, mbedtls, lua, zstd, the stb family, miniaudio — executes its semantic contract on the musl libc on both architectures. The takeaway for users: fully static dependency-free binaries are real for everything except libraries that are the system's own (windowing) or the driver's own (Vulkan), exactly as the pins document.
