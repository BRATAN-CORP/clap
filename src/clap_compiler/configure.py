"""Configure-time feature detection — the autoconf/cmake shape, honestly.

Real C projects gate their code on what the target platform provides:
HAVE_PTHREAD_H, HAVE_STRLCPY, config.h substitution. Adopting them
without this machinery means hand-editing headers, which is exactly the
zero-setup promise broken. The checks here are compile-only probes —
never execution — because the answer must be true for the TARGET, and a
cross-compiled probe cannot run on the host. That is the same contract
autoconf discovered forty years ago, kept deliberately.

Results cache keyed by probe content plus compiler plus flags: a no-op
build pays nothing, a changed toolchain or flag set re-probes honestly —
the cache cannot lie about a world that no longer exists.
"""

from __future__ import annotations

import re
import hashlib
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional


def _probe_source(check: Dict) -> str:
    """The smallest translation unit whose compilation answers the question."""
    headers = list(check.get("headers", []))
    lines = []
    if check["kind"] == "source":
        # check_c_source_compiles extraction carries the probe translation
        # unit verbatim — the question is the compile itself, so the probe
        # source IS the cmake snippet. cmake's own contract applies: the
        # snippet must define main.
        return check["subject"] + "\n"
    if check["kind"] == "include":
        # cmake's check_include_files plural form probes the combination:
        # every header in one translation unit, because the question is an
        # AND — STDC_HEADERS means all four, not any one.
        for header in (check.get("headers") or [check["subject"]]):
            lines.append(f"#include <{header}>")
        lines.append("int main(void) { return 0; }")
    elif check["kind"] == "function":
        if headers:
            # explicit headers mean the strict form: the declared prototype is
            # in scope, so taking the address proves both declaration and link.
            for header in headers:
                lines.append(f"#include <{header}>")
        else:
            # autoconf's own probe shape: the fake declaration is a deliberate
            # lie that compiles everywhere, so the question reduces to whether
            # the linker resolves the symbol — which is exactly what
            # AC_CHECK_FUNCS means. probes never execute, so the wrong
            # prototype can do no harm; a strict-prototype probe false-negatives
            # every function no default header declares (flock is the classic —
            # it lives in sys/file.h, and configure.ac never tells you that).
            lines.append("#ifdef __cplusplus")
            lines.append('extern "C"')
            lines.append("#endif")
            lines.append(f"char {check['subject']}(void);")
        # Optimizers can fold an address comparison to a constant before
        # the linker sees the symbol. Force a real reference without calling
        # a function whose signature (and side effects) may be unknown.
        ref = "clap_probe_ref" if check["subject"] != "clap_probe_ref" else "clap_probe_ptr"
        lines.append("int main(void) {")
        lines.append(f"    void (*volatile {ref})(void) = (void (*)(void))&{check['subject']};")
        lines.append(f"    return {ref} == 0;")
        lines.append("}")
    elif check["kind"] == "library":
        # AC_CHECK_LIB's shape: the question is not whether a header exists
        # but whether the linker resolves the library at all — probing the
        # link is the only honest answer, since a library can be present
        # and still wrong for the target.
        lines.append("int main(void) { return 0; }")
    elif check["kind"] in ("endian_big", "endian_little"):
        # endianness is a target truth, not a host habit — the only honest
        # probe compiles against the target compiler, exactly where zig's
        # predefined macros answer it. autoconf's own runtime test reduces
        # to the same constants on every compiler newer than 2005.
        order = "__ORDER_BIG_ENDIAN__" if check["kind"] == "endian_big" else "__ORDER_LITTLE_ENDIAN__"
        lines.append("#if !defined(__BYTE_ORDER__) || __BYTE_ORDER__ != " + order)
        lines.append("#error wrong endianness")
        lines.append("#endif")
        lines.append("int main(void) { return 0; }")
    elif check["kind"] == "linker_flag":
        # the question is the link itself: a trivial main linked with the
        # flag answers exactly whether the linker accepts it.
        lines.append("int main(void) { return 0; }")
    elif check["kind"] == "symbol":
        for header in headers:
            lines.append(f"#include <{header}>")
        lines.append("int main(void) {")
        lines.append(f"    return (int){check['subject']} == 0 ? 0 : 0;")
        lines.append("}")
    elif check["kind"] == "struct_member":
        for header in headers:
            lines.append(f"#include <{header}>")
        lines.append("int main(void) {")
        # sizeof through the null-cast chain is the compile-time member
        # question exactly: the nested dot-walk (st_atim.tv_nsec) compiles
        # only when every segment exists, and nothing here executes.
        lines.append(f"    (void)sizeof((({check['struct_type']} *)0)->{check['subject']});")
        lines.append("    return 0;")
        lines.append("}")
    return "\n".join(lines) + "\n"


def _cache_key(compiler: List[str], flags: List[str], check: Dict, probe: str) -> str:
    digest = hashlib.sha256()
    digest.update("\x00".join(compiler).encode())
    digest.update(b"\x00")
    digest.update("\x00".join(flags).encode())
    digest.update(b"\x00")
    digest.update(check["kind"].encode())
    digest.update(check["subject"].encode())
    digest.update(check.get("struct_type", "").encode())
    digest.update("\x00".join(check.get("link", [])).encode())
    if check.get("library_flags"):
        digest.update(b"\x00libpathv1\x00")
        digest.update("\x00".join(check["library_flags"]).encode())
    digest.update(b"incdirv1")
    digest.update("\x00".join(check.get("include_dirs", [])).encode())
    digest.update(str(check.get("search", False)).encode())
    # Old entries encoded a successful library prefix, not an individual
    # search candidate. Do not reuse those decisions on the final link.
    digest.update(b"linkv3" if check.get("link") else b"")
    # header-filter-v2: the tolerant include filter previously probed with
    # -fsyntax-only, which zig cc answers with a cache-rename error — every
    # accumulated header read as uncompilable. cached false negatives from
    # that era must re-probe once rather than keep the wrong answer.
    digest.update(b"hdrv6" if check.get("headers") else b"")
    # width-candidates-v2: the candidate tuple grew struct-plausible sizes
    # (sockaddr_in6 is 28 bytes — no small-power width ever matched, so
    # struct presence probes false-negatived wholesale). cached zeros from
    # the narrow-candidate era must re-probe once.
    digest.update(b"wcv2" if check["kind"] == "type_size" else b"")
    # probe language is answer-changing truth exactly like the compiler:
    # condition_variable exists for the c++ driver and not for cc, so a
    # cached answer must never cross the language boundary.
    digest.update(b"langcxx" if check.get("lang") == "cxx" else b"")
    digest.update(probe.encode())
    return digest.hexdigest()[:24]



_SOURCE_HEADER_CACHE = {}
_SOURCE_HEADER_LOCK = None


def _source_probe_header_compiles(header, compiler_command, compile_flags, probe_dir, key):
    """compile-test one header line for source-probe tolerant filtering,
    cached per header: probe chains share the accumulation, so the same
    header is questioned dozens of times in one build."""
    global _SOURCE_HEADER_LOCK
    import threading as _threading
    if _SOURCE_HEADER_LOCK is None:
        _SOURCE_HEADER_LOCK = _threading.Lock()
    cache_key = (header, tuple(compiler_command), tuple(compile_flags))
    with _SOURCE_HEADER_LOCK:
        if cache_key in _SOURCE_HEADER_CACHE:
            return _SOURCE_HEADER_CACHE[cache_key]
    probe_source = probe_dir / f"hdr-{abs(hash(header)) % 999999}-{_threading.current_thread().ident}.c"
    probe_object = probe_dir / f"hdr-{abs(hash(header)) % 999999}-{_threading.current_thread().ident}.o"
    result = False
    try:
        probe_source.write_text(f"#include <{header}>\nint main(void) {{ return 0; }}\n", encoding="utf-8")
        completed = subprocess.run(
            [*compiler_command, *compile_flags, "-c", str(probe_source), "-o", str(probe_object)],
            capture_output=True, timeout=30, check=False,
        )
        result = completed.returncode == 0
    except (OSError, subprocess.SubprocessError):
        result = False
    finally:
        for artifact in (probe_source, probe_object):
            try:
                artifact.unlink()
            except OSError:
                pass
    with _SOURCE_HEADER_LOCK:
        _SOURCE_HEADER_CACHE[cache_key] = result
        if len(_SOURCE_HEADER_CACHE) > 4096:
            _SOURCE_HEADER_CACHE.clear()
    return result


_ACCUM_COMPILE_CACHE = {}
_ACCUM_LOCK = None


