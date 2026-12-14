import hashlib
import time
from contextlib import contextmanager
import os
import platform
import shutil
import stat
import sys
import subprocess
import tempfile
from pathlib import Path
from typing import Iterable, Optional, Tuple

from .cache_paths import cache_root
from .models import Toolchain

ZIG_VERSION = "0.17.1"

ZIG_ARTIFACTS = {
    "x86_64-windows": (
        "https://ziglang.org/download/0.17.1/zig-x86_64-windows-0.17.1.zip",
        "b03f477a1943673e02aca0f570e8030dffd536ce1f45cbc4d3326ec31159562e",
        100343666,
    ),
    "aarch64-windows": (
        "https://ziglang.org/download/0.17.1/zig-aarch64-windows-0.17.1.zip",
        "4789895bdb1e312a2ea73b2a7c0a0cc8d2ab62ba6976e834a7c54cf443377c15",
        96063469,
    ),
    "x86_64-linux": (
        "https://ziglang.org/download/0.17.1/zig-x86_64-linux-0.17.1.tar.xz",
        "3581863e3cbcfd0fce0efc682ce7e9e93da96668a977791d356a26d2a7e9b17a",
        57411036,
    ),
    "aarch64-linux": (
        "https://ziglang.org/download/0.17.1/zig-aarch64-linux-0.17.1.tar.xz",
        "a1546d5646eb184437918d6635ca6b762a0e889eac09cef720ee7a1ed3fe7795",
        52977364,
    ),
    "x86_64-macos": (
        "https://ziglang.org/download/0.17.1/zig-x86_64-macos-0.17.1.tar.xz",
        "9af07b20319fbd0c92ee46ad23e81d6a782b1aaea2cfb8dcbff35f1d2c7ddbb7",
        59496824,
    ),
    "aarch64-macos": (
        "https://ziglang.org/download/0.17.1/zig-aarch64-macos-0.17.1.tar.xz",
        "75f1bc7a1e9852f17ec9a0c1895f767c4ec56d46bc8a834920eece1d0359dd8d",
        54001240,
    ),
}


class ToolchainError(RuntimeError):
    pass


def platform_key(system: Optional[str] = None, machine: Optional[str] = None) -> str:
    system_name = (system or platform.system()).lower()
    machine_name = (machine or platform.machine()).lower()
    if machine_name in {"amd64", "x86_64"}:
        arch = "x86_64"
    elif machine_name in {"arm64", "aarch64"}:
        arch = "aarch64"
    else:
        raise ToolchainError(f"unsupported processor architecture: {machine_name}")
    if system_name == "windows":
        return f"{arch}-windows"
    if system_name == "darwin":
        return f"{arch}-macos"
    if system_name == "linux":
        return f"{arch}-linux"
    raise ToolchainError(f"unsupported operating system: {system_name}")


def _toolchain_directory(key: Optional[str] = None) -> Path:
    return cache_root() / "toolchains" / ZIG_VERSION / (key or platform_key())


def _zig_executable(directory: Path) -> Path:
    return directory / ("zig.exe" if os.name == "nt" else "zig")


def _complete_marker(directory: Path) -> Path:
    return directory / ".clap-complete"


def cached_zig() -> Optional[str]:
    directory = _toolchain_directory()
    executable = _zig_executable(directory)
    marker = _complete_marker(directory)
    artifact = ZIG_ARTIFACTS.get(platform_key())
    if not artifact or not executable.is_file() or not marker.is_file():
        return None
    if marker.read_text(encoding="utf-8").strip() != artifact[1]:
        return None
    if _version(str(executable), "zig") != ZIG_VERSION:
        return None
    return str(executable)


