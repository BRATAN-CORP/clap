const fs = require("fs");
const path = require("path");
const vscode = require("vscode");

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function waitFor(check, description) {
  const deadline = Date.now() + 10000;
  while (Date.now() < deadline) {
    if (check()) {
      return;
    }
    await sleep(100);
  }
  throw new Error(`timed out waiting for ${description}`);
}

async function run() {
  const extension = vscode.extensions.getExtension("bratan-corp.clap-compiler");
  if (!extension) {
    throw new Error("CLAP extension is not installed in the extension host");
  }
  await extension.activate();

  const commands = await vscode.commands.getCommands(true);
  for (const command of [
    "clap.bootstrap",
    "clap.build",
    "clap.run",
    "clap.test",
    "clap.coverage",
    "clap.inspect",
    "clap.deps",
    "clap.toolchainInfo",
    "clap.configure",
    "clap.clean",
    "clap.refresh",
  ]) {
    if (!commands.includes(command)) {
      throw new Error(`missing registered command ${command}`);
    }
  }

  const workspace = process.env.CLAP_TEST_WORKSPACE;
  const executable = process.env.CLAP_FAKE_EXECUTABLE;
  const log = process.env.CLAP_FAKE_LOG;
  if (!workspace || !executable || !log) {
    throw new Error("missing extension-host test environment");
  }
  const root = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
  if (root !== workspace) {
    throw new Error(`unexpected workspace root: ${root}`);
  }
  await vscode.workspace
    .getConfiguration("clap")
    .update("executablePath", executable, vscode.ConfigurationTarget.Workspace);


  const tasks = await vscode.tasks.fetchTasks({ type: "clap" });
  for (const name of ["CLAP build", "CLAP run", "CLAP test", "CLAP coverage"]) {
    if (!tasks.some((task) => task.name === name && task.source === "clap")) {
      throw new Error(`missing registered task ${name}`);
    }
  }

  const configured = await vscode.commands.executeCommand("clap.configure");
  if (configured !== true) {
    throw new Error("clap.configure did not report success");
  }
  await waitFor(
    () => fs.existsSync(log) && fs.readFileSync(log, "utf8").includes(`vscode ${workspace}`),
    "configure invocation",
  );

  const built = await vscode.commands.executeCommand("clap.build");
  if (built !== true) {
    throw new Error("clap.build did not report success");
  }
  await waitFor(
    () => fs.readFileSync(log, "utf8").includes("build --compile-commands-output"),
    "build invocation",
  );

  const sourceUri = vscode.Uri.file(path.join(workspace, "main.c"));
  await waitFor(
    () => vscode.languages.getDiagnostics(sourceUri).length === 1,
    "compiler diagnostic publication",
  );
  const [diagnostic] = vscode.languages.getDiagnostics(sourceUri);
  if (diagnostic.severity !== vscode.DiagnosticSeverity.Warning) {
    throw new Error(`unexpected diagnostic severity ${diagnostic.severity}`);
  }
  if (!diagnostic.message.includes("synthetic extension-host warning")) {
    throw new Error(`unexpected diagnostic message ${diagnostic.message}`);
  }
}

module.exports = { run };
