# clap-compiler npm wrapper draft

This directory is an unpublished npm packaging draft. It is a transparent wrapper around the pinned Python wheel: it does not implement a compiler in Node.js and it does not download an unpinned compiler.

Before packing, run `npm run prepare:package`. That maintainer-side step downloads the exact published PyPI wheel, verifies its SHA-256, and stores it under `vendor/`. `vendor/.npmignore` deliberately overrides the git ignore rule for the wheel so the generated npm package contains that wheel while excluding only the install-time `extracted/` directory. At install time the `postinstall` script extracts the wheel with Python's standard-library `zipfile` module; at runtime `bin/clap.js` executes `python -m clap_compiler` with the extracted package first on `PYTHONPATH`.

Python 3.10+ must already be installed and available as `python3`, `python`, or Windows `py -3`. CLAP itself downloads and verifies its pinned Zig toolchain on first compiler use unless the user chooses a system/offline compiler.

Publication requires an npm account and release credentials; none are stored here.
