# pkg-config zlib example

This example resolves zlib through `pkg-config`; CLAP adds the reported compile and linker flags to the direct build.

Prerequisites: a C compiler-visible zlib installation and a `zlib.pc` file (`zlib1g-dev` on Debian/Ubuntu, `zlib-devel` on Fedora, or an equivalent pkg-config-visible installation).

```bash
cd examples/pkg-config-zlib
clap lock   # optional: record exact pkg-config resolution in clap.lock.json
clap run
clap deps   # inspect lock/version status
```

If `clap.lock.json` exists, later builds verify that the installed zlib version still matches the locked version.
