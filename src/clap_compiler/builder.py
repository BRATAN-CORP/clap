import os
import subprocess
from pathlib import Path
from typing import List, Optional, Sequence

from .diagnostics import parse
from .models import BuildResult, Toolchain


def _is_cpp(files: Sequence[Path]) -> bool:
    return any(path.suffix.lower() in {".cc", ".cpp", ".cxx", ".c++"} for path in files)


def build(files: Sequence[Path], output: Path, toolchain: Toolchain,
          flags: Optional[Sequence[str]] = None) -> BuildResult:
    files = [Path(file) for file in files]
    missing = [str(path) for path in files if not path.is_file()]
    if missing:
        return BuildResult(False, diagnostics=parse("error: source file not found: " + ", ".join(missing)), toolchain=toolchain)

    flags = list(flags or [])
    if toolchain.name == "msvc":
        command = [toolchain.compiler, "/nologo", *map(str, files), f"/Fe:{output}", *flags]
    elif toolchain.name == "zig":
        driver = "c++" if _is_cpp(files) else "cc"
        command = [toolchain.compiler, driver, *map(str, files), "-o", str(output), *flags]
    else:
        compiler = toolchain.compiler
        if not _is_cpp(files) and Path(compiler).name.lower().replace(".exe", "") in {"g++", "clang++"}:
            sibling = Path(compiler).with_name(Path(compiler).name.replace("++", ""))
            compiler = str(sibling) if sibling.exists() else compiler
        command = [compiler, *map(str, files), "-o", str(output), *flags]

    try:
        completed = subprocess.run(command, capture_output=True, text=True,
                                   cwd=str(Path.cwd()), check=False)
    except OSError as exc:
        return BuildResult(False, command, output, [parse("error: " + str(exc))[0]], toolchain=toolchain)

    diagnostics = parse((completed.stderr or "") + (completed.stdout or ""))
    return BuildResult(completed.returncode == 0, command, output, diagnostics,
                       completed.stdout, completed.stderr, toolchain)