def _download_archive(
    url: str, destination: Path, expected_sha256: str, expected_size: int
) -> None:
    import urllib.request

    digest = hashlib.sha256()
    size = 0
    request = urllib.request.Request(
        url, headers={"User-Agent": f"clap-compiler/{ZIG_VERSION}"}
    )
    # A full read can take tens of seconds on a slow link. Report the first
    # 64 KiB, then cap terminal repaints and keep logs to quarter milestones.
    interactive = sys.stderr.isatty()
    mib = 1024 * 1024
    total_mib = expected_size / mib
    next_mark = 0
    last_paint = None
    try:
        with (
            urllib.request.urlopen(request, timeout=30) as response,
            destination.open("wb") as output,
        ):
            while chunk := response.read(64 * 1024):
                output.write(chunk)
                digest.update(chunk)
                size += len(chunk)
                if size >= expected_size:
                    continue
                percent = size * 100 // expected_size
                label = f"{percent}%" if percent else "<1%"
                if interactive:
                    now = time.monotonic()
                    if last_paint is None or now - last_paint >= 0.25:
                        # Return to column zero for any concurrent heartbeat.
                        sys.stderr.write(
                            f"\rdownloading zig — {size / mib:.1f}/{total_mib:.1f} MiB ({label:>3})\r"
                        )
                        sys.stderr.flush()
                        last_paint = now
                elif percent >= next_mark:
                    print(
                        f"downloading zig — {label} of {total_mib:.1f} MiB",
                        file=sys.stderr,
                    )
                    next_mark = (percent // 25 + 1) * 25
    finally:
        if last_paint is not None:
            sys.stderr.write("\r" + " " * 60 + "\r")
            sys.stderr.flush()
    if size != expected_size:
        raise ToolchainError(
            f"downloaded Zig archive has size {size}, expected {expected_size}"
        )
    actual = digest.hexdigest()
    if actual != expected_sha256:
        raise ToolchainError(
            f"downloaded Zig archive has sha256 {actual}, expected {expected_sha256}"
        )
    if not interactive:
        print(f"downloading zig — 100% of {total_mib:.1f} MiB", file=sys.stderr)


def _ensure_inside(base: Path, target: Path) -> None:
    base_resolved = str(base.resolve())
    target_resolved = str(target.resolve(strict=False))
    if os.path.commonpath([base_resolved, target_resolved]) != base_resolved:
        raise ToolchainError(f"archive member escapes extraction directory: {target}")


def _safe_extract_zip(archive_path: Path, destination: Path) -> None:
    import zipfile

    with zipfile.ZipFile(archive_path) as archive:
        for member in archive.infolist():
            _ensure_inside(destination, destination / member.filename)
            mode = member.external_attr >> 16
            if mode and not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                raise ToolchainError(
                    f"archive member type is not supported: {member.filename}"
                )
        archive.extractall(destination)


def _safe_extract_tar(archive_path: Path, destination: Path) -> None:
    import tarfile

    with tarfile.open(archive_path, "r:xz") as archive:
        for member in archive.getmembers():
            member_path = destination / member.name
            _ensure_inside(destination, member_path)
            if member.issym() or member.islnk():
                raise ToolchainError(f"archive links are not supported: {member.name}")
            if not (member.isfile() or member.isdir()):
                raise ToolchainError(
                    f"archive member type is not supported: {member.name}"
                )
        archive.extractall(destination)


def _verified_cached(directory: Path) -> Optional[str]:
    executable = _zig_executable(directory)
    marker = _complete_marker(directory)
    artifact = ZIG_ARTIFACTS.get(platform_key())
    if not artifact or not executable.is_file() or not marker.is_file():
        return None
    if marker.read_text(encoding="utf-8").strip() != artifact[1]:
        return None
    if _version(str(executable), "zig") != ZIG_VERSION:
        return None
    return str(executable)


@contextmanager
def _cache_lock(parent: Path):
    parent.mkdir(parents=True, exist_ok=True)
    lock_path = parent / "zig-bootstrap.lock"
    with lock_path.open("a+b") as lock_file:
        if os.name == "nt":
            import msvcrt

            lock_file.seek(0, os.SEEK_END)
            if lock_file.tell() == 0:
                lock_file.write(b"\0")
                lock_file.flush()
            lock_file.seek(0)
            while True:
                try:
                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.05)
            try:
                yield
            finally:
                lock_file.seek(0)
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def download_zig() -> str:
    key = platform_key()
    artifact = ZIG_ARTIFACTS.get(key)
    if not artifact:
        raise ToolchainError(f"CLAP has no automatic Zig toolchain for {key}")
    url, expected_sha256, expected_size = artifact
    directory = _toolchain_directory(key)
    cached = _verified_cached(directory)
    if cached and _complete_marker(directory).is_file():
        return cached

    parent = directory.parent
    parent.mkdir(parents=True, exist_ok=True)
    with _cache_lock(parent):
        cached = _verified_cached(directory)
        if cached and _complete_marker(directory).is_file():
            return cached
        with tempfile.TemporaryDirectory(
            prefix="clap-download-", dir=str(parent)
        ) as temporary:
            archive_path = Path(temporary) / (
                "zig.zip" if url.endswith(".zip") else "zig.tar.xz"
            )
            try:
                _download_archive(url, archive_path, expected_sha256, expected_size)
            except OSError as exc:
                raise ToolchainError(
                    f"could not download Zig toolchain: {exc}"
                ) from exc

            extract_parent = Path(
                tempfile.mkdtemp(prefix="clap-extract-", dir=str(parent))
            )
            try:
                if archive_path.suffix == ".zip":
                    _safe_extract_zip(archive_path, extract_parent)
                else:
                    _safe_extract_tar(archive_path, extract_parent)
                roots = list(extract_parent.iterdir())
                if len(roots) != 1 or not roots[0].is_dir():
                    raise ToolchainError(
                        "Zig archive has an unexpected directory layout"
                    )
                extracted = roots[0]
                if not _zig_executable(extracted).is_file():
                    raise ToolchainError(
                        "downloaded Zig archive does not contain its executable"
                    )
                _complete_marker(extracted).write_text(
                    expected_sha256, encoding="utf-8"
                )
                if directory.exists():
                    shutil.rmtree(directory)
                os.replace(str(extracted), str(directory))
            finally:
                shutil.rmtree(extract_parent, ignore_errors=True)
    return str(_zig_executable(directory))


