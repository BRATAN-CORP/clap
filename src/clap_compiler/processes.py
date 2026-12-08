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
    # drain both pipes on daemon threads and wait only for the DIRECT child's
    # exit — never for pipe EOF. communicate() cannot make that distinction:
    # grandchildren (compiler driver workers, cache helpers) inherit the build
    # tool's stdout/stderr, and if any of them outlives the build the pipes
    # never reach EOF and communicate() hangs forever even though the build
    # itself finished. everything the build had to say is written before it
    # exits, so once the direct child is dead the remaining drain is bounded.
    import threading

    stdout_parts: list = []
    stderr_parts: list = []

    def drain(stream, parts):
        # os.read, not stream.read: TextIOWrapper.read(n) blocks until it has
        # n characters or EOF — and EOF may never come when a grandchild holds
        # the pipe — while os.read returns whatever the kernel already has.
        # decoding is incremental so a multibyte character split across two
        # reads still decodes correctly.
        import codecs

        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        fd = stream.fileno()
        try:
            while True:
                chunk = os.read(fd, 65536)
                if not chunk:
                    break
                parts.append(decoder.decode(chunk))
        except (OSError, ValueError):
            pass

    out_thread = threading.Thread(target=drain, args=(process.stdout, stdout_parts), daemon=True)
    err_thread = threading.Thread(target=drain, args=(process.stderr, stderr_parts), daemon=True)
    out_thread.start()
    err_thread.start()
    try:
        while True:
            try:
                process.wait(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                continue
    except BaseException:
        terminate_process_tree(process)
        process.wait()
        raise
    # the child is dead: its writes are all in the pipe already, so the
    # drainers finish as soon as the os delivers the buffered bytes — bounded,
    # unlike waiting for grandchildren to close their inherited copies.
    out_thread.join(timeout=2)
    err_thread.join(timeout=2)
    stdout = "".join(stdout_parts)
    stderr = "".join(stderr_parts)
    return subprocess.CompletedProcess(list(command), process.returncode, stdout, stderr)

def run_captured_streaming(
    command: Sequence[str],
    cwd: Path,
    environment: Optional[dict] = None,
    on_stdout_line=None,
) -> subprocess.CompletedProcess:
    """run_captured plus live stdout delivery: each line is still captured
    verbatim, and additionally handed to on_stdout_line as it arrives, so a
    long-running build tool's progress output can surface in human mode
    without giving up captured-output diagnostics."""
    import threading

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
    stdout_parts = []

    def reader():
        for line in process.stdout:
            stdout_parts.append(line)
            if on_stdout_line is not None:
                try:
                    on_stdout_line(line)
                except Exception:
                    pass

    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    try:
        # stderr is drained in the calling thread; the reader thread keeps
        # stdout from filling its pipe, so neither side can deadlock
        stderr = process.stderr.read()
        process.wait()
    except BaseException:
        terminate_process_tree(process)
        process.communicate()
        raise
    thread.join()
    return subprocess.CompletedProcess(
        list(command), process.returncode, "".join(stdout_parts), stderr
    )
