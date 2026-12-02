# winget portable artifact

`build_portable.py` assembles the self-contained Windows zip that a truthful
winget package needs:

```
python packaging/winget/build_portable.py 0.44.0 --output clap-compiler-0.44.0-windows-x64-portable.zip
```

The layout is a real portable application rather than a Python-wheel trick:

- `clap.exe` — native launcher cross-compiled from `clap-launcher.c` with the
  pinned Zig toolchain; forwards every argument to the embedded Python and
  propagates the exit code.
- `python/` — the official python.org embeddable CPython 3.12.8 runtime.
- `python/Lib/site-packages/` — the exact PyPI `clap-compiler` wheel plus the
  win_amd64 `cmake` and `ninja` wheels. CLAP discovers the CMake/Ninja binaries
  through its bundled-module fallback, so no PATH scripts are required.

Assembly is cross-platform by design: pip downloads the win_amd64 wheels and
they are unpacked as plain zip archives, so the artifact is reproducible from
Linux CI without wine or a Windows runner. The zip must still be validated on
real Windows before any manifest is written: unpack, run `clap.exe --version`,
`clap.exe init`/`run` in a scratch directory, and a CMake configure.

The 0.44.0 artifact was validated end to end on stripped-PATH Windows
(`clap.exe --version`, `init`/`run`, CMake configure/build/run with the
private toolchain — no system Python or compiler involved) and is attached to
the GitHub release as `clap-portable.zip`.

The manifest draft lives in `manifest/` (zip installer with a portable nested
`clap.exe`). Submission is maintainer-gated: the Microsoft CLA must be signed
once from the maintainer GitHub account before opening the winget-pkgs PR,
and the winget-pkgs pipeline will re-validate the artifact on its own runners.
The legacy 0.35.1 submission in `microsoft/winget-pkgs#493908` is superseded
by this artifact path and should not be treated as current-release coverage.

When a new release is cut, rebuild the zip, validate on Windows, attach it to
the release, and update `InstallerSha256`/version fields in `manifest/`.