def _run_version(command: Iterable[str], environment: Optional[dict] = None) -> str:
    try:
        completed = subprocess.run(
            list(command),
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            timeout=5,
            check=False,
            env=environment,
        )
        lines = (completed.stdout or completed.stderr).splitlines()
        return lines[0].strip() if lines else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _version(executable: str, family: str, environment: Optional[dict] = None) -> str:
    if family == "zig":
        return _run_version([executable, "version"], environment)
    if family == "msvc":
        return _run_version([executable], environment)
    return _run_version([executable, "--version"], environment)


def _classify(executable: str) -> str:
    name = Path(executable).name.lower().replace(".exe", "")
    if name == "zig":
        return "zig"
    if name == "cl":
        return "msvc"
    if "clang" in name:
        return "clang"
    if name in {"gcc", "g++"} or name.startswith("gcc") or name.startswith("g++"):
        return "gcc"
    return "generic"


def _which(candidate: str) -> Optional[str]:
    if os.path.sep in candidate or (os.path.altsep and os.path.altsep in candidate):
        path = Path(candidate).expanduser()
        return str(path) if path.is_file() else None
    return shutil.which(candidate)


def toolchain_from_executable(
    executable: str, source: str, environment: Optional[dict] = None
) -> Toolchain:
    family = _classify(executable)
    return Toolchain(
        family,
        executable,
        version=_version(executable, family, environment),
        source=source,
        environment=environment,
    )


def _parse_environment_set(output: str) -> dict:
    environment = {}
    for line in output.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            if key:
                environment[key] = value
    return environment


def _vswhere() -> Optional[str]:
    executable = shutil.which("vswhere.exe") or shutil.which("vswhere")
    if executable:
        return executable
    program_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    candidate = (
        Path(program_files_x86)
        / "Microsoft Visual Studio"
        / "Installer"
        / "vswhere.exe"
    )
    return str(candidate) if candidate.is_file() else None


def _find_in_path(executable: str, path_value: str) -> Optional[str]:
    for directory in path_value.split(os.pathsep):
        if not directory:
            continue
        candidate = Path(directory) / executable
        if candidate.is_file():
            return str(candidate)
    return None


def _environment_value(environment: dict, key: str) -> Optional[str]:
    wanted = key.lower()
    for existing, value in environment.items():
        if existing.lower() == wanted:
            return value
    return None


