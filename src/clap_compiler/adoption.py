"""Discover inputs for clap init --adopt in one project-relative walk."""

import os
from dataclasses import dataclass
from pathlib import Path


_SOURCE_SUFFIXES = (".c", ".cpp", ".cc", ".cxx", ".c++", ".s", ".S")
_HEADER_SUFFIXES = (".h", ".hpp", ".hh", ".hxx")
_TEMPLATE_SUFFIXES = (".h.in", ".hpp.in", ".h.cmakein", ".hpp.cmakein", ".in.in")

# Modules and CMakeLists.txt can be shipped in build/cmake, even though
# ordinary source discovery must skip build/. Only vendor and Git are
# excluded from all three searches.
_SOURCE_SKIP = {
    "build", "out", ".clap-ninja", "__pycache__", "node_modules",
    "test", "tests", "testing", "example", "examples", "samples", "contrib", "bench", "benchmarks",
    # harness parity with the cmake vocabulary: civetweb's unittest/ and
    # fuzztest/ are the same class as tests/ — partial inclusion is worse
    # than either consistent answer, exactly as zmq's unittests/ proved.
    "unittest", "unittests", "fuzztest",
    "ossfuzz", "fuzz", "fuzzing", "doc", "docs", ".github", "cmake", "scripts", "tools", "reference-projects", "demo",
    # deprecated code is by definition not the build — stb keeps the retired
    # image-resize generation under deprecated/, windows-only harness units
    # and all, and globbing it in is pure breakage.
    "deprecated",
}
# harness directories are not the product, and partial inclusion is worse
# than either consistent answer: zmq's unittests/ escaped the skip while
# tests/ did not, so the unit-test executables extracted but their
# testutil-static/unity link targets (declared in the skipped directory)
# fell through to bogus system-library flags. whatever the harness
# directory calls itself, the adoption philosophy is the same — the
# library is the product.
_CMAKE_SKIP = {"test", "tests", "testing", "unittest", "unittests", "example", "examples", "bench", "benchmark", "benchmarks", "ossfuzz", "fuzz", "fuzzing", "demo", "demos", "contrib", "doc", "docs", ".github", "scripts"}


@dataclass
class AdoptionFiles:
    sources: list[Path]
    headers: dict[str, str]
    templates: list[Path]
    cmake_files: list[Path]
    cmake_modules: list[Path]


def _includes_compilation_unit(path: Path) -> bool:
    """a unit that textually #includes a sibling compilation unit — semver's
    semver_unit.c carrying #include "semver.c" — is an inclusion-amalgamation
    harness, never a translation unit meant to compile beside its inclusion:
    both in the same link duplicates every symbol. test harnesses use the
    idiom to reach static internals; the inclusion itself is the evidence."""
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")[:8000]
    except OSError:
        return False
    import re as _re_inc
    if not _re_inc.search(r'(?m)^\s*#\s*include\s*"[^"]+\.(?:c|cc|cpp|cxx|m|mm)"', text):
        return False
    # the discrimination is main: a unit including sibling units AND carrying
    # main is a test runner reaching for static internals (semver_unit.c).
    # a mainless including unit is the unity-build product itself —
    # googletest's gtest-all.cc is the canonical compilation unit BECAUSE it
    # includes the parts — and dropping it starves the library.
    return bool(_re_inc.search(r"(?m)^\s*(?:int|auto)\s+(?:[A-Za-z_][A-Za-z0-9_]*\s+)*main\s*\(", text))


# sdk headers that exist only inside a foreign platform's toolchain — never on
# a posix or windows host clap targets. a unit including one of these UNGUARDED
# (preprocessor depth zero) cannot compile on any host at all: duktape's
# dukweb.c reaches for emscripten.h, mjs's platforms/arm units reach for
# FreeRTOS.h — both are the platform binding itself, not portable code with
# conditional sections. windows.h is deliberately absent here: mingw
# cross-compilation is a real clap workflow, so win32 units stay.
_FOREIGN_PLATFORM_HEADERS = (
    "emscripten.h", "freertos.h", "mgos.h", "arduino.h", "esp_attr.h", "esp_system.h",
)


