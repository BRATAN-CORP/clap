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

The winget manifest itself is intentionally still absent. Once the artifact is
validated on Windows and attached to a release, the manifest is a zip
installer with a portable nested `clap.exe`; the legacy 0.35.1 submission in
`microsoft/winget-pkgs#493908` is superseded by this artifact path and should
not be treated as current-release coverage.
