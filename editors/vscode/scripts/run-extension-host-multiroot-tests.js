const fs = require("fs");
const os = require("os");
const path = require("path");
const { downloadAndUnzipVSCode, runTests } = require("@vscode/test-electron");

function writeProject(root) {
  fs.mkdirSync(root, { recursive: true });
  fs.writeFileSync(path.join(root, "clap.toml"), '[project]\nsources = ["main.c"]\n', "utf8");
  fs.writeFileSync(path.join(root, "main.c"), "int main(void){return 0;}\n", "utf8");
}

async function main() {
  const extensionDevelopmentPath = path.resolve(__dirname, "..");
  const base = fs.mkdtempSync(path.join(os.tmpdir(), "clap-vscode-multiroot-"));
  const first = path.join(base, "one");
  const second = path.join(base, "two");
  writeProject(first);
  writeProject(second);
  const workspaceFile = path.join(base, "multiroot.code-workspace");
  fs.writeFileSync(
    workspaceFile,
    JSON.stringify({ folders: [{ path: "one" }, { path: "two" }] }, null, 2),
    "utf8",
  );

  const bin = path.join(base, "bin");
  fs.mkdirSync(bin);
  const executable = path.join(bin, process.platform === "win32" ? "clap-fake.cmd" : "clap-fake");
  const log = path.join(base, "clap-invocations.log");
  if (process.platform === "win32") {
    fs.writeFileSync(
      executable,
      `@echo off\r\necho %*>> "${log}"\r\nif "%1"=="inspect" echo {"project":{"sources":["main.c"],"output":"main"}}\r\nif "%1"=="build" timeout /t 1 /nobreak ^>nul\r\nif "%1"=="build" echo main.c:1:1: warning: synthetic multi-root warning 1>&2\r\nexit /b 0\r\n`,
      "utf8",
    );
  } else {
    fs.writeFileSync(
      executable,
      `#!/bin/sh\nprintf '%s\\n' "$*" >> '${log}'\nif [ "$1" = inspect ]; then printf '%s' '{"project":{"sources":["main.c"],"output":"main"}}'; fi\nif [ "$1" = build ]; then sleep 1; printf '%s\n' 'main.c:1:1: warning: synthetic multi-root warning' >&2; fi\nexit 0\n`,
      "utf8",
    );
    fs.chmodSync(executable, 0o755);
  }

  const vscodeExecutablePath = await downloadAndUnzipVSCode("stable");
  await runTests({
    vscodeExecutablePath,
    extensionDevelopmentPath,
    extensionTestsPath: path.join(extensionDevelopmentPath, "test", "extensionHost", "multiroot.js"),
    launchArgs: [workspaceFile, "--disable-extensions", "--disable-gpu", "--no-sandbox"],
    extensionTestsEnv: {
      CLAP_FAKE_EXECUTABLE: executable,
      CLAP_FAKE_LOG: log,
      CLAP_TEST_WORKSPACE_ONE: first,
      CLAP_TEST_WORKSPACE_TWO: second,
    },
  });
  console.log("VS Code multi-root extension host validation passed");
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
