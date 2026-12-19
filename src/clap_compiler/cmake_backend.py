import hashlib
import os
import sys
import time
import shutil
import subprocess
from pathlib import Path
from typing import List, Optional, Sequence

from .cache_paths import cache_root
from .diagnostics import parse
from .object_cache import prune_cache
from .models import BuildResult, Toolchain
from .processes import run_captured, short_process_cwd
from .toolchains import toolchain_for_language


class CMakeToolError(RuntimeError):
    pass


def _module_binary(module_name: str, attribute: str, executable: str) -> Optional[str]:
    try:
        module = __import__(module_name)
    except ModuleNotFoundError:
        return None
    directory = getattr(module, attribute, None)
    if not directory:
        return None
    candidate = Path(directory) / executable
    return str(candidate) if candidate.is_file() else None


def find_cmake() -> Optional[str]:
    executable = "cmake.exe" if os.name == "nt" else "cmake"
    bundled = _module_binary("cmake", "CMAKE_BIN_DIR", executable)
    return bundled or shutil.which(executable)


def find_ninja() -> Optional[str]:
    executable = "ninja.exe" if os.name == "nt" else "ninja"
    bundled = _module_binary("ninja", "BIN_DIR", executable)
    return bundled or shutil.which(executable)


def find_ctest() -> Optional[str]:
    executable = "ctest.exe" if os.name == "nt" else "ctest"
    bundled = _module_binary("cmake", "CMAKE_BIN_DIR", executable)
    return bundled or shutil.which(executable)


def _error(
    message: str, build_dir: Path, toolchain: Toolchain, timing: Optional[dict] = None
) -> BuildResult:
    return BuildResult(
        False,
        output=build_dir,
        diagnostics=parse("error: " + message),
        toolchain=toolchain,
        error=message,
        timing=timing or {},
    )


def _run(
    command: Sequence[str], cwd: Path, environment: Optional[dict] = None
) -> subprocess.CompletedProcess:
    return run_captured(command, short_process_cwd(cwd), environment)


def _compiler_definitions(toolchain: Toolchain) -> List[str]:
    c_toolchain = toolchain_for_language(toolchain, cpp=False)
    cxx_toolchain = toolchain_for_language(toolchain, cpp=True)
    if toolchain.name == "zig":
        return [
            f"-DCMAKE_C_COMPILER={toolchain.compiler}",
            "-DCMAKE_C_COMPILER_ARG1=cc",
            f"-DCMAKE_CXX_COMPILER={toolchain.compiler}",
            "-DCMAKE_CXX_COMPILER_ARG1=c++",
        ]
    return [
        f"-DCMAKE_C_COMPILER={c_toolchain.compiler}",
        f"-DCMAKE_CXX_COMPILER={cxx_toolchain.compiler}",
    ]


def prepare_file_api_query(build_dir: Path) -> None:
    query = build_dir / ".cmake" / "api" / "v1" / "query"
    query.mkdir(parents=True, exist_ok=True)
    (query / "codemodel-v2").touch()


def cmake_system_settings(target: str) -> tuple:
    normalized = target.lower()
    arch = normalized.split("-", 1)[0]
    if "windows" in normalized:
        system_name = "Windows"
        processor = {"x86_64": "AMD64", "aarch64": "ARM64"}.get(arch, arch)
    elif "linux" in normalized:
        system_name = "Linux"
        processor = arch
    elif "darwin" in normalized or "macos" in normalized or "apple" in normalized:
        system_name = "Darwin"
        processor = "arm64" if arch == "aarch64" else arch
    elif "freebsd" in normalized:
        system_name = "FreeBSD"
        processor = arch
    else:
        system_name = "Generic"
        processor = arch
    return system_name, processor


def object_cache_launcher(toolchain: Toolchain, language: str) -> List[str]:
    version_hash = hashlib.sha256(toolchain.version.encode("utf-8")).hexdigest()
    return [
        sys.executable,
        "-m",
        "clap_compiler.object_cache",
        "--launcher",
        "--compiler-version",
        version_hash,
        "--language",
        language,
    ]


def object_cache_launcher_definition(toolchain: Toolchain, language: str) -> str:
    return ";".join(object_cache_launcher(toolchain, language))


