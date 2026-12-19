import base64
import binascii
import json
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
PACKAGING = ROOT / "packaging"
_PYPROJECT = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
VERSION = re.search(r"^version = \"([^\"]+)\"", _PYPROJECT, re.MULTILINE).group(1)
PUBLISHED_VERSION = "0.205.0"
SDIST_SHA256 = "1707c158aaeff7bdd050b3da32cf2379ba6a7497c2dee10ed5dcbf126acc5b6d"
WHEEL_SHA256 = "74d4d3285ab158c1e0f9dcbd9e18ecb253dc864b4432268956e85103f9202edb"


def sri_sha256(hex_digest):
    return "sha256-" + base64.b64encode(binascii.unhexlify(hex_digest)).decode("ascii")


def test_homebrew_formula_is_pinned_to_published_sdist():
    formula = (PACKAGING / "homebrew" / "clap-compiler.rb").read_text(encoding="utf-8")
    assert 'url "https://files.pythonhosted.org/packages/' in formula
    assert f'clap_compiler-{PUBLISHED_VERSION}.tar.gz' in formula
    assert f'sha256 "{SDIST_SHA256}"' in formula
    assert "not been submitted" in formula
    assert "include Language::Python::Virtualenv" in formula
    assert "virtualenv_install_with_resources" in formula
    assert 'libexec/"bin/pip"' not in formula


def test_scoop_manifest_is_pinned_to_published_wheel():
    manifest = json.loads(
        (PACKAGING / "scoop" / "clap-compiler.json").read_text(encoding="utf-8")
    )
    assert manifest["version"] == PUBLISHED_VERSION
    assert manifest["depends"] == ["python", "cmake", "ninja"]
    assert manifest["url"].endswith(f"clap_compiler-{PUBLISHED_VERSION}-py3-none-any.whl#/clap-compiler.zip")
    assert manifest["hash"] == f"sha256:{WHEEL_SHA256}"
    assert manifest["bin"] == "clap.ps1"
    launcher = "\n".join(manifest["pre_install"])
    assert "python -m clap_compiler @args" in launcher
    assert "PYTHONPATH" in launcher


def test_aur_snap_and_nix_versions_and_hashes_match_release_sdist():
    aur = (PACKAGING / "aur" / "PKGBUILD").read_text(encoding="utf-8")
    assert re.search(rf"^pkgver={re.escape(PUBLISHED_VERSION)}$", aur, re.MULTILINE)
    assert f"sha256sums=('{SDIST_SHA256}')" in aur

    snap = (PACKAGING / "snap" / "snapcraft.yaml").read_text(encoding="utf-8")
    assert f"version: '{PUBLISHED_VERSION}'" in snap
    assert f"clap_compiler-{PUBLISHED_VERSION}.tar.gz" in snap
    assert f"source-checksum: sha256/{SDIST_SHA256}" in snap

    nix = (PACKAGING / "nix" / "package.nix").read_text(encoding="utf-8")
    assert f'version = "{PUBLISHED_VERSION}";' in nix
    assert f'hash = "{sri_sha256(SDIST_SHA256)}";' in nix
    assert "dontUseCmakeConfigure = true;" in nix
    assert "dontCheckRuntimeDeps = true;" in nix
    assert "python3Packages.cmake" in nix
    assert "python3Packages.ninja" in nix


