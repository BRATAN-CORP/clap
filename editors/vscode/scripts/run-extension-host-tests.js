const fs = require("fs");
const os = require("os");
const path = require("path");
const { downloadAndUnzipVSCode, runTests } = require("@vscode/test-electron");

async function main() {
  const extensionDevelopmentPath = path.resolve(__dirname, "..");
  const workspace = fs.mkdtempSync(path.join(os.tmpdir(), "clap-vscode-workspace-"));
  fs.writeFileSync(path.join(workspace, "clap.toml"), '[project]\nsources = ["main.c"]\n', "utf8");
  fs.writeFileSync(path.join(workspace, "main.c"), "int main(void){return 0;}\n", "utf8");

  const bin = path.join(workspace, "bin");
  fs.mkdirSync(bin);
  const executable = path.join(bin, process.platform === "win32" ? "clap-fake.cmd" : "clap-fake");
  const log = path.join(workspace, "clap-invocations.log");
  if (process.platform === "win32") {
    fs.writeFileSync(
      executable,
      `@echo off\r\necho %*>> "${log}"\r\nif "%1"=="inspect" echo {"project":{"sources":["main.c"],"output":"main"}}\r\nif "%1"=="build" timeout /t 1 /nobreak ^>nul\r\nif "%1"=="build" echo main.c:1:1: warning: synthetic extension-host warning 1>&2\r\nexit /b 0\r\n`,
      "utf8",
    );
  } else {
    fs.writeFileSync(
      executable,
      `#!/bin/sh\nprintf '%s\\n' "$*" >> '${log}'\nif [ "$1" = inspect ]; then printf '%s' '{"project":{"sources":["main.c"],"output":"main"}}'; fi\nif [ "$1" = build ]; then sleep 1; printf '%s\n' 'main.c:1:1: warning: synthetic extension-host warning' >&2; fi\nexit 0\n`,
      "utf8",
    );
    fs.chmodSync(executable, 0o755);
  }

  const vscodeExecutablePath = await downloadAndUnzipVSCode("stable");
  await runTests({
    vscodeExecutablePath,
    extensionDevelopmentPath,
    extensionTestsPath: path.join(extensionDevelopmentPath, "test", "extensionHost", "index.js"),
    launchArgs: [workspace, "--disable-extensions", "--disable-gpu", "--no-sandbox"],
    extensionTestsEnv: {
      CLAP_FAKE_EXECUTABLE: executable,
      CLAP_FAKE_LOG: log,
      CLAP_TEST_WORKSPACE: workspace,
    },
  });
  console.log("VS Code extension host validation passed");
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