def _accum_compile(trial, compiler_command, compile_flags, probe_dir):
    """compile-test a tuple of headers together, cached by the exact tuple:
    accumulation chains re-walk the same prefixes across dozens of probes,
    so each distinct accumulation state compiles once per build."""
    global _ACCUM_LOCK
    import threading as _threading
    if _ACCUM_LOCK is None:
        _ACCUM_LOCK = _threading.Lock()
    cache_key = (tuple(trial), tuple(compiler_command), tuple(compile_flags))
    with _ACCUM_LOCK:
        if cache_key in _ACCUM_COMPILE_CACHE:
            return _ACCUM_COMPILE_CACHE[cache_key]
    tag = abs(hash(tuple(trial))) % 999999
    # the suffix is the language: zig's c++ driver reads a .c file as C
    # exactly like clang does, so a C++ probe accumulating into a .c file
    # fails every header for the wrong reason — zmq's condition_variable
    # probe died here, and with it the whole CV_IMPL selection chain.
    acc_suffix = ".cc" if any(piece == "c++" for piece in compiler_command) else ".c"
    probe_source = probe_dir / f"acc-{tag}-{_threading.current_thread().ident}{acc_suffix}"
    probe_object = probe_dir / f"acc-{tag}-{_threading.current_thread().ident}.o"
    result = False
    try:
        probe_source.write_text("".join(f"#include <{h}>\n" for h in trial) + "int main(void) { return 0; }\n", encoding="utf-8")
        completed = subprocess.run(
            [*compiler_command, *compile_flags, "-c", str(probe_source), "-o", str(probe_object)],
            capture_output=True, timeout=30, check=False,
        )
        result = completed.returncode == 0
    except (OSError, subprocess.SubprocessError):
        result = False
    finally:
        for artifact in (probe_source, probe_object):
            try:
                artifact.unlink()
            except OSError:
                pass
    with _ACCUM_LOCK:
        _ACCUM_COMPILE_CACHE[cache_key] = result
        if len(_ACCUM_COMPILE_CACHE) > 8192:
            _ACCUM_COMPILE_CACHE.clear()
    return result


def _accumulate_headers(headers, compiler_command, compile_flags, probe_dir):
    """cmake-truth accumulation: a chain appends a header only when the probe
    compiling the accumulated set PLUS that header succeeds. pairwise conflicts
    (linux/mount.h macros colliding with sys/mount.h enums) self-limit exactly
    the way the real configure does — an independent per-header existence
    filter passes both sides of the conflict and the combined probe still
    fails, which is how libarchive's wchar chain answered false for a header
    every Linux host ships."""
    acc = []
    for header in headers:
        trial = acc + [header]
        if _accum_compile(trial, compiler_command, compile_flags, probe_dir):
            acc = trial
    return acc


def _execute_probe(check, compiler_command, compile_flags, key, probe_dir):
    """one probe, end to end: write the source, compile/link, clean up.

    isolated as a unit so run_checks can fan probes out across threads —
    each probe is a subprocess against unique file names, so the only
    shared state is the compiler's own cache, which zig/cc compilers
    already mediate for parallel ninja invocations."""
    probe = _probe_source(check)
    if check["kind"] == "source":
        # a source probe is a self-contained test program: cmake's try_compile
        # compiles it against CMAKE_REQUIRED_DEFINITIONS (which the probe's
        # own defines key already carries) and nothing else — target defines
        # and the adoption fixed-point's seeded -D answers never reach it.
        # curl's CurlTests.c is the canonical victim of the leak: eighty-eight
        # seeded -DHAVE_* selectors compile every guarded fragment at once,
        # the fragments conflict, and HAVE_IN_ADDR_T answers false on a host
        # where in_addr_t has existed for thirty years.
        compile_flags = [flag for flag in compile_flags if not flag.startswith("-D")]
    cxx = check.get("lang") == "cxx"
    suffix = ".cc" if cxx else ".c"
    if cxx:
        # zig c++ is the same binary's C++ driver — a C compile of a C++
        # probe answers false for the wrong reason (snappy's intrinsics).
        compiler_command = [
            "c++" if piece == "cc" and index == len(compiler_command) - 1 else piece
            for index, piece in enumerate(compiler_command)
        ]
    # project-tree probe headers (curl/system.h for the curl_off_t width)
    # compile only when CMAKE_REQUIRED_INCLUDES reaches the compile line —
    # the extraction carries the positional include dirs on the probe and
    # they are ordinary -I flags here.
    include_flags = [f"-I{incdir}" for incdir in (check.get("include_dirs") or [])]
    if include_flags:
        compile_flags = [*compile_flags, *include_flags]
    # CMAKE_REQUIRED_DEFINITIONS is cmake's probe-configuration vocabulary
    # exactly: the tree declares which defines the probe compile carries,
    # and the answer is wrong for the strict world without them — json-c's
    # vasprintf probe needs -D_GNU_SOURCE exactly like the units do.
    define_flags = [d if d.startswith("-D") else f"-D{d}" for d in (check.get("defines") or [])]
    if define_flags:
        compile_flags = [*compile_flags, *define_flags]
    probe_source = probe_dir / f"probe-{key}{suffix}"
    probe_object = probe_dir / f"probe-{key}.o"
    probe_binary = probe_dir / f"probe-{key}.bin"
    outcome = "0"
    if check.get("headers") and check["kind"] in {"symbol", "function", "include", "struct_member"}:
        # header accumulations are probe-dependent upstream — curl's
        # CURL_INCLUDES collects what exists through its concat macro, and
        # adoption reads the accumulation as a superset (amigaos and windows
        # headers ride along). the faithful build-time reading tolerantly
        # includes exactly the headers that compile, never the ones that do
        # not — same contract the type-size probes already carry. include-kind
        # probes filter too: upstream accumulation idioms (libevent's
        # EVENT_INCLUDES) only ever list headers that individually exist,
        # so the AND over the compilable subset is the faithful reading.
        # the cached header oracle answers repeat questions for free:
        # libevent's accumulation idioms interrogate the same dozens of
        # headers across a hundred-plus probes, and an uncached compile per
        # header per probe multiplies into thousands of subprocesses —
        # adoption of libevent measured in tens of minutes exactly here.
        kept = _accumulate_headers(list(check["headers"]), compiler_command, compile_flags, probe_dir)
        # the upstream accumulation idiom appends the queried header LAST:
        # check_include_files("${EVENT_INCLUDES}sys/random.h" ...) asks about
        # the tail specifically. it must survive filtering, or a missing
        # header would answer true through the compilable rest. this pinning
        # is include-kind logic exactly — a symbol probe's subject is the
        # symbol, and its tail header is just another passenger (curl's
        # proto/bsdsocket.h riding the recv probe) that must drop freely.
        if check["kind"] == "include" and check["headers"] and check["headers"][-1] not in kept:
            kept.append(check["headers"][-1])
        if kept != list(check["headers"]):
            check = dict(check, headers=kept)
            probe = _probe_source(check)
    if check["kind"] == "type_size":
        # the compile-time array trick: exactly one candidate width makes
        # the array bound positive, so a compile-only probe answers a VALUE
        # question without ever executing target code — cross-safe by
        # construction, which a run-probe never could be.
        # header filtering is hoisted out of the candidate loop and answered
        # through the cached oracle: the uncompilable set does not depend on
        # the width being tested, and the naive shape recompiled every header
        # sixteen-plus times per probe.
        extra = ""
        for header in check.get("headers", []) or []:
            if _source_probe_header_compiles(header, compiler_command, compile_flags, probe_dir, key):
                extra += f"#include <{header}>\n"
        for candidate in (1, 2, 4, 8, 16, 20, 24, 28, 32, 40, 48, 56, 64, 80, 96, 128):
            probe_source.write_text(
                "#include <sys/types.h>\n#include <stdint.h>\n#include <stddef.h>\n"
                + extra
                + f"char probe_array[(sizeof({check['subject']}) == {candidate}) ? 1 : -1];\n"
                "int main(void) { return (int)sizeof(probe_array); }\n",
                encoding="utf-8",
            )
            try:
                completed = subprocess.run(
                    [*compiler_command, *compile_flags, "-c", str(probe_source), "-o", str(probe_object)],
                    capture_output=True,
                    timeout=60,
                    check=False,
                )
                if completed.returncode == 0:
                    outcome = str(candidate)
                    break
            except (OSError, subprocess.SubprocessError):
                break
        for artifact in (probe_source, probe_object, probe_binary):
            try:
                artifact.unlink()
            except OSError:
                pass
        return outcome
    # Library paths apply only to the link. Passing -L to compile-only
    # header checks can trigger unused-argument failures under -Werror.
    if check.get("library_flags"):
        compile_flags = [*compile_flags, *check["library_flags"]]
    if check["kind"] == "source" and "#include" in probe:
        # raw-source probes carry their include accumulation inline — the
        # superset reading (c-ares's CARES_EXTRAINCLUDE_IFSET chain unions
        # windows-only headers onto a linux probe) fails the whole compile
        # on the first missing header, answering every type-exists question
        # false. the faithful build-time reading is the same tolerant
        # contract the symbol/type-size probes already carry: exactly the
        # headers that compile participate. unexpanded variable references
        # (${...}) are extraction corruption, never compilable, and drop
        # unconditionally.
        import re as _re_inc
        lines = probe.splitlines(keepends=True)
        include_lines = []
        for index, probe_line in enumerate(lines):
            inc_match = _re_inc.match(r"\s*#\s*include\s*[<\"]([^>\"]+)[>\"]", probe_line)
            if inc_match:
                include_lines.append((index, inc_match.group(1)))
        if include_lines:
            kept_lines = list(lines)
            dropped = False
            # the subject-header exemption: when the probe's own variable
            # names a header in the snippet — LWS_HAVE_NET_IF_ETHER_H asking
            # about net/if_ether.h — that header IS the question, and the
            # tolerant reading inverts the answer: dropping it compiles the
            # remainder trivially and reports the NetBSD header present on a
            # linux host. accumulation passengers still drop; the named
            # subject never does.
            import re as _re_subj
            var_flat = _re_subj.sub(r"[^a-z0-9]+", "_", (check.get("var") or "").lower()).strip("_")
            def is_subject_header(header):
                stem = header.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()
                stem_flat = _re_subj.sub(r"[^a-z0-9]+", "_", stem).strip("_")
                if not stem_flat or len(stem_flat) < 3:
                    return False
                return stem_flat in var_flat
            for index, header in include_lines:
                if "${" in header:
                    kept_lines[index] = ""
                    dropped = True
                    continue
                if is_subject_header(header):
                    continue
                if _source_probe_header_compiles(header, compiler_command, compile_flags, probe_dir, key):
                    continue
                kept_lines[index] = ""
                dropped = True
            if dropped:
                probe = "".join(kept_lines)
    probe_source.write_text(probe, encoding="utf-8")
    try:
        if check["kind"] == "package":
            # pkg-config presence is a HOST truth, honestly documented: the
            # probe answers whether the build machine can resolve the module,
            # which is exactly what a dependency unit gated on it needs.
            # cross-compile sysroots are outside the probe vocabulary —
            # zig cross targets do not link host system libraries anyway.
            import shutil as _shutil
            if _shutil.which("pkg-config"):
                completed = subprocess.run(
                    ["pkg-config", "--exists", check["subject"]],
                    capture_output=True,
                    timeout=30,
                    check=False,
                )
                outcome = "1" if completed.returncode == 0 else "0"
            for artifact in (probe_source, probe_object, probe_binary):
                try:
                    artifact.unlink()
                except OSError:
                    pass
            return outcome
        if check["kind"] == "function":
            # Search checks try libc first. Ordinary link lists are required
            # together (AC_CHECK_LIB with a single library is the common case).
            bare_first = not check.get("link") or check.get("search")
            command = [
                *compiler_command,
                *compile_flags,
                str(probe_source),
                *([] if bare_first else [f"-l{lib}" for lib in check.get("link", [])]),
                "-o",
                str(probe_binary),
            ]
        elif check["kind"] == "linker_flag":
            command = [
                *compiler_command,
                *compile_flags,
                str(probe_source),
                check["subject"],
                "-o",
                str(probe_binary),
            ]
        elif check["kind"] == "library":
            command = [
                *compiler_command,
                *compile_flags,
                str(probe_source),
                f"-l{check['subject']}",
                "-o",
                str(probe_binary),
            ]
        else:
            command = [
                *compiler_command,
                *compile_flags,
                "-c",
                str(probe_source),
                "-o",
                str(probe_object),
            ]
        completed = subprocess.run(
            command,
            capture_output=True,
            timeout=60,
            check=False,
        )
        outcome = "1" if completed.returncode == 0 else "0"
        if outcome == "1" and check["kind"] == "function" and check.get("link"):
            # For a search, zero means no extra library is needed.
            needed = 0 if check.get("search") else len(check["link"])
            outcome = f"1:{needed}"
        if outcome == "0" and check["kind"] == "function" and check.get("search"):
            # AC_SEARCH_LIBS tries alternatives, not cumulative prefixes.
            # Report the one-based index so the consumer links only the winner.
            for index, library in enumerate(check.get("link", []), 1):
                candidate = [
                    *compiler_command,
                    *compile_flags,
                    str(probe_source),
                    f"-l{library}",
                    "-o",
                    str(probe_binary),
                ]
                retry = subprocess.run(
                    candidate,
                    capture_output=True,
                    timeout=60,
                    check=False,
                )
                if retry.returncode == 0:
                    outcome = f"1:{index}"
                    break
    except (OSError, subprocess.SubprocessError):
        outcome = "0"
    finally:
        for artifact in (probe_source, probe_object, probe_binary):
            try:
                artifact.unlink()
            except OSError:
                pass
    return outcome


