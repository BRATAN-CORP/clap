# Packaging plan

CLAP's reference package is the Python package `clap-compiler`. Everything else should be a thin, honest wrapper around it — not a second compiler implementation and not a downloader that hides extra unverified binaries.

Current state:

| Target | Status | Notes |
| --- | --- | --- |
| PyPI | planned | canonical install: `python -m pip install clap-compiler` |
| npm | placeholder | wrapper idea only; npm must not pretend Node can compile C by itself |
| Debian/Ubuntu `.deb` | placeholder | should be generated from the Python wheel rather than a manually copied binary |
| Snap | placeholder | strict confinement needs a real compiler-workspace story before publishing |
| AUR | placeholder | package can reuse system `cmake`/`ninja`, with Python package metadata intact |
| Nix/NixOS | placeholder | should pin Python dependencies and respect `CLAP_CACHE` |
| GitHub Releases | active | source and wheel artifacts are built by `.github/workflows/release.yml` |

Rules for future packages:

1. Never download an unpinned toolchain.
2. Never bypass the SHA-256 and size checks in `clap_compiler.toolchains`.
3. Do not install compilers globally or mutate the user's `PATH`.
4. Keep `clap` as the command name unless a platform forces otherwise.
5. If a package is only a wrapper, say that it is a wrapper.

Publishing PyPI/npm/Snap/AUR/Nix packages requires accounts and credentials that are not stored in this repository.
