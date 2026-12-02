#!/usr/bin/env python3
"""Build the CLAP portable Windows zip used by the winget manifest.

The zip is a self-contained x86-64 Windows layout:

    clap.exe            native launcher, cross-compiled with the pinned Zig
    python/             official python.org embeddable CPython runtime
    python/Lib/site-packages/  clap-compiler plus cmake/ninja wheels

It is assembled without running Windows: pip downloads the exact win_amd64
wheels and they are unpacked as plain zip archives. The launcher forwards
every argument to `python\\python.exe -m clap_compiler` and propagates the
exit code. Because CLAP discovers CMake/Ninja through the bundled Python
package fallback (`_module_binary`), no PATH scripts are needed.
"""

import argparse
import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent

PYTHON_VERSION = "3.12.8"
PYTHON_URL = (
    f"https://www.python.org/ftp/python/{PYTHON_VERSION}/"
    f"python-{PYTHON_VERSION}-embed-amd64.zip"
)
ZIG = os.environ.get(
    "CLAP_ZIG",
    str(Path.home() / ".cache/clap/toolchains/0.17.1/x86_64-linux/zig"),
)


def download(url: str, destination: Path) -> str:
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=60) as response, destination.open("wb") as out:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            digest.update(chunk)
    return digest.hexdigest()


def build_launcher(workdir: Path) -> Path:
    source = ROOT / "packaging/winget/clap-launcher.c"
    output = workdir / "clap.exe"
    subprocess.run(
        [
            ZIG, "cc", "-target", "x86_64-windows-gnu", "-municode", "-O2",
            "-o", str(output), str(source),
        ],
        check=True,
    )
    return output


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("version")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--wheel",
        type=Path,
        help="use this locally built clap-compiler wheel instead of downloading "
        "from PyPI — required during the release workflow, where the release "
        "wheel does not exist on PyPI yet",
    )
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="clap-portable-") as tmp:
        workdir = Path(tmp)
        layout = workdir / "layout"
        python_dir = layout / "python"
        python_dir.mkdir(parents=True)

        archive = workdir / "python-embed.zip"
        digest = download(PYTHON_URL, archive)
        print(f"python embed sha256: {digest}")
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(python_dir)

        wheels_dir = workdir / "wheels"
        wheels_dir.mkdir(exist_ok=True)
        if args.wheel:
            wheel = args.wheel.resolve()
            if not wheel.is_file():
                raise SystemExit(f"--wheel not found: {wheel}")
            shutil.copy2(wheel, wheels_dir / wheel.name)
            print(f"using local wheel {wheel.name}")
        else:
            subprocess.run(
                [
                    sys.executable, "-m", "pip", "download", "--quiet",
                    "--only-binary=:all:", "--platform", "win_amd64",
                    "--python-version", "312", "--implementation", "cp",
                    "--abi", "cp312", "--no-deps", "--dest", str(wheels_dir),
                    f"clap-compiler=={args.version}",
                ],
                check=True,
            )
        # dependencies: cmake and ninja win_amd64 wheels (tomli is unnecessary on 3.12)
        subprocess.run(
            [
                sys.executable, "-m", "pip", "download", "--quiet",
                "--only-binary=:all:", "--platform", "win_amd64",
                "--python-version", "312", "--implementation", "cp",
                "--abi", "cp312", "--no-deps", "--dest", str(wheels_dir),
                "cmake==4.4.5", "ninja==1.13.2",
            ],
            check=True,
        )

        site_packages = python_dir / "Lib" / "site-packages"
        site_packages.mkdir(parents=True)
        scripts_dir = python_dir / "Scripts"
        for wheel in sorted(wheels_dir.glob("*.whl")):
            print(f"unpacking {wheel.name}")
            with zipfile.ZipFile(wheel) as zf:
                zf.extractall(site_packages)

        # wheels ship entry-point binaries under <dist>-<ver>.data/scripts/ in
        # their raw layout; a real pip install relocates them into the
        # environment's Scripts directory. Reproduce that relocation or the
        # ninja package cannot find ninja.exe (cmake works because it keeps
        # binaries inside the module itself).
        scripts_dir.mkdir(exist_ok=True)
        for data_dir in sorted(site_packages.glob("*.data/scripts")):
            for binary in data_dir.iterdir():
                target = scripts_dir / binary.name
                print(f"relocating {binary.name} to Scripts/")
                shutil.copy2(binary, target)
            shutil.rmtree(data_dir)
            try:
                data_dir.parent.rmdir()
            except OSError:
                pass

        # let the embeddable runtime see site-packages
        pth_files = list(python_dir.glob("python3*._pth"))
        if len(pth_files) != 1:
            raise SystemExit("expected exactly one python3*._pth file")
        pth = pth_files[0]
        lines = pth.read_text(encoding="utf-8").splitlines()
        if "Lib\\site-packages" not in lines:
            lines.append("Lib\\site-packages")
        lines = ["import site" if line.strip() == "#import site" else line for line in lines]
        pth.write_text("\n".join(lines) + "\n", encoding="utf-8")

        launcher = build_launcher(workdir)
        shutil.copy2(launcher, layout / "clap.exe")

        shutil.copy2(ROOT / "LICENSE", layout / "LICENSE.txt")
        (layout / "README-portable.txt").write_text(
            "CLAP portable Windows bundle\r\n"
            "===========================\r\n\r\n"
            "Run clap.exe from any directory. The bundle carries its own\r\n"
            "CPython runtime, the clap-compiler package, and pip's CMake/Ninja\r\n"
            "binaries. On first use CLAP downloads its pinned, checksum-verified\r\n"
            "Zig toolchain into the user cache unless a system compiler is selected.\r\n",
            encoding="utf-8",
        )

        args.output.parent.mkdir(parents=True, exist_ok=True)
        if args.output.exists():
            args.output.unlink()
        with zipfile.ZipFile(args.output, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(layout.rglob("*")):
                zf.write(path, path.relative_to(layout))
        print(f"wrote {args.output} ({args.output.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