def test_npm_and_chocolatey_packages_are_honest_and_pinned():
    npm_package = json.loads((PACKAGING / "npm" / "package.json").read_text(encoding="utf-8"))
    assert npm_package["version"] == PUBLISHED_VERSION
    assert npm_package["bin"] == {"clap": "bin/clap.js"}
    assert "prepare:package" in npm_package["scripts"]

    prepare = (PACKAGING / "npm" / "scripts" / "prepare.js").read_text(encoding="utf-8")
    assert WHEEL_SHA256 in prepare
    assert f"clap_compiler-{PUBLISHED_VERSION}-py3-none-any.whl" in prepare
    assert "SHA-256 mismatch" in prepare

    launcher = (PACKAGING / "npm" / "bin" / "clap.js").read_text(encoding="utf-8")
    assert "python" in launcher and "clap_compiler" in launcher

    nuspec = (PACKAGING / "chocolatey" / "clap-compiler.nuspec").read_text(encoding="utf-8")
    assert f"<version>{PUBLISHED_VERSION}</version>" in nuspec
    assert "hash-pinned PyPI wheel" in nuspec
    install = (PACKAGING / "chocolatey" / "tools" / "chocolateyInstall.ps1").read_text(encoding="utf-8")
    assert WHEEL_SHA256 in install
    assert "Get-ChocolateyWebFile" in install
    assert "Install-BinFile" in install
    launcher = (PACKAGING / "chocolatey" / "tools" / "clap.cmd").read_text(encoding="utf-8")
    assert "python -m clap_compiler" in launcher
    uninstall = (PACKAGING / "chocolatey" / "tools" / "chocolateyUninstall.ps1").read_text(encoding="utf-8")
    assert "Uninstall-BinFile" in uninstall

    winget = (PACKAGING / "winget" / "README.md").read_text(encoding="utf-8")
    assert "build_portable.py" in winget
    assert "manifest/" in winget
    manifest = (PACKAGING / "winget" / "manifest" / "BratanCorp.CLAPCompiler.installer.yaml").read_text(encoding="utf-8")
    assert "InstallerType: zip" in manifest
    assert "clap-portable.zip" in manifest
    assert "PortableCommandAlias: clap" in manifest
    builder = (PACKAGING / "winget" / "build_portable.py").read_text(encoding="utf-8")
    assert "python-3.12.8-embed-amd64.zip" in builder or "PYTHON_VERSION" in builder
    assert "win_amd64" in builder
    launcher_source = (PACKAGING / "winget" / "clap-launcher.c").read_text(encoding="utf-8")
    assert "CreateProcessW" in launcher_source
    assert "clap_compiler" in launcher_source


def test_winget_zip_matches_its_manifest_version():
    manifests = PACKAGING / "winget" / "manifest"
    text = (manifests / "BratanCorp.CLAPCompiler.installer.yaml").read_text(encoding="utf-8")
    version = re.search(r"^PackageVersion: (\S+)$", text, re.M).group(1)
    assert f"InstallerUrl: https://github.com/BRATAN-CORP/clap/releases/download/v{version}/clap-portable.zip" in text
    assert re.search(r"^\s+InstallerSha256: [0-9A-F]{64}$", text, re.M)
    for path in manifests.glob("*.yaml"):
        assert f"PackageVersion: {version}" in path.read_text(encoding="utf-8").splitlines()


def test_windows_demo_and_verification_guide_track_the_published_artifacts():
    demo = (ROOT / "scripts" / "clean-machine-demo.ps1").read_text(encoding="utf-8")
    guide = (ROOT / "docs" / "clean-machine-demo.md").read_text(encoding="utf-8")
    assert f"[string]$Version = '{PUBLISHED_VERSION}'" in demo
    assert f"installs CLAP\n{PUBLISHED_VERSION} from PyPI" in guide
    assert "clap-compiler==$Version" in demo
    assert "CLAP_CACHE" in demo and "Remove-Item" in demo
    assert "0.43.0" in guide
    assert "not a substitute for an independent fresh-VM report" in guide

    text = (ROOT / "docs" / "RELEASE_VERIFICATION.md").read_text(encoding="utf-8")
    assert f"{WHEEL_SHA256}  clap_compiler-{PUBLISHED_VERSION}-py3-none-any.whl" in text
    assert f"{SDIST_SHA256}  clap_compiler-{PUBLISHED_VERSION}.tar.gz" in text
    assert "gh attestation verify" in text


def test_full_release_pin_update_covers_docs_and_portable_zip(tmp_path, monkeypatch):
    import shutil

    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import update_packaging_pins as pins

    shutil.copytree(PACKAGING, tmp_path / "packaging")
    for name in (
        "scripts/clean-machine-demo.ps1", "docs/clean-machine-demo.md",
        "docs/RELEASE_VERIFICATION.md", "tests/test_packaging_manifests.py",
    ):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / name, tmp_path / name)
    monkeypatch.setattr(pins.update_packaging, "ROOT", tmp_path)
    artifacts = {
        "sdist": {
            "digests": {"sha256": "a" * 64},
            "url": "https://files.pythonhosted.org/packages/aa/clap_compiler-9.9.9.tar.gz",
        },
        "wheel": {
            "digests": {"sha256": "b" * 64},
            "url": "https://files.pythonhosted.org/packages/bb/clap_compiler-9.9.9-py3-none-any.whl",
        },
    }
    pins.update("9.9.9", artifacts, "c" * 64)
    manifest = (tmp_path / "packaging/winget/manifest/BratanCorp.CLAPCompiler.installer.yaml").read_text()
    assert "PackageVersion: 9.9.9" in manifest
    assert "/v9.9.9/clap-portable.zip" in manifest
    assert "InstallerSha256: " + "C" * 64 in manifest
    assert "[string]$Version = '9.9.9'" in (tmp_path / "scripts/clean-machine-demo.ps1").read_text()
    assert "9.9.9 from PyPI" in (tmp_path / "docs/clean-machine-demo.md").read_text()
    verify = (tmp_path / "docs/RELEASE_VERIFICATION.md").read_text(encoding="utf-8")
    assert "a" * 64 + "  clap_compiler-9.9.9.tar.gz" in verify
    assert "b" * 64 + "  clap_compiler-9.9.9-py3-none-any.whl" in verify
    assert "published 9.9.9 source archive" in (tmp_path / "packaging/README.md").read_text(encoding="utf-8")


