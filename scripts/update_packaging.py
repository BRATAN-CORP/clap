#!/usr/bin/env python3
"""Update packaging drafts from the pinned artifacts published on PyPI."""

import argparse
import base64
import json
import re
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def fetch_artifacts(version):
    url = f"https://pypi.org/pypi/clap-compiler/{version}/json"
    with urllib.request.urlopen(url, timeout=30) as response:
        payload = json.load(response)
    artifacts = {}
    for item in payload["urls"]:
        filename = item["filename"]
        if item["packagetype"] == "sdist" and filename.endswith(".tar.gz"):
            artifacts["sdist"] = item
        elif item["packagetype"] == "bdist_wheel" and filename.endswith("py3-none-any.whl"):
            artifacts["wheel"] = item
    missing = {"sdist", "wheel"} - artifacts.keys()
    if missing:
        raise ValueError(f"PyPI release {version} is missing: {', '.join(sorted(missing))}")
    return artifacts


def replace_regex(path, pattern, replacement):
    text = path.read_text(encoding="utf-8")
    updated, count = re.subn(pattern, replacement, text, count=1, flags=re.MULTILINE)
    if count != 1:
        raise ValueError(f"{path}: pattern did not match exactly once: {pattern}")
    path.write_text(updated, encoding="utf-8")


