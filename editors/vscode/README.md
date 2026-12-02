# CLAP Compiler VS Code extension scaffold

<img src="media/icon.png" alt="CLAP icon" width="96">

This directory contains the source for the published [CLAP Compiler VS Code extension](https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler).

The extension contributes Command Palette commands for template-based project creation, toolchain bootstrap, build, run, test, coverage reports, project inspection, dependency status, workspace configuration, cleanup, cancellation, and a compact project status item. It activates for `clap.toml`, `CMakeLists.txt`, and ordinary C/C++ workspaces. Commands invoke the configured `clap` executable directly without shell interpolation. In multi-root workspaces they use the folder containing the active editor, falling back to the first folder when no editor is active; independent roots may run commands concurrently while overlapping commands in the same root remain guarded.

Build and test commands are guarded against overlapping execution, show cancellable progress, and terminate the child process tree on cancellation. Project status refreshes after `clap.toml`/`CMakeLists.txt` changes and after C/C++ sources are created or deleted. Missing executable errors include an action that opens the `clap.executablePath` setting.

GCC/Clang-style and MSVC-style compiler diagnostics in command output are parsed into native VS Code diagnostics with source locations and severities. The extension also contributes native tasks with stable `CLAP: …` labels, build/test task groups, compiler problem matchers where useful, shared-terminal presentation, and exact command details.

## Development

```bash
cd editors/vscode
npm ci
npm test
xvfb-run -a npm run test:extension-host       # fake-clap editor integration validation
xvfb-run -a npm run test:extension-host-real  # real CLAP build/test/run/configure validation
xvfb-run -a npm run test:extension-host-multiroot  # concurrent multi-root command/diagnostic validation
npm run package
```

`test:extension-host` downloads the official VS Code test build into `.vscode-test/` (ignored), starts a real extension host against a temporary `clap.toml` workspace, registers all CLAP commands, verifies native task metadata, rejects overlapping commands, exercises cancellation, and verifies diagnostic publication through a fake local `clap` executable. It validates editor integration rather than compiler correctness. The separate multi-root host test opens a two-folder workspace, verifies folder-qualified tasks, runs builds concurrently in both roots, and verifies that diagnostics from both roots remain published simultaneously.

`test:extension-host-real` uses the repository Python package as the configured executable in another temporary workspace and verifies real build, test, run, generated tasks, `compile_commands.json`, and JUnit output. Set `CLAP_SKIP_VSCODE_HOST=1` when running `scripts/ci-local.sh` in an environment where downloading VS Code is undesirable.

`npm run package` creates a `.vsix` file through `@vscode/vsce`; install it locally with VS Code's “Extensions: Install from VSIX...” command. Marketplace publication uses `.github/workflows/publish-vscode.yml` with GitHub OIDC Trusted Publishing and no stored PAT.

The generated `.vscode/tasks.json` integration remains useful even without this extension. This scaffold is for users who want commands, diagnostics, cancellation, native tasks, and status integration in the editor itself.

## Validated UI evidence

These screenshots come from a real VS Code Extension Development Host running the local extension against the real repository CLAP executable:

| Command surface | Native tasks |
|---|---|
| ![CLAP commands in VS Code](../../docs/assets/vscode-command-palette.jpg) | ![Native CLAP tasks in VS Code](../../docs/assets/vscode-native-tasks.jpg) |

| Cancellable execution | Compiler diagnostic |
|---|---|
| ![Cancellable CLAP run progress](../../docs/assets/vscode-cancellable-run.jpg) | ![Compiler diagnostic in VS Code Problems](../../docs/assets/vscode-compiler-diagnostic.jpg) |

## Current limitations

- Multi-root command selection still depends on which editor is active; cancellation of several concurrent commands uses the active editor workspace.
- The extension does not implement a language server; IntelliSense still comes from the recommended Microsoft C/C++ extension and generated `compile_commands.json`.
- MSVC-style parsing is unit-tested, while end-to-end MSVC compiler validation requires a Windows/MSVC environment.