def test_invalid_portable_metadata_stops_before_pypi_edits(tmp_path, monkeypatch):
    import pytest

    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import update_packaging_pins as pins

    monkeypatch.setattr(pins.update_packaging, "ROOT", tmp_path)
    with pytest.raises(ValueError, match="SHA-256"):
        pins.update("9.9.9", {}, "bad")

    path = tmp_path / "packaging/winget/manifest/BratanCorp.CLAPCompiler.installer.yaml"
    path.parent.mkdir(parents=True)
    incomplete = "PackageVersion: 0.50.0\nInstallerSha256: " + "A" * 64 + "\n"
    path.write_text(incomplete, encoding="utf-8")
    with pytest.raises(ValueError, match="InstallerUrl"):
        pins.update("9.9.9", {}, "c" * 64)
    assert path.read_text(encoding="utf-8") == incomplete


def test_packaging_update_script_covers_every_draft_format():
    script = (ROOT / "scripts" / "update_packaging.py").read_text(encoding="utf-8")
    for path in [
        "packaging/homebrew/clap-compiler.rb",
        "packaging/scoop/clap-compiler.json",
        "packaging/aur/PKGBUILD",
        "packaging/snap/snapcraft.yaml",
        "packaging/nix/package.nix",
        "packaging/npm/package.json",
        "packaging/npm/scripts/prepare.js",
        "packaging/chocolatey/clap-compiler.nuspec",
        "packaging/chocolatey/tools/chocolateyInstall.ps1",
        "tests/test_packaging_manifests.py",
    ]:
        assert path in script
    assert "https://pypi.org/pypi/clap-compiler/" in script
    assert "digests" in script and "sha256" in script
    assert "--dry-run" in script


