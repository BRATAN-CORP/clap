import * as cp from "child_process";
import * as path from "path";
import * as vscode from "vscode";
import { commandArguments, commandKinds, CommandKind, displayCommand, inspectSummary } from "./commands";
import { parseCompilerDiagnostics, ParsedCompilerDiagnostic } from "./diagnostics";

let output: vscode.OutputChannel;
let status: vscode.StatusBarItem;
let compilerDiagnostics: vscode.DiagnosticCollection;

function workspaceRoot(): string {
  const folder = vscode.workspace.workspaceFolders?.[0];
  if (!folder) {
    throw new Error("Open a workspace folder before running CLAP commands.");
  }
  return folder.uri.fsPath;
}

function executablePath(): string {
  return vscode.workspace
    .getConfiguration("clap")
    .get<string>("executablePath", "clap");
}

function showStatus(visible: boolean): void {
  if (!vscode.workspace.getConfiguration("clap").get<boolean>("showStatusBar", true)) {
    visible = false;
  }
  if (visible) {
    status.show();
  } else {
    status.hide();
  }
}


function diagnosticSeverity(item: ParsedCompilerDiagnostic): vscode.DiagnosticSeverity {
  if (item.severity === "warning") {
    return vscode.DiagnosticSeverity.Warning;
  }
  if (item.severity === "note") {
    return vscode.DiagnosticSeverity.Information;
  }
  return vscode.DiagnosticSeverity.Error;
}

function publishCompilerDiagnostics(root: string, text: string): void {
  const grouped = new Map<string, vscode.Diagnostic[]>();
  for (const item of parseCompilerDiagnostics(text)) {
    const file = path.isAbsolute(item.file)
      ? item.file
      : path.resolve(root, item.file);
    const line = Math.max(0, item.line - 1);
    const column = Math.max(0, item.column - 1);
    const range = new vscode.Range(line, column, line, column + 1);
    const diagnostic = new vscode.Diagnostic(range, item.message, diagnosticSeverity(item));
    diagnostic.source = "clap";
    const key = vscode.Uri.file(file).toString();
    const existing = grouped.get(key) ?? [];
    existing.push(diagnostic);
    grouped.set(key, existing);
  }
  compilerDiagnostics.clear();
  for (const [key, items] of grouped) {
    compilerDiagnostics.set(vscode.Uri.parse(key), items);
  }
}

async function runClap(kind: CommandKind): Promise<boolean> {
  let root: string;
  try {
    root = workspaceRoot();
  } catch (error) {
    void vscode.window.showErrorMessage((error as Error).message);
    return false;
  }

  const executable = executablePath();
  const args = commandArguments(kind, root);
  output.appendLine(`$ ${displayCommand(executable, args)}`);
  output.show(true);

  return new Promise((resolve) => {
    compilerDiagnostics.clear();
    const captured: Buffer[] = [];
    const child = cp.spawn(executable, args, {
      cwd: root,
      env: process.env,
      shell: false,
      windowsHide: true,
    });
    child.stdout.on("data", (data: Buffer) => {
      captured.push(data);
      output.append(data.toString());
    });
    child.stderr.on("data", (data: Buffer) => {
      captured.push(data);
      output.append(data.toString());
    });
    child.on("error", (error: NodeJS.ErrnoException) => {
      const detail = error.code === "ENOENT"
        ? `CLAP executable not found: ${executable}. Install clap-compiler or set clap.executablePath.`
        : `Could not start CLAP: ${error.message}`;
      output.appendLine(detail);
      void vscode.window.showErrorMessage(detail);
      resolve(false);
    });
    child.on("close", (code) => {
      publishCompilerDiagnostics(root, Buffer.concat(captured).toString());
      output.appendLine("");
      if (code === 0) {
        void refreshStatus(false);
      } else {
        void vscode.window.showErrorMessage(`CLAP ${kind} failed with exit code ${code}.`);
      }
      resolve(code === 0);
    });
  });
}

