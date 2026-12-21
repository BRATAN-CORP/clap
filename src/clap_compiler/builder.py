import re
import concurrent.futures
import json
import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .cmake_backend import find_ninja
from .diagnostics import parse
from .models import BuildResult, Diagnostic, Toolchain
from .object_cache import find_cached_object, lookup_key, prune_cache, store_cached_object
from .cache_paths import cache_root
from .processes import run_captured, short_process_cwd
from .toolchains import toolchain_for_language

C_SUFFIXES = {".c"}
CPP_SUFFIXES = {".cc", ".cpp", ".cxx", ".c++"}
# .s is pure assembler, .S is assembler with C preprocessing — every
# driver clap wraps (zig cc, gcc, clang) compiles both transparently.
ASM_SUFFIXES = {".s", ".S", ".asm"}
SOURCE_SUFFIXES = C_SUFFIXES | CPP_SUFFIXES | ASM_SUFFIXES


def is_asm_file(path: Path) -> bool:
    return path.suffix.lower() in ASM_SUFFIXES


def is_cpp_file(path: Path) -> bool:
    return path.suffix.lower() in CPP_SUFFIXES or path.suffix == ".C"


def is_c_file(path: Path) -> bool:
    return path.suffix.lower() in C_SUFFIXES and path.suffix != ".C"


def _error(message: str, output: Path, toolchain: Toolchain) -> BuildResult:
    return BuildResult(
        False,
        output=output,
        diagnostics=[Diagnostic("error", message)],
        toolchain=toolchain,
        error=message,
    )


def _base_command(toolchain: Toolchain, cpp: bool, target: Optional[str]) -> List[str]:
    if toolchain.name == "zig":
        command = [toolchain.compiler, "c++" if cpp else "cc"]
        # zig cc/c++ enables UB sanitizer traps in unoptimized builds, unlike every
        # other toolchain — hashing/noise libraries rely on wrapping signed overflow
        # and abort on first use. -fwrapv restores the de-facto standard semantics
        # while keeping zig's other runtime checks intact.
        command.append("-fwrapv")
        # pointer-overflow traps are the same class: real-world libraries do sizing
        # passes with NULL+offset arithmetic that is never dereferenced (utf8proc's
        # two-pass normalization is the canonical example), and no other toolchain
        # traps it. Keeping the trap would make zero-setup debug builds abort inside
        # correct-in-practice library code the user did not write.
        command.append("-fno-sanitize=pointer-overflow")
        # null-member-access traps are the same class again: the intrusive-list
        # container_of idiom universal in systems C (quickjs's GC lists are the
        # canonical example) forms technically-invalid intermediate pointers that
        # are never dereferenced as null, and a genuine NULL dereference faults
        # deterministically at the hardware level anyway — the trap adds no
        # signal over what the machine already provides, while aborting
        # correct-in-practice library code. Verified: quickjs's eval roundtrip
        # aborts under zig debug musl builds without this flag and passes with it.
        command.append("-fno-sanitize=null")
        # alignment traps are the same class once more: compression and
        # hashing fast paths load machine words at arbitrary byte offsets
        # because x86 has always permitted it (zopfli's lz77 GetMatch is the
        # canonical example), and no other toolchain traps it — the C
        # standard's strictures notwithstanding, this is the de-facto ABI of
        # systems C on every platform clap targets.
        command.append("-fno-sanitize=alignment")
        if target:
            command.extend(["-target", target])
        return command
    if toolchain.name == "msvc":
        if target:
            raise ValueError("--target requires the Zig or Clang toolchain")
        return [toolchain.compiler, "/nologo"]
    command = [toolchain_for_language(toolchain, cpp).compiler]
    if target:
        if toolchain.name == "clang":
            command.append(f"--target={target}")
        else:
            raise ValueError("--target requires the Zig or Clang toolchain")
    return command


def _std_flag(toolchain: Toolchain, std: Optional[str]) -> List[str]:
    if not std:
        return []
    if toolchain.name == "msvc":
        return [f"/std:{std}"]
    return [f"-std={std}"]


def _run(
    command: Sequence[str],
    cwd: Path,
    environment: Optional[dict] = None,
    dry_run: bool = False,
) -> subprocess.CompletedProcess:
    if dry_run:
        return subprocess.CompletedProcess(list(command), 0, "", "")
    return run_captured(command, short_process_cwd(cwd), environment)


def _completed_result(
    completed: subprocess.CompletedProcess,
    command: Sequence[str],
    output: Path,
    toolchain: Toolchain,
) -> BuildResult:
    stderr = completed.stderr or ""
    stdout = completed.stdout or ""
    diagnostics = parse(stderr + ("\n" if stderr and stdout else "") + stdout)
    result = BuildResult(
        completed.returncode == 0,
        list(command),
        output,
        diagnostics,
        stdout,
        stderr,
        toolchain,
    )
    result.commands = [list(command)]
    return result


def _msvc_assembly_object(object_file: Path, target: Optional[str]) -> Path:
    suffix = object_file_suffix(target)
    directory = object_file.parent / ".clap-assembly-objects"
    return directory / (object_file.stem + suffix)


def _compile_object(
    source: Path,
    object_file: Path,
    cpp: bool,
    toolchain: Toolchain,
    flags: Sequence[str],
    target: Optional[str],
    std: Optional[str],
    cwd: Path,
    dry_run: bool = False,
    assembly: bool = False,
    preprocess: bool = False,
) -> Optional[BuildResult]:
    try:
        command = _base_command(toolchain, cpp, target)
    except ValueError as exc:
        return _error(str(exc), object_file, toolchain)
    if assembly:
        if toolchain.name == "msvc":
            intermediate = _msvc_assembly_object(object_file, target)
            intermediate.parent.mkdir(parents=True, exist_ok=True)
            command.extend(
                [
                    str(source),
                    "/FA",
                    f"/Fa{object_file}",
                    "/c",
                    f"/Fo:{intermediate}",
                    *_std_flag(toolchain, std),
                    *flags,
                ]
            )
        else:
            command.extend(
                [
                    *_std_flag(toolchain, std),
                    str(source),
                    "-S",
                    "-o",
                    str(object_file),
                    *flags,
                ]
            )
    elif preprocess:
        if toolchain.name == "msvc":
            command.extend(
                [
                    str(source),
                    "/P",
                    f"/Fi{object_file}",
                    *_std_flag(toolchain, std),
                    *flags,
                ]
            )
        else:
            command.extend(
                [
                    *_std_flag(toolchain, std),
                    str(source),
                    "-E",
                    "-o",
                    str(object_file),
                    *flags,
                ]
            )
    elif toolchain.name == "msvc":
        command.extend(
            [
                *map(str, [source]),
                "/c",
                f"/Fo:{object_file}",
                *_std_flag(toolchain, std),
                *flags,
            ]
        )
    else:
        command.extend(
            [
                *_std_flag(toolchain, std),
                str(source),
                "-c",
                "-o",
                str(object_file),
                *flags,
            ]
        )
    try:
        completed = _run(command, cwd, toolchain.environment, dry_run)
    except OSError as exc:
        return _error(str(exc), object_file, toolchain)
    return _completed_result(completed, command, object_file, toolchain)


def _shell_command(command: Sequence[str]) -> str:
    values = [str(part) for part in command]
    if os.name == "nt":
        return subprocess.list2cmdline(values)
    return shlex.join(values)


def _ninja_path(path: Path, build_dir: Path, absolute: bool = False) -> str:
    if absolute:
        value = Path(path).resolve().as_posix()
    else:
        value = Path(os.path.relpath(path, build_dir)).as_posix()
    return value.replace("$", "$$").replace(" ", "$ ").replace(":", "$:")


def _ninja_value(value: str) -> str:
    return value.replace("$", "$$")


def _zig_isystem_resolution_shim(flags):
    """zig cc include resolution diverges from gcc/clang in two ways: its
    builtin system directories precede user -isystem directories, and the
    mere presence of -isystem for a path poisons even a plain -I of the
    same path — the vendored copy is never found. qemu's vendored
    linux-headers lose to the host's older kernel headers under zig where
    gcc honors the tree's intent in both orders. the only spelling zig
    resolves like gcc is a plain -I with the -isystem form removed
    entirely, so the shim rewrites: warning suppression for those paths is
    the cost, and no tree in the validation fleet compiles fatal warnings
    out of its vendored kernel headers.
    """
    out = []
    idx = 0
    changed = False
    while idx < len(flags):
        token = flags[idx]
        if token == "-isystem" and idx + 1 < len(flags):
            out.append("-I" + flags[idx + 1])
            idx += 2
            changed = True
            continue
        if token.startswith("-isystem") and len(token) > len("-isystem"):
            out.append("-I" + token[len("-isystem"):])
            changed = True
        else:
            out.append(token)
        idx += 1
    return out if changed else list(flags)


