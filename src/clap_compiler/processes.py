import os
import signal
import subprocess
import tempfile
from pathlib import Path
from typing import Optional, Sequence


WINDOWS_MAX_PATH = 260


def short_process_cwd(cwd: Path, windows: Optional[bool] = None) -> Path:
    if windows is None:
        windows = os.name == "nt"
    cwd = Path(cwd)
    if not windows or len(str(cwd)) < WINDOWS_MAX_PATH:
        return cwd
    for parent in cwd.parents:
        if len(str(parent)) < WINDOWS_MAX_PATH:
            return parent
    return Path(tempfile.gettempdir()).resolve()


def windows_executable_image(path: Path, windows: Optional[bool] = None) -> Optional[str]:
    if windows is None:
        windows = os.name == "nt"
    raw = str(Path(path))
    if not windows or len(raw) < WINDOWS_MAX_PATH or raw.startswith("\\\\?\\"):
        return None
    if raw.startswith("\\\\"):
        return "\\\\?\\UNC\\" + raw.lstrip("\\")
    return "\\\\?\\" + raw


def _controlled_popen_kwargs():
    if os.name == "nt":
        return {
            "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        }
    return {"start_new_session": True}


def terminate_process_tree(process: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (OSError, ProcessLookupError, PermissionError):
            pass
    if process.poll() is None:
        try:
            process.kill()
        except OSError:
            pass
    try:
        process.wait(timeout=5)
    except subprocess.SubprocessError:
        pass


def run_captured(
    command: Sequence[str],
    cwd: Path,
    environment: Optional[dict] = None,
) -> subprocess.CompletedProcess:
    process = subprocess.Popen(
        list(command),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(cwd),
        env=environment,
        **_controlled_popen_kwargs(),
    )
    try:
        while True:
            try:
                stdout, stderr = process.communicate(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                continue
    except BaseException:
        terminate_process_tree(process)
        process.communicate()
        raise
    return subprocess.CompletedProcess(list(command), process.returncode, stdout, stderr)