def run_checks(
    checks: List[Dict],
    compiler_command: List[str],
    compile_flags: List[str],
    cache_path: Path,
    target: Optional[str] = None,
    probe_meta: Optional[Dict] = None,
    library_flags: Optional[List[str]] = None,
) -> Dict[str, str]:
    """Compile-only probes against the TARGET toolchain, cached by content.

    A probe compiles and links — include/symbol answers live in the compile,
    but a function answer is a link question: the header may declare what the
    library does not ship. Compile failures and link failures both mean 0,
    which is the autoconf semantics and the only honest one.

    Probes are subprocess-bound and independent, so they fan out across a
    thread pool sized by cpu count: tmux's 54-probe cold configure is the
    shape this exists for — serial probing would spend the whole configure
    inside one compiler at a time while fifteen cores idle."""
    cache: Dict[str, str] = {}
    if cache_path.is_file():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            cache = {}
    results: Dict[str, str] = {}
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    def _record(var, raw):
        # Link metadata follows a colon: required list length or winning
        # search index (zero for libc). Keep it out of the public value.
        answer = raw.split(":", 1)[0]
        results[var] = answer
        if probe_meta is not None and raw.startswith("1"):
            probe_meta[var] = {"chain": int(raw.split(":", 1)[1]) if ":" in raw else None}

    pending = []
    for check in checks:
        if library_flags and check["kind"] in {"function", "library"}:
            check = dict(check, library_flags=library_flags)
        probe = _probe_source(check)
        key = _cache_key(compiler_command, compile_flags, check, probe)
        if key in cache:
            _record(check["var"], cache[key])
        else:
            pending.append((check, key))

    if pending:
        workers = min(len(pending), max(2, (os.cpu_count() or 4)))
        outcomes: Dict[str, str] = {}
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(_execute_probe, check, compiler_command, compile_flags, key, cache_path.parent): (check, key)
                for check, key in pending
            }
            for future in as_completed(futures):
                check, key = futures[future]
                try:
                    outcome = future.result()
                except Exception:
                    outcome = "0"
                cache[key] = outcome
                outcomes[key] = outcome
        for check, key in pending:
            _record(check["var"], outcomes[key])
        cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True), encoding="utf-8")
    # cmake's check_type_size sets HAVE_<var> alongside the width — true
    # exactly when the type exists. the derivation is part of the probe
    # answer, not a separate probe: jansson's private config cmakedefines
    # HAVE_SSIZE_T and nothing else in the vocabulary ever produces it.
    for check in checks:
        if check.get("kind") == "type_size" and check["var"] in results:
            width = results[check["var"]]
            exists = "1" if width not in ("", "0") else "0"
            results.setdefault("HAVE_" + check["var"], exists)
    return results