def _compile_command(
    source: Path,
    object_file: Path,
    cpp: bool,
    toolchain: Toolchain,
    flags: Sequence[str],
    target: Optional[str],
    std: Optional[str],
    depfile: Optional[Path] = None,
    assembly: bool = False,
    preprocess: bool = False,
) -> List[str]:
    if toolchain.name == "zig":
        flags = _zig_isystem_resolution_shim(list(flags))
    command = _base_command(toolchain, cpp, target)
    if assembly:
        if toolchain.name == "msvc":
            return [
                *command,
                str(source),
                "/FA",
                f"/Fa{object_file}",
                "/c",
                f"/Fo:{_msvc_assembly_object(object_file, target)}",
                *_std_flag(toolchain, std),
                *flags,
            ]
        return [
            *command,
            *_std_flag(toolchain, std),
            str(source),
            "-S",
            "-o",
            str(object_file),
            *(["-MMD", "-MF", str(depfile)] if depfile else []),
            *flags,
        ]
    if preprocess:
        if toolchain.name == "msvc":
            return [
                *command,
                str(source),
                "/P",
                f"/Fi{object_file}",
                *_std_flag(toolchain, std),
                *flags,
            ]
        return [
            *command,
            *_std_flag(toolchain, std),
            str(source),
            "-E",
            "-o",
            str(object_file),
            *(["-MMD", "-MF", str(depfile)] if depfile else []),
            *flags,
        ]
    if toolchain.name == "msvc":
        return [
            *command,
            str(source),
            "/c",
            f"/Fo:{object_file}",
            *(["/showIncludes"] if depfile else []),
            *_std_flag(toolchain, std),
            *flags,
        ]
    if str(source).lower().endswith(".asm"):
        # nasm syntax is not gas — zig cc cannot parse it. dav1d/SVT/vpx
        # spell hand-written x86 assembly as .asm units exactly so, and meson
        # compiles them with the host nasm. only -I/-D flags translate;
        # every C compile flag is foreign to the assembler.
        nasm = shutil.which("nasm")
        if nasm:
            translated = []
            for flag in flags:
                if flag.startswith(("-I", "-D", "-P")):
                    translated.append(flag)
            return [
                nasm,
                "-f", "elf64",
                str(source),
                "-o", str(object_file),
                *translated,
            ]
    return [
        *command,
        *([] if is_asm_file(source) else _std_flag(toolchain, std)),
        str(source),
        "-c",
        "-o",
        str(object_file),
        *(["-MMD", "-MF", str(depfile)] if depfile else []),
        *flags,
    ]


def _response_file_command(command, obj_dir: Path, stem: str):
    """Collapse a long command into a response file when the windows process
    limit demands it.

    CreateProcess caps the command line near 32767 characters, and modern
    ninja no longer shells through cmd — the limit applies to the direct
    invocation. a link edge with a few hundred objects crosses it in
    production-sized projects. clang (and zig cc with it) expands `@file`
    arguments as if their contents stood on the command line, so the fix is
    mechanical: everything after the compiler binary moves into a response
    file beside the objects. posix shells never come near the limit, so the
    collapse is windows-only — the generated ninja stays byte-comparable
    across hosts otherwise.
    """
    if os.name != "nt":
        return command
    total = sum(len(str(part)) + 1 for part in command)
    if total < 30000:
        return command
    obj_dir.mkdir(parents=True, exist_ok=True)
    rsp = obj_dir / f"{stem}.link.rsp"

    def quote(part):
        text = str(part)
        if any(ch in text for ch in " \t'"):
            return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
        return text

    rsp.write_text("\n".join(quote(part) for part in command[1:]) + "\n", encoding="utf-8")
    return [command[0], "@" + str(rsp)]


def _link_command(
    objects: Sequence[Path],
    output: Path,
    cpp: bool,
    toolchain: Toolchain,
    flags: Sequence[str],
    target: Optional[str],
) -> List[str]:
    command = _base_command(toolchain, cpp, target)
    if toolchain.name == "msvc":
        return [*command, *map(str, objects), f"/Fe:{output}", *flags]
    return [*command, *map(str, objects), "-o", str(output), *flags]


def _environment_path(environment: Optional[dict]) -> Optional[str]:
    if not environment:
        return None
    for key, value in environment.items():
        if key.lower() == "path":
            return value
    return None


def _archive_command(
    objects: Sequence[Path], output: Path, toolchain: Toolchain
) -> List[str]:
    if toolchain.name == "zig":
        return [toolchain.compiler, "ar", "rcs", str(output), *map(str, objects)]
    if toolchain.name == "msvc":
        beside_compiler = Path(toolchain.compiler).with_name("lib.exe")
        archiver = (
            str(beside_compiler)
            if beside_compiler.is_file()
            else shutil.which("lib.exe", path=_environment_path(toolchain.environment))
            or shutil.which("lib", path=_environment_path(toolchain.environment))
        )
        if not archiver:
            raise ValueError("MSVC lib.exe is not available for static libraries")
        return [archiver, "/nologo", f"/OUT:{output}", *map(str, objects)]
    archiver = shutil.which("ar", path=_environment_path(toolchain.environment))
    if not archiver:
        raise ValueError("ar is not available for static libraries")
    return [archiver, "rcs", str(output), *map(str, objects)]


def _shared_link_command(
    objects: Sequence[Path],
    output: Path,
    cpp: bool,
    toolchain: Toolchain,
    flags: Sequence[str],
    target: Optional[str],
) -> List[str]:
    command = _base_command(toolchain, cpp, target)
    if toolchain.name == "msvc":
        return [*command, "/LD", *map(str, objects), f"/Fe:{output}", *flags]
    # a shared library without a soname is recorded by consumers as the
    # literal path it was linked from — which chains the binary to the build
    # tree forever and makes rpath dead weight, because names containing a
    # slash are never searched. the soname is what makes the library
    # redistributable at all. macos spells the same mechanism install_name
    # and its ld errors on -soname outright — @rpath/ is the distributable
    # form there exactly as the bare name is the distributable form in ELF.
    from .project import _target_platform
    if _target_platform(target) == "macos":
        soname = f"-Wl,-install_name,@rpath/{output.name}"
    else:
        soname = f"-Wl,-soname,{output.name}"
    tail = list(flags)
    if toolchain.name == "zig" and _target_platform(target) in (None, "linux", "linux-gnu", "linux-musl"):
        # zig cc truth: linking a shared library does NOT bake compiler-rt /
        # libunwind in — every undefined _Unwind_* reference (rust archives,
        # c++ exception frames) stays a dynamic undefined the final consumer
        # cannot satisfy, because zig's own libunwind.a symbols are hidden
        # visibility: ld.lld errors with 'non-exported symbol _Unwind_Resume
        # is referenced by DSO' on all 301 gtk composition consumers of
        # libaccesskit-c-0.18.so. spelling -lgcc_s resolves the unwind
        # surface into the shared object itself, exactly the gcc runtime
        # shape linux expects.
        tail.append("-lgcc_s")
    return [*command, "-shared", soname, *map(str, objects), "-o", str(output), *tail]


