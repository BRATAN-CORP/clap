import base64
import binascii
import json
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
PACKAGING = ROOT / "packaging"
_PYPROJECT = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
VERSION = re.search(r"^version = \"([^\"]+)\"", _PYPROJECT, re.MULTILINE).group(1)
SDIST_SHA256 = "f64d74f529bb939f0291ea3654485bc00fd71a88f62a92df08baefc163fe5e13"
WHEEL_SHA256 = "9e2c5d146732253bf0644f5444d3298233ec5ee337c7cad5314930a993b77df1"


def sri_sha256(hex_digest):
    return "sha256-" + base64.b64encode(binascii.unhexlify(hex_digest)).decode("ascii")


def test_homebrew_formula_is_pinned_to_published_sdist():
    formula = (PACKAGING / "homebrew" / "clap-compiler.rb").read_text(encoding="utf-8")
    assert 'url "https://files.pythonhosted.org/packages/' in formula
    assert f'clap_compiler-{VERSION}.tar.gz' in formula
    assert f'sha256 "{SDIST_SHA256}"' in formula
    assert "not been submitted" in formula
    assert "include Language::Python::Virtualenv" in formula
    assert "virtualenv_install_with_resources" in formula
    assert 'libexec/"bin/pip"' not in formula


def test_scoop_manifest_is_pinned_to_published_wheel():
    manifest = json.loads(
        (PACKAGING / "scoop" / "clap-compiler.json").read_text(encoding="utf-8")
    )
    assert manifest["version"] == VERSION
    assert manifest["depends"] == ["python", "cmake", "ninja"]
    assert manifest["url"].endswith(f"clap_compiler-{VERSION}-py3-none-any.whl#/clap-compiler.zip")
    assert manifest["hash"] == f"sha256:{WHEEL_SHA256}"
    assert manifest["bin"] == "clap.ps1"
    launcher = "\n".join(manifest["pre_install"])
    assert "python -m clap_compiler @args" in launcher
    assert "PYTHONPATH" in launcher


def test_aur_snap_and_nix_versions_and_hashes_match_release_sdist():
    aur = (PACKAGING / "aur" / "PKGBUILD").read_text(encoding="utf-8")
    assert re.search(rf"^pkgver={re.escape(VERSION)}$", aur, re.MULTILINE)
    assert f"sha256sums=('{SDIST_SHA256}')" in aur

    snap = (PACKAGING / "snap" / "snapcraft.yaml").read_text(encoding="utf-8")
    assert f"version: '{VERSION}'" in snap
    assert f"clap_compiler-{VERSION}.tar.gz" in snap
    assert f"source-checksum: sha256/{SDIST_SHA256}" in snap

    nix = (PACKAGING / "nix" / "package.nix").read_text(encoding="utf-8")
    assert f'version = "{VERSION}";' in nix
    assert f'hash = "{sri_sha256(SDIST_SHA256)}";' in nix


def test_packaging_readme_keeps_drafts_honest():
    readme = (PACKAGING / "README.md").read_text(encoding="utf-8")
    assert "not submitted or published" in readme
    assert "requires accounts and credentials" in readme
    assert "never download an unpinned toolchain" in readme.lower()