def msvc_toolchain() -> Optional[Toolchain]:
    """Discover Visual Studio's MSVC compiler even outside a developer prompt."""
    if os.name != "nt":
        return None
    vswhere = _vswhere()
    if not vswhere:
        return None
    query = [
        vswhere,
        "-latest",
        "-products",
        "*",
        "-requires",
        "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
        "-property",
        "installationPath",
    ]
    try:
        completed = subprocess.run(
            query, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    installation = (completed.stdout or "").splitlines()
    if completed.returncode != 0 or not installation:
        return None
    machine = platform.machine().lower()
    script_name = (
        "vcvarsarm64.bat" if machine in {"arm64", "aarch64"} else "vcvars64.bat"
    )
    script = Path(installation[0].strip()) / "VC" / "Auxiliary" / "Build" / script_name
    if not script.is_file():
        return None
    command = f'call "{script}" >NUL 2>&1 && set'
    try:
        completed = subprocess.run(
            ["cmd.exe", "/d", "/s", "/c", command],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    environment = _parse_environment_set(completed.stdout or "")
    if completed.returncode != 0 or not _environment_value(environment, "INCLUDE"):
        return None
    executable = _find_in_path("cl.exe", _environment_value(environment, "PATH") or "")
    if not executable:
        return None
    return toolchain_from_executable(executable, "system", environment)


def system_toolchain(cpp: bool = False) -> Optional[Toolchain]:
    if os.name == "nt":
        cl = shutil.which("cl.exe") or shutil.which("cl")
        if cl:
            return toolchain_from_executable(cl, "system")
        msvc = msvc_toolchain()
        if msvc:
            return msvc
    if os.name == "nt":
        names = ("g++", "clang++", "c++") if cpp else ("gcc", "clang", "cc")
    else:
        names = ("clang++", "g++", "c++") if cpp else ("clang", "gcc", "cc")
    for name in names:
        executable = shutil.which(name)
        if executable:
            return toolchain_from_executable(executable, "system")
    return None


def toolchain_for_language(toolchain: Toolchain, cpp: bool) -> Toolchain:
    if toolchain.name not in {"gcc", "clang"}:
        return toolchain
    path = Path(toolchain.compiler)
    name = path.name.lower().replace(".exe", "")
    c_name = "gcc" if toolchain.name == "gcc" else "clang"
    cpp_name = "g++" if toolchain.name == "gcc" else "clang++"
    wanted = cpp_name if cpp else c_name
    other = c_name if cpp else cpp_name
    if name == wanted or name.startswith(wanted + "-"):
        return toolchain

    candidates = []
    if name == other or name.startswith(other + "-"):
        swapped = wanted + name[len(other) :]
        candidates.append(
            path.with_name(swapped + (".exe" if path.suffix.lower() == ".exe" else ""))
        )
    found_in_path = shutil.which(wanted)
    if found_in_path:
        candidates.append(Path(found_in_path))
    for candidate in candidates:
        if candidate.is_file():
            executable = str(candidate)
            return Toolchain(
                toolchain.name,
                executable,
                version=_version(executable, toolchain.name),
                source=toolchain.source,
                environment=toolchain.environment,
            )
    return toolchain


def discover(
    preferred: Optional[str] = None,
    allow_download: bool = True,
    cpp: bool = False,
    prefer_system: bool = False,
) -> Tuple[Optional[Toolchain], Optional[str]]:
    """Find a compiler, preferring CLAP's pinned private Zig toolchain.

    Returns (toolchain, bootstrap_error). An explicit compiler is authoritative:
    if it cannot be found, no fallback is selected.
    """
    if preferred:
        executable = _which(preferred)
        if executable:
            return toolchain_from_executable(executable, "explicit"), None
        if os.name == "nt" and preferred.lower() in {"cl", "cl.exe", "msvc"}:
            msvc = msvc_toolchain()
            if msvc:
                msvc.source = "explicit"
                return msvc, None
        return None, f"compiler not found: {preferred}"

    if prefer_system:
        system = system_toolchain(cpp)
        if system:
            return system, None

    cached = cached_zig()
    if cached:
        return toolchain_from_executable(cached, "private"), None

    bootstrap_error = None
    if allow_download:
        try:
            downloaded = download_zig()
            return toolchain_from_executable(downloaded, "private"), None
        except (OSError, ToolchainError) as exc:
            bootstrap_error = str(exc)

    system = system_toolchain(cpp)
    if system:
        return system, bootstrap_error
    return None, bootstrap_error


def _directory_size(path: Path) -> int:
    total = 0
    for item in path.rglob("*"):
        if item.is_file() and not item.is_symlink():
            try:
                total += item.stat().st_size
            except OSError:
                pass
    return total


def zig_toolchain_inventory():
    root = cache_root() / "toolchains"
    entries = []
    if not root.is_dir():
        return entries
    for version_directory in sorted((path for path in root.iterdir() if path.is_dir()), key=lambda path: path.name):
        for platform_directory in sorted((path for path in version_directory.iterdir() if path.is_dir()), key=lambda path: path.name):
            platform_name = platform_directory.name
            executable_name = "zig.exe" if platform_name.endswith("windows") else "zig"
            executable = platform_directory / executable_name
            artifact = ZIG_ARTIFACTS.get(platform_name)
            marker = _complete_marker(platform_directory)
            marker_matches = bool(
                artifact
                and marker.is_file()
                and marker.read_text(encoding="utf-8", errors="replace").strip() == artifact[1]
            )
            complete = executable.is_file() and marker_matches
            entries.append(
                {
                    "version": version_directory.name,
                    "platform": platform_name,
                    "path": platform_directory,
                    "executable": executable if executable.is_file() else None,
                    "size_bytes": _directory_size(platform_directory),
                    "complete": complete,
                    "current_version": version_directory.name == ZIG_VERSION,
                    "current_platform": platform_name == platform_key(),
                }
            )
    return entries


def remove_cached_toolchain(path: Path) -> None:
    root = (cache_root() / "toolchains").resolve()
    target = Path(path).resolve()
    if target == root or os.path.commonpath([str(root), str(target)]) != str(root):
        raise ToolchainError(f"refusing to remove path outside the toolchain cache: {path}")
    if not target.exists():
        raise ToolchainError(f"toolchain cache path does not exist: {path}")
    shutil.rmtree(target)