def _compile_objects(
    files: Sequence[Path],
    object_files: Sequence[Path],
    toolchain: Toolchain,
    flags: Sequence[str],
    target: Optional[str],
    std: Optional[str],
    c_std: Optional[str],
    cpp_std: Optional[str],
    cwd: Path,
    jobs: Optional[int] = None,
    dry_run: bool = False,
    assembly: bool = False,
    preprocess: bool = False,
    progress=None,
    per_file_flags: Optional[Dict] = None,
) -> Tuple[
    Optional[List[Path]],
    Optional[BuildResult],
    List[List[str]],
    str,
    str,
    List[Diagnostic],
]:
    diagnostics = []
    stdout_parts = []
    stderr_parts = []
    objects = []
    commands = []

    def compile_one(pair):
        source, object_file = pair
        if not dry_run:
            object_file.parent.mkdir(parents=True, exist_ok=True)
        edge_extra = (per_file_flags or {}).get(Path(source).resolve())
        edge_flags = [*flags, *edge_extra] if edge_extra else flags
        return object_file, _compile_object(
            source,
            object_file,
            is_cpp_file(source),
            toolchain,
            edge_flags,
            target,
            language_standard(std, c_std, cpp_std, is_cpp_file(source)),
            cwd,
            dry_run,
            assembly,
            preprocess,
        )

    pairs = list(zip(files, object_files))
    workers = jobs or min(len(pairs), os.cpu_count() or 1)
    total = len(pairs)
    done = [0]

    def _note(source):
        done[0] += 1
        if progress is not None:
            progress(done[0], total, source)

    if workers > 1 and len(pairs) > 1:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
            future_to_pair = {executor.submit(compile_one, pair): pair for pair in pairs}
            ordered = {}
            for future in concurrent.futures.as_completed(future_to_pair):
                pair = future_to_pair[future]
                ordered[pair[0]] = future.result()
                _note(pair[0])
            compiled_items = [ordered[pair[0]] for pair in pairs]
    else:
        compiled_items = []
        for pair in pairs:
            compiled_items.append(compile_one(pair))
            _note(pair[0])
    for object_file, compiled in compiled_items:
        diagnostics.extend(compiled.diagnostics)
        stdout_parts.append(compiled.stdout)
        stderr_parts.append(compiled.stderr)
        commands.append(list(compiled.command))
        if not compiled.success:
            return (
                None,
                BuildResult(
                    False,
                    compiled.command,
                    object_file,
                    diagnostics,
                    "".join(stdout_parts),
                    "".join(stderr_parts),
                    toolchain,
                    compiled.error,
                    commands,
                ),
                commands,
                "".join(stdout_parts),
                "".join(stderr_parts),
                diagnostics,
            )
        objects.append(object_file)
    return (
        objects,
        None,
        commands,
        "".join(stdout_parts),
        "".join(stderr_parts),
        diagnostics,
    )


def normalize_search_path_flags(flags: Sequence[str], cwd: Path) -> List[str]:
    normalized = []
    index = 0
    values = list(flags)
    while index < len(values):
        flag = values[index]
        # zig's bundled lld does not implement --exclude-libs — seatd spells
        # it for symbol hygiene in its static-private library, and dropping
        # the flag keeps every symbol resolvable (strictly more permissive),
        # which is honest degradation: the alternative is the link failing
        # on the spelling itself before any object is even consulted.
        if flag.startswith("-Wl,--exclude-libs"):
            index += 1
            continue
        prefix = None
        value = None
        for candidate in ("-I", "-L", "/I", "/LIBPATH:"):
            if flag == candidate and index + 1 < len(values):
                prefix = candidate
                value = values[index + 1]
                break
            if flag.startswith(candidate) and len(flag) > len(candidate):
                prefix = candidate
                value = flag[len(candidate) :]
                break
        if prefix is None or not value:
            normalized.append(flag)
            index += 1
            continue
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = (cwd / path).resolve()
        normalized.append(prefix + str(path))
        if flag == prefix:
            index += 2
        else:
            index += 1
    return normalized


def include_flag(toolchain: Toolchain, path: str) -> str:
    return f"/I{path}" if toolchain.name == "msvc" else f"-I{path}"


def define_flag(toolchain: Toolchain, definition: str) -> str:
    return f"/D{definition}" if toolchain.name == "msvc" else f"-D{definition}"


def library_flag(toolchain: Toolchain, library: str) -> str:
    if toolchain.name == "msvc":
        return library if library.lower().endswith(".lib") else library + ".lib"
    if library.startswith("-l"):
        return library
    # zig intercepts -lunwind with its own runtime archive — compiler-runtime
    # ownership is zig's truth, but its archive keeps the unw_* entry points
    # hidden and never carries _Ux86_64_getcontext at all, so any tree linking
    # the system libunwind (sysprof inside glib, transitively everything in
    # the gtk composition) dies with the symbol undefined while gcc links the
    # exact same line cleanly. the -l: exact-filename form carries identical
    # linker semantics for the system library and zig does not intercept it.
    if toolchain.name == "zig" and library in ("unwind", "unwind-generic"):
        return "-l:lib" + library + ".so"
    return "-l" + library


def library_path_flag(toolchain: Toolchain, path: str) -> str:
    return f"/LIBPATH:{path}" if toolchain.name == "msvc" else f"-L{path}"


def language_standard(
    std: Optional[str], c_std: Optional[str], cpp_std: Optional[str], cpp: bool
) -> Optional[str]:
    # the shared `std` key means "the project's language level" — but a project
    # mixing C and C++ (ninja carries getopt.c beside its .cc units, the exact
    # tree that surfaced this) cannot let `-std=c++17` ride onto a C edge:
    # clang rejects it as invalid-for-C and the file never compiles. a standard
    # naming the other language simply does not apply; the language-specific
    # keys (c_std/cpp_std) remain the way to state both levels precisely.
    if cpp:
        chosen = cpp_std or std
        if chosen and _is_c_standard(chosen) and not cpp_std:
            return None
        return _first_standard(chosen)
    chosen = c_std or std
    if chosen and _is_cpp_standard(chosen) and not c_std:
        return None
    return _first_standard(chosen)


def _first_standard(value: Optional[str]) -> Optional[str]:
    # meson truth: c_std spelled as a comma-separated list is an ordered
    # preference — the compiler uses the first standard it supports.
    # wlroots spells 'c23,c11' and libxkbcommon 'gnu99,c99' through exactly
    # this form; passed through as one token the compiler rejects the
    # spelling itself and every unit of the project fails before parsing.
    if value and "," in value:
        for candidate in value.split(","):
            candidate = candidate.strip()
            if candidate and candidate != "none":
                return candidate
        return None
    if value == "none":
        return None
    return value


def _is_cpp_standard(value: str) -> bool:
    normalized = value.lower().lstrip("-").replace("std=", "")
    return "++" in normalized or normalized.startswith("cxx")


def _is_c_standard(value: str) -> bool:
    normalized = value.lower().lstrip("-").replace("std=", "")
    return not _is_cpp_standard(value) and (
        normalized.startswith("c") or normalized.startswith("gnu") or normalized.startswith("iso")
    )


def object_file_suffix(target: Optional[str] = None) -> str:
    windows = "windows" in target.lower() if target else os.name == "nt"
    return ".obj" if windows else ".o"


def write_compilation_database(
    files: Sequence[Path],
    output: Path,
    toolchain: Toolchain,
    flags: Optional[Sequence[str]] = None,
    target: Optional[str] = None,
    std: Optional[str] = None,
    c_std: Optional[str] = None,
    cpp_std: Optional[str] = None,
    destination: Optional[Path] = None,
    pch: Optional[Path] = None,
) -> Path:
    files = [Path(file).resolve() for file in files]
    output = Path(output).resolve()
    destination = Path(destination or output.parent / "compile_commands.json")
    object_suffix = object_file_suffix(target)
    object_dir = output.parent / ".clap-ninja" / "obj"
    entries = []
    for index, source in enumerate(files):
        object_file = object_dir / f"{index}-{source.stem}{object_suffix}"
        entry_flags = normalize_search_path_flags(list(flags or []), Path.cwd())
        if pch is not None:
            # the database must carry the force-include — without it clangd
            # analyzes a file that does not compile as written. the -include-pch
            # half stays out deliberately: the gch is a zig-build artifact whose
            # format is version-locked to the clang that wrote it, while the
            # user's clangd is a different clang entirely — feeding it a foreign
            # pch risks hard errors where plain reparsing costs only time.
            entry_flags = [*entry_flags, "-include", str(pch)]
        arguments = _compile_command(
            source,
            object_file,
            is_cpp_file(source),
            toolchain,
            entry_flags,
            target,
            language_standard(std, c_std, cpp_std, is_cpp_file(source)),
            object_file.with_suffix(".d"),
        )
        entries.append(
            {
                "directory": str(source.parent),
                "file": str(source),
                "output": str(object_file),
                "arguments": [str(argument) for argument in arguments],
            }
        )
    # merge with what already stands: a test run compiles different files than
    # the build it follows, and clobbering the database each time would leave
    # clangd blind to whichever half ran less recently. entries keyed by the
    # absolute source path; the new write wins for files it compiled, stale
    # entries for sources that no longer exist are dropped rather than
    # immortalized.
    fresh = {entry["file"] for entry in entries}
    if destination.exists():
        try:
            existing = json.loads(destination.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            existing = []
        for entry in existing if isinstance(existing, list) else []:
            if not isinstance(entry, dict) or "file" not in entry:
                continue
            if entry["file"] in fresh or not Path(entry["file"]).exists():
                continue
            entries.append(entry)
    entries.sort(key=lambda entry: entry["file"])
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return destination


def _build_lock(path: Path):
    """Cross-platform exclusive lock serializing builds that share a ninja
    build directory. Concurrent clap invocations in one project otherwise
    rewrite each other's build.ninja mid-run — the first build then links
    the second's graph (or nothing) while reporting success. POSIX flock
    and Windows msvcrt both release on process death, so a crashed build
    can never wedge the project. The file is only the rendezvous point;
    it is never truncated."""
    import contextlib

    @contextlib.contextmanager
    def held():
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o666)
        try:
            if os.name == "nt":
                import msvcrt

                while True:
                    try:
                        msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
                        break
                    except OSError:
                        # LK_LOCK gives up after ~10s; keep waiting — a
                        # raylib-sized build legitimately holds for minutes
                        continue
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            try:
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
            finally:
                os.close(fd)

    return held()


