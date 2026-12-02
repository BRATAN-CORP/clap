# CLAP Compiler VS Code extension scaffold

This directory contains a local, source-built VS Code extension scaffold for CLAP. It is intentionally not presented as a published Marketplace extension yet.

The extension contributes Command Palette commands for toolchain bootstrap, build, run, test, coverage reports, project inspection, dependency status, workspace configuration, cleanup, and a compact project status item. Commands invoke the configured `clap` executable directly in the first workspace folder without shell interpolation.

## Development

```bash
cd editors/vscode
npm ci
npm test
npm run package
```

`npm run package` creates a `.vsix` file through `@vscode/vsce`; install it locally with VS Code's “Extensions: Install from VSIX...” command. Marketplace publication still requires a real publisher account and credentials and is outside this repository draft.

The generated `.vscode/tasks.json` integration remains useful even without this extension. This scaffold is for users who want commands and status integration in the editor itself.