def substitute_template(template: str, values: Dict[str, str]) -> str:
    """cmake-compatible substitution: @VAR@, #cmakedefine, #cmakedefine01.

    The cmake dialect is the one real projects actually ship — sqlite,
    redis's dependencies, half the autotools world writes templates in a
    shape close enough that supporting exactly these three forms covers
    the adopting-a-project case without inventing a new template language.
    """
    truthy = {"1", "true", "yes", "on"}

    def resolve_value(value):
        # a substitution value may itself name another variable — probe-gated
        # renames adopt as Y = "@HAVE_X@" and the cmakedefine decision for Y
        # is the probe's own answer, not the literal reference spelling.
        # two levels cover the chains real trees write.
        for _depth in range(3):
            if not isinstance(value, str):
                return value
            ref = None
            if value.startswith("@") and value.endswith("@") and len(value) > 2:
                ref = value[1:-1]
            elif value.startswith("${") and value.endswith("}"):
                ref = value[2:-1]
            if ref is None:
                return value
            # the conditional form carries a non-boolean probe gate:
            # @PROBE?VALUE@ is VALUE when the probe answered true and
            # emptiness otherwise — cmake's if(HAVE_X) set(Y something)
            # idiom maps probes onto arbitrary substitution values, and
            # only the boolean special case collapses to a plain rename.
            if "?" in ref:
                probe_name, gated = ref.split("?", 1)
                probe_answer = values.get(probe_name, "")
                return gated if probe_answer.lower() in truthy or (probe_answer not in {"", "0", "false", "no", "off"}) else ""
            if ref not in values:
                return value
            value = values[ref]
        return value

    output_lines = []
    for line in template.splitlines():
        stripped = line.strip()
        if stripped.startswith("#cmakedefine01"):
            var = stripped.split(None, 1)[1].strip() if len(stripped.split(None, 1)) > 1 else ""
            value = resolve_value(values.get(var, "0"))
            output_lines.append(f"#define {var} {1 if value.lower() in truthy else 0}")
            continue
        if stripped.startswith("#undef") and len(stripped.split()) == 2:
            # autoconf templates carry bare #undef lines for exactly the same
            # purpose as cmakedefine — configure replaces them with the define
            # or leaves them commented. supporting the dialect is what makes
            # .in-only trees (the autotools half of the world) adoptable.
            var = stripped.split(None, 1)[1].strip()
            value = resolve_value(values.get(var))
            if value is not None and value.lower() not in {"0", "false", "no", "off", ""}:
                output_lines.append(f"#define {var} 1" if value.lower() in truthy else f"#define {var} {value}")
            else:
                output_lines.append(f"/* #undef {var} */")
            continue
        if stripped.startswith("#cmakedefine"):
            rest = stripped[len("#cmakedefine"):].strip()
            parts = rest.split(None, 1)
            var = parts[0] if parts else ""
            cm_value = resolve_value(values.get(var)) if var in values else None
            # cmake false spellings are case-insensitive — FALSE is exactly as
            # false as false. the precedence-shaped reading of this condition
            # once defined WORDS_BIGENDIAN on a little-endian host because
            # "FALSE" failed the case-sensitive exclusion.
            if cm_value is not None and cm_value.lower() not in {"0", "false", "no", "off", ""}:
                if len(parts) > 1 and parts[1]:
                    # cmake's exact semantics: the text after the variable is
                    # the template's own — `#cmakedefine X "@X@"` emits the
                    # value INSIDE the template's quotes. raw-value emission
                    # drops them, and a path value lands as bare tokens that
                    # no C translation unit can read (libxml2's SYSCONFDIR).
                    output_lines.append(f"#define {var} {parts[1]}")
                else:
                    output_lines.append(f"#define {var}")
            else:
                output_lines.append(f"/* #undef {var} */")
            continue
        output_lines.append(line)
    # nested substitution resolves to a fixpoint: a substitution value may
    # itself name another variable — probe-gated assignments in cmake
    # (if(HAVE_X) set(Y 1) else set(Y 0)) adopt as Y = "@HAVE_X@", and the
    # probe outcome arrives only when HAVE_X itself substitutes. two passes
    # cover the one level of nesting real trees use; the loop bound keeps a
    # self-referential value from spinning.
    text = "\n".join(output_lines) + "\n"
    for _ in range(3):
        substituted = text
        for var, value in values.items():
            resolved = resolve_value(value)
            substituted = substituted.replace(f"@{var}@", resolved)
            # cmake's configure_file substitutes the ${VAR} spelling too
            # unless @ONLY — snappy's stubs header writes probe outcomes
            # straight into preprocessor expressions exactly that way.
            substituted = substituted.replace("${" + var + "}", resolved)
        if substituted == text:
            break
        text = substituted
    return text


def run_configure(
    entries: List[Dict],
    values: Dict[str, str],
    project_root: Path,
) -> List[Path]:
    written = []
    for entry in entries:
        template_path = project_root / entry["input"]
        output_path = project_root / entry["output"]
        merged = dict(entry.get("vars", {}))
        merged.update(values)
        # cmake's CheckTypeSize generates a VAR_CODE fragment per probed
        # type — the literal `#define VAR width` line a template drops in
        # verbatim. the probe answer IS the width, so the fragment is
        # mechanical: curl's curl_config.h consumes exactly this shape.
        for key in list(values):
            if key.endswith("_CODE") or not key.startswith("SIZEOF"):
                continue
            width = str(values.get(key, "")).strip()
            if width.isdigit() and width not in {"0", "1"}:
                # the build-time probe is authoritative over whatever the
                # adoption bake recorded: a probe that answers fresh must
                # rewrite the fragment even when the baked entry exists as
                # an empty string — setdefault let the stale bake shadow
                # the re-verified answer, and curl's curl_config.h carried
                # no SIZEOF_CURL_OFF_T into the dep build exactly here.
                merged[key + "_CODE"] = f"#define {key} {width}"
        merged.update(values)
        # surrogateescape round-trips non-utf8 bytes exactly — proj ships
        # templates carrying binary fragments, and cmake's own substitution
        # is byte-mechanical, never encoding-strict. the strict read crashed
        # the whole configure step before a single output materialized.
        text = substitute_template(template_path.read_text(encoding="utf-8", errors="surrogateescape"), merged)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        # restat semantics: unchanged content does not rewrite the file, so
        # downstream compile edges keyed on mtime stay no-op — a configure
        # that re-stamps an identical header rebuilds the world for nothing.
        if output_path.is_file() and output_path.read_text(encoding="utf-8", errors="surrogateescape") == text:
            continue
        output_path.write_text(text, encoding="utf-8", errors="surrogateescape")
        written.append(output_path)
    return written


def _m4_scan_brackets(text: str, start: int):
    """read a bracket-quoted m4 argument starting at text[start] == '['.
    m4 quotes nest, so a regex cannot parse them — the scanner counts depth
    and returns (content, end_index) with end just past the closing bracket,
    or None when the bracket never closes."""
    if start >= len(text) or text[start] != "[":
        return None
    depth = 0
    for index in range(start, len(text)):
        char = text[index]
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return text[start + 1:index], index + 1
    return None