def _apply_unity(files: Sequence[Path], unity_dir: Path, batch_size: int) -> List[Path]:
    """Collapse translation units into batched unity sources.

    Each batch becomes one generated file of #include lines — the preprocessor
    does the concatenation, so dependency tracking keeps working for free:
    the compiler-written depfile names every batch member, and ninja rebuilds
    the batch object when any member changes. Batches are per-language because
    C sources do not compile as C++. A single-file batch compiles the file
    itself — wrapping it would only rename the object.

    The write is content-compared: rewriting an unchanged unity file would
    refresh its mtime and recompile the batch for nothing, and no-op builds
    are the whole point of incremental compilation.
    """
    c_files = [f for f in files if not is_cpp_file(f)]
    cpp_files = [f for f in files if is_cpp_file(f)]
    unity_dir.mkdir(parents=True, exist_ok=True)
    out: List[Path] = []
    for lang_files, suffix, tag in ((c_files, ".c", "c"), (cpp_files, ".cpp", "cpp")):
        for start in range(0, len(lang_files), batch_size):
            chunk = lang_files[start:start + batch_size]
            if len(chunk) == 1:
                out.append(chunk[0])
                continue
            unity_file = unity_dir / f"unity_{tag}_{start // batch_size}{suffix}"
            content = "".join(f'#include "{source}"\n' for source in chunk)
            if not unity_file.is_file() or unity_file.read_text(encoding="utf-8") != content:
                unity_file.write_text(content, encoding="utf-8")
            out.append(unity_file)
    return out


def ninja_build_dir(output: Path, build_tag: Optional[str] = None) -> Path:
    # Multi-target projects share output.parent across targets; object files
    # keyed by source name would collide when two targets compile one source
    # with different flags. The build tag scopes the whole ninja directory.
    ninja_dirname = ".clap-ninja" + (f"-{build_tag}" if build_tag else "")
    return output.parent / ninja_dirname


