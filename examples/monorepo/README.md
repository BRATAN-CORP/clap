# monorepo — path dependencies between clap projects

The shape real multi-project C codebases have: `app/` consumes the sibling
`core/` library by path. Nothing is vendored or copied — `clap build` in
`app/` builds the library in place, incrementally, for the same target, and
links its archive directly.

```bash
cd app && clap run
```

Cross-compiling the consumer cross-compiles the dependency:

```bash
cd app && clap build --profile windows-x86_64
```

Edit `core/src/core.c` and the next build in `app/` rebuilds the library
*and* relinks the executable — the archive is a real input of the link
edge, not just a flag.
