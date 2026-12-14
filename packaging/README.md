See `../docs/PUBLISHING.md` for account, credential, legal, and publication-order requirements.

# Packaging plan

CLAP's reference package is the Python package `clap-compiler`. Everything else should be a thin, honest wrapper around it — not a second compiler implementation and not a downloader that hides extra unverified binaries.

Current state:

| Target | Status | Notes |
| --- | --- | --- |
| PyPI | published | canonical install: `python -m pip install clap-compiler` |
| npm | packaging draft | `npm/` wraps the hash-verified Python wheel with Node/Python launch glue; locally packed and smoke-validated, not published |
| Homebrew | packaging draft | `homebrew/clap-compiler.rb` installs the pinned PyPI sdist in a Python virtualenv and uses Homebrew CMake/Ninja; natively validated on macOS but not submitted or published |
| Scoop | published in `BRATAN-CORP/scoop-clap` | `scoop/clap-compiler.json` extracts the pinned PyPI wheel as a zip payload, depends on Scoop Python/CMake/Ninja, and generates a Python launcher; natively validated on Windows and published in the existing public bucket |
| Chocolatey | submitted; in moderation | `chocolatey/` downloads and checksum-verifies the pinned PyPI wheel, extracts it, and uses Chocolatey shim helpers; version 0.43.0 was pushed to the Community Repository and awaits moderation approval; the automated 0.44.0 push during the release workflow received a 403 Forbidden from push.chocolatey.org, which needs account-side investigation before the next push |
| winget | manifest draft | The portable ZIP, launcher and local manifests are in [winget/](winget/README.md). A draft is not a published winget package. |
| Debian/Ubuntu `.deb` | buildable draft | `debian/build-deb.sh` generates a local binary package from the wheel |
| Snap | build and install validated | `snap/snapcraft.yaml` uses classic confinement because compilers need workspace access; validated 2026-12-02: `snapcraft pack` succeeds in a managed core24 LXD instance, and the dangerous-installed snap ran `init`/`run` end to end (exit 0, `Hello from CLAP`). The store command is namespaced as `clap-compiler.clap` until an auto-alias for `clap` is granted |
| AUR | packaging draft | `aur/PKGBUILD` builds the release sdist and uses system `cmake`/`ninja`; Docker-based Arch validation passed but it is not submitted or published |
| Nix/NixOS | packaging draft | `nix/package.nix` builds the release sdist and wraps `clap` with Nix CMake/Ninja; Docker-based Nix validation passed but it is not submitted or published |
| GitHub Releases | active | source and wheel artifacts are built by `.github/workflows/release.yml` |


After a release is visible on PyPI, set `version` to its exact version number.
Preview the artifact URLs and hashes before updating:

```bash
python scripts/update_packaging.py "$version" --dry-run
```

Use **one** of these local update paths:

- For PyPI-based drafts and the Windows demo, run `python scripts/update_packaging.py "$version"`.
  It does not update winget, which needs a separate portable ZIP.
- Once `clap-portable.zip` is attached to the GitHub release, run
  `python scripts/update_packaging_pins.py "$version"`. This includes the PyPI
  updates, hashes the portable ZIP, updates winget and runs the packaging tests.

Neither command publishes packages, tags a release or changes `pyproject.toml`.
Check a local change with `python -m pytest tests/test_packaging_manifests.py`.

Rules for future packages:


1. Never download an unpinned toolchain.
2. Never bypass the SHA-256 and size checks in `clap_compiler.toolchains`.
3. Do not install compilers globally or mutate the user's `PATH`.
4. Keep `clap` as the command name unless a platform forces otherwise.
5. If a package is only a wrapper, say that it is a wrapper.

The Debian draft is intentionally simple: it requires Python 3.11+ so `tomllib` comes from the standard library, then uses system CMake and Ninja instead of bundling their pip packages. The npm draft deliberately avoids a second compiler implementation: package preparation verifies and vendors the exact PyPI wheel, installation extracts it through Python's standard library, and the Node launcher delegates to `python -m clap_compiler`. Python remains an explicit runtime prerequisite.

The Homebrew, AUR, Snap, and Nix drafts are pinned to the published 0.172.0 source archive; the Scoop draft is pinned to the published 0.172.0 wheel. Both artifact classes carry SHA-256 verification. Publishing Homebrew/npm/Snap/AUR/Nix packages still requires accounts, credentials, or approved public infrastructure that is not stored in this repository. Scoop and the VS Code Marketplace are already published; Chocolatey is submitted and awaiting moderation.
