import os
import shutil
import subprocess
import json
import platform
import tempfile
import urllib.request
import urllib.error
import zipfile
import tarfile
from pathlib import Path
from typing import Iterable, Optional

from .models import Toolchain

_ZIG_INDEX = "https://ziglang.org/download/index.json"
_CACHE = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache")) / "CLAP" / "toolchains"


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


def _platform_key() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()
    arch = "x86_64" if machine in {"amd64", "x86_64"} else "aarch64"
    if system == "windows":
        return f"{arch}-windows"
    if system == "darwin":
        return f"{arch}-macos"
    return f"{arch}-linux"


def _cached_zig() -> Optional[str]:
    candidates = list(_CACHE.glob("**/zig.exe" if os.name == "nt" else "**/zig"))
    return str(candidates[0]) if candidates else None


def _download_zig() -> str:
    """Download the self-contained Zig toolchain once per user account."""
    target = _platform_key()
    with urllib.request.urlopen(_ZIG_INDEX, timeout=20) as response:
        releases = json.load(response)
    version = releases.get("master", {}).get(target)
    if not version:
        raise RuntimeError(f"CLAP has no automatic toolchain for {target}")
    url = version["tarball"]
    archive_name = url.rsplit("/", 1)[-1]
    destination = _CACHE / archive_name.removesuffix(".zip").removesuffix(".tar.xz")
    executable = destination / ("zig.exe" if os.name == "nt" else "zig")
    if executable.exists():
        return str(executable)

    _CACHE.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix="clap-zig-", suffix=".archive", delete=False) as temporary:
        archive_path = Path(temporary.name)
    try:
        urllib.request.urlretrieve(url, archive_path)
        destination.mkdir(parents=True, exist_ok=True)
        if archive_name.endswith(".zip"):
            with zipfile.ZipFile(archive_path) as archive:
                archive.extractall(destination)
        else:
            with tarfile.open(archive_path, "r:xz") as archive:
                archive.extractall(destination)
        nested = next(destination.glob("zig-*/"), None)
        if nested:
            executable = nested / executable.name
        if not executable.exists():
            raise RuntimeError("Downloaded Zig archive does not contain its executable")
        return str(executable)
    finally:
        archive_path.unlink(missing_ok=True)


def discover(preferred: Optional[str] = None, allow_download: bool = True) -> Optional[Toolchain]:
    """Find a compiler, bootstrapping a private Zig toolchain when needed."""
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
            return Toolchain("msvc", cl, version=_msvc_version(cl))
    cached = _cached_zig()
    if cached:
        return Toolchain("zig", cached, version=_version(cached))
    if allow_download:
        try:
            downloaded = _download_zig()
            return Toolchain("zig", downloaded, version=_version(downloaded))
        except (OSError, RuntimeError, ValueError, urllib.error.URLError):
            return None
    return None


def _msvc_version(executable: str) -> str:
    try:
        completed = subprocess.run([executable], capture_output=True, text=True,
                                   timeout=5, check=False)
        text = (completed.stdout or completed.stderr).splitlines()
        return text[0].strip() if text else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"