def _expand_m4_macros(text: str) -> str:
    """inline project-local m4_define/AC_DEFUN macros at their call sites.

    autoconf projects keep their probe ladders in project-local macros —
    htop's HTOP_CHECK_LIB/HTOP_CHECK_SCRIPT nested fallback chains are the
    canonical shape — and every probe inside a macro body is invisible to
    extraction until the invocation is expanded. the semantics here are
    exactly m4's: positional parameters $1..$9 substitute literally, and
    expansion is recursive because invocations nest as arguments. user-defined
    macros only — autoconf's builtins keep their fixed extraction paths, and
    a macro whose body mentions its own name expands once rather than forever.
    """
    definitions = {}
    plain_defines = set()
    pattern = re.compile(r"(m4_define|AC_DEFUN|m4_defun|AU_DEFUN)\(\s*\[?([A-Za-z_][A-Za-z0-9_]*)\]?\s*,")
    for match in pattern.finditer(text):
        name = match.group(2)
        index = match.end()
        while index < len(text) and text[index] in " \t\n":
            index += 1
        scanned = _m4_scan_brackets(text, index)
        if scanned is None:
            # unbracketed literal bodies are legal m4 — twemcache writes
            # m4_define([MC_MAJOR], 2) — and the argument runs to the close
            # paren with no quoting at all. only the pure-literal shape is
            # a macro body worth capturing; anything shell-shaped stays
            # invisible exactly like before.
            tail = text[index:text.find(")", index)]
            if re.fullmatch(r"[0-9A-Za-z_.+\-]+", tail.strip() or ""):
                scanned = (tail.strip(), index + len(tail))
            else:
                continue
        body = scanned[0]
        # a macro redefining an autoconf builtin would poison every extraction
        # below; user macros in real projects never share those names.
        if name.startswith(("AC_", "AM_")) and name not in ("AC_DEFUN",):
            continue
        definitions[name] = body
        if match.group(1) == "m4_define":
            plain_defines.add(name)
    if not definitions:
        return text

    def expand_once(fragment: str):
        for name, body in definitions.items():
            search = 0
            while True:
                call = fragment.find(name + "(", search)
                if call < 0:
                    break
                if call > 0 and (fragment[call - 1].isalnum() or fragment[call - 1] == "_"):
                    search = call + 1
                    continue
                args = []
                index = call + len(name) + 1
                end_index = -1
                ok = True
                while index < len(fragment):
                    while index < len(fragment) and fragment[index] in " \t\n":
                        index += 1
                    if index >= len(fragment):
                        ok = False
                        break
                    if fragment[index] == ")":
                        end_index = index + 1
                        break
                    if fragment[index] == "[":
                        scanned = _m4_scan_brackets(fragment, index)
                        if scanned is None:
                            ok = False
                            break
                        args.append(scanned[0])
                        index = scanned[1]
                    else:
                        start = index
                        depth = 0
                        while index < len(fragment) and (fragment[index] not in ",)" or depth > 0):
                            if fragment[index] in "([":
                                depth += 1
                            elif fragment[index] in ")]":
                                depth -= 1
                            index += 1
                        args.append(fragment[start:index].strip())
                    while index < len(fragment) and fragment[index] in " \t\n":
                        index += 1
                    if index < len(fragment) and fragment[index] == ",":
                        index += 1
                        continue
                    if index < len(fragment) and fragment[index] == ")":
                        end_index = index + 1
                        break
                    ok = False
                    break
                if not ok or end_index < 0:
                    search = call + 1
                    continue
                expanded = body
                # m4 expands arguments eagerly before substitution: a nested
                # invocation passed as an argument expands even when the body
                # never references it (fallback chains pass the next candidate
                # exactly this way). lazy substitution would discard the
                # nested probe ladder unexpanded.
                eager_args = [expand_once(argument) for argument in args]
                for position, argument in enumerate(eager_args[:9], start=1):
                    expanded = expanded.replace("$" + str(position), argument)
                # m4 leaves no residue for missing parameters; substituting the
                # empty string matches what a configure run expands.
                for position in range(len(eager_args) + 1, 10):
                    expanded = expanded.replace("$" + str(position), "")
                fragment = fragment[:call] + expanded + fragment[end_index:]
                search = call + len(expanded)
        return fragment

    # expansion recurses because invocations nest as arguments — htop passes
    # HTOP_CHECK_LIB inside HTOP_CHECK_SCRIPT's fallback parameter. iterate
    # to a fixed point with a hard cap so a self-referential macro cannot
    # loop; real probe ladders settle within three or four passes.
    for _ in range(8):
        expanded = expand_once(text)
        if expanded == text:
            break
        text = expanded
    # bareword expansion: m4 needs no parentheses to invoke a macro —
    # twemcache's m4_define([MC_MAJOR], 2) expands inside the bare text
    # "MC_MAJOR.MC_MINOR.MC_PATCH" exactly like the parenthesized form.
    # the restraint is literal bodies only: a version constant substitutes
    # everywhere it stands, while a shell fragment could corrupt text the
    # regex scan would otherwise read faithfully. definition sites strip
    # with the macro itself afterwards, exactly as m4 expands m4_define
    # to nothing.
    for name in sorted(plain_defines, key=len, reverse=True):
        body = definitions[name]
        if not re.fullmatch(r"[0-9A-Za-z_.+\-]+", body or ""):
            continue
        pattern = re.compile(r"(?<![A-Za-z0-9_\[])" + re.escape(name) + r"(?![A-Za-z0-9_(\]])")
        text = pattern.sub(body, text)
    if plain_defines:
        text = re.sub(r"(?m)^[ \t]*m4_define\([^\n]*\)[ \t]*$", "", text)
    return text


