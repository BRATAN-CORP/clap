# multitarget — one clap.toml, three artifacts

A workspace-shaped project: a static library both executables link against.

```
clap build              # builds core, then server and client
clap run --only server  # builds what server needs, runs it
clap dist               # per-platform archives carrying both executables
```

The `link = ["core"]` edges resolve to the exact archive the sibling
target produced, so cross-compiling to windows (`clap build --profile
windows-x86_64`) links `libcore.lib` correctly without any flag surgery.