def _build_with_ninja(
    files: Sequence[Path],
    output: Path,
    toolchain: Toolchain,
    flags: Sequence[str],
    target: Optional[str],
    std: Optional[str],
    cpp: bool,
    c_std: Optional[str] = None,
    cpp_std: Optional[str] = None,
    artifact: str = "exe",
    link_flags: Optional[Sequence[str]] = None,
    jobs: Optional[int] = None,
    object_cache: bool = False,
    progress=None,
    build_tag: Optional[str] = None,
    generate: Optional[Sequence[Dict]] = None,
    unity: int = 0,
    per_file_flags: Optional[Dict] = None,
    pch: Optional[Path] = None,
) -> BuildResult:
    ninja = find_ninja()
    if not ninja:
        return _error(
            "Ninja is not available. Reinstall clap-compiler with its pip dependencies.",
            output,
            toolchain,
        )
    if object_cache and toolchain.name == "msvc":
        return _error(
            "--object-cache currently supports GCC, Clang, and Zig direct builds",
            output,
            toolchain,
        )
    build_dir = ninja_build_dir(output, build_tag)
    object_dir = build_dir / "obj"
    object_dir.mkdir(parents=True, exist_ok=True)
    overridden = set(per_file_flags or {})
    if unity and artifact not in {"asm", "preprocess", "object"} and len(files) > 1:
        # a file with its own flags is special by definition — batching it
        # would average the specialty away, so overrides opt out of unity
        # and compile as their own edges.
        unity_files = [f for f in files if f.resolve() not in overridden]
        solo_files = [f for f in files if f.resolve() in overridden]
        files = _apply_unity(unity_files, build_dir / "unity", unity) + solo_files if unity_files or solo_files else files
    object_suffix = object_file_suffix(target)
    compile_flags = list(flags)
    if (
        artifact == "shared"
        and toolchain.name != "msvc"
        and "-fPIC" not in compile_flags
    ):
        compile_flags.append("-fPIC")
    if artifact in {"object", "asm", "preprocess"}:
        suffix = (
            ".s"
            if artifact == "asm"
            else ".i"
            if artifact == "preprocess"
            else object_suffix
        )
        if len(files) == 1:
            object_files = [output]
        else:
            output.mkdir(parents=True, exist_ok=True)
            object_files = [
                output / f"{index}-{source.stem}{suffix}"
                for index, source in enumerate(files)
            ]
    else:
        object_files = [
            object_dir / f"{index}-{source.stem}{object_suffix}"
            for index, source in enumerate(files)
        ]
    process_cwd = short_process_cwd(build_dir)
    absolute_ninja_paths = process_cwd != build_dir
    lines = ["ninja_required_version = 1.5"]
    generate = list(generate or [])
    if absolute_ninja_paths:
        lines.append("builddir = " + _ninja_path(build_dir, build_dir, absolute=True))
    lines.extend(["", "rule clap", "  command = false", ""])
    # Generated sources are ordinary ninja edges: the producing command runs
    # exactly when the output is missing or an input is newer, and the compile
    # edge consuming the generated file orders behind it automatically because
    # the file itself is the input.
    generation_index = {}
    for entry in generate:
        gen_output = Path(entry["output"]).resolve()
        gen_inputs = " ".join(
            _ninja_path(Path(dep).resolve(), build_dir, absolute_ninja_paths)
            for dep in entry.get("inputs", [])
        )
        suffix = " " + gen_inputs if gen_inputs else ""
        lines.extend(
            [
                f"build {_ninja_path(gen_output, build_dir, absolute_ninja_paths)}: clap{suffix}",
                "  command = "
                + _ninja_value(
                    # modern ninja executes rule commands through CreateProcess
                    # directly on windows — no cmd /c anywhere in the chain —
                    # so shell builtins do not exist there at all: `cd` is not
                    # an executable, and the edge dies before starting. the
                    # windows form wraps explicitly; cmd /c parses the rest of
                    # the line, safe here because it does not begin with a
                    # quote. posix ninja shells through sh -c as always.
                    (
                        "cmd /c cd /d "
                        + '"'
                        + str(entry.get("cwd", gen_output.parent)).replace('"', "")
                        + '"'
                        if os.name == "nt"
                        else "cd " + shlex.quote(str(entry.get("cwd", gen_output.parent)))
                    )
                    + " && "
                    + entry["command"]
                ),
                "  description = generating " + gen_output.name,
                "",
            ]
        )
        generation_index[gen_output] = entry
    # generated headers are not inputs of any compile edge — they are included
    # by sources, and ninja learns that only from depfiles AFTER the first
    # compile. the first build must already order behind generation: every
    # compile edge carries them as IMPLICIT inputs, not order-only: order-only
    # orders the first build but never rebuilds — the depfile reference compares
    # mtimes at plan time, when the regenerated header is still the old file, so
    # a regenerated version.h would leave consumers compiled against yesterday's
    # constants. implicit inputs both order and propagate.
    generated_headers = [
        gen_output
        for gen_output in generation_index
        if gen_output.suffix.lower() in {".h", ".hh", ".hpp", ".hxx"}
    ]
    pch_outputs: Dict[str, Path] = {}
    if pch is not None:
        languages_present = {is_cpp_file(source) for source in files}
        for is_cpp in sorted(languages_present):
            language_tag = "c++" if is_cpp else "c"
            pch_output = object_dir / f"pch.{language_tag}.gch"
            pch_outputs[is_cpp] = pch_output
            pch_standard = language_standard(std, c_std, cpp_std, is_cpp)
            pch_compile = [
                *_base_command(toolchain, is_cpp, target),
                *compile_flags,
                # clang validates the consuming compile against the pch: language
                # standard is part of the contract — a c11 project consuming a
                # default-std pch is a hard error, not a warning. the standard
                # flag is not in compile_flags (it rides per-edge through
                # language_standard), so the pch edge must spell it explicitly.
                *((["-std=" + pch_standard]) if pch_standard and toolchain.name != "msvc" else []),
                "-x", "c++-header" if is_cpp else "c-header",
                str(pch),
                "-o", str(pch_output),
            ]
            # the gch rides as an implicit input of every compile edge of its
            # language: regenerating it recompiles the world that consumed it,
            # which is precisely correct — the pch IS the flags-and-headers
            # prologue of every translation unit.
            lines.extend(
                [
                    f"build {_ninja_path(pch_output, build_dir, absolute_ninja_paths)}: clap {_ninja_path(pch, build_dir, absolute_ninja_paths)}"
                    + (
                        " | "
                        + " ".join(
                            _ninja_path(header, build_dir, absolute_ninja_paths)
                            for header in generated_headers
                        )
                        if generated_headers
                        else ""
                    ),
                    "  command = " + _ninja_value(_shell_command(pch_compile)),
                    "  description = precompiling " + pch.name,
                    "",
                ]
            )
    objects = []
    compile_commands = []
    pending_cache_stores = []
    try:
        per_file_flags = per_file_flags or {}
        for index, source in enumerate(files):
            object_file = object_files[index]
            depfile = object_file.with_suffix(".d")
            edge_extra = per_file_flags.get(source.resolve())
            edge_flags = [*compile_flags, *edge_extra] if edge_extra else compile_flags
            edge_pch_input = None
            overridden = Path(source).resolve() in (per_file_flags or {})
            if pch is not None and not overridden and artifact not in {"asm", "preprocess"}:
                pch_output = pch_outputs.get(is_cpp_file(source))
                if pch_output is not None:
                    edge_flags = [*compile_flags, "-include", str(pch), "-include-pch", str(pch_output)]
                    edge_pch_input = pch_output
            compile_command = _compile_command(
                source,
                object_file,
                is_cpp_file(source),
                toolchain,
                edge_flags,
                target,
                language_standard(std, c_std, cpp_std, is_cpp_file(source)),
                depfile,
                artifact == "asm",
                artifact == "preprocess",
            )
            objects.append(object_file)
            compile_commands.append(list(compile_command))
            executed_command = compile_command
            if object_cache and artifact not in {"asm", "preprocess"}:
                compile_command = [
                    "-MD" if part == "-MMD" else part for part in compile_command
                ]
                key = lookup_key(
                    compiler=toolchain.compiler,
                    compiler_version=toolchain.version,
                    cpp=is_cpp_file(source),
                    target=target,
                    std=language_standard(std, c_std, cpp_std, is_cpp_file(source)),
                    flags=edge_flags,
                    source=source,
                    environment=toolchain.environment,
                )
                cache_hit = False
                object_exists = object_file.is_file()
                try:
                    # Keep no-op mtimes, but restore a matching cache variant
                    # when the local object belongs to a different build.
                    cache_hit = find_cached_object(
                        cache_root(),
                        key,
                        object_file,
                        depfile,
                        source.parent,
                        require_coverage_note=any(
                            part == "--coverage"
                            or part.startswith("--coverage=")
                            or part == "-ftest-coverage"
                            for part in compile_command
                        ),
                        portability_root=source.parent,
                        preserve_matching=object_exists,
                    )
                except Exception:
                    cache_hit = False
                if not cache_hit:
                    # Compile directly and store the result into the cache from
                    # this process after the Ninja run: spawning a Python wrapper
                    # per translation unit dominates the fixed cost of cached
                    # builds for many small sources. A miss means the object is
                    # stale by definition, so remove it: Ninja then always runs
                    # the compile edge even when depfile-based dependency state
                    # is unavailable.
                    pending_cache_stores.append((key, object_file, depfile, source.parent))
                    try:
                        object_file.unlink()
                    except OSError:
                        pass
                    executed_command = compile_command
                else:
                    # CLAP regenerates this internal Ninja graph on every invocation after
                    # validating cache dependencies, so a restored hit needs no compile edge.
                    executed_command = None
            if object_cache and artifact not in {"asm", "preprocess"}:
                # Ninja deletes depfiles it consumes after importing them, but the
                # post-build cache store needs the compiler-written depfile; cache
                # validation at graph-generation time replaces Ninja-level header
                # tracking, so these edges carry no depfile metadata.
                dependency_lines = []
            else:
                dependency_lines = (
                    [
                        "  deps = msvc",
                        "  msvc_deps_prefix = Note: including file:",
                    ]
                    if toolchain.name == "msvc"
                    else [
                        "  depfile = " + _ninja_path(depfile, build_dir, absolute_ninja_paths),
                        "  deps = gcc",
                    ]
                )
            if executed_command is not None:
                lines.extend(
                    [
                        f"build {_ninja_path(object_file, build_dir, absolute_ninja_paths)}: clap {_ninja_path(source, build_dir, absolute_ninja_paths)}"
                        + (
                            " | "
                            + " ".join(
                                _ninja_path(input_path, build_dir, absolute_ninja_paths)
                                for input_path in [*generated_headers, *([edge_pch_input] if edge_pch_input else [])]
                            )
                            if generated_headers or edge_pch_input
                            else ""
                        ),
                        "  command = " + _ninja_value(_shell_command(executed_command)),
                        "  description = compiling " + source.name,
                        *dependency_lines,
                        "",
                    ]
                )
        if artifact in {"object", "asm", "preprocess"}:
            final_command = None
        elif artifact == "static":
            # meson truth: a static archive swallows every object the target
            # carries — generator-produced .o link inputs (vpx assembles its
            # simd layer through nasm exactly so) ride the link flags
            # channel, and an archive that ignores them ships the library
            # without a single simd symbol inside.
            extra_objects = [
                flag for flag in (link_flags or [])
                if isinstance(flag, str)
                and flag.endswith((".o", ".obj"))
                and Path(flag).exists()
            ]
            final_command = _archive_command([*objects, *extra_objects], output, toolchain)
        elif artifact == "shared":
            final_command = _shared_link_command(
                objects, output, cpp, toolchain, [*flags, *(link_flags or [])], target
            )
        else:
            final_command = _link_command(
                objects, output, cpp, toolchain, [*flags, *(link_flags or [])], target
            )
    except ValueError as exc:
        return _error(str(exc), output, toolchain)
    if artifact in {"object", "asm", "preprocess"}:
        phony_inputs = " ".join(_ninja_path(item, build_dir, absolute_ninja_paths) for item in objects)
    else:
        output_name = _ninja_path(output, build_dir, absolute_ninja_paths)
        # direct file paths in link flags — sibling-target archives, path
        # dependency archives, user-pinned .a files — are real inputs of the
        # link edge. without them ninja considers the output fresh when only
        # the archive changed, and the consumer keeps yesterday's symbols:
        # the staleness bug windows validation triage surfaced. implicit
        # inputs (after |) trigger the rebuild without joining $in.
        implicit_inputs = []
        for part in (link_flags or []):
            if part.startswith("-"):
                continue
            candidate = Path(part)
            if candidate.is_file() and candidate.suffix.lower() in {".a", ".lib", ".so", ".dylib", ".o", ".obj"}:
                resolved = candidate.resolve()
                if resolved not in implicit_inputs:
                    implicit_inputs.append(resolved)
        implicit_suffix = ""
        if implicit_inputs:
            implicit_suffix = " | " + " ".join(
                _ninja_path(item, build_dir, absolute_ninja_paths) for item in implicit_inputs
            )
        lines.extend(
            [
                f"build {output_name}: clap "
                + " ".join(_ninja_path(item, build_dir, absolute_ninja_paths) for item in objects)
                + implicit_suffix,
                "  command = "
                + _ninja_value(
                    _shell_command(_response_file_command(final_command, object_dir, output.stem))
                ),
                "  description = linking " + output.name,
                "",
            ]
        )
        phony_inputs = output_name
    lines.extend(
        [
            f"build clap-output: phony {phony_inputs}",
            "default clap-output",
            "",
        ]
    )
    ninja_file = build_dir / "build.ninja"
    command = [ninja, "-f", str(ninja_file)]
    if jobs:
        command.extend(["-j", str(jobs)])
    command.append("clap-output")
    run_environment = toolchain.environment
    if object_cache:
        run_environment = (
            toolchain.environment.copy()
            if toolchain.environment is not None
            else os.environ.copy()
        )
        run_environment["CLAP_OBJECT_CACHE_DEFER_PRUNE"] = "1"
    try:
        # the graph write and the ninja run must be atomic across concurrent
        # invocations: a second clap rewriting build.ninja mid-run rewires
        # the graph under the first build — the exact race that once linked
        # p2 inside a run that then reported "Built p1"
        with _build_lock(build_dir / ".clap-build.lock"):
            ninja_file.write_text("\n".join(lines), encoding="utf-8")
            if progress is not None:
                from clap_compiler.processes import run_captured_streaming

                edge_re = re.compile(r"^\[(\d+)/(\d+)\]\s*(.*)$")

                def note_edge(line):
                    match = edge_re.match(line.strip())
                    if match:
                        progress(int(match.group(1)), int(match.group(2)), match.group(3))

                completed = run_captured_streaming(
                    command, short_process_cwd(process_cwd), run_environment, note_edge
                )
            else:
                completed = _run(command, process_cwd, run_environment)
    except OSError as exc:
        return _error(str(exc), output, toolchain)
    if object_cache:
        root = cache_root()
        defer_previous = os.environ.get("CLAP_OBJECT_CACHE_DEFER_PRUNE")
        os.environ["CLAP_OBJECT_CACHE_DEFER_PRUNE"] = "1"
        try:
            for key, object_file, depfile, source_dir in pending_cache_stores:
                if not object_file.is_file():
                    continue
                try:
                    store_cached_object(
                        root,
                        key,
                        object_file,
                        depfile,
                        source_dir,
                        portability_root=source_dir,
                    )
                except Exception:
                    pass
        finally:
            if defer_previous is None:
                os.environ.pop("CLAP_OBJECT_CACHE_DEFER_PRUNE", None)
            else:
                os.environ["CLAP_OBJECT_CACHE_DEFER_PRUNE"] = defer_previous
        try:
            prune_cache(root)
        except OSError:
            pass
    logical_commands = list(compile_commands)
    if final_command is not None:
        logical_commands.append(list(final_command))
    logical_command = logical_commands[-1] if logical_commands else command
    result = _completed_result(completed, logical_command, output, toolchain)
    result.commands = logical_commands
    # ninja exiting 0 proves a graph ran — not that OUR artifact exists.
    # a clobbered or stale graph can link something else entirely (or the
    # linker can drop its output) while ninja still reports success, and a
    # green result for a missing artifact is the false-confidence failure
    # class this project exists to eliminate.
    if result.success and final_command is not None and not output.is_file():
        missing_diagnostic = Diagnostic(
            "error",
            f"build completed but the expected output does not exist: {output}",
        )
        result = BuildResult(
            False,
            list(logical_command),
            output,
            [missing_diagnostic],
            result.stdout,
            result.stderr,
            toolchain=result.toolchain,
            error=missing_diagnostic.message,
        )
        result.commands = logical_commands
    return result


