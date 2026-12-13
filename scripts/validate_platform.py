#!/usr/bin/env python3
"""Run repeatable end-to-end CLAP validation scenarios on the current machine.

The script intentionally uses only the Python standard library and the source
checkout's CLI. It writes a machine-readable JSON report so Windows, macOS,
and Linux validation runs can be compared without relying on shell scripts.
"""

import argparse
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from clap_compiler.processes import _controlled_popen_kwargs, terminate_process_tree  # noqa: E402


def run_cli(project: Path, arguments, timeout: int, extra_env=None):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC) + os.pathsep + env.get("PYTHONPATH", "")
    if extra_env:
        env.update(extra_env)
    started = time.monotonic()
    try:
        completed = subprocess.run(
            [sys.executable, "-m", "clap_compiler.cli", *arguments],
            cwd=project,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        elapsed = time.monotonic() - started
        stdout = completed.stdout or ""
        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError:
            payload = None
        return {
            "exit_code": completed.returncode,
            "elapsed_seconds": round(elapsed, 6),
            "stdout": stdout[-4000:],
            "stderr": (completed.stderr or "")[-4000:],
            "json": payload,
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "exit_code": None,
            "elapsed_seconds": round(time.monotonic() - started, 6),
            "stdout": (exc.stdout or "")[-4000:] if isinstance(exc.stdout, str) else "",
            "stderr": f"timed out after {timeout}s",
            "json": None,
        }
    except OSError as exc:
        return {
            "exit_code": None,
            "elapsed_seconds": round(time.monotonic() - started, 6),
            "stdout": "",
            "stderr": f"could not start CLI process: {exc}",
            "json": None,
        }


def record(results, name, status, **details):
    entry = {"name": name, "status": status, **details}
    results.append(entry)
    return entry


def command_step(
    results, name, project, arguments, timeout, extra_env=None, *,
    expected_stdout=None, require_private=False,
):
    result = run_cli(project, arguments, timeout, extra_env)
    payload = result["json"] if isinstance(result["json"], dict) else {}
    error = None
    if result["exit_code"] != 0:
        error = payload.get("error") or result["stderr"].strip() or f"CLI exit code: {result['exit_code']}"
    elif not payload:
        error = "Expected one non-empty JSON object on stdout."
    elif arguments[0] == "doctor":
        # doctor reports its version and environment, not a success field.
        if not payload.get("clap"):
            error = "Expected doctor JSON to include the CLAP version."
    elif payload.get("success") is not True:
        error = payload.get("error") or "Expected success: true in CLI JSON."

    if not error and require_private:
        compiler = payload.get("toolchain")
        if not isinstance(compiler, dict) or compiler.get("source") != "private":
            error = "Cold-cache run did not use the private toolchain."
    if not error and expected_stdout is not None:
        run = payload.get("run")
        if not isinstance(run, dict) or run.get("exit_code") != 0:
            error = "Expected a successful program run in CLI JSON."
        elif not isinstance(run.get("stdout"), str) or run["stdout"].strip() != expected_stdout:
            error = f"Expected program output {expected_stdout!r}."

    record(
        results,
        name,
        "failed" if error else "passed",
        exit_code=result["exit_code"],
        elapsed_seconds=result["elapsed_seconds"],
        error=error,
        details={
            "output": payload.get("output"),
            "toolchain": payload.get("toolchain"),
            "timing": payload.get("timing"),
        },
    )
    return result


def write_direct_project(project: Path):
    project.mkdir(parents=True, exist_ok=True)
    (project / "main.c").write_text(
        '#include "util.h"\n#include <stdio.h>\n'
        'int main(void){printf("%d\\n", answer());return 0;}\n',
        encoding="utf-8",
    )
    (project / "util.c").write_text(
        '#include "util.h"\nint answer(void){return VALUE;}\n', encoding="utf-8"
    )
    (project / "util.h").write_text(
        "#ifndef UTIL_H\n#define UTIL_H\n#define VALUE 42\nint answer(void);\n#endif\n",
        encoding="utf-8",
    )


def write_cmake_project(project: Path):
    project.mkdir(parents=True, exist_ok=True)
    (project / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.20)\n"
        "project(platform_smoke C)\n"
        "add_executable(platform_smoke main.c)\n"
        "enable_testing()\n"
        "add_test(NAME platform_smoke COMMAND platform_smoke)\n",
        encoding="utf-8",
    )
    (project / "main.c").write_text("int main(void){return 0;}\n", encoding="utf-8")


