# Declared dependencies: doctest in one word

The dependency workflow end-to-end: `doctest` is declared in `clap.toml`
with a pinned URL + SHA-256. The vendored copy is **not** committed —

```bash
clap sync    # downloads, verifies the hash, vendors into vendor/doctest/
clap test    # discovers tests/ and runs everything in it
```

The pin in `clap.toml` is exactly what `clap add doctest` would write —
try it in your own project. Drift or a missing vendor tree fails the build
with the remediation spelled out; `clap sync` repairs it. `clap doctor`
reports dependency health for the project.
