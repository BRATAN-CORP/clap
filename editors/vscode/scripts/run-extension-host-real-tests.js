const fs = require("fs");
const os = require("os");
const path = require("path");
const { downloadAndUnzipVSCode, runTests } = require("@vscode/test-electron");

function shellQuote(value) {
  return `'${value.replace(/'/g, `'\\''`)}'`;
}

async function main() {
  const extensionDevelopmentPath = path.resolve(__dirname, "..");
  const repositoryRoot = path.resolve(extensionDevelopmentPath, "..", "..");
  const sourceDirectory = path.join(repositoryRoot, "src");
  const workspace = fs.mkdtempSync(path.join(os.tmpdir(), "clap-vscode-real-workspace-"));
  fs.writeFileSync(path.join(workspace, "clap.toml"), '[project]\nsources = ["main.c"]\n', "utf8");
  fs.writeFileSync(
    path.join(workspace, "main.c"),
    '#include <stdio.h>\nint main(void){puts("vscode-real-ok");return 0;}\n',
    "utf8",
  );

  const bin = path.join(workspace, "bin");
  fs.mkdirSync(bin);
  const executable = path.join(bin, process.platform === "win32" ? "clap-real.cmd" : "clap-real");
  const python = process.env.CLAP_TEST_PYTHON || (process.platform === "win32" ? "python" : "python3");
  if (process.platform === "win32") {
    fs.writeFileSync(
      executable,
      `@echo off\r\nset "PYTHONPATH=${sourceDirectory}"\r\n"${python}" -m clap_compiler %*\r\nexit /b %ERRORLEVEL%\r\n`,
      "utf8",
    );
  } else {
    fs.writeFileSync(
      executable,
      `#!/bin/sh\nPYTHONPATH=${shellQuote(sourceDirectory)} exec ${shellQuote(python)} -m clap_compiler "$@"\n`,
      "utf8",
    );
    fs.chmodSync(executable, 0o755);
  }

  const vscodeExecutablePath = await downloadAndUnzipVSCode("stable");
  await runTests({
    vscodeExecutablePath,
    extensionDevelopmentPath,
    extensionTestsPath: path.join(extensionDevelopmentPath, "test", "extensionHost", "real.js"),
    launchArgs: [workspace, "--disable-extensions", "--disable-gpu", "--no-sandbox"],
    extensionTestsEnv: {
      CLAP_REAL_EXECUTABLE: executable,
      CLAP_TEST_WORKSPACE: workspace,
    },
  });
  console.log("VS Code real-CLAP extension host validation passed");
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