def parse_configure_ac(text: str) -> dict:
    def _scan_parens(source, start):
        # start is positioned just inside an already-open paren, so the
        # outermost close is the one that returns depth to zero.
        depth = 1
        for index in range(start, len(source)):
            if source[index] == "(":
                depth += 1
            elif source[index] == ")":
                depth -= 1
                if depth == 0:
                    return source[start:index], index
        return source[start:], len(source)
    """extract the canonical feature-probe vocabulary from an autoconf
    configure.ac — the macros whose semantics are fixed by autoconf itself
    rather than by the project's m4 glue. AC_CHECK_HEADERS, AC_CHECK_FUNCS
    and AC_REPLACE_FUNCS all mean "probe, then define HAVE_*", and autoconf
    documents the exact variable naming, so a regex over the literal
    invocations recovers precisely what a configure run would probe.

    the macro arguments are whitespace/backslash/newline separated lists
    inside brackets; anything more exotic (such as per-item shell logic)
    is deliberately invisible — partial truth written
    into the manifest is worth more than a clever guess that is wrong."""
    text = _expand_m4_macros(text)
    def _list_args(macro: str):
        results = []
        # match MACRO([ ... ]) including multiline bodies; the bracketed form
        # is what real projects write for lists, and unbracketed single items
        # appear as MACRO(item) — both shapes end at the closing paren.
        # the first argument is the probe list; action arguments may follow
        # (the nested fallback chain — htop's ncursesw/curses.h → ncurses.h
        # ladder), so the match must not demand the closing paren. bracketed
        # lists and bare single items both appear.
        for match in re.finditer(macro + r"\s*\(\s*(?:\[([^\]]*)\]|([^\s\)\[,]+))", text, re.S):
            body = match.group(1) if match.group(1) is not None else match.group(2)
            body = re.sub(r"\\\s*\n", " ", body)  # line continuations
            body = re.sub(r"#[^\n]*", " ", body)  # trailing comments
            for item in re.split(r"[\s]+", body.strip()):
                if item and re.match(r"^[A-Za-z0-9_./+-]+$", item):
                    results.append(item)
        return results

    def _header_var(header: str) -> str:
        stem = re.sub(r"[^A-Za-z0-9]", "_", header).upper()
        return f"HAVE_{stem}"

    def _func_var(func: str) -> str:
        return "HAVE_" + re.sub(r"[^A-Za-z0-9]", "_", func).upper()

    def _link_args(macro):
        # Accept literal arguments with or without M4 brackets. Validate the
        # whole list below: a shell expansion is not a partial list of names.
        arg = r"(?:\s*\[([^\[\]]+)\]\s*|([^\[\](),]+))"
        pattern = rf"\b{macro}\s*\({arg},{arg}(?=[,)])"
        for match in re.finditer(pattern, text):
            first = (match[1] or match[2]).strip()
            second = (match[3] or match[4]).strip()
            yield first, re.sub(r"\\[ \t]*\r?\n", " ", second)

    checks = []
    seen = set()
    for header in _list_args("AC_CHECK_HEADERS"):
        var = _header_var(header)
        if var not in seen:
            seen.add(var)
            checks.append({"kind": "include", "subject": header, "var": var})
    for func, candidates in _link_args("AC_SEARCH_LIBS"):
        libs = candidates.split()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", func):
            continue
        if not libs or not all(re.fullmatch(r"[A-Za-z0-9_+-]+", lib) for lib in libs):
            continue
        var = _func_var(func)
        if var not in seen:
            seen.add(var)
            checks.append({"kind": "function", "subject": func, "var": var, "link": libs, "search": True})
    for lib, func in _link_args("AC_CHECK_LIB"):
        if not re.fullmatch(r"[A-Za-z0-9_+-]+", lib) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", func):
            continue
        var = _func_var(func)
        if var not in seen:
            seen.add(var)
            checks.append({"kind": "function", "subject": func, "var": var, "link": [lib]})
    # the singular forms nested in shell conditionals: tmux probes ncurses.h
    # through AC_CHECK_HEADER deep inside the found_ncurses shell ladder.
    # the probe answers truthfully per host whatever the shell logic around
    # it decides — extracting it is the same over-inclusive philosophy as
    # the cmake scan: a false probe result is the truth a fallback needs,
    # and the actions the shell wraps around it stay invisible either way.
    for match in re.finditer(r"AC_CHECK_HEADER\(\s*\[?([A-Za-z0-9_./+-]+)", text):
        header = match.group(1)
        var = _header_var(header)
        # an action carrying AC_DEFINE renames the probe's answer: htop asks
        # whether sys/sysmacros.h exists but writes MAJOR_IN_SYSMACROS, and
        # the code only ever reads the renamed truth.
        open_paren = text.index("(", match.start())
        _args_body, args_end = _scan_parens(text, open_paren + 1)
        action_define = re.search(
            r"AC_DEFINE\(\s*\[?([A-Za-z_][A-Za-z0-9_]*)\]?",
            text[match.end():args_end],
        )
        if action_define:
            var = action_define.group(1)
        if var not in seen:
            seen.add(var)
            checks.append({"kind": "include", "subject": header, "var": var})
    for match in re.finditer(r"AC_CHECK_FUNC\(\s*\[?([A-Za-z0-9_]+)", text):
        func = match.group(1)
        var = _func_var(func)
        if var not in seen:
            seen.add(var)
            checks.append({"kind": "function", "subject": func, "var": var})
    # the manual AC_LINK_IFELSE ladder: autoconf projects probe "function X
    # needs -lfoo" by flipping LIBS and link-testing a body that calls the
    # function — tmux's b64_ntop-with-lresolv is the canonical shape. the
    # extraction reads exactly the fixed shape: a LIBS="-l<lib>" assignment
    # within a few lines before the test, and exactly one lowercase function
    # call in the probe body. the variable naming follows the AC_DEFINE in
    # the enclosing region when one exists (HAVE_B64_NTOP), the default
    # otherwise — the define is what the compile lines consume either way.
    for match in re.finditer(
        r'LIBS="\$OLD_LIBS\s+(-l[A-Za-z0-9_+-]+)"[^;]{0,400}?'
        r'AC_LINK_IFELSE\(\[?AC_LANG_PROGRAM\(\s*\[([^\]]*)\]\s*,\s*\[([^\]]{1,400}?)\]',
        text, re.S,
    ):
        lib = match.group(1)[2:]  # remove exactly "-l", not a leading l in the name
        prologue, body = match.group(2), match.group(3)
        calls = re.findall(r"\b([a-z][a-z0-9_]{2,})\s*\(", body)
        calls = [c for c in calls if c not in ("if", "for", "while", "return", "sizeof", "switch")]
        if len(set(calls)) != 1:
            continue
        func = calls[0]
        # the AC_DEFINE naming the outcome lives in the shell logic around
        # the ladder — scan a window after the probe for the conventional
        # HAVE_ define carrying the function's uppercased name.
        window = text[match.end(): match.end() + 1200]
        define_match = re.search(r"AC_DEFINE\(\s*\[?(HAVE_[A-Z0-9_]+)\]?\s*[,\)]", window)
        if define_match and func.upper() in define_match.group(1):
            var = define_match.group(1)
        else:
            var = _func_var(func)
        if var not in seen:
            seen.add(var)
            entry = {"kind": "function", "subject": func, "var": var, "link": [lib]}
            # The declaration may rename the symbol (e.g. resolv.h maps
            # b64_ntop to __b64_ntop). Keep literal angle-bracket includes
            # in order; never copy arbitrary prologue code into a check.
            part = r"[A-Za-z0-9_][A-Za-z0-9_.+-]*"
            headers = re.findall(
                rf"^[ \t]*#[ \t]*include[ \t]*<({part}(?:/{part})*)>",
                re.sub(r"/\*.*?\*/", "", prologue, flags=re.S), re.M,
            )
            if headers:
                entry["headers"] = list(dict.fromkeys(headers))
            checks.append(entry)
    # AC_LIBOBJ(func) inside shell actions is the same compile-the-fallback
    # contract as AC_REPLACE_FUNCS — tmux gates compat/strtonum.c exactly
    # this way through AC_RUN_IFELSE result arms. the probe semantics here
    # are function existence, which is a faithful approximation on every
    # platform where the function is either absent (probe false, compat
    # compiles — correct) or present-and-working (probe true, compat stays
    # out — correct); the exists-but-broken refinement the AC_RUN test
    # distinguishes is documented configure-time knowledge, not extraction
    # truth, and the manifest stays reviewable either way.
    # unconditional AC_LIBOBJ is not a probe gate at all — tmux's
    # AC_LIBOBJ(getopt) at top level means ALWAYS compile the compat unit
    # (upstream distrusts every host getopt), and emitting it as a
    # probe-conditional replace would drop a required unit on every host
    # where the function exists. only the shell-conditional occurrences
    # carry the replace contract.
    def _is_unconditional_invocation(position):
        # an unconditional AC_LIBOBJ stands alone on its own line outside
        # any shell conditional — tmux's `AC_LIBOBJ(getopt)` at column zero.
        # conditional occurrences ride inside m4 action brackets
        # ([AC_LIBOBJ(strtonum) AC_MSG...]) where other tokens share the
        # line, or inside shell if bodies the depth tracking sees.
        line_start = text.rfind("\n", 0, position) + 1
        line_end = text.find("\n", position)
        line = text[line_start: line_end if line_end != -1 else len(text)]
        stripped = line.strip()
        alone = bool(re.match(r"^AC_LIBOBJ\(\s*[A-Za-z0-9_-]+\s*\)\s*$", stripped))
        if not alone:
            return False
        depth = 0
        for preceding in text[:position].splitlines():
            token = preceding.strip()
            if re.match(r"^if\s", token) or re.match(r"^elif\s", token):
                depth += 1 if re.match(r"^if\s", token) else 0
            elif token == "fi" or token.startswith("fi "):
                depth = max(0, depth - 1)
        return depth == 0
    replace_gate_vars = {}
    unconditional_libobjs = []
    for match in re.finditer(r"AC_LIBOBJ\(\s*([A-Za-z0-9_-]+)\s*\)", text):
        if _is_unconditional_invocation(match.start()):
            unconditional_libobjs.append(match.group(1))
            continue
        func = match.group(1)
        # the AC_DEFINE/AC_LIBOBJ couple: tmux's ladder ends
        #   if test "x$found_b64_ntop" = xyes; then
        #       AC_DEFINE(HAVE_B64_NTOP)
        #   else
        #       AC_LIBOBJ(base64)
        #   fi
        # — the compat unit gates on the DEFINE's variable, not on a
        # probe-shaped guess derived from the unit stem (HAVE_BASE64 names
        # no probe anything declares). the nearest preceding AC_DEFINE in a
        # small window is the couple's other half; the probe with that var
        # already exists from the ladder extraction, so the libobj only
        # rebinds the replace wiring and no bogus probe is created.
        window_start = max(0, match.start() - 700)
        preceding = text[window_start:match.start()]
        define_candidates = []
        for define_match in re.finditer(r"AC_DEFINE\(\s*\[?(HAVE_[A-Z0-9_]+)", preceding):
            # the couple is one shell conditional: the define sits in the
            # yes-arm, the libobj in the else-arm, and an else (or the
            # arm-flipping if without else, whose negation is the same
            # couple) separates them. a define outside the construct —
            # the previous probe's, still inside the scan window — is not
            # evidence.
            between = preceding[define_match.end():]
            if re.search(r"\belse\b", between) and "fi" not in between.split("else", 1)[0]:
                define_candidates.append(define_match.group(1))
        coupled_var = define_candidates[-1] if define_candidates else None
        if coupled_var and coupled_var in seen:
            replace_gate_vars[func] = coupled_var
            continue
        func = match.group(1)
        var = _func_var(func)
        if var not in seen:
            seen.add(var)
            checks.append({"kind": "function", "subject": func, "var": var, "replace": True})
    for macro in ("AC_CHECK_FUNCS", "AC_REPLACE_FUNCS"):
        for func in _list_args(macro):
            var = _func_var(func)
            if var not in seen:
                seen.add(var)
                entry = {"kind": "function", "subject": func, "var": var}
                # AC_REPLACE_FUNCS is stronger than detection: it means the
                # tree ships a fallback unit to compile when the probe fails.
                # marking it lets adoption write the probe-conditional source
                # wiring instead of leaving the maintainer a silent duplicate.
                if macro == "AC_REPLACE_FUNCS":
                    entry["replace"] = True
                checks.append(entry)

    headers_out = []
    config_match = re.search(r"AC_CONFIG_HEADERS?\(\s*\[?([A-Za-z0-9_./-]+)", text)
    if config_match:
        headers_out.append(config_match.group(1))
    # PKG_CHECK_MODULES(PREFIX, [module >= version]) — pkg-config shaped
    # dependencies, fixed vocabulary. the module name strips brackets and
    # version constraints; what pkg-config cannot find at build time fails
    # there, which is exactly where the honest answer lives.
    packages = []
    for match in re.finditer(r"PKG_CHECK_MODULES\(\s*[A-Za-z0-9_]+\s*,\s*\[?([A-Za-z0-9_ +<>=.-]+?)\]?\s*[,\)]", text, re.S):
        for token in match.group(1).split():
            # drop version constraints and operators: `libevent_core >= 2`
            # splits into the module, the operator (already excluded), and
            # a bare version number that matches the name regex.
            if re.match(r"^[A-Za-z_][A-Za-z0-9_.+-]*$", token) and token not in packages:
                packages.append(token)
        # AC_ARG_ENABLE(feature, ...) — the opt-in feature vocabulary. default-on
    # versus default-off is buried in the action scripts and admits no static
    # truth, so extraction treats every feature as opt-in: a feature that was
    # really default-on shows up as a one-line review edit, never a wrong
    # silent default.
    features = []
    for match in re.finditer(r"AC_ARG_ENABLE\(\s*\[?([A-Za-z0-9][A-Za-z0-9_-]*)", text):
        name = match.group(1)
        if name not in features:
            features.append(name)
    # static substitution vocabulary: AC_INIT carries the package version in
    # its second slot, and shell-style VAR=value assignments that AC_SUBST
    # exports are exactly the constants autoconf would write into templates —
    # libsodium's version header is nothing else. computed assignments
    # (anything referencing $ or backticks) stay invisible honestly.
    subst_vars = {}
    # the package name itself carries spaces inside the m4 brackets —
    # AC_INIT([GNU nano], ...) — so the match must span them, not stop.
    init_match = re.search(r"AC_INIT\(\s*\[?([^,\]]+?)\]?\s*,\s*\[?([0-9][A-Za-z0-9.+-]*)\]?", text)
    if init_match:
        package_name = init_match.group(1).strip()
        subst_vars["VERSION"] = init_match.group(2)
        subst_vars["PACKAGE_VERSION"] = init_match.group(2)
        subst_vars["PACKAGE"] = package_name.lower().replace(" ", "_")
        subst_vars["PACKAGE_NAME"] = package_name
        subst_vars["PACKAGE_STRING"] = package_name + " " + init_match.group(2)
        subst_vars["PACKAGE_TARNAME"] = package_name.lower().replace(" ", "_")
    subst_exported = set(re.findall(r"AC_SUBST\(\s*\[?([A-Za-z0-9_]+)", text))
    for match in re.finditer(r"(?m)^\s*([A-Z][A-Z0-9_]+)=([A-Za-z0-9][A-Za-z0-9_.+-]*)\s*$", text):
        if match.group(1) in subst_exported:
            subst_vars.setdefault(match.group(1), match.group(2))
    # an AC_SUBST-exported variable no unconditional assignment reaches is
    # still a registered substitution — autoconf truth says it expands empty
    # (libsodium's SODIUM_LIBRARY_MINIMAL_DEF: assigned only inside the
    # --enable-minimal conditional). leaving it literal writes a broken
    # header; empty is the correct default-path answer.
    for exported in subst_exported:
        subst_vars.setdefault(exported, "")
    # value-carrying AC_DEFINE with a literal value is static truth: htop's
    # COPYRIGHT is a bracketed string literal, and autoheader's #undef line
    # for it substitutes exactly that value. shell-dependent values ($var,
    # backticks) are configure-runtime knowledge and stay honestly invisible.
    literal_defines = {}
    for def_match in re.finditer(
        r"AC_DEFINE(?:_UNQUOTED)?\(\s*\[?([A-Za-z_][A-Za-z0-9_]*)\]?\s*,\s*(?:\[((?:[^\[\]])*)\]|\"((?:[^\"]*))\")\s*[,\)]", text
    ):
        # double quotes are literal characters in m4, not quoting — the
        # value autoheader writes carries them into config.h as the C
        # string literal, which is exactly the spelling a string define
        # needs (twemcache's AC_DEFINE(MC_VERSION_STRING, "2.2.0")).
        name = def_match.group(1)
        raw_value = (
            def_match.group(2) if def_match.group(2) is not None else '"' + def_match.group(3) + '"'
        ).strip()
        if "$" in raw_value or "`" in raw_value:
            continue
        # restraint is the difference between configuration and conviction:
        # probe actions also write AC_DEFINE, and HAVE_X=1 extracted as
        # literal truth would fake every probe it names. string-literal
        # values are the configuration shape — copyright strings, path
        # constants, version text — because a probe never needs one.
        if not raw_value.startswith('"'):
            continue
        literal_defines[name] = raw_value
    # shell-variable-indirect define values: autoconf projects compute flag
    # spellings in shell variables and define through the indirection —
    # nano's nano_reg_extended holding REG_EXTENDED or REG_EXTENDED |
    # REG_ENHANCED depending on the enhanced-regex probe is the canonical
    # shape. the assignments are static text: last-wins in file order is
    # the else-branch bias, which is the minimal-host answer — exactly the
    # conservative direction, and correct on glibc where REG_ENHANCED does
    # not exist. values must be pure literal tokens: anything carrying a
    # further indirection stays invisible.
    shell_vars = {}
    # bracketed assignments are m4 argument spelling: AC_ARG_WITH writes
    # its default action as [with_config="/.config"], and path values carry
    # slashes and dots the token-only class rejected. two assignment truths
    # compete: an UNCONDITIONAL assignment is the default action and wins
    # over any conditional override (htop's with_config default /.config
    # loses to /.pcp only on the pcp platform variant), while among
    # conditional assignments last-wins is the else-branch bias — the
    # minimal-host answer nano's nano_reg_extended needs.
    conditional_vars = {}
    if_depth = 0
    for line in text.splitlines():
        stripped_line = line.strip()
        if re.match(r"^if\s", stripped_line):
            if_depth += 1
        elif re.match(r"^fi\b", stripped_line) or stripped_line == "fi":
            if_depth = max(0, if_depth - 1)
        assign_match = re.match(r"\s*\[?([a-z_][a-z0-9_]*)=(?:\"([A-Za-z0-9_ |/.+-]+)\"|'([A-Za-z0-9_ |/.+-]+)'|([A-Za-z0-9_]+))\]?\s*$", stripped_line)
        if assign_match:
            conditional_vars[assign_match.group(1)] = assign_match.group(2) or assign_match.group(3) or assign_match.group(4)
    shell_vars = dict(conditional_vars)
    # the AC_ARG_WITH/AC_ARG_ENABLE default action is precise static truth:
    # its assignments run exactly when the user passes nothing, which is
    # adoption's position always — htop's with_config default /.config
    # loses to /.pcp only on the pcp platform variant, and a naive if/fi
    # depth count cannot tell the difference inside real configure.ac
    # shell. macro-argument extraction can.
    for arg_macro in re.finditer(r"AC_ARG_(?:WITH|ENABLE)\(", text):
        open_paren = text.index("(", arg_macro.start())
        try:
            args_body, args_end = _scan_parens(text, open_paren + 1)
        except Exception:
            continue
        body_text = text[open_paren + 1:args_end]
        for default_assign in re.finditer(r"\[\s*([a-z_][a-z0-9_]*)=(?:\"([A-Za-z0-9_ |/.+-]+)\"|'([A-Za-z0-9_ |/.+-]+)')\s*\]", body_text):
            shell_vars[default_assign.group(1)] = default_assign.group(2) or default_assign.group(3)
    # the enable-feature idiom is autoconf's default-on shape: AC_ARG_ENABLE
    # with no action, then `if test "x$enable_x" != xno` gating the define —
    # the feature is ON unless the user disabled it, and adoption carries no
    # user args, so the default is the truth. nano defines nearly its whole
    # feature surface this way (ENABLE_HELP do_help linking is the casualty
    # when the idiom stays invisible). the != xno polarity is the load-bearing
    # half: = xyes is default-off and stays invisible honestly.
    for feature_match in re.finditer(
        r'if\s+test\s+"x\$enable_[a-z_]+"\s*!=\s*xno;?\s*then\s*(.*?)\bfi\b', text, re.S
    ):
        for feat_define in re.finditer(
            r"AC_DEFINE(?:_UNQUOTED)?\(\s*\[?([A-Za-z_][A-Za-z0-9_]*)\]?\s*,\s*1\s*[,\)]", feature_match.group(1)
        ):
            literal_defines.setdefault(feat_define.group(1), "1")
    for indirect_match in re.finditer(
        r'AC_DEFINE(?:_UNQUOTED)?\(\s*\[?([A-Za-z_][A-Za-z0-9_]*)\]?\s*,\s*\[?("?)\$([a-z_][a-z0-9_]*)("?)\]?\s*[,\)]', text
    ):
        name, quote_open, shell_var, quote_close = indirect_match.groups()
        resolved = shell_vars.get(shell_var)
        if resolved and "$" not in resolved and name not in literal_defines:
            # the define's own quoting is part of the value: htop writes
            # CONFIGDIR as ["$with_config"] because the path IS a string
            # literal in C — dropping the quotes substitutes bare tokens
            # that no longer parse as expressions.
            if quote_open and quote_close:
                resolved = '"' + resolved + '"'
            literal_defines[name] = resolved
    # AC_C_BIGENDIAN is fixed vocabulary: the macro probes byte order and
    # runs the matching action branch, whose AC_DEFINEs are the project's
    # own spelling of the answer — jq's IEEE_8087/IEEE_MC68k are the canonical
    # pair. the probe compiles against the target compiler, so a cross build
    # answers for the target, never for the host that happens to adopt.
    # AC_RUN_IFELSE is a runtime probe clap cannot run at build time — but
    # the htop shape (run the affinity call, AC_DEFINE on success) reduces
    # to a compile-and-link truth on every host where the function exists:
    # a probe that links sched_setaffinity answers HAVE_AFFINITY honestly
    # wherever glibc provides it, which is exactly the hosts the runtime
    # probe would pass on. the extraction pairs the first lowercase-underscore
    # call in the program body with the single AC_DEFINE in the success branch.
    for run_match in re.finditer(r"AC_RUN_IFELSE\s*\(", text):
        open_paren = text.index("(", run_match.start())
        run_body, run_end = _scan_parens(text, open_paren + 1)
        # the define usually lives outside the run-ifelse itself: htop runs
        # the probe, sets enable_affinity=yes inside, then the AC_DEFINE sits
        # in the next shell conditional a few lines down. pairing by proximity
        # is what the shell script itself does by data flow.
        define_match = re.search(
            r"AC_DEFINE\(\s*\[?([A-Za-z_][A-Za-z0-9_]*)\]?",
            run_body + text[run_end:run_end + 2000],
        )
        if not define_match:
            continue
        run_var = define_match.group(1)
        call_match = re.search(r"(?<![A-Za-z0-9_])((?:sched|set|get|cpu|pthread|clock|sys|aio|posix)[a-z0-9_]+)\s*\(", run_body)
        if not call_match:
            continue
        subject = call_match.group(1)
        if run_var not in seen:
            seen.add(run_var)
            checks.append({"kind": "function", "subject": subject, "var": run_var, "link": []})
    for endian_match in re.finditer(r"AC_C_BIGENDIAN\s*\(", text):
        endian_args, _end = _scan_parens(text, endian_match.end())
        # top-level comma split: branch actions carry their own nested
        # parens (AC_DEFINE([X], ...)), so depth counting is the split.
        branches = []
        depth = 0
        bracket_depth = 0
        current = ""
        for ch in endian_args:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            elif ch == "[":
                bracket_depth += 1
            elif ch == "]":
                bracket_depth -= 1
            if ch == "," and depth == 0 and bracket_depth == 0:
                branches.append(current)
                current = ""
            else:
                current += ch
        if current.strip():
            branches.append(current)
        for branch_index, kind in ((0, "endian_big"), (1, "endian_little")):
            if branch_index >= len(branches):
                continue
            for define_match in re.finditer(r"AC_DEFINE\(\s*\[?([A-Za-z][A-Za-z0-9_]*)", branches[branch_index]):
                checks.append({"kind": kind, "subject": kind, "var": define_match.group(1)})
    return {"checks": checks, "config_headers": headers_out, "packages": packages, "features": features, "vars": subst_vars, "unconditional_libobjs": unconditional_libobjs, "literal_defines": literal_defines, "libobj_gate_vars": replace_gate_vars}


