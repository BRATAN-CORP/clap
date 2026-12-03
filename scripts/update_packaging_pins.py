#!/usr/bin/env python3
"""Re-pin every packaging manifest to a published release.

Usage: python scripts/update_packaging_pins.py 0.48.0 [--zip-sha256 HEX]

Fetches the published wheel/sdist URLs and SHA-256 digests from the PyPI
JSON API, hashes the GitHub release portable zip (downloaded unless
--zip-sha256 is given), rewrites every manifest under packaging/ plus the
test constants, and verifies with the packaging test module. Run
`python -m pytest tests/test_packaging_manifests.py` afterwards; the script
also runs it itself and fails nonzero on mismatch.
"""

import argparse
import base64
import binascii
import hashlib
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent.parent
PACKAGING = ROOT / "packaging"


def pypi_artifacts(version):
    url = f"https://pypi.org/pypi/clap-compiler/{version}/json"
    with urllib.request.urlopen(url, timeout=30) as response:
        data = json.load(response)
    artifacts = {}
    for item in data["urls"]:
        if item["filename"].endswith(".whl"):
            artifacts["wheel"] = (item["url"], item["digests"]["sha256"])
        elif item["filename"].endswith(".tar.gz"):
            artifacts["sdist"] = (item["url"], item["digests"]["sha256"])
    if len(artifacts) != 2:
        raise SystemExit(f"PyPI release {version} does not have both wheel and sdist: {sorted(artifacts)}")
    return artifacts


def portable_zip_sha256(version):
    url = f"https://github.com/BRATAN-CORP/clap/releases/download/v{version}/clap-portable.zip"
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=120) as response:
        while chunk := response.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def sri(hex_digest):
    return "sha256-" + base64.b64encode(binascii.unhexlify(hex_digest)).decode("ascii")


def replace(path, pattern, replacement, count=0, flags=0):
    text = path.read_text(encoding="utf-8")
    new, n = re.subn(pattern, replacement, text, count=count, flags=flags)
    if n == 0:
        raise SystemExit(f"no match in {path.name} for {pattern!r}")
    path.write_text(new, encoding="utf-8")
    return n


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("version")
    parser.add_argument("--zip-sha256", default=None)
    args = parser.parse_args()
    version = args.version

    artifacts = pypi_artifacts(version)
    wheel_url, wheel_sha = artifacts["wheel"]
    sdist_url, sdist_sha = artifacts["sdist"]
    zip_sha = args.zip_sha256 or portable_zip_sha256(version)
    print(f"wheel {wheel_sha}\nsdist {sdist_sha}\nzip   {zip_sha}")

    old = re.compile(r"0\.4[0-9]\.[0-9]+")

    tests = ROOT / "tests" / "test_packaging_manifests.py"
    replace(tests, r'PUBLISHED_VERSION = "[^"]+"', f'PUBLISHED_VERSION = "{version}"', count=1)
    replace(tests, r'SDIST_SHA256 = "[0-9a-f]{64}"', f'SDIST_SHA256 = "{sdist_sha}"', count=1)
    replace(tests, r'WHEEL_SHA256 = "[0-9a-f]{64}"', f'WHEEL_SHA256 = "{wheel_sha}"', count=1)

    replace(PACKAGING / "homebrew" / "clap-compiler.rb",
            r'url "https://files\.pythonhosted\.org/packages/[^"]+"', f'url "{sdist_url}"', count=1)
    replace(PACKAGING / "homebrew" / "clap-compiler.rb",
            r'sha256 "[0-9a-f]{64}"', f'sha256 "{sdist_sha}"', count=1)

    scoop = PACKAGING / "scoop" / "clap-compiler.json"
    replace(scoop, r'"version": "[^"]+"', f'"version": "{version}"', count=1)
    replace(scoop, r'"url": "https://files\.pythonhosted\.org/packages/[^"]+"',
            f'"url": "{wheel_url}#/clap-compiler.zip"', count=1)
    replace(scoop, r'"hash": "sha256:[0-9a-f]{64}"', f'"hash": "sha256:{wheel_sha}"', count=1)

    replace(PACKAGING / "aur" / "PKGBUILD", r'^pkgver=.+$', f"pkgver={version}", count=1, flags=re.M)
    replace(PACKAGING / "aur" / "PKGBUILD", r"sha256sums=\('[0-9a-f]{64}'\)", f"sha256sums=('{sdist_sha}')", count=1)

    snap = PACKAGING / "snap" / "snapcraft.yaml"
    replace(snap, r"^version: '.+'$", f"version: '{version}'", count=1, flags=re.M)
    replace(snap, r"source: https://github\.com/BRATAN-CORP/clap/releases/download/v[^\s]+",
            f"source: https://github.com/BRATAN-CORP/clap/releases/download/v{version}/clap_compiler-{version}.tar.gz", count=1)
    replace(snap, r"source-checksum: sha256/[0-9a-f]{64}", f"source-checksum: sha256/{sdist_sha}", count=1)

    nix = PACKAGING / "nix" / "package.nix"
    replace(nix, r'version = "[^"]+";', f'version = "{version}";', count=1)
    replace(nix, r'hash = "sha256-[^"]+";', f'hash = "{sri(sdist_sha)}";', count=1)

    replace(PACKAGING / "npm" / "package.json", r'"version": "[^"]+"', f'"version": "{version}"', count=1)
    prepare = PACKAGING / "npm" / "scripts" / "prepare.js"
    replace(prepare, r"const url = 'https://files\.pythonhosted\.org/packages/[^']+';", f"const url = '{wheel_url}';", count=1)
    replace(prepare, r"const expectedSha256 = '[0-9a-f]{64}';", f"const expectedSha256 = '{wheel_sha}';", count=1)

    replace(PACKAGING / "chocolatey" / "clap-compiler.nuspec", r"<version>[^<]+</version>", f"<version>{version}</version>", count=1)
    ps1 = PACKAGING / "chocolatey" / "tools" / "chocolateyInstall.ps1"
    replace(ps1, r"\$version = '[^']+'", f"$version = '{version}'", count=1)
    replace(ps1, r"\$url = 'https://files\.pythonhosted\.org/packages/[^']+'", f"$url = '{wheel_url}'", count=1)
    replace(ps1, r"\$sha256 = '[0-9a-f]{64}'", f"$sha256 = '{wheel_sha}'", count=1)

    for manifest in (PACKAGING / "winget" / "manifest").glob("*.yaml"):
        text = manifest.read_text(encoding="utf-8")
        text = re.sub(r"PackageVersion: .+", f"PackageVersion: {version}", text)
        text = re.sub(r"/v0\.4[0-9.]+/clap-portable\.zip", f"/v{version}/clap-portable.zip", text)
        text = re.sub(r"InstallerSha256: [0-9A-F]{64}", f"InstallerSha256: {zip_sha.upper()}", text)
        manifest.write_text(text, encoding="utf-8")

    result = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/test_packaging_manifests.py", "-x", "-q"],
        cwd=ROOT, capture_output=True, text=True,
    )
    print(result.stdout.strip().splitlines()[-1] if result.stdout.strip() else result.stderr.strip()[-200:])
    if result.returncode != 0:
        print(result.stdout[-1500:], file=sys.stderr)
        raise SystemExit("packaging manifest tests failed after re-pinning")
    print(f"all packaging manifests pinned to {version}")


if __name__ == "__main__":
    main()