def _cache_entries(build_dir: Path) -> dict:
    cache = build_dir / "CMakeCache.txt"
    entries = {}
    if not cache.is_file():
        return entries
    try:
        lines = cache.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return entries
    for line in lines:
        if not line or line.startswith(("//", "#")) or "=" not in line:
            continue
        key_type, value = line.split("=", 1)
        key = key_type.split(":", 1)[0]
        entries[key] = value
    return entries


def _normalized_path(value: str) -> str:
    return os.path.normcase(os.path.abspath(os.path.expanduser(value)))


def _cmake_overrides(cmake_args: Optional[Sequence[str]]) -> dict:
    overrides = {}
    values = list(cmake_args or [])
    for index, argument in enumerate(values):
        if argument == "-G" and index + 1 < len(values):
            overrides["generator"] = values[index + 1]
        elif argument.startswith("-G") and len(argument) > 2:
            overrides["generator"] = argument[2:]
        if argument == "-D" and index + 1 < len(values):
            definition = values[index + 1]
        elif argument.startswith("-D"):
            definition = argument[2:]
        else:
            continue
        if "=" not in definition:
            continue
        key, value = definition.split("=", 1)
        key = key.split(":", 1)[0]
        if key in {
            "CMAKE_C_COMPILER",
            "CMAKE_CXX_COMPILER",
            "CMAKE_SYSTEM_NAME",
            "CMAKE_SYSTEM_PROCESSOR",
        }:
            overrides[key] = value
    return overrides


def _cache_needs_reset(
    build_dir: Path,
    compiler: Toolchain,
    cmake_args: Optional[Sequence[str]] = None,
    target: Optional[str] = None,
    object_cache: bool = False,
) -> bool:
    entries = _cache_entries(build_dir)
    if not entries:
        return False
    overrides = _cmake_overrides(cmake_args)
    generator = entries.get("CMAKE_GENERATOR")
    wanted_generator = overrides.get("generator", "Ninja")
    if generator and generator != wanted_generator:
        return True
    c_compiler = overrides.get(
        "CMAKE_C_COMPILER", toolchain_for_language(compiler, cpp=False).compiler
    )
    cxx_compiler = overrides.get(
        "CMAKE_CXX_COMPILER", toolchain_for_language(compiler, cpp=True).compiler
    )
    expected = {
        "CMAKE_C_COMPILER": c_compiler,
        "CMAKE_CXX_COMPILER": cxx_compiler,
    }
    for key, wanted in expected.items():
        cached = entries.get(key)
        if cached and _normalized_path(cached) != _normalized_path(wanted):
            return True
    for key in ("CMAKE_C_COMPILER_LAUNCHER", "CMAKE_CXX_COMPILER_LAUNCHER"):
        cached = entries.get(key, "")
        launcher_active = "clap_compiler.object_cache" in cached
        if launcher_active != object_cache:
            return True
    if compiler.name == "zig":
        arguments = {"CMAKE_C_COMPILER_ARG1": "cc", "CMAKE_CXX_COMPILER_ARG1": "c++"}
        for key, wanted in arguments.items():
            cached = entries.get(key)
            if cached and cached != wanted:
                return True
    cached_system = entries.get("CMAKE_SYSTEM_NAME")
    if target:
        default_system, default_processor = cmake_system_settings(target)
        wanted_system = overrides.get("CMAKE_SYSTEM_NAME", default_system)
        wanted_processor = overrides.get("CMAKE_SYSTEM_PROCESSOR", default_processor)
        if cached_system != wanted_system:
            return True
        if entries.get("CMAKE_SYSTEM_PROCESSOR") != wanted_processor:
            return True
        if f"-target {target}" not in entries.get("CMAKE_C_FLAGS", ""):
            return True
    elif cached_system:
        wanted_system = overrides.get("CMAKE_SYSTEM_NAME")
        if not wanted_system or cached_system != wanted_system:
            return True
        wanted_processor = overrides.get("CMAKE_SYSTEM_PROCESSOR")
        if (
            wanted_processor
            and entries.get("CMAKE_SYSTEM_PROCESSOR") != wanted_processor
        ):
            return True
    elif "-target " in entries.get("CMAKE_C_FLAGS", ""):
        return True
    return False


def _reset_cmake_cache(build_dir: Path) -> None:
    for relative in ("CMakeCache.txt", "CMakeFiles"):
        path = build_dir / relative
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()