interface InspectMetadataShape {
  project?: {
    sources?: unknown;
    output?: unknown;
    name?: string;
  };
}

function inspect(root: string): Promise<InspectMetadataShape | null> {
  return new Promise((resolve) => {
    cp.execFile(
      executablePath(),
      ["inspect", root],
      { cwd: root, timeout: 5000, windowsHide: true },
      (error, stdout) => {
        if (error) {
          resolve(null);
          return;
        }
        try {
          resolve(JSON.parse(stdout) as InspectMetadataShape);
        } catch {
          resolve(null);
        }
      },
    );
  });
}

async function refreshStatus(reportMissing: boolean): Promise<void> {
  const folders = vscode.workspace.workspaceFolders;
  if (!folders?.length) {
    showStatus(false);
    return;
  }
  const summary = await inspect(folders[0].uri.fsPath);
  if (!summary) {
    status.text = "$(warning) CLAP";
    status.tooltip = "CLAP project metadata is unavailable. Run CLAP: Inspect Project for details.";
    status.command = "clap.inspect";
    showStatus(reportMissing);
    return;
  }
  const details = inspectSummary(summary);
  status.text = `$(tools) CLAP ${details.count} src`;
  status.tooltip = details.output
    ? `CLAP project: ${details.count} source file(s), output ${details.output}`
    : `CLAP project: ${details.count} source file(s)`;
  status.command = "clap.inspect";
  showStatus(true);
}


function createClapTask(kind: CommandKind, root: string): vscode.Task {
  const definition: vscode.TaskDefinition = { type: "clap", command: kind };
  const execution = new vscode.ProcessExecution(executablePath(), commandArguments(kind, root), {
    cwd: root,
  });
  return new vscode.Task(
    definition,
    vscode.TaskScope.Workspace,
    `CLAP ${kind}`,
    "clap",
    execution,
    "$gcc",
  );
}

class ClapTaskProvider implements vscode.TaskProvider {
  provideTasks(): vscode.Task[] {
    try {
      const root = workspaceRoot();
      return commandKinds.map((kind) => createClapTask(kind, root));
    } catch {
      return [];
    }
  }

  resolveTask(task: vscode.Task): vscode.Task | undefined {
    const kind = task.definition.command;
    if (!commandKinds.includes(kind)) {
      return undefined;
    }
    try {
      return createClapTask(kind, workspaceRoot());
    } catch {
      return undefined;
    }
  }
}

export function activate(context: vscode.ExtensionContext): void {
  output = vscode.window.createOutputChannel("CLAP Compiler");
  status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 90);
  compilerDiagnostics = vscode.languages.createDiagnosticCollection("clap");
  context.subscriptions.push(output, status, compilerDiagnostics);
  context.subscriptions.push(vscode.tasks.registerTaskProvider("clap", new ClapTaskProvider()));

  const registrations: Array<[string, CommandKind | "refresh"]> = [
    ["clap.bootstrap", "bootstrap"],
    ["clap.build", "build"],
    ["clap.run", "run"],
    ["clap.test", "test"],
    ["clap.coverage", "coverage"],
    ["clap.inspect", "inspect"],
    ["clap.deps", "deps"],
    ["clap.toolchainInfo", "toolchainInfo"],
    ["clap.configure", "configure"],
    ["clap.clean", "clean"],
    ["clap.refresh", "refresh"],
  ];
  for (const [id, kind] of registrations) {
    context.subscriptions.push(
      vscode.commands.registerCommand(id, async () => {
        if (kind === "refresh") {
          await refreshStatus(true);
          return true;
        }
        return runClap(kind);
      }),
    );
  }

  context.subscriptions.push(
    vscode.workspace.onDidChangeConfiguration((event) => {
      if (event.affectsConfiguration("clap")) {
        void refreshStatus(false);
      }
    }),
  );
  void refreshStatus(false);
}

export function deactivate(): void {
  status?.dispose();
  compilerDiagnostics?.dispose();
  output?.dispose();
}