# assembler directives that exist only on a foreign architecture — an x86 host
# can never assemble thumb code, and the directive sits at column zero inside
# the first lines of the unit, so the scan is exact rather than heuristic.
# mjs's arm_exc_top.S is the witness shape: .thumb/.eabi_attribute in an arm
# exception trampoline that no posix host target can link.
_FOREIGN_ASM_DIRECTIVES = (".thumb", ".eabi_attribute", ".syntax unified")


def _foreign_platform_unit(path: Path) -> bool:
    """convict a unit as foreign-platform-only when it includes an sdk-only
    header at preprocessor depth zero — the unguarded position proves the
    include is not a conditional compatibility section but the unit's own
    platform binding. guarded mentions (#ifdef __EMSCRIPTEN__ sections in
    otherwise portable code) scan at depth one and stay."""
    import re as _re_fp
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")[:24000]
    except OSError:
        return False
    if path.suffix in (".s", ".S"):
        import platform as _plat
        host_machine = _plat.machine().lower()
        if host_machine.startswith(("arm", "aarch64")):
            return False
        head = text[:8000]
        return any(directive in head for directive in _FOREIGN_ASM_DIRECTIVES)
    # platform-specific directory names are the same conviction without
    # opening the file: a unit under esp32/ exists only for the ESP-IDF
    # toolchain (mruby's mrbgems/hw-pwm/ports/esp32 reaches for driver/ledc.h,
    # an sdk header no host carries), and the directory name is upstream's
    # own platform partition exactly like plat/freertos.
    try:
        path_parts = [part.lower() for part in path.parts]
    except OSError:
        path_parts = []
    # rp2040 is the Raspberry Pi Pico SDK partition (hardware/adc.h), stm32
    # and nrf5 the STM32Cube and Nordic SDKs — the same embedded-toolchain
    # truth: no host compiler carries their headers, and upstream builds them
    # only inside the cross SDK.
    if any(part in ("esp32", "esp31", "esp8266", "esp-idf", "xtensa", "rp2040", "stm32", "nrf5", "nrf52") for part in path_parts):
        return True
    # cpu-architecture directory partitions are the same conviction spelled
    # by the host truth: openh264's codec/common/loongarch compiles only on
    # LoongArch hosts — the units reach for intrinsics no other target's
    # compiler defines, and upstream's cmake gates the directory on the host
    # processor exactly. the host's own family stays (x86 sources build on
    # x86_64), every other arch partition is foreign here.
    import platform as _plat_arch
    host_machine = _plat_arch.machine().lower()
    host_arches = {host_machine}
    if host_machine in ("x86_64", "amd64"):
        host_arches |= {"x86_64", "amd64", "x86", "i386", "i486", "i586", "i686"}
    elif host_machine.startswith(("arm", "aarch64")):
        host_arches |= {"arm", "aarch64", "arm64"}
    all_arches = {"x86_64", "amd64", "x86", "i386", "i486", "i586", "i686",
                  "arm", "aarch64", "arm64", "riscv", "riscv32", "riscv64",
                  "mips", "mips64", "mipsel", "powerpc", "ppc", "ppc64", "ppc64le",
                  "sparc", "sparc64", "loongarch", "loongarch64", "s390", "s390x",
                  "sh4", "m68k", "alpha", "hppa"}
    foreign_arches = all_arches - host_arches
    if any(part in foreign_arches for part in path_parts):
        return True
    import sys as _sys_fp
    foreign_headers = _FOREIGN_PLATFORM_HEADERS
    if not _sys_fp.platform.startswith("win"):
        # windows.h unguarded at preprocessor depth zero is the unit's own
        # platform binding exactly like emscripten.h: no posix host compiles
        # it, so any upstream build system excludes the unit on posix —
        # binn's src/win32/dllmain.c is the canonical shape. the mingw
        # cross-compile workflow names windows targets explicitly and never
        # passes through host adoption truth.
        foreign_headers = foreign_headers + ("windows.h",)
    depth = 0
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("#"):
            continue
        body = stripped[1:].strip()
        if _re_fp.match(r"(?:if|ifdef|ifndef)\b", body):
            depth += 1
        elif body.startswith("endif"):
            depth = max(0, depth - 1)
        elif depth == 0:
            match = _re_fp.match(r'include\s*[<"]([^>"]+)[>"]', body)
            if match and match.group(1).replace("\\", "/").rsplit("/", 1)[-1].lower() in foreign_headers:
                return True
    return False


