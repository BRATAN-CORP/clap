import * as cp from "child_process";
import * as vscode from "vscode";
import { commandArguments, CommandKind, displayCommand, inspectSummary } from "./commands";

let output: vscode.OutputChannel;
let status: vscode.StatusBarItem;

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
    const child = cp.spawn(executable, args, {
      cwd: root,
      env: process.env,
      shell: false,
      windowsHide: true,
    });
    child.stdout.on("data", (data: Buffer) => output.append(data.toString()));
    child.stderr.on("data", (data: Buffer) => output.append(data.toString()));
    child.on("error", (error: NodeJS.ErrnoException) => {
      const detail = error.code === "ENOENT"
        ? `CLAP executable not found: ${executable}. Install clap-compiler or set clap.executablePath.`
        : `Could not start CLAP: ${error.message}`;
      output.appendLine(detail);
      void vscode.window.showErrorMessage(detail);
      resolve(false);
    });
    child.on("close", (code) => {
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

export function activate(context: vscode.ExtensionContext): void {
  output = vscode.window.createOutputChannel("CLAP Compiler");
  status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 90);
  context.subscriptions.push(output, status);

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
  output?.dispose();
}