def check(
    files: Sequence[Path],
    toolchain: Toolchain,
    flags: Optional[Sequence[str]] = None,
    target: Optional[str] = None,
    std: Optional[str] = None,
    c_std: Optional[str] = None,
    cpp_std: Optional[str] = None,
    cwd: Optional[Path] = None,
    jobs: Optional[int] = None,
    progress=None,
) -> BuildResult:
    files = [Path(file).resolve() for file in files]
    missing = [str(path) for path in files if not path.is_file()]
    if missing:
        return BuildResult(
            False,
            diagnostics=[
                Diagnostic("error", "source file not found: " + ", ".join(missing))
            ],
            toolchain=toolchain,
            error="source file not found: " + ", ".join(missing),
        )
    cwd = Path.cwd() if cwd is None else Path(cwd)
    flags = normalize_search_path_flags(list(flags or []), cwd)
    check_object_dir = None
    if toolchain.name == "zig":
        check_object_dir = Path(tempfile.mkdtemp(prefix="clap-check-"))
    object_outputs = (
        {
            source: check_object_dir
            / f"{index}-{source.stem}{object_file_suffix(target)}"
            for index, source in enumerate(files)
        }
        if check_object_dir is not None
        else {}
    )

    try:
        def command_for(source: Path) -> List[str]:
            cpp = is_cpp_file(source)
            command = _base_command(toolchain, cpp, target)
            language_std = language_standard(std, c_std, cpp_std, cpp)
            if toolchain.name == "msvc":
                return [
                    *command,
                    str(source),
                    "/Zs",
                    *_std_flag(toolchain, language_std),
                    *flags,
                ]
            if toolchain.name == "zig":
                return [
                    *command,
                    *_std_flag(toolchain, language_std),
                    str(source),
                    "-c",
                    "-o",
                    str(object_outputs[source]),
                    *flags,
                ]
            return [
                *command,
                *_std_flag(toolchain, language_std),
                str(source),
                "-fsyntax-only",
                *flags,
            ]

        def check_one(source: Path):
            try:
                command = command_for(source)
            except ValueError as exc:
                return None, str(exc), [], "", ""
            try:
                completed = _run(command, cwd, toolchain.environment)
            except OSError as exc:
                return None, str(exc), [], "", ""
            result = _completed_result(completed, command, source, toolchain)
            return result, None, result.diagnostics, result.stdout, result.stderr

        workers = jobs or min(len(files), os.cpu_count() or 1)
        if workers > 1 and len(files) > 1:
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
                total = len(files)
                done = [0]
                indexed = {}
                future_to_index = {
                    executor.submit(check_one, source): index
                    for index, source in enumerate(files)
                }
                for future in concurrent.futures.as_completed(future_to_index):
                    index = future_to_index[future]
                    indexed[index] = future.result()
                    done[0] += 1
                    if progress is not None:
                        progress(done[0], total, files[index])
                results = [indexed[index] for index in range(len(files))]
        else:
            total = len(files)
            results = []
            for done_count, source in enumerate(files, start=1):
                results.append(check_one(source))
                if progress is not None:
                    progress(done_count, total, source)
    finally:
        if check_object_dir is not None:
            shutil.rmtree(check_object_dir, ignore_errors=True)

    diagnostics = []
    stdout_parts = []
    stderr_parts = []
    commands = []
    errors = []
    success = True
    for result, error, result_diagnostics, stdout, stderr in results:
        diagnostics.extend(result_diagnostics)
        stdout_parts.append(stdout)
        stderr_parts.append(stderr)
        if error:
            errors.append(error)
            success = False
        elif result is not None:
            commands.append(list(result.command))
            if not result.success:
                success = False
    return BuildResult(
        success,
        commands[-1] if commands else [],
        None,
        diagnostics,
        "".join(stdout_parts),
        "".join(stderr_parts),
        toolchain,
        "; ".join(errors) if errors else None,
        commands,
    )


_ANALYZER_TAG_CLANG = re.compile(r"\[[a-z][a-zA-Z0-9]*(?:\.[A-Za-z0-9]+)+\]")
_ANALYZER_TAG_GCC = re.compile(r"\[-Wanalyzer-[a-z0-9-]+\]")


def _analyzer_findings(stderr: str, toolchain_name: str) -> List[str]:
    """Static-analysis findings carry checker tags ordinary warnings never
    have: clang emits [core.NullDereference]-style ids, gcc names its
    analyzer warnings -Wanalyzer-*. Counting every warning as a finding
    would make --analyze unusable on real code — the contract is exactly
    the path-sensitive findings, nothing else."""
    findings = []
    for line in stderr.splitlines():
        if _ANALYZER_TAG_CLANG.search(line) or _ANALYZER_TAG_GCC.search(line):
            findings.append(line.strip())
    return findings


