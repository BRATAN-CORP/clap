import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from . import __version__
from .builder import build
from .cmake_backend import build_cmake
from .toolchains import discover
from .transpiler import ClapSyntaxError, translate_file


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="clap", description="Build and run C/C++ without IDE-specific setup")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("build", "run"):
        command = sub.add_parser(action, help=f"{action} C/C++ source files")
        command.add_argument("files", nargs="+", type=Path)
        command.add_argument("-o", "--output", type=Path)
        command.add_argument("--compiler", help="compiler executable or name")
        command.add_argument("--offline", action="store_true", help="never download a toolchain")
        command.add_argument("--json", action="store_true", help="machine-readable result for agents")
        command.add_argument("--flag", action="append", default=[], help="forward a compiler flag")
        command.add_argument("--cmake-arg", action="append", default=[], help="forward an argument to CMake")
        command.add_argument("--build-dir", type=Path, default=Path("build"), help="CMake build directory")
        command.add_argument("--target", help="CMake target to build")
    cmake = sub.add_parser("cmake", help="configure and build a CMake project")
    cmake.add_argument("directory", nargs="?", type=Path, default=Path("."))
    cmake.add_argument("--build-dir", type=Path, default=Path("build"))
    cmake.add_argument("--compiler", help="compiler executable or name")
    cmake.add_argument("--offline", action="store_true", help="never download tools")
    cmake.add_argument("--json", action="store_true", help="machine-readable result for agents")
    cmake.add_argument("--cmake-arg", action="append", default=[])
    cmake.add_argument("--target")
    doctor = sub.add_parser("doctor", help="explain the local compiler setup")
    doctor.add_argument("--offline", action="store_true", help="never download a toolchain")
    init = sub.add_parser("init", help="create a minimal CLAP project")
    init.add_argument("directory", nargs="?", type=Path, default=Path("."))
    return parser


def _result_json(result):
    return json.dumps({
        "success": result.success,
        "command": result.command,
        "output": str(result.output) if result.output else None,
        "toolchain": result.toolchain.name if result.toolchain else None,
        "diagnostics": [diagnostic.__dict__ for diagnostic in result.diagnostics],
    }, ensure_ascii=False, indent=2)


def main() -> int:
    args = _parser().parse_args()
    if args.action == "doctor":
        toolchain = discover(allow_download=not args.offline)
        if not toolchain:
            print("No compiler is available and CLAP could not download its portable toolchain.")
            print("Check internet access or run without --offline to bootstrap Zig automatically.")
            return 1
        print(f"CLAP {__version__}")
        print(f"compiler: {toolchain.name}")
        print(f"path: {toolchain.compiler}")
        print(f"version: {toolchain.version}")
        print(f"platform: {sys.platform}")
        return 0

    if args.action == "init":
        directory = args.directory.resolve()
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "main.c").write_text('#include <stdio.h>\n\nint main(void) {\n    puts("Hello from CLAP");\n    return 0;\n}\n', encoding="utf-8")
        (directory / "clap.toml").write_text('[project]\nname = "hello-clap"\nentry = "main.c"\n', encoding="utf-8")
        print(f"Created {directory / 'main.c'} and {directory / 'clap.toml'}")
        return 0

    if args.action == "cmake" or (args.action in {"build", "run"} and
                                   len(args.files) == 1 and
                                   (args.files[0].is_dir() or (args.files[0] / "CMakeLists.txt").is_file())):
        source = args.directory if args.action == "cmake" else args.files[0]
        source = source.resolve()
        if source.is_file():
            source = source.parent
        toolchain = discover(args.compiler, allow_download=not args.offline)
        if not toolchain:
            message = "No compiler is available. CLAP could not bootstrap its portable toolchain."
            print(json.dumps({"success": False, "error": message}) if args.json else message, file=sys.stderr)
            return 2
        result = build_cmake(source, args.build_dir, toolchain,
                             allow_download=not args.offline,
                             cmake_args=args.cmake_arg, target=args.target)
        if args.json:
            print(_result_json(result))
        elif result.success:
            print(f"Built CMake project in {result.output}")
        else:
            print(result.stderr or "CMake build failed", file=sys.stderr)
        return 0 if result.success else 1

    toolchain = discover(args.compiler, allow_download=not args.offline)
    if not toolchain:
        message = "No compiler is available. CLAP could not bootstrap its portable toolchain."
        print(json.dumps({"success": False, "error": message}) if args.json else message, file=sys.stderr)
        return 2
    output = args.output or (Path("main.exe") if os.name == "nt" else Path("main"))
    source_files = args.files
    with tempfile.TemporaryDirectory(prefix="clap-") as temporary:
        generated = []
        try:
            for source in source_files:
                if source.suffix.lower() == ".clap":
                    generated.append(translate_file(source, Path(temporary) / f"{source.stem}.c"))
                else:
                    generated.append(source)
            result = build(generated, output, toolchain, args.flag)
        except ClapSyntaxError as exc:
            if args.json:
                print(json.dumps({"success": False, "error": str(exc)}, ensure_ascii=False))
            else:
                print(str(exc), file=sys.stderr)
            return 1
    if args.json:
        print(_result_json(result))
    else:
        if result.success:
            print(f"Built {result.output} with {toolchain.name}")
        else:
            print(result.stderr or "Build failed", file=sys.stderr)
    if result.success and args.action == "run":
        return subprocess.run([str(result.output)], check=False).returncode
    return 0 if result.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