def synthesize_config_template(checks: list) -> str:
    """an autoconf tree without a shipped config.h.in still means config.h —
    the template is implicit in the probe set. the synthesized form uses the
    bare #undef dialect the substitution engine already speaks, ordered so
    the review diff reads like the configure.ac it came from."""
    lines = [
        "/* synthesized by clap init --adopt from configure.ac —",
        "   the template autoconf carries implicitly in its probe set.",
        "   review the entries, then build; probes run against the target. */",
    ]
    for check in checks:
        lines.append(f"#undef {check['var']}")
    return "\n".join(lines) + "\n"
def scan_generated_headers(makefile_text: str) -> dict:
    """automake rules whose targets are generated headers the git tree never
    ships. two honest shapes exist in the wild: the version header, where the
    recipe emits `#define X_VERSION` from the distribution VERSION (jq's
    src/version.h — the git-describe path is the primary, the VERSION sed is
    the documented fallback), and the revision stub, where the recipe writes
    only when git succeeds and touches an empty file otherwise (nano's
    revision.h — ifdef-guarded in every consumer, so empty is literally the
    correct content). returns {target: {"kind": ..., "define": ...}}."""
    generated = {}
    lines = makefile_text.split("\n")
    # recipe-local variable expansions: jq computes the define inside a
    # variable (generate_ver = ...) the recipe then invokes, so the recipe
    # text alone never mentions the define. pull simple `name = value` and
    # `name := value` definitions into scope for expansion.
    definitions = {}
    for line in lines:
        assign = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*[:?]?=\s*(.+)$", line)
        if assign and not line.startswith(("\t", "@", " ")):
            definitions.setdefault(assign.group(1), assign.group(2).strip())
    for index, line in enumerate(lines):
        target_match = re.match(r"^([A-Za-z0-9_./-]+\.(?:h|inc))\s*:\s*", line)
        if not target_match:
            continue
        target = target_match.group(1)
        recipe_lines = []
        for follower in lines[index + 1: index + 14]:
            if follower.startswith(("\t", "@")) or (follower.startswith(" ") and follower.strip()):
                recipe_lines.append(follower)
            elif not follower.strip():
                continue
            else:
                break
        recipe = "\n".join(recipe_lines)
        # expand $(var) references one hop into their definitions
        def _expand_var(match):
            return definitions.get(match.group(1), "")
        expanded = re.sub(r"\$\((?:make\s+)?([A-Za-z_][A-Za-z0-9_]*)\)|\$\{([A-Za-z_][A-Za-z0-9_]*)\}",
                          lambda m: definitions.get(m.group(1) or m.group(2), ""), recipe)
        combined = recipe + "\n" + expanded
        if "git describe" in combined or "git rev-parse" in combined:
            # the AC_INIT-fallback shape inside the same recipe: htslib's
            # htscodecs version.h rule falls back to awk-extracting the
            # version out of the component's own configure.ac when git
            # describe cannot answer — and in an adoption tree (no git
            # metadata for the submodule) the fallback IS the truth. the
            # consumer uses the macro unconditionally, so an empty stub is
            # not merely conservative here, it is wrong.
            acinit_match = re.search(r"AC_INIT\\\((\w+),?.*?awk.*?(\S*configure\.ac)", combined, re.S) or re.search(r"awk[^\n]*configure\.ac", combined)
            define_in_recipe = re.search(r"#define\\?\s+([A-Z_][A-Z0-9_]*)", combined)
            if acinit_match and define_in_recipe:
                generated[target] = {"kind": "version-acinit", "define": define_in_recipe.group(1)}
            else:
                generated[target] = {"kind": "stub"}
            continue
        define_match = re.search(r"#define\\?\s+([A-Z_][A-Z0-9_]*)", combined)
        if define_match and ("VERSION" in combined or "$(VERSION)" in combined):
            generated[target] = {"kind": "version", "define": define_match.group(1)}
            continue
        # the build-flags record shape: htslib's config_vars.h printf emits
        # #define lines capturing the compiler and its flags — content that
        # is a build-time record consumers read only for version reporting.
        # the honest adoption answer is the same defines with the values
        # the makefile evidence supports: empty flags, since no configure
        # ran and the compile line belongs to clap's own build either way.
        if define_match and "printf" in combined:
            all_defines = re.findall(r"#define\\?\s+([A-Z_][A-Z0-9_]*)", combined)
            if all_defines:
                generated[target] = {"kind": "buildflags", "defines": all_defines}
                continue
        # the static-fallback shape: the recipe pipes a probe result through
        # sed, and the probe's failure branch is a literal echo — jq's
        # config_opts.inc is `else echo "(unknown)"` dressed as #define
        # JQ_CONFIG. the fallback text is the entire honest content of the
        # file whenever the probe (here: a config.status that never exists
        # in a fresh adoption) is absent.
        if define_match:
            echo_match = re.search(r"else\s+echo\s+[\"']([^\"']+)[\"']", combined)
            if echo_match:
                generated[target] = {"kind": "fallback", "define": define_match.group(1), "value": echo_match.group(1)}
        if target not in generated:
            # the embed-file idiom: sed escapes an input text file into C
            # string lines — jq's builtin.inc is builtin.jq dressed in quotes.
            # the transformation is deterministic and probe-free, so the
            # adoption can perform exactly the make recipe's own escaping.
            sed_match = re.search(r"sed\s+((?:-e\s+'[^']*'\s*)+)\s*(\S+?)\s*>\s*\$@", combined)
            if sed_match:
                expressions = re.findall(r"-e\s+'([^']*)'", sed_match.group(1))
                if expressions and "s/^/\"/" in expressions:

                    generated[target] = {"kind": "embedded", "input": sed_match.group(2)}
    return generated


def stringify_c_lines(text: str) -> str:
    """the exact transformation the sed stringification idiom performs:
    backslashes doubled, quotes escaped, every line wrapped in quotes with
    a literal newline escape — what embedding a text file as a C string
    means in every makefile that does it by hand."""
    out = []
    for line in text.splitlines():
        escaped = line.replace("\\", "\\\\").replace('"', '\\"')
        out.append('"' + escaped + '\\n"')
    return "\n".join(out) + "\n"
