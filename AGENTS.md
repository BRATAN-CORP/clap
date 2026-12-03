# Guidance for AI agents working with CLAP

CLAP is designed to be safe for autonomous agents: every command is non-interactive, fails loudly with a nonzero exit code, and can emit machine-readable JSON instead of human output.

## Invoking CLAP programmatically

- Always pass `--json` when consuming output programmatically. JSON output is additive-stable: new fields may appear, existing ones keep their meaning.
- Never parse human output or progress text; it is not a stable interface.
- Use `clap inspect .` to discover the project layout, toolchain resolution, dependency locks, and cache state before and after making changes.
- Use `clap doctor` to diagnose environment problems instead of probing manually.
- In a directory that already has C/C++ sources, use `clap init --adopt .` — it writes only clap.toml adopting existing sources instead of refusing or scaffolding over them.
- For third-party libraries, prefer the declarative workflow: `clap add <name>` uses the curated hash-verified pins (doctest, cjson, sqlite, nlohmann-json) and `clap add <url>` pins anything else in one step, `clap sync` reproduces the pins exactly, and builds then need zero extra flags. Use `clap deps` as the fail-fast gate before building: it exits non-zero when anything is missing or drifted. Edit `clap.toml` pins only when changing versions deliberately — never patch files inside `vendor/`; repair is always `clap sync`.
- Cross-compilation needs no orchestration: `--profile` selects a documented target, and on Linux hosts `clap run`/`clap test` execute foreign-architecture artifacts transparently when qemu-user is present — check `clap doctor` cross-run lines before assuming.

## Behavioral contract

- Failed builds/tests return nonzero and carry structured diagnostics in JSON mode; do not retry blindly — fix the source or flags.
- CLAP never installs system packages, never modifies the host compiler setup, and never writes outside the project directory and the user cache (`clap clean --cache` removes both build output and cache).
- Network access happens only for the pinned Zig toolchain download, the pinned doctest bootstrap, explicit `clap vendor` fetches, and vcpkg/bootstrapper flows the user explicitly opted into. `--offline` fails closed instead of downloading.

## Working on this repository

- Run `scripts/ci-local.sh` before opening a pull request; it mirrors the GitHub CI gate.
- Tests are pytest-based in `tests/`; extension unit tests run with `npm test` in `editors/vscode/`.
- Do not claim platform behavior (Windows/macOS) without validation evidence; see `docs/PLATFORM_VALIDATION.md` for how evidence is recorded.
- Packaging pins (homebrew/scoop/aur/snap/nix/winget/chocolatey/npm) must move together with `tests/test_packaging_manifests.py` constants or CI fails. Use `python scripts/update_packaging_pins.py <version>` after the release workflow publishes — never edit the pins by hand.