def analyze(
    files: Sequence[Path],
    toolchain: Toolchain,
    flags: Optional[Sequence[str]] = None,
    target: Optional[str] = None,
    std: Optional[str] = None,
    c_std: Optional[str] = None,
    cpp_std: Optional[str] = None,
    cwd: Optional[Path] = None,
    jobs: Optional[int] = None,
    progress=None,
) -> BuildResult:
    """Run the compiler's deep static analyzer over every translation unit.

    Unlike check() — which answers "does this compile" — analyze runs the
    path-sensitive analyzer (clang static analyzer through zig/clang, GCC's
    -fanalyzer, MSVC /analyze): the pass that finds null dereferences,
    uninitialized reads, use-after-free and leaks by exploring execution
    paths rather than syntax. The toolchain the user already has is enough;
    there is nothing extra to install, which is the entire point.
    """
    files = [Path(file).resolve() for file in files]
    missing = [str(path) for path in files if not path.is_file()]
    if missing:
        return BuildResult(
            False,
            diagnostics=[
                Diagnostic("error", "source file not found: " + ", ".join(missing))
            ],
            toolchain=toolchain,
            error="source file not found: " + ", ".join(missing),
        )
    cwd = Path.cwd() if cwd is None else Path(cwd)
    flags = normalize_search_path_flags(list(flags or []), cwd)
    # gcc's analyzer only runs during real compilation — -fsyntax-only
    # suppresses it — so gcc needs throwaway object outputs; clang-family
    # --analyze never writes objects at all.
    needs_objects = toolchain.name in {"gcc", "msvc"}
    object_dir = None
    if needs_objects:
        object_dir = Path(tempfile.mkdtemp(prefix="clap-analyze-"))
    zig_cache_dir = None
    if toolchain.name == "zig":
        zig_cache_dir = Path(tempfile.mkdtemp(prefix="clap-analyze-zig-cache-"))
    object_outputs = (
        {
            source: object_dir / f"{index}-{source.stem}{object_file_suffix(target)}"
            for index, source in enumerate(files)
        }
        if object_dir is not None
        else {}
    )

    try:
        def command_for(source: Path) -> List[str]:
            cpp = is_cpp_file(source)
            command = _base_command(toolchain, cpp, target)
            language_std = language_standard(std, c_std, cpp_std, cpp)
            if toolchain.name == "msvc":
                return [
                    *command,
                    str(source),
                    "/Zs",
                    "/analyze",
                    *_std_flag(toolchain, language_std),
                    *flags,
                ]
            if toolchain.name == "gcc":
                return [
                    *command,
                    *_std_flag(toolchain, language_std),
                    str(source),
                    "-fanalyzer",
                    "-c",
                    "-o",
                    str(object_outputs[source]),
                    *flags,
                ]
            # zig and clang share the clang static analyzer frontend.
            # zig's driver mis-pipelines --analyze: it treats the analyzer's
            # plist output as a compiled object and attempts a link step that
            # can never succeed. The analysis itself runs correctly first and
            # reports findings on stderr — the link noise is filtered in
            # analyze_one below.
            return [
                *command,
                *_std_flag(toolchain, language_std),
                "--analyze",
                str(source),
                *flags,
            ]

        def analyze_one(source: Path):
            try:
                command = command_for(source)
            except ValueError as exc:
                return None, str(exc), [], "", ""
            environment = toolchain.environment
            if toolchain.name == "zig":
                # zig's compilation cache does not replay analyzer warnings on
                # cache hits — a second analyze run would report nothing. Each
                # run gets a throwaway cache so findings are always emitted.
                environment = (
                    toolchain.environment.copy()
                    if toolchain.environment is not None
                    else os.environ.copy()
                )
                environment["ZIG_GLOBAL_CACHE_DIR"] = str(
                    zig_cache_dir or object_dir or cwd
                )
                environment["ZIG_LOCAL_CACHE_DIR"] = str(
                    zig_cache_dir or object_dir or cwd
                )
            try:
                completed = _run(command, cwd, environment)
            except OSError as exc:
                return None, str(exc), [], "", ""
            stderr = completed.stderr or ""
            returncode = completed.returncode
            if toolchain.name == "zig":
                # zig exits nonzero on every analysis because its driver tries
                # to link the analyzer's plist output as if it were an object.
                # Strip exactly that noise — the ld.lld error line, its >>>
                # context lines, and the -c-unused warning — then recompute
                # success from what remains: analysis findings are warnings,
                # genuine compile errors still surface as error diagnostics.
                kept = []
                for line in stderr.splitlines():
                    if line.startswith("ld.lld: error:"):
                        continue
                    if line.startswith(">>>"):
                        continue
                    if "argument unused during compilation" in line:
                        continue
                    kept.append(line)
                stderr = "\n".join(kept) + ("\n" if kept else "")
                has_compile_error = any(
                    ": error:" in line for line in stderr.splitlines()
                )
                returncode = 1 if has_compile_error else 0
                completed = subprocess.CompletedProcess(
                    completed.args, returncode, completed.stdout, stderr
                )
            result = _completed_result(completed, command, source, toolchain)
            return result, None, result.diagnostics, result.stdout, stderr

        workers = jobs or min(len(files), os.cpu_count() or 1)
        if workers > 1 and len(files) > 1:
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
                total = len(files)
                done = [0]
                indexed = {}
                future_to_index = {
                    executor.submit(analyze_one, source): index
                    for index, source in enumerate(files)
                }
                for future in concurrent.futures.as_completed(future_to_index):
                    index = future_to_index[future]
                    indexed[index] = future.result()
                    done[0] += 1
                    if progress is not None:
                        progress(done[0], total, files[index])
                results = [indexed[index] for index in range(len(files))]
        else:
            total = len(files)
            results = []
            for done_count, source in enumerate(files, start=1):
                results.append(analyze_one(source))
                if progress is not None:
                    progress(done_count, total, source)
    finally:
        if object_dir is not None:
            shutil.rmtree(object_dir, ignore_errors=True)
        if zig_cache_dir is not None:
            shutil.rmtree(zig_cache_dir, ignore_errors=True)

    diagnostics = []
    stdout_parts = []
    stderr_parts = []
    commands = []
    errors = []
    findings = []
    compile_failed = False
    for result, error, result_diagnostics, stdout, stderr in results:
        diagnostics.extend(result_diagnostics)
        stdout_parts.append(stdout)
        stderr_parts.append(stderr)
        if error:
            errors.append(error)
            compile_failed = True
        elif result is not None:
            commands.append(list(result.command))
            findings.extend(_analyzer_findings(stderr, toolchain.name))
            if not result.success:
                compile_failed = True
    success = not compile_failed and not findings
    error_text = "; ".join(errors) if errors else None
    if error_text is None and findings:
        error_text = f"static analysis found {len(findings)} issue(s)"
    return BuildResult(
        success,
        commands[-1] if commands else [],
        None,
        diagnostics,
        "".join(stdout_parts),
        "".join(stderr_parts),
        toolchain,
        error_text,
        commands,
    )