def update(version, artifacts):
    sdist = artifacts["sdist"]
    wheel = artifacts["wheel"]
    sdist_sha = sdist["digests"]["sha256"]
    wheel_sha = wheel["digests"]["sha256"]
    sdist_url = sdist["url"]
    wheel_url = wheel["url"]
    nix_hash = "sha256-" + base64.b64encode(bytes.fromhex(sdist_sha)).decode("ascii")

    homebrew = ROOT / "packaging/homebrew/clap-compiler.rb"
    replace_regex(homebrew, r'url "https://files\.pythonhosted\.org/packages/[^"]+"', f'url "{sdist_url}"')
    replace_regex(homebrew, r'sha256 "[0-9a-f]{64}"', f'sha256 "{sdist_sha}"')

    scoop_path = ROOT / "packaging/scoop/clap-compiler.json"
    scoop = json.loads(scoop_path.read_text(encoding="utf-8"))
    scoop["version"] = version
    scoop["url"] = wheel_url + "#/clap-compiler.zip"
    scoop["hash"] = "sha256:" + wheel_sha
    scoop_path.write_text(json.dumps(scoop, indent=2) + "\n", encoding="utf-8")

    aur = ROOT / "packaging/aur/PKGBUILD"
    replace_regex(aur, r"^pkgver=.*$", f"pkgver={version}")
    replace_regex(aur, r"sha256sums=\('[0-9a-f]{64}'\)", f"sha256sums=('{sdist_sha}')")

    snap = ROOT / "packaging/snap/snapcraft.yaml"
    replace_regex(snap, r"^version: '[^']+'", f"version: '{version}'")
    replace_regex(
        snap,
        r"source: https://github\.com/BRATAN-CORP/clap/releases/download/v[^/]+/clap_compiler-[^/]+\.tar\.gz",
        f"source: https://github.com/BRATAN-CORP/clap/releases/download/v{version}/clap_compiler-{version}.tar.gz",
    )
    replace_regex(snap, r"source-checksum: sha256/[0-9a-f]{64}", f"source-checksum: sha256/{sdist_sha}")

    nix = ROOT / "packaging/nix/package.nix"
    replace_regex(nix, r'version = "[^"]+";', f'version = "{version}";')
    replace_regex(nix, r'hash = "sha256-[^"]+";', f'hash = "{nix_hash}";')

    npm_package_path = ROOT / "packaging/npm/package.json"
    npm_package = json.loads(npm_package_path.read_text(encoding="utf-8"))
    npm_package["version"] = version
    npm_package_path.write_text(json.dumps(npm_package, indent=2) + "\n", encoding="utf-8")
    npm_prepare = ROOT / "packaging/npm/scripts/prepare.js"
    replace_regex(npm_prepare, r"const url = 'https://files\.pythonhosted\.org/packages/[^']+';", f"const url = '{wheel_url}';")
    replace_regex(npm_prepare, r"const expectedSha256 = '[0-9a-f]{64}';", f"const expectedSha256 = '{wheel_sha}';")

    nuspec = ROOT / "packaging/chocolatey/clap-compiler.nuspec"
    replace_regex(nuspec, r"<version>[^<]+</version>", f"<version>{version}</version>")
    chocolatey = ROOT / "packaging/chocolatey/tools/chocolateyInstall.ps1"
    replace_regex(chocolatey, r"\$version = '[^']+'", f"$version = '{version}'")
    replace_regex(chocolatey, r"\$url = 'https://files\.pythonhosted\.org/packages/[^']+'", f"$url = '{wheel_url}'")
    replace_regex(chocolatey, r"\$sha256 = '[0-9a-f]{64}'", f"$sha256 = '{wheel_sha}'")

    tests = ROOT / "tests/test_packaging_manifests.py"
    replace_regex(tests, r'PUBLISHED_VERSION = "[^"]+"', f'PUBLISHED_VERSION = "{version}"')
    replace_regex(tests, r'SDIST_SHA256 = "[0-9a-f]{64}"', f'SDIST_SHA256 = "{sdist_sha}"')
    replace_regex(tests, r'WHEEL_SHA256 = "[0-9a-f]{64}"', f'WHEEL_SHA256 = "{wheel_sha}"')

    packaging_readme = ROOT / "packaging/README.md"
    replace_regex(
        packaging_readme,
        r"The Homebrew, AUR, Snap, and Nix drafts are pinned to the published [^ ]+ source archive; the Scoop draft is pinned to the published [^ ]+ wheel\.",
        f"The Homebrew, AUR, Snap, and Nix drafts are pinned to the published {version} source archive; the Scoop draft is pinned to the published {version} wheel.",
    )

    demo_script = ROOT / "scripts/clean-machine-demo.ps1"
    if demo_script.exists():
        replace_regex(demo_script, r"\[string\]\$Version = '[^']+'", f"[string]$Version = '{version}'")
    demo_doc = ROOT / "docs/clean-machine-demo.md"
    if demo_doc.exists():
        replace_regex(demo_doc, r"installs CLAP\n[^\n]+from PyPI", f"installs CLAP\n{version} from PyPI")

    release_doc = ROOT / "docs/RELEASE_VERIFICATION.md"
    if release_doc.exists():
        replace_regex(release_doc, r"For `[^`]+`, the published hashes are:", f"For `{version}`, the published hashes are:")
        replace_regex(release_doc, r"[0-9a-f]{64}  clap_compiler-[^\n]+\.whl", f"{wheel_sha}  clap_compiler-{version}-py3-none-any.whl")
        replace_regex(release_doc, r"[0-9a-f]{64}  clap_compiler-[^\n]+\.tar\.gz", f"{sdist_sha}  clap_compiler-{version}.tar.gz")
        release_doc_text = release_doc.read_text(encoding="utf-8")
        release_doc_text = re.sub(
            r"clap_compiler-[0-9]+(?:\.[0-9]+)*-py3-none-any\.whl",
            f"clap_compiler-{version}-py3-none-any.whl",
            release_doc_text,
        )
        release_doc.write_text(release_doc_text, encoding="utf-8")

    clap_tests = ROOT / "tests/test_clap.py"
    if clap_tests.exists() and 'test_release_verification_docs_include_current_hashes' in clap_tests.read_text(encoding="utf-8"):
        replace_regex(clap_tests, r'assert "[0-9a-f]{64}" in text\n    assert "[0-9a-f]{64}" in text', f'assert "{wheel_sha}" in text\n    assert "{sdist_sha}" in text')

    return {
        "version": version,
        "sdist_sha256": sdist_sha,
        "wheel_sha256": wheel_sha,
        "sdist_url": sdist_url,
        "wheel_url": wheel_url,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="published clap-compiler version to pin")
    parser.add_argument("--dry-run", action="store_true", help="fetch and print artifact metadata without editing files")
    args = parser.parse_args()
    artifacts = fetch_artifacts(args.version)
    if args.dry_run:
        result = {
            "version": args.version,
            "sdist_sha256": artifacts["sdist"]["digests"]["sha256"],
            "wheel_sha256": artifacts["wheel"]["digests"]["sha256"],
            "sdist_url": artifacts["sdist"]["url"],
            "wheel_url": artifacts["wheel"]["url"],
        }
    else:
        result = update(args.version, artifacts)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
