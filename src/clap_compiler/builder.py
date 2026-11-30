import os
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional, Sequence

from .diagnostics import parse
from .models import BuildResult, Diagnostic, Toolchain
from .toolchains import toolchain_for_language

C_SUFFIXES = {".c"}
CPP_SUFFIXES = {".cc", ".cpp", ".cxx", ".c++"}
SOURCE_SUFFIXES = C_SUFFIXES | CPP_SUFFIXES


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
    command: Sequence[str], cwd: Path, environment: Optional[dict] = None
) -> subprocess.CompletedProcess:
    return subprocess.run(
        list(command),
        capture_output=True,
        text=True,
        cwd=str(cwd),
        check=False,
        env=environment,
    )


def _completed_result(
    completed: subprocess.CompletedProcess,
    command: Sequence[str],
    output: Path,
    toolchain: Toolchain,
) -> BuildResult:
    stderr = completed.stderr or ""
    stdout = completed.stdout or ""
    diagnostics = parse(stderr + ("\n" if stderr and stdout else "") + stdout)
    return BuildResult(
        completed.returncode == 0,
        list(command),
        output,
        diagnostics,
        stdout,
        stderr,
        toolchain,
    )


def _compile_object(
    source: Path,
    object_file: Path,
    cpp: bool,
    toolchain: Toolchain,
    flags: Sequence[str],
    target: Optional[str],
    std: Optional[str],
    cwd: Path,
) -> Optional[BuildResult]:
    try:
        command = _base_command(toolchain, cpp, target)
    except ValueError as exc:
        return _error(str(exc), object_file, toolchain)
    if toolchain.name == "msvc":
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
        completed = _run(command, cwd, toolchain.environment)
    except OSError as exc:
        return _error(str(exc), object_file, toolchain)
    return _completed_result(completed, command, object_file, toolchain)


def build(
    files: Sequence[Path],
    output: Path,
    toolchain: Toolchain,
    flags: Optional[Sequence[str]] = None,
    target: Optional[str] = None,
    std: Optional[str] = None,
) -> BuildResult:
    files = [Path(file).resolve() for file in files]
    output = Path(output).resolve()
    missing = [str(path) for path in files if not path.is_file()]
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

    flags = list(flags or [])
    cpp = any(is_cpp_file(path) for path in files)
    mixed = cpp and any(is_c_file(path) for path in files)
    output.parent.mkdir(parents=True, exist_ok=True)
    cwd = Path.cwd()

    if mixed and toolchain.name != "msvc":
        object_suffix = ".obj" if os.name == "nt" else ".o"
        diagnostics = []
        stdout_parts = []
        stderr_parts = []
        with tempfile.TemporaryDirectory(prefix="clap-objects-") as temporary:
            objects = []
            for index, source in enumerate(files):
                object_file = Path(temporary) / f"{index}-{source.stem}{object_suffix}"
                compiled = _compile_object(
                    source,
                    object_file,
                    is_cpp_file(source),
                    toolchain,
                    flags,
                    target,
                    std,
                    cwd,
                )
                diagnostics.extend(compiled.diagnostics)
                stdout_parts.append(compiled.stdout)
                stderr_parts.append(compiled.stderr)
                if not compiled.success:
                    return BuildResult(
                        False,
                        compiled.command,
                        output,
                        diagnostics,
                        "".join(stdout_parts),
                        "".join(stderr_parts),
                        toolchain,
                        compiled.error,
                    )
                objects.append(object_file)
            try:
                command = _base_command(toolchain, True, target)
            except ValueError as exc:
                return _error(str(exc), output, toolchain)
            command.extend([*map(str, objects), "-o", str(output), *flags])
            try:
                completed = _run(command, cwd, toolchain.environment)
            except OSError as exc:
                return _error(str(exc), output, toolchain)
            result = _completed_result(completed, command, output, toolchain)
            result.diagnostics = diagnostics + result.diagnostics
            result.stdout = "".join(stdout_parts) + result.stdout
            result.stderr = "".join(stderr_parts) + result.stderr
            return result

    try:
        command = _base_command(toolchain, cpp, target)
    except ValueError as exc:
        return _error(str(exc), output, toolchain)
    if toolchain.name == "msvc":
        command.extend(
            [*map(str, files), f"/Fe:{output}", *_std_flag(toolchain, std), *flags]
        )
    else:
        command.extend(
            [*_std_flag(toolchain, std), *map(str, files), "-o", str(output), *flags]
        )

    try:
        completed = _run(command, cwd, toolchain.environment)
    except OSError as exc:
        return _error(str(exc), output, toolchain)
    return _completed_result(completed, command, output, toolchain)
