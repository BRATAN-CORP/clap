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

async function openEditor(root) {
  const document = await vscode.workspace.openTextDocument(path.join(root, "main.c"));
  await vscode.window.showTextDocument(document);
}

async function run() {
  const extension = vscode.extensions.getExtension("bratan-corp.clap-compiler");
  if (!extension) {
    throw new Error("CLAP extension is not installed in the extension host");
  }
  await extension.activate();

  const firstRoot = process.env.CLAP_TEST_WORKSPACE_ONE;
  const secondRoot = process.env.CLAP_TEST_WORKSPACE_TWO;
  const executable = process.env.CLAP_FAKE_EXECUTABLE;
  const log = process.env.CLAP_FAKE_LOG;
  if (!firstRoot || !secondRoot || !executable || !log) {
    throw new Error("missing multi-root extension-host test environment");
  }
  const roots = (vscode.workspace.workspaceFolders ?? []).map((folder) => folder.uri.fsPath);
  if (!roots.includes(firstRoot) || !roots.includes(secondRoot)) {
    throw new Error(`expected both test roots, got ${roots.join(",")}`);
  }
  await vscode.workspace
    .getConfiguration("clap")
    .update("executablePath", executable, vscode.ConfigurationTarget.Workspace);

  const tasks = await vscode.tasks.fetchTasks({ type: "clap" });
  const firstName = path.basename(firstRoot);
  const secondName = path.basename(secondRoot);
  for (const expected of [`CLAP: Build (${firstName})`, `CLAP: Build (${secondName})`]) {
    if (!tasks.some((task) => task.name === expected && task.source === "clap")) {
      throw new Error(`missing folder-qualified task ${expected}`);
    }
  }

  await openEditor(firstRoot);
  const firstBuild = vscode.commands.executeCommand("clap.build");
  await openEditor(secondRoot);
  const secondBuild = vscode.commands.executeCommand("clap.build");
  const [firstResult, secondResult] = await Promise.all([firstBuild, secondBuild]);
  if (firstResult !== true || secondResult !== true) {
    throw new Error(`concurrent root builds returned ${firstResult}/${secondResult}`);
  }

  const firstSource = vscode.Uri.file(path.join(firstRoot, "main.c"));
  const secondSource = vscode.Uri.file(path.join(secondRoot, "main.c"));
  await waitFor(
    () => vscode.languages.getDiagnostics(firstSource).length === 1
      && vscode.languages.getDiagnostics(secondSource).length === 1,
    "diagnostics from both concurrent roots",
  );
  const invocations = fs.readFileSync(log, "utf8");
  if ((invocations.match(/^build /gm) ?? []).length < 2) {
    throw new Error("both workspace root builds were not invoked");
  }
}

module.exports = { run };