def scan_adoption_tree(root: Path) -> AdoptionFiles:
    # Preserve the old pattern order and sort within each source/template
    # group. On Windows .s and .S refer to the same group.
    sources = {os.path.normcase(ext): [] for ext in _SOURCE_SUFFIXES}
    templates = {ext: [] for ext in _TEMPLATE_SUFFIXES}
    headers = {}
    cmake_files = []
    cmake_modules = []
    cmake_cache = os.path.normcase("CMakeCache.txt")
    cmake_lists = os.path.normcase("CMakeLists.txt")
    skipped_cmake = []
    for folder, children, names in os.walk(root):
        directory = Path(folder)
        relative = directory.relative_to(root)
        if directory != root and any(os.path.normcase(name) == cmake_cache for name in names):
            children.clear()
            continue
        children[:] = sorted(child for child in children if child not in {"vendor", ".git"})
        source_dir = _SOURCE_SKIP.isdisjoint(relative.parts)
        cmake_dir = _CMAKE_SKIP.isdisjoint(relative.parts)
        for name in names:
            key = os.path.normcase(name)
            if key == cmake_lists:
                if cmake_dir:
                    cmake_files.append(directory / name)
                else:
                    skipped_cmake.append(directory / name)
            if key.endswith(".cmake"):
                cmake_modules.append(directory / name)
            if not source_dir:
                continue
            stem = os.path.splitext(key)[0]
            # harness stems are never product units even when they live at
            # the tree root: snappy_unittest.cc and snappy_benchmark.cc sit
            # beside the library sources, need gtest/benchmark harnesses the
            # tree does not vendor, and fail the adoption build for units
            # nobody ships. the cmake extraction path composes its own
            # target sources upstream-explicitly and never reads this scan.
            normalized_stem = stem.replace("-", "_")
            import re as _re_stem
            numbered_harness = bool(_re_stem.match(r"(?:example|demo|sample|test)\d+$", normalized_stem))
            if (
                numbered_harness
                or normalized_stem.endswith(("_test", "_unittest", "_benchmark", "_bench"))
                or normalized_stem.startswith("test_")
                or normalized_stem in ("bench", "example", "demo", "test", "tests", "unittest")
            ):
                # a harness stem is not proof of harness content: jq's
                # jq_test.c carries jq_testsuite as a LIBRARY function the
                # main program calls — no main of its own, no test framework
                # — and dropping it starves the link of a symbol upstream's
                # own LIBJQ_SRC votes for. the discrimination is exact: a
                # unit with no main function and no harness-framework include
                # is support code wearing a misleading name, and stays.
                try:
                    unit_text = (directory / name).read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    unit_text = ""
                import re as _re_harness
                has_main = bool(_re_harness.search(r"(?m)^\s*(?:int|auto)\s+(?:[A-Za-z_][A-Za-z0-9_]*\s+)*main\s*\(", unit_text))
                has_framework = bool(_re_harness.search(r'include\s*[<"](?:gtest|benchmark|cmocka|check|criterion|catch2?|doctest)', unit_text))
                if has_main or has_framework:
                    continue
            suffix = os.path.splitext(key)[1]
            # a file carrying the synthesis marker is not tree content — it is
            # the artifact of a previous adoption run, and treating it as
            # shipped input poisons re-adoption: the empty version.h stub an
            # earlier run wrote before the AC_INIT-fallback mechanism existed
            # shadowed the real generation exactly this way, and re-adoption
            # never repaired it.
            if suffix in sources or suffix in _HEADER_SUFFIXES or suffix in (".in", ".cmakein"):
                try:
                    with open(directory / name, encoding="utf-8", errors="ignore") as probe_head:
                        head = probe_head.read(200)
                except OSError:
                    head = ""
                if "synthesized by clap adoption" in head:
                    continue
            if suffix in sources:
                if _includes_compilation_unit(directory / name):
                    continue
                if _foreign_platform_unit(directory / name):
                    continue
                sources[suffix].append(directory / name)
            elif suffix in _HEADER_SUFFIXES:
                headers.setdefault(name, relative.as_posix())
            elif suffix in (".in", ".cmakein"):
                for ending in templates:
                    if key.endswith(ending):
                        templates[ending].append(directory / name)
                        break
    # amalgamation-overlap detection: mongoose ships the 17000-line
    # mongoose.c amalgamation at the tree root AND the split units it was
    # concatenated from in src/ — globbing both links every symbol twice.
    # the evidence chain is exact: a root-level .c file sharing the tree's
    # own name, large enough to be a concatenation, whose text carries the
    # function definitions of several split units — overlapping definitions
    # cannot coexist in one link, so the split units are the same code
    # spelled twice, and the amalgamation is the canonical distribution
    # upstream ships for exactly this consumption shape.
    flat_sources = [path for group in sources.values() for path in sorted(group)]
    root = Path(str(root))
    # the amalgamation does not always live at the root: duktape's
    # distribution tarball ships src/duktape.c (the amalgamation) beside
    # src-separate/ (the same library as split units), src-noline/ (the
    # amalgamation without line directives) and src-input/ (the generator
    # inputs) — four spellings of one library in one tree, and globbing
    # them all both duplicates every symbol and compiles units that were
    # never meant to compile standalone (the inputs reference generated
    # headers that do not exist). the name evidence is the same wherever
    # the file lives: the tree's own name starting with the unit's stem —
    # duktape-2.7.0/duktape.c — is upstream naming its canonical artifact
    # after itself.
    root_amalgams = [
        path for path in flat_sources
        if (path.stem == root.name or root.name.endswith("-" + path.stem) or root.name.endswith(path.stem)
            or root.name.startswith(path.stem + "-") or root.name.startswith(path.stem + "_")) and path.stat().st_size > 100_000
    ]
    if root_amalgams:
        import re as _re_overlap
        # several candidates are the same amalgamation in variant spellings
        # — duktape ships src/duktape.c AND src-noline/duktape.c, differing
        # only in line directives. linking both duplicates every symbol the
        # overlap pass cannot see (neither is scanned as a unit), so exactly
        # one survives: the shallowest, shortest-path spelling is upstream's
        # canonical layout name.
        root_amalgams.sort(key=lambda p: (len(p.relative_to(root).parts), len(str(p))))
        root_amalgams = root_amalgams[:1]
        src_units = [path for path in flat_sources if path not in root_amalgams]
        for amalgam in root_amalgams:
            try:
                amalgam_text = amalgam.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            overlapping = []
            for unit in src_units:
                try:
                    unit_text = unit.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                defs = _re_overlap.findall(r"(?m)^[A-Za-z_][A-Za-z0-9_ *]*?\b([A-Za-z_][A-Za-z0-9_]{3,})\s*\([^;{]*\)\s*\{", unit_text)
                witnesses = [d for d in defs[:12] if (d + "(") in amalgam_text or (d + " (") in amalgam_text]
                if len(witnesses) >= 2:
                    overlapping.append(unit)
            if overlapping:
                # directory-level conviction: the survivors of the witness
                # pass are the units whose first definitions happen to be
                # static helpers or pure data tables (duk_unicode_tables.c
                # carries zero functions) — the witness scan can never
                # convict them individually. but a directory whose units
                # mostly overlap the amalgamation IS the same library
                # spelled as split units: duktape's src-separate/ and
                # src-input/ are exactly the amalgamation's parts, and the
                # odd data-table unit travels with its siblings.
                from collections import Counter as _Ctr
                dir_totals = _Ctr(os.path.normcase(str(u.parent)) for u in src_units)
                dir_dropped = _Ctr(os.path.normcase(str(u.parent)) for u in overlapping)
                convicted_dirs = {d for d, n in dir_dropped.items() if n >= 2 and n / dir_totals[d] >= 0.5}
                drop = {os.path.normcase(str(path)) for path in overlapping}
                drop |= {os.path.normcase(str(u)) for u in src_units if os.path.normcase(str(u.parent)) in convicted_dirs}
                for key in sources:
                    sources[key] = [path for path in sources[key] if os.path.normcase(str(path)) not in drop]

    # harness-skip yields to execution truth: a skipped directory whose
    # add_subdirectory edge sits at the top level of its parent — never
    # inside any if() region — is unconditionally part of the build exactly
    # the way cmake executes it. wiredtiger's ext/test/ extensions are
    # loadable product modules reached precisely this way, while xz's
    # if(BUILD_TESTING)-gated harnesses stay skipped. edges chain: a
    # resurrected parent's own unconditional edges resurrect further.
    import re as _re_resurrect
    sub_edge = _re_resurrect.compile(r"(?im)^\s*add_subdirectory\s*\(\s*\"?([A-Za-z0-9_./+-]+)")

    def unconditional_edges(cmake_path):
        try:
            lines = cmake_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            return []
        edges = []
        depth = 0
        for line in lines:
            stripped = line.strip()
            if _re_resurrect.match(r"(?i)^if\s*\(", stripped):
                depth += 1
                continue
            if _re_resurrect.match(r"(?i)^endif", stripped):
                depth = max(0, depth - 1)
                continue
            if depth == 0:
                edge = sub_edge.match(line)
                if edge:
                    edges.append(edge.group(1))
        return edges

    # edge targets precomputed once per live dir — resurrection only adds
    # dirs, and a dir's own edges are evaluated the single time it goes live
    edge_targets = {}
    pending_dirs = []
    for cf in cmake_files:
        live_dir = cf.parent.resolve()
        if live_dir not in edge_targets:
            targets = set()
            for edge in unconditional_edges(live_dir / "CMakeLists.txt"):
                try:
                    targets.add((live_dir / edge).resolve())
                except OSError:
                    continue
            edge_targets[live_dir] = targets
            pending_dirs.append(live_dir)
    for _round in range(8):
        unskipped = []
        for candidate in list(skipped_cmake):
            candidate_dir = candidate.parent.resolve()
            hit = any(candidate_dir in edge_targets[d] for d in pending_dirs)
            if hit:
                unskipped.append(candidate)
        if not unskipped:
            break
        pending_dirs = []
        for candidate in unskipped:
            skipped_cmake.remove(candidate)
            cmake_files.append(candidate)
            new_dir = candidate.parent.resolve()
            if new_dir in edge_targets:
                continue
            targets = set()
            for edge in unconditional_edges(new_dir / "CMakeLists.txt"):
                try:
                    targets.add((new_dir / edge).resolve())
                except OSError:
                    continue
            edge_targets[new_dir] = targets
            pending_dirs.append(new_dir)
        if not pending_dirs:
            break

    return AdoptionFiles(
        sources=[path for group in sources.values() for path in sorted(group)],
        headers=headers,
        templates=[path for group in templates.values() for path in sorted(group)],
        cmake_files=sorted(cmake_files),
        cmake_modules=sorted(cmake_modules),
    )