def build_cmake(
    source: Path,
    build_dir: Optional[Path],
    compiler: Toolchain,
    cmake_args: Optional[Sequence[str]] = None,
    cmake_target: Optional[str] = None,
    build_type: Optional[str] = None,
    target: Optional[str] = None,
    jobs: Optional[int] = None,
    install: bool = False,
    object_cache: bool = False,
) -> BuildResult:
    source = source.resolve()
    if source.is_file():
        source = source.parent
    if not (source / "CMakeLists.txt").is_file():
        message = f"not a CMake project: {source} (missing CMakeLists.txt)"
        return _error(message, source / "build", compiler)

    cmake = find_cmake()
    ninja = find_ninja()
    build_dir = build_dir if build_dir is not None else Path("build")
    if not build_dir.is_absolute():
        build_dir = source / build_dir
    build_dir = build_dir.resolve()
    if not cmake or not ninja:
        message = "CMake or Ninja is not available. Reinstall clap-compiler with its pip dependencies."
        return _error(message, build_dir, compiler)

    if target and compiler.name not in {"zig", "clang"}:
        return _error(
            "--target requires the Zig or Clang toolchain", build_dir, compiler
        )
    cross_settings = cmake_system_settings(target) if target else None
    prepare_file_api_query(build_dir)
    if _cache_needs_reset(build_dir, compiler, cmake_args, target, object_cache):
        _reset_cmake_cache(build_dir)
    configure = [
        cmake,
        "-S",
        str(source),
        "-B",
        str(build_dir),
        "-G",
        "Ninja",
        f"-DCMAKE_MAKE_PROGRAM={ninja}",
        "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
        *(["-DCMAKE_BUILD_TYPE=" + build_type] if build_type else []),
        *(
            [
                "-DCMAKE_SYSTEM_NAME=" + cross_settings[0],
                "-DCMAKE_SYSTEM_PROCESSOR=" + cross_settings[1],
                "-DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY",
                "-DCMAKE_C_FLAGS_INIT=-target " + target,
                "-DCMAKE_CXX_FLAGS_INIT=-target " + target,
                "-DCMAKE_EXE_LINKER_FLAGS_INIT=-target " + target,
                "-DCMAKE_SHARED_LINKER_FLAGS_INIT=-target " + target,
                "-DCMAKE_MODULE_LINKER_FLAGS_INIT=-target " + target,
            ]
            if target
            else []
        ),
        *_compiler_definitions(compiler),
        *(
            [
                "-DCMAKE_C_COMPILER_LAUNCHER="
                + object_cache_launcher_definition(compiler, "c"),
                "-DCMAKE_CXX_COMPILER_LAUNCHER="
                + object_cache_launcher_definition(compiler, "cxx"),
            ]
            if object_cache
            else []
        ),
        *(cmake_args or []),
    ]
    build_command = [cmake, "--build", str(build_dir)]
    if jobs:
        build_command.extend(["--parallel", str(jobs)])
    if cmake_target:
        build_command.extend(["--target", cmake_target])

    stdout_parts: List[str] = []
    stderr_parts: List[str] = []
    diagnostics = []
    commands: List[List[str]] = []
    timing = {}
    run_environment = compiler.environment
    if object_cache:
        run_environment = (
            compiler.environment.copy()
            if compiler.environment is not None
            else os.environ.copy()
        )
        run_environment["CLAP_OBJECT_CACHE_DEFER_PRUNE"] = "1"

    def prune_after_build():
        if object_cache:
            try:
                prune_cache(cache_root())
            except OSError:
                pass

    for phase, command in (("configure", configure), ("build", build_command)):
        commands.append(list(command))
        started = time.monotonic()
        try:
            completed = _run(command, source, run_environment)
        except OSError as exc:
            return _error(str(exc), build_dir, compiler, timing)
        finally:
            timing[phase] = round(time.monotonic() - started, 6)
        stdout_parts.append(completed.stdout or "")
        stderr_parts.append(completed.stderr or "")
        diagnostics.extend(
            parse(
                (completed.stderr or "")
                + ("\n" if completed.stderr and completed.stdout else "")
                + (completed.stdout or "")
            )
        )
        if completed.returncode != 0:
            if phase == "configure" and "cmake_minimum_required" in (completed.stderr or "") and "CMAKE_POLICY_VERSION_MINIMUM" not in " ".join(command):
                # cmake 4 dropped compatibility below 3.5, and a generation of
                # otherwise-healthy trees (libsoundio, libqrencode) declare
                # cmake_minimum_required(VERSION 2.8.x) — upstream's code is
                # fine, only the declared floor predates the toolchain. cmake
                # ships the exact escape hatch for this, and the retry uses
                # it verbatim rather than patching the tree.
                retry_command = list(command) + ["-DCMAKE_POLICY_VERSION_MINIMUM=3.5"]
                commands[-1] = list(retry_command)
                try:
                    completed = _run(retry_command, source, run_environment)
                except OSError as exc:
                    return _error(str(exc), build_dir, compiler, timing)
                stdout_parts.append(completed.stdout or "")
                stderr_parts.append(completed.stderr or "")
            if completed.returncode != 0:
                prune_after_build()
                return BuildResult(
                    False,
                    list(command),
                    build_dir,
                    diagnostics,
                    "".join(stdout_parts),
                    "".join(stderr_parts),
                    compiler,
                    commands=commands,
                    timing=timing,
                )
    prune_after_build()
    final_command = build_command
    success = True
    if install:
        install_command = [cmake, "--install", str(build_dir)]
        commands.append(list(install_command))
        started = time.monotonic()
        try:
            completed = _run(install_command, source, compiler.environment)
        except OSError as exc:
            return _error(str(exc), build_dir, compiler)
        finally:
            timing["install"] = round(time.monotonic() - started, 6)
        final_command = install_command
        stdout_parts.append(completed.stdout or "")
        stderr_parts.append(completed.stderr or "")
        diagnostics.extend(
            parse(
                (completed.stderr or "")
                + ("\n" if completed.stderr and completed.stdout else "")
                + (completed.stdout or "")
            )
        )
        success = completed.returncode == 0
    return BuildResult(
        success,
        final_command,
        build_dir,
        diagnostics,
        "".join(stdout_parts),
        "".join(stderr_parts),
        compiler,
        commands=commands,
        timing=timing,
    )


