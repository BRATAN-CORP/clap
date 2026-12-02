# pkg-config zlib example

This example resolves zlib through `pkg-config`; CLAP adds the reported compile and linker flags to the direct build.

Prerequisites: the `pkg-config`/`pkgconf` executable plus a C compiler-visible zlib installation and a `zlib.pc` file. Examples: `zlib1g-dev` on Debian/Ubuntu, `zlib-devel` on Fedora, `pkgconf` on macOS/Homebrew (the macOS SDK exposes a system `zlib.pc`), or a pkg-config-visible zlib installation on Windows. CLAP does not install these system dependencies automatically.

```bash
cd examples/pkg-config-zlib
clap lock   # optional: record exact pkg-config resolution in clap.lock.json
clap run
clap deps   # inspect lock/version status
# use --no-lock (or --ignore-lock) only for a one-off diagnosis
```

If `clap.lock.json` exists, later builds verify that the installed zlib version still matches the locked version.
