const fs = require("fs");
const path = require("path");
const vscode = require("vscode");

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function waitFor(check, description, timeoutMs = 30000) {
  const deadline = Date.now() + timeoutMs;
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

  const workspace = process.env.CLAP_TEST_WORKSPACE;
  const executable = process.env.CLAP_REAL_EXECUTABLE;
  if (!workspace || !executable) {
    throw new Error("missing real extension-host test environment");
  }
  const root = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
  if (root !== workspace) {
    throw new Error(`unexpected workspace root: ${root}`);
  }
  await vscode.workspace
    .getConfiguration("clap")
    .update("executablePath", executable, vscode.ConfigurationTarget.Workspace);

  const built = await vscode.commands.executeCommand("clap.build");
  if (built !== true) {
    throw new Error("real clap.build did not report success");
  }
  const compileCommands = path.join(workspace, "compile_commands.json");
  await waitFor(() => fs.existsSync(compileCommands), "real compile_commands.json");
  const compilationDatabase = JSON.parse(fs.readFileSync(compileCommands, "utf8"));
  if (!compilationDatabase.some((entry) => entry.file.endsWith("main.c"))) {
    throw new Error("compile_commands.json does not contain main.c");
  }

  const tested = await vscode.commands.executeCommand("clap.test");
  if (tested !== true) {
    throw new Error("real clap.test did not report success");
  }
  const junit = path.join(workspace, "test-results.xml");
  await waitFor(() => fs.existsSync(junit), "real JUnit report");
  const junitText = fs.readFileSync(junit, "utf8");
  if (!junitText.includes("testsuite") || junitText.includes('failures="1"')) {
    throw new Error("real JUnit report does not look successful");
  }

  const configured = await vscode.commands.executeCommand("clap.configure");
  if (configured !== true) {
    throw new Error("real clap.configure did not report success");
  }
  const tasksPath = path.join(workspace, ".vscode", "tasks.json");
  await waitFor(() => fs.existsSync(tasksPath), "generated VS Code tasks");
  const tasks = JSON.parse(fs.readFileSync(tasksPath, "utf8"));
  for (const label of ["CLAP: Build", "CLAP: Test Coverage Report", "CLAP: Configure"]) {
    if (!tasks.tasks.some((task) => task.label === label)) {
      throw new Error(`generated tasks.json is missing ${label}`);
    }
  }

  const ran = await vscode.commands.executeCommand("clap.run");
  if (ran !== true) {
    throw new Error("real clap.run did not report success");
  }

  const testsDir = path.join(workspace, "tests");
  fs.mkdirSync(testsDir, { recursive: true });
  fs.writeFileSync(
    path.join(testsDir, "test_widget.c"),
    "int main(void) { return 2 + 2 == 4 ? 0 : 1; }\n",
    "utf8",
  );
  const discovered = await vscode.commands.executeCommand("clap._testExplorerCount");
  if (discovered < 1) {
    throw new Error(`test explorer discovered ${discovered} tests, expected at least 1`);
  }

  fs.writeFileSync(
    path.join(testsDir, "test_cases.cpp"),
    [
      "#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN",
      '#include <doctest/doctest.h>',
      'TEST_CASE("alpha passes") { CHECK(1 == 1); }',
      'TEST_CASE("beta passes") { CHECK(2 == 2); }',
      "int main(int argc, char** argv) { return 0; }",
      "",
    ].join("\n"),
    "utf8",
  );
  await vscode.workspace.saveAll(false);
  const caseCount = await vscode.commands.executeCommand("clap._testExplorerCaseCount");
  if (caseCount < 2) {
    throw new Error(`test explorer discovered ${caseCount} doctest cases, expected at least 2`);
  }

  const mainSource = path.join(workspace, "main.c");
  fs.writeFileSync(mainSource, "int main(void) {\n  return ;\n}\n", "utf8");
  const failed = await vscode.commands.executeCommand("clap.build");
  if (failed !== false) {
    throw new Error("real clap.build should fail for a syntax error");
  }
  const sourceUri = vscode.Uri.file(mainSource);
  await waitFor(
    () => vscode.languages.getDiagnostics(sourceUri).length > 0,
    "real compiler diagnostics from a failing Ninja build",
  );
  const diagnostics = vscode.languages.getDiagnostics(sourceUri);
  if (!diagnostics.some((diagnostic) => diagnostic.severity === vscode.DiagnosticSeverity.Error)) {
    throw new Error("real compiler diagnostics did not include an error");
  }
}

module.exports = { run };