def test_cmake(
    source: Path,
    build_dir: Optional[Path],
    compiler: Toolchain,
    cmake_args: Optional[Sequence[str]] = None,
    cmake_target: Optional[str] = None,
    build_type: Optional[str] = None,
    target: Optional[str] = None,
    jobs: Optional[int] = None,
    ctest_args: Optional[Sequence[str]] = None,
    object_cache: bool = False,
) -> BuildResult:
    result = build_cmake(
        source,
        build_dir,
        compiler,
        cmake_args,
        cmake_target,
        build_type,
        target,
        jobs,
        object_cache=object_cache,
    )
    if not result.success:
        return result
    ctest = find_ctest()
    if not ctest:
        return _error(
            "CTest is not available. Reinstall clap-compiler with its pip dependencies.",
            result.output,
            compiler,
        )
    # ctest exits 0 when zero tests are registered — a vacuous success that
    # reports "tests passed" for a run that executed nothing (verified: the
    # default Catch2 cmake build registers no tests and plain ctest exits 0).
    # A test run that executes nothing is a failure of the testing intent;
    # --no-tests=error (ctest >= 3.26, bundled cmake is newer) makes it loud.
    command = [ctest, "--test-dir", str(result.output), "--output-on-failure", "--no-tests=error"]
    if jobs:
        command.extend(["--parallel", str(jobs)])
    command.extend(ctest_args or [])
    started = time.monotonic()
    try:
        completed = _run(command, result.output, compiler.environment)
    except OSError as exc:
        return _error(str(exc), result.output, compiler, result.timing)
    finally:
        test_time = round(time.monotonic() - started, 6)
    stdout = result.stdout + (completed.stdout or "")
    stderr = result.stderr + (completed.stderr or "")
    diagnostics = result.diagnostics + parse(
        (completed.stderr or "")
        + ("\n" if completed.stderr and completed.stdout else "")
        + (completed.stdout or "")
    )
    test_result = BuildResult(
        completed.returncode == 0,
        list(command),
        result.output,
        diagnostics,
        stdout,
        stderr,
        compiler,
    )
    test_result.commands = result.commands + [list(command)]
    test_result.timing = dict(result.timing)
    test_result.timing["test"] = test_time
    return test_result