def build(
    files: Sequence[Path],
    output: Path,
    toolchain: Toolchain,
    flags: Optional[Sequence[str]] = None,
    target: Optional[str] = None,
    std: Optional[str] = None,
    c_std: Optional[str] = None,
    cpp_std: Optional[str] = None,
    use_ninja: Optional[bool] = None,
    artifact: str = "exe",
    cwd: Optional[Path] = None,
    link_flags: Optional[Sequence[str]] = None,
    jobs: Optional[int] = None,
    dry_run: bool = False,
    object_cache: bool = False,
    progress=None,
    build_tag: Optional[str] = None,
    generate: Optional[Sequence[Dict]] = None,
    unity: int = 0,
    per_file_flags: Optional[Dict] = None,
    pch: Optional[Path] = None,
    cpp_override: Optional[bool] = None,
) -> BuildResult:
    files = [Path(file).resolve() for file in files]
    output = Path(output).resolve()
    generated_outputs = {
        Path(entry["output"]).resolve() for entry in (generate or [])
    }
    missing = [
        str(path)
        for path in files
        if not path.is_file() and path not in generated_outputs
    ]
    if missing:
        return _error("source file not found: " + ", ".join(missing), output, toolchain)
    unsupported = [
        str(path)
        for path in files
        if path.suffix.lower() not in SOURCE_SUFFIXES and path.suffix != ".C"
    ]
    if unsupported:
        return _error(
            "unsupported source file type: " + ", ".join(unsupported), output, toolchain
        )

    cpp = any(is_cpp_file(path) for path in files)
    if cpp_override is not None:
        # cmake's linker-language truth: the driver is the highest-preference
        # language among the target's own sources AND every static library it
        # links. the caller knows the sibling graph; this function only sees
        # its own translation units, so the composition answer rides in.
        cpp = cpp_override
    if not dry_run:
        output.parent.mkdir(parents=True, exist_ok=True)
    cwd = Path.cwd() if cwd is None else Path(cwd)
    flags = normalize_search_path_flags(list(flags or []), cwd)
    link_flags = normalize_search_path_flags(list(link_flags or []), cwd)

    ninja_available = find_ninja() is not None
    if unity and not (use_ninja or (use_ninja is None and not dry_run and ninja_available)):
        return _error(
            "unity builds require ninja — the fallback driver compiles files one by one by design",
            output,
            toolchain,
        )
    if pch is not None and not (use_ninja or (use_ninja is None and not dry_run and ninja_available)):
        return _error(
            "precompiled headers require ninja — the fallback driver compiles files one by one by design",
            output,
            toolchain,
        )
    if use_ninja or (use_ninja is None and not dry_run and ninja_available):
        return _build_with_ninja(
            files,
            output,
            toolchain,
            flags,
            target,
            std,
            cpp,
            c_std,
            cpp_std,
            artifact,
            link_flags,
            jobs,
            object_cache,
            progress=progress,
            build_tag=build_tag,
            generate=generate,
            unity=unity,
            per_file_flags=per_file_flags,
            pch=pch,
        )

    for entry in (generate or []):
        gen_output = Path(entry["output"]).resolve()
        if gen_output.is_file() and all(
            not Path(dep).is_file() or gen_output.stat().st_mtime >= Path(dep).stat().st_mtime
            for dep in entry.get("inputs", [])
        ):
            continue
        gen_output.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            entry["command"], shell=True, cwd=str(entry.get("cwd", output.parent)), capture_output=True, text=True
        )
        if proc.returncode != 0:
            return _error(
                "generation failed for " + gen_output.name + ": " + (proc.stderr or proc.stdout).strip(),
                output,
                toolchain,
            )
    if artifact not in {"exe", "object", "static", "shared", "asm", "preprocess"}:
        return _error(
            "artifact must be one of: exe, object, static, shared, asm, preprocess",
            output,
            toolchain,
        )
    # meson truth: generator-produced object files ride the link-flags
    # channel into static archives legitimately (vpx's nasm simd layer is
    # exactly this shape) — only actual linker FLAGS are meaningless for a
    # non-linking artifact.
    if artifact in {"object", "static", "asm", "preprocess"} and link_flags:
        non_object_flags = [
            flag for flag in link_flags
            if not (isinstance(flag, str) and flag.endswith((".o", ".obj")))
        ]
        if artifact != "static" or non_object_flags:
            return _error(
                "linker flags cannot be used when building object, static, assembly, or preprocessed artifacts",
                output,
                toolchain,
            )
    if artifact in {"object", "static", "shared", "asm", "preprocess"}:
        object_suffix = object_file_suffix(target)
        compile_flags = list(flags)
        if (
            artifact == "shared"
            and toolchain.name != "msvc"
            and "-fPIC" not in compile_flags
        ):
            compile_flags.append("-fPIC")
        if artifact in {"object", "asm", "preprocess"}:
            if len(files) == 1:
                object_files = [output]
                artifact_output = output
            else:
                if output.suffix.lower() in {".o", ".obj"}:
                    return _error(
                        "multi-source object output must be a directory",
                        output,
                        toolchain,
                    )
                suffix = (
                    ".s"
                    if artifact == "asm"
                    else ".i"
                    if artifact == "preprocess"
                    else object_suffix
                )
                object_files = [
                    output / f"{index}-{source.stem}{suffix}"
                    for index, source in enumerate(files)
                ]
                artifact_output = output
            compile_cwd = cwd
            persistent_objects = object_files
            temporary = None
        else:
            temporary = tempfile.TemporaryDirectory(prefix="clap-objects-")
            object_root = Path(temporary.name)
            persistent_objects = [
                object_root / f"{index}-{source.stem}{object_suffix}"
                for index, source in enumerate(files)
            ]
            object_files = persistent_objects
            artifact_output = output
            compile_cwd = cwd
        (
            objects,
            failure,
            commands,
            object_stdout,
            object_stderr,
            object_diagnostics,
        ) = _compile_objects(
            files,
            object_files,
            toolchain,
            compile_flags,
            target,
            std,
            c_std,
            cpp_std,
            compile_cwd,
            jobs,
            dry_run,
            artifact == "asm",
            artifact == "preprocess",
            progress=progress,
            per_file_flags=per_file_flags,
        )
        if failure:
            if temporary:
                temporary.cleanup()
            return failure
        if artifact in {"object", "asm", "preprocess"}:
            if temporary:
                temporary.cleanup()
            return BuildResult(
                True,
                commands[-1] if commands else [],
                artifact_output,
                object_diagnostics,
                object_stdout,
                object_stderr,
                toolchain,
                commands=commands,
            )
        try:
            if artifact == "static":
                # meson truth: a static archive swallows every object the
                # target carries — generator-produced .o link inputs (vpx
                # assembles its simd layer through nasm exactly so) ride the
                # link flags channel, and an archive that ignores them ships
                # the library without a single simd symbol inside.
                extra_objects = [
                    flag for flag in (link_flags or [])
                    if isinstance(flag, str)
                    and flag.endswith((".o", ".obj"))
                    and Path(flag).exists()
                ]
                command = _archive_command([*(objects or []), *extra_objects], output, toolchain)
            else:
                command = _shared_link_command(
                    objects or [], output, cpp, toolchain, [*flags, *link_flags], target
                )
        except ValueError as exc:
            if temporary:
                temporary.cleanup()
            return _error(str(exc), output, toolchain)
        try:
            completed = _run(command, cwd, toolchain.environment, dry_run)
        except OSError as exc:
            if temporary:
                temporary.cleanup()
            return _error(str(exc), output, toolchain)
        result = _completed_result(completed, command, output, toolchain)
        result.diagnostics = object_diagnostics + result.diagnostics
        result.stdout = object_stdout + result.stdout
        result.stderr = object_stderr + result.stderr
        result.commands = commands + result.commands
        if temporary:
            temporary.cleanup()
        return result

    if len(files) > 1:
        object_suffix = object_file_suffix(target)
        with tempfile.TemporaryDirectory(prefix="clap-objects-") as temporary:
            object_files = [
                Path(temporary) / f"{index}-{source.stem}{object_suffix}"
                for index, source in enumerate(files)
            ]
            (
                objects,
                failure,
                _commands,
                object_stdout,
                object_stderr,
                object_diagnostics,
            ) = _compile_objects(
                files,
                object_files,
                toolchain,
                flags,
                target,
                std,
                c_std,
                cpp_std,
                cwd,
                jobs,
                dry_run,
                progress=progress,
            )
            if failure:
                failure.output = output
                return failure
            try:
                command = _link_command(
                    objects or [], output, cpp, toolchain, [*flags, *link_flags], target
                )
            except ValueError as exc:
                return _error(str(exc), output, toolchain)
            try:
                completed = _run(command, cwd, toolchain.environment, dry_run)
            except OSError as exc:
                return _error(str(exc), output, toolchain)
            result = _completed_result(completed, command, output, toolchain)
            result.diagnostics = object_diagnostics + result.diagnostics
            result.stdout = object_stdout + result.stdout
            result.stderr = object_stderr + result.stderr
            result.commands = _commands + result.commands
            return result

    try:
        command = _base_command(toolchain, cpp, target)
    except ValueError as exc:
        return _error(str(exc), output, toolchain)
    if toolchain.name == "msvc":
        command.extend(
            [
                *map(str, files),
                f"/Fe:{output}",
                *_std_flag(toolchain, language_standard(std, c_std, cpp_std, cpp)),
                *flags,
                *link_flags,
            ]
        )
    else:
        command.extend(
            [
                *_std_flag(toolchain, language_standard(std, c_std, cpp_std, cpp)),
                *map(str, files),
                "-o",
                str(output),
                *flags,
                *link_flags,
            ]
        )

    try:
        completed = _run(command, cwd, toolchain.environment, dry_run)
    except OSError as exc:
        return _error(str(exc), output, toolchain)
    return _completed_result(completed, command, output, toolchain)
