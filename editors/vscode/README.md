# CLAP Compiler VS Code extension scaffold

This directory contains a local, source-built VS Code extension scaffold for CLAP. It is intentionally not presented as a published Marketplace extension yet.

The extension contributes Command Palette commands for toolchain bootstrap, build, run, test, coverage reports, project inspection, dependency status, workspace configuration, cleanup, and a compact project status item. Commands invoke the configured `clap` executable directly in the first workspace folder without shell interpolation. GCC/Clang-style compiler diagnostics in command output are parsed into native VS Code diagnostics with source locations and severities.

## Development

```bash
cd editors/vscode
npm ci
npm test
xvfb-run -a npm run test:extension-host   # Linux validation without opening a visible window
npm run package
```

`test:extension-host` downloads the official VS Code test build into `.vscode-test/` (ignored), starts a real extension host against a temporary `clap.toml` workspace, registers all CLAP commands, and verifies that `configure`/`build` spawn the configured executable without shell interpolation. It uses a fake local `clap` executable that emits a synthetic warning, so it validates editor integration and diagnostic publication rather than compiler correctness. Set `CLAP_SKIP_VSCODE_HOST=1` when running `scripts/ci-local.sh` in an environment where downloading VS Code is undesirable.

`npm run package` creates a `.vsix` file through `@vscode/vsce`; install it locally with VS Code's “Extensions: Install from VSIX...” command. Marketplace publication still requires a real publisher account and credentials and is outside this repository draft.

The generated `.vscode/tasks.json` integration remains useful even without this extension. This scaffold is for users who want commands and status integration in the editor itself.
