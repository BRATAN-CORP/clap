import json
import os
import platform
import shutil
import subprocess
import tempfile
import urllib.request
import urllib.error
import zipfile
import tarfile
from pathlib import Path
from typing import List, Optional, Sequence

from .diagnostics import parse
from .models import BuildResult, Toolchain
from .toolchains import _CACHE

_CMAKE_API = "https://api.github.com/repos/Kitware/CMake/releases/latest"
_NINJA_API = "https://api.github.com/repos/ninja-build/ninja/releases/latest"


def _asset_suffix() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()
    arch = "x86_64" if machine in {"amd64", "x86_64"} else "aarch64"
    if system == "windows":
        return "windows-x86_64.zip" if arch == "x86_64" else "windows-arm64.zip"
    if system == "darwin":
        return "macos-universal.tar.gz"
    return "linux-x86_64.tar.gz" if arch == "x86_64" else "linux-aarch64.tar.gz"


def _download_latest(api_url: str, suffix: str, directory: Path, executable: str) -> str:
    with urllib.request.urlopen(api_url, timeout=20) as response:
        release = json.load(response)
    asset = next((item for item in release["assets"] if item["name"].endswith(suffix)), None)
    if not asset:
        raise RuntimeError(f"No downloadable tool found for {suffix}")
    archive_name = asset["name"]
    install = directory / archive_name.rsplit(".", 2)[0]
    executable_path = next(install.glob(f"**/{executable}"), None) if install.exists() else None
    if executable_path:
        return str(executable_path)

    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix="clap-tool-", suffix=".archive", delete=False) as temporary:
        archive_path = Path(temporary.name)
    try:
        urllib.request.urlretrieve(asset["browser_download_url"], archive_path)
        install.mkdir(parents=True, exist_ok=True)
        if archive_name.endswith(".zip"):
            with zipfile.ZipFile(archive_path) as archive:
                archive.extractall(install)
        else:
            with tarfile.open(archive_path, "r:gz") as archive:
                archive.extractall(install)
        executable_path = next(install.glob(f"**/{executable}"), None)
        if not executable_path:
            raise RuntimeError(f"Downloaded archive does not contain {executable}")
        return str(executable_path)
    finally:
        archive_path.unlink(missing_ok=True)


def find_cmake(allow_download: bool = True) -> Optional[str]:
    existing = shutil.which("cmake")
    if existing:
        return existing
    if not allow_download:
        return None
    try:
        executable = "cmake.exe" if os.name == "nt" else "cmake"
        return _download_latest(_CMAKE_API, _asset_suffix(), _CACHE / "cmake", executable)
    except (OSError, RuntimeError, ValueError, urllib.error.URLError):
        return None


def find_ninja(allow_download: bool = True) -> Optional[str]:
    existing = shutil.which("ninja")
    if existing:
        return existing
    if not allow_download:
        return None
    try:
        executable = "ninja.exe" if os.name == "nt" else "ninja"
        suffix = "ninja-win.zip" if os.name == "nt" else "ninja-linux.zip"
        return _download_latest(_NINJA_API, suffix, _CACHE / "ninja", executable)
    except (OSError, RuntimeError, ValueError, urllib.error.URLError):
        return None


def build_cmake(source: Path, build_dir: Path, compiler: Toolchain,
                allow_download: bool = True, cmake_args: Optional[Sequence[str]] = None,
                target: Optional[str] = None) -> BuildResult:
    cmake = find_cmake(allow_download)
    ninja = find_ninja(allow_download)
    if not cmake or not ninja:
        message = "CLAP could not provision CMake and Ninja. Check internet access or remove --offline."
        return BuildResult(False, diagnostics=parse("error: " + message), toolchain=compiler)

    build_dir = build_dir.resolve()
    build_dir.mkdir(parents=True, exist_ok=True)
    configure = [cmake, "-S", str(source.resolve()), "-B", str(build_dir), "-G", "Ninja"]
    configure.append(f"-DCMAKE_MAKE_PROGRAM={ninja}")
    if compiler.name == "zig":
        configure.extend([
            f"-DCMAKE_C_COMPILER={compiler.compiler}",
            "-DCMAKE_C_COMPILER_ARG1=cc",
            f"-DCMAKE_CXX_COMPILER={compiler.compiler}",
            "-DCMAKE_CXX_COMPILER_ARG1=c++",
        ])
    configure.extend(cmake_args or [])
    build = [cmake, "--build", str(build_dir)]
    if target:
        build.extend(["--target", target])
    commands = [configure, build]
    stdout_parts: List[str] = []
    stderr_parts: List[str] = []
    for command in commands:
        try:
            completed = subprocess.run(command, capture_output=True, text=True,
                                       cwd=str(source.resolve()), check=False)
        except OSError as exc:
            return BuildResult(False, command, build_dir, parse("error: " + str(exc)), toolchain=compiler)
        stdout_parts.append(completed.stdout or "")
        stderr_parts.append(completed.stderr or "")
        if completed.returncode != 0:
            diagnostics = parse((completed.stderr or "") + (completed.stdout or ""))
            return BuildResult(False, command, build_dir, diagnostics,
                               "\n".join(stdout_parts), "\n".join(stderr_parts), compiler)
    return BuildResult(True, build, build_dir, parse("\n".join(stderr_parts)),
                       "\n".join(stdout_parts), "\n".join(stderr_parts), compiler)
