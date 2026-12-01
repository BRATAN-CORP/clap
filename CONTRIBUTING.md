# Contributing to CLAP

CLAP is small on purpose. The best contributions keep that feeling intact: a person installs one Python package, types `clap run main.c`, and does not have to care which compiler had to appear underneath.

## Ground rules

- CLAP is a zero-setup C/C++ compiler frontend. It is not a new C-like language.
- Toolchain downloads must be pinned and verified. No surprise “latest” binaries.
- Features need real behavior behind them: parser support, tests, documentation, and preferably CI coverage.
- Windows is a first-class target, not an afterthought. Think about MSVC, paths with spaces, `.exe` suffixes, and cross-compilation.
- Do not claim PyPI, npm, Snap, Debian, AUR, or Nix packages are published until they actually are.

## Local development

```bash
python -m pip install -e '.[dev]'
python -m ruff check src tests
python -m pytest -q
# or the complete local validation gate used before maintainer pushes:
bash scripts/ci-local.sh
```

Useful smoke checks:

```bash
clap run examples/hello.c --system --offline
clap build examples/hello.c --system --offline --ninja
clap build examples/hello.c --system --offline --dry-run --json
clap doctor --probe
```

## Pull requests

Keep commits readable and scoped. A good PR usually does one thing: implement the behavior, add tests, update documentation, then prepare the release metadata. If CI is red, say why in the PR instead of hiding it. GitHub Actions is intentionally lightweight because public-platform smoke coverage is validated locally/by maintainers; run `bash scripts/ci-local.sh` before pushing substantive changes.

Do not force-push over someone else's review without a reason. Rebase onto `main` before merge and delete the topic branch afterward.

## Reporting bugs

Include the command you ran, the operating system, whether you used `--system` or the private Zig toolchain, and the JSON output when possible:

```bash
clap build main.c --json
clap doctor --json --probe
```

That output is deliberately machine-readable. Paste the important parts; no need to dump hundreds of lines of compiler noise.
