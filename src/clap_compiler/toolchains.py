import os
import shutil
import subprocess
from pathlib import Path
from typing import Iterable, Optional

from .models import Toolchain


def _version(executable: str) -> str:
    try:
        completed = subprocess.run(
            [executable, "--version"], capture_output=True, text=True,
            timeout=5, check=False,
        )
        text = (completed.stdout or completed.stderr).splitlines()
        return text[0].strip() if text else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _find(names: Iterable[str]) -> Optional[str]:
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    return None


def discover(preferred: Optional[str] = None) -> Optional[Toolchain]:
    """Find a usable compiler without requiring a shell or an IDE."""
    candidates = [preferred] if preferred else []
    candidates.extend(["clang++", "g++", "c++", "zig"])

    for candidate in candidates:
        if not candidate:
            continue
        executable = shutil.which(candidate)
        if not executable:
            continue
        name = Path(executable).name.lower()
        if name in {"cl", "cl.exe"}:
            return Toolchain("msvc", executable, version=_msvc_version(executable))
        if name == "zig":
            return Toolchain("zig", executable, version=_version(executable))
        return Toolchain("clang" if "clang" in name else "gcc", executable,
                         version=_version(executable))

    if os.name == "nt":
        cl = _find(["cl.exe", "cl"])
        if cl:
            return Toolchain("msvc", cl, version=_version(cl))
    return None


def _msvc_version(executable: str) -> str:
    try:
        completed = subprocess.run([executable], capture_output=True, text=True,
                                   timeout=5, check=False)
        text = (completed.stdout or completed.stderr).splitlines()
        return text[0].strip() if text else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"