def pid_running(pid: int) -> bool:
    if os.name == "nt":
        import ctypes

        process = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not process:
            return False
        exit_code = ctypes.c_ulong()
        try:
            if not ctypes.windll.kernel32.GetExitCodeProcess(
                process, ctypes.byref(exit_code)
            ):
                return False
            return exit_code.value == 259
        finally:
            ctypes.windll.kernel32.CloseHandle(process)
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def wait_pid_exit(pid: int, timeout=2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not pid_running(pid):
            return True
        time.sleep(0.02)
    return not pid_running(pid)


def process_tree_step(results):
    parent_code = (
        "import subprocess,sys,time,os;"
        "p=subprocess.Popen([sys.executable,'-c',\"import time;time.sleep(30)\"]);"
        "print(p.pid,flush=True);time.sleep(30)"
    )
    parent = subprocess.Popen(
        [sys.executable, "-c", parent_code],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        **_controlled_popen_kwargs(),
    )
    try:
        line = parent.stdout.readline() if parent.stdout else ""
        grandchild_pid = int(line.strip()) if line.strip().isdigit() else None
        if grandchild_pid is None:
            record(
                results,
                "process-tree-termination",
                "failed",
                error="child PID was not produced",
            )
            return
        terminate_process_tree(parent)
        parent_exited = wait_pid_exit(parent.pid)
        grandchild_exited = wait_pid_exit(grandchild_pid)
        ok = parent_exited and grandchild_exited
        record(
            results,
            "process-tree-termination",
            "passed" if ok else "failed",
            parent_exited=parent_exited,
            grandchild_exited=grandchild_exited,
        )
    finally:
        if parent.poll() is None:
            terminate_process_tree(parent)


def coverage_toolchain():
    if shutil.which("gcc") and shutil.which("gcov"):
        return "gcc"
    if shutil.which("clang") and shutil.which("llvm-cov"):
        return "clang"
    return None


def deep_project(root: Path) -> Path:
    current = root / "deep"
    while len(str(current)) < 270:
        current = current / ("very-long-directory-name-" + "x" * 24)
    current.mkdir(parents=True, exist_ok=True)
    return current


def validate(args):
    results = []
    with tempfile.TemporaryDirectory(prefix="clap-platform-validation-") as temporary:
        work = Path(temporary)
        validation_env = None
        if args.cold_cache:
            # Isolate the compiler's own caches as well as CLAP's download.
            validation_env = {
                "CLAP_CACHE": str(work / "clap-cache"),
                "ZIG_GLOBAL_CACHE_DIR": str(work / "zig-global"),
                "ZIG_LOCAL_CACHE_DIR": str(work / "zig-local"),
            }
        version = run_cli(work, ["--version"], args.timeout, validation_env)
        record(
            results,
            "version",
            "passed"
            if version["exit_code"] == 0 and version["stdout"].strip()
            else "failed",
            exit_code=version["exit_code"],
            elapsed_seconds=version["elapsed_seconds"],
            output=version["stdout"].strip(),
            error=version["stderr"].strip(),
        )

        direct = work / "unicode é space"
        write_direct_project(direct)
        offline = ["--offline"] if args.offline else []
        command_step(
            results,
            "direct-run",
            direct,
            ["run", "main.c", "util.c", *offline, "--json"],
            args.timeout,
            extra_env=validation_env,
            expected_stdout="42",
            require_private=args.cold_cache,
        )
        command_step(
            results,
            "incremental-noop-build",
            direct,
            ["build", "main.c", "util.c", *offline, "--json"],
            args.timeout,
            extra_env=validation_env,
        )
        command_step(
            results,
            "toolchain-verify",
            work,
            ["toolchain", "verify", "--json"],
            args.timeout,
            extra_env=validation_env,
        )

        doctor = command_step(
            results,
            "doctor-json",
            work,
            ["doctor", "--json"],
            args.timeout,
            extra_env=validation_env,
        )
        if results[-1]["status"] == "passed":
            doctor_payload = doctor["json"]
            results[-1]["details"] = {
                "selected_toolchain": doctor_payload.get("selected_toolchain"),
                "cmake": bool(doctor_payload.get("cmake")),
                "ninja": bool(doctor_payload.get("ninja")),
            }

        cmake_project = work / "cmake-project"
        write_cmake_project(cmake_project)
        command_step(
            results,
            "cmake-ctest",
            cmake_project,
            ["test", ".", *offline, "--json"],
            args.timeout,
            extra_env=validation_env,
        )

        compiler = coverage_toolchain()
        if compiler:
            coverage_project = work / "coverage-project"
            write_direct_project(coverage_project)
            command_step(
                results,
                "coverage-report",
                coverage_project,
                [
                    "run",
                    "main.c",
                    "util.c",
                    "--system",
                    "--compiler",
                    compiler,
                    "--offline",
                    "--coverage-report",
                    "coverage",
                    "--json",
                ],
                args.timeout,
                extra_env=validation_env,
                expected_stdout="42",
            )
            xml_exists = (coverage_project / "coverage" / "coverage.xml").is_file()
            if results[-1]["status"] == "passed" and not xml_exists:
                results[-1]["status"] = "failed"
                results[-1]["error"] = "coverage.xml was not written"
            results[-1]["details"]["coverage_xml"] = xml_exists
            results[-1]["details"]["compiler"] = compiler
        else:
            record(
                results,
                "coverage-report",
                "skipped",
                reason="requires gcc+gcov or clang+llvm-cov in PATH",
            )

        process_tree_step(results)

        if args.deep_path:
            try:
                deep = deep_project(work)
                write_direct_project(deep)
                executable = deep / ("main.exe" if os.name == "nt" else "main")
                command_step(
                    results,
                    "deep-path-direct-run",
                    work,
                    [
                        "run",
                        str(deep / "main.c"),
                        str(deep / "util.c"),
                        *offline,
                        "--output",
                        str(executable),
                        "--json",
                    ],
                    args.timeout,
                    extra_env=validation_env,
                    expected_stdout="42",
                )
            except OSError as exc:
                status = "skipped" if os.name == "nt" else "failed"
                record(
                    results,
                    "deep-path-direct-run",
                    status,
                    reason=f"could not create deep project path in this environment: {exc}",
                )
        else:
            record(
                results,
                "deep-path-direct-run",
                "skipped",
                reason="pass --deep-path to create a >270 character project path",
            )

    failed = [entry for entry in results if entry["status"] == "failed"]
    return {
        "schema_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "success": not failed,
        "cold_cache": bool(args.cold_cache),
        "machine": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "results": results,
    }


def missing_cmake_runtime():
    missing = []
    for module_name, executable in (("cmake", "cmake"), ("ninja", "ninja")):
        executable_name = executable + (".exe" if os.name == "nt" else "")
        if importlib.util.find_spec(module_name) is None and not shutil.which(
            executable_name
        ):
            missing.append(module_name)
    return missing


def missing_runtime_dependency():
    try:
        importlib.import_module("clap_compiler.cli")
    except ModuleNotFoundError as exc:
        return exc
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--offline", action="store_true", help="never download the private toolchain"
    )
    parser.add_argument(
        "--cold-cache",
        action="store_true",
        help="use isolated empty CLAP and Zig caches and require a private-toolchain run",
    )
    parser.add_argument(
        "--deep-path",
        action="store_true",
        help="also validate a project path longer than 270 characters",
    )
    parser.add_argument(
        "--timeout", type=int, default=180, help="per-command timeout in seconds"
    )
    parser.add_argument(
        "--output", type=Path, help="write the JSON report to this path"
    )
    args = parser.parse_args(argv)
    if args.offline and args.cold_cache:
        parser.error("--offline and --cold-cache cannot be combined")
    missing = missing_runtime_dependency()
    if missing:
        parser.exit(
            2,
            "error: missing CLAP runtime dependency "
            f"{missing.name!r}; run `python -m pip install -e .` "
            "from the source checkout before validation\n",
        )
    missing_tools = missing_cmake_runtime()
    if missing_tools:
        parser.exit(
            2,
            "error: missing CMake/Ninja runtime pieces "
            + ", ".join(missing_tools)
            + "; run `python -m pip install -e .` from the source checkout "
            + "or install system CMake/Ninja before validation\n",
        )
    report = validate(args)
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    if hasattr(sys.stdout, "buffer"):
        sys.stdout.buffer.write(text.encode("utf-8"))
    else:
        print(text, end="")
    for entry in report["results"]:
        print(f"{entry['status']}: {entry['name']}", file=sys.stderr)
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