def test_packaging_update_script_rewrites_every_pinned_reference(tmp_path, monkeypatch):
    import importlib.util
    import shutil

    spec = importlib.util.spec_from_file_location(
        "update_packaging", ROOT / "scripts" / "update_packaging.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    shutil.copytree(PACKAGING, tmp_path / "packaging")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_packaging_manifests.py").write_text(
        'PUBLISHED_VERSION = "0.42.0"\n'
        f'SDIST_SHA256 = "{SDIST_SHA256}"\n'
        f'WHEEL_SHA256 = "{WHEEL_SHA256}"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(module, "ROOT", tmp_path)

    artifacts = {
        "sdist": {
            "digests": {"sha256": "a" * 64},
            "url": "https://files.pythonhosted.org/packages/aa/clap_compiler-9.9.9.tar.gz",
        },
        "wheel": {
            "digests": {"sha256": "b" * 64},
            "url": "https://files.pythonhosted.org/packages/bb/clap_compiler-9.9.9-py3-none-any.whl",
        },
    }
    result = module.update("9.9.9", artifacts)
    assert result["version"] == "9.9.9"

    assert 'clap_compiler-9.9.9.tar.gz' in (tmp_path / "packaging/homebrew/clap-compiler.rb").read_text()
    assert '"version": "9.9.9"' in (tmp_path / "packaging/scoop/clap-compiler.json").read_text()
    assert "pkgver=9.9.9" in (tmp_path / "packaging/aur/PKGBUILD").read_text()
    assert "version: '9.9.9'" in (tmp_path / "packaging/snap/snapcraft.yaml").read_text()
    assert 'version = "9.9.9";' in (tmp_path / "packaging/nix/package.nix").read_text()
    assert '"version": "9.9.9"' in (tmp_path / "packaging/npm/package.json").read_text()
    assert "clap_compiler-9.9.9-py3-none-any.whl" in (tmp_path / "packaging/npm/scripts/prepare.js").read_text()
    assert "<version>9.9.9</version>" in (tmp_path / "packaging/chocolatey/clap-compiler.nuspec").read_text()
    assert "$version = '9.9.9'" in (tmp_path / "packaging/chocolatey/tools/chocolateyInstall.ps1").read_text()
    assert 'PUBLISHED_VERSION = "9.9.9"' in (tmp_path / "tests/test_packaging_manifests.py").read_text()
    assert "published 9.9.9 source archive" in (tmp_path / "packaging/README.md").read_text()


def test_docker_packaging_validation_script_is_honest_and_covering_drafts():
    script_path = ROOT / "scripts" / "validate-packaging-docker.sh"
    script = script_path.read_text(encoding="utf-8")
    assert "archlinux:latest" in script
    assert "nixos/nix:latest" in script
    assert "makepkg -f --nodeps" in script
    assert "pacman -U" in script
    assert "nix-build" in script
    assert "aur-validation-pass" in script
    assert "nix-validation-pass" in script
    assert "docker push" not in script
    assert "publish" not in script.lower()


def test_packaging_readme_keeps_drafts_honest():
    readme = (PACKAGING / "README.md").read_text(encoding="utf-8")
    assert "not submitted or published" in readme
    assert "requires accounts, credentials, or approved public infrastructure" in readme
    assert "never download an unpinned toolchain" in readme.lower()


def test_chocolatey_release_automation_skips_cleanly_without_credentials():
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "Chocolatey pack failed" in workflow
    assert "CHOCOLATEY_API_KEY is not configured" in workflow
    assert "configured=false" in workflow
    assert "$published = $null -ne $feed.feed.entry" in workflow
    assert "$published = @($feed.feed.entry).Count -gt 0" not in workflow
    assert "steps.publication.outputs.configured == 'true'" in workflow
    assert "choco push $package.FullName" in workflow
    assert "clap-compiler ${version}" in workflow
    assert "clap-compiler $version:" not in workflow
    assert 'throw "Set the CHOCOLATEY_API_KEY' not in workflow

def test_manual_chocolatey_publication_workflow_is_explicit_and_secret_safe():
    workflow = (ROOT / ".github" / "workflows" / "publish-chocolatey.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch:" in workflow
    assert "default: \"0.43.0\"" in workflow
    assert "environment:" in workflow and "name: chocolatey" in workflow
    assert "python scripts/update_packaging.py $env:INPUT_VERSION" in workflow
    assert "choco pack packaging/chocolatey/clap-compiler.nuspec" in workflow
    assert "community.chocolatey.org/api/v2/Packages" in workflow
    assert "$published = $null -ne $feed.feed.entry" in workflow
    assert "$published = @($feed.feed.entry).Count -gt 0" not in workflow
    assert "choco push $package.FullName" in workflow
    assert "--api-key $env:CHOCOLATEY_API_KEY" in workflow
    assert "secrets.CHOCOLATEY_API_KEY" in workflow
    assert "echo $env:CHOCOLATEY_API_KEY" not in workflow

def test_npm_and_openvsx_manual_publication_workflows_are_secret_safe():
    npm = (ROOT / ".github" / "workflows" / "publish-npm.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch:" in npm
    assert "name: npm" in npm
    assert "python scripts/update_packaging.py" in npm
    assert "npm run prepare:package" in npm
    assert "npm view" in npm and "published=false" in npm
    assert "npm publish --access public" in npm
    assert "secrets.NPM_TOKEN" in npm
    assert "echo $NODE_AUTH_TOKEN" not in npm

    openvsx = (ROOT / ".github" / "workflows" / "publish-openvsx.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch:" in openvsx
    assert "name: openvsx" in openvsx
    assert "npm test" in openvsx
    assert "ovsx@1.4.0 create-namespace bratan-corp" in openvsx
    assert "ovsx@1.4.0 publish" in openvsx
    assert "secrets.OVSX_PAT" in openvsx
    assert "echo $OVSX_PAT" not in openvsx


def test_package_version_syncs_across_sources():
    """the 0.157.0 wheel shipped reporting itself as 0.156.0 because
    __init__.__version__ drifted from pyproject — the release pipeline
    publishes whatever pyproject says while --version reads the module."""
    import re
    init = (ROOT / "src" / "clap_compiler" / "__init__.py").read_text(encoding="utf-8")
    pyproject_version = re.search(r'^version = "([^"]+)"', _PYPROJECT, re.M).group(1)
    init_version = re.search(r'^__version__ = "([^"]+)"', init, re.M).group(1)
    assert init_version == pyproject_version
