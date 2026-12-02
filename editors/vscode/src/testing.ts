import * as cp from "child_process";
import * as path from "path";
import * as vscode from "vscode";
import { isTestSource, testItemLabel } from "./testDiscovery";

/** Test Explorer integration for CLAP direct tests.
 *
 * Discovery is intentionally heuristic and documented: direct tests are
 * independent executables, so any C/C++ file whose name starts with test_
 * or ends with _test/-test is offered as a test item. Running an item is
 * literally `clap test <file>` — pass means the test binary exits zero.
 */

export interface DiscoveredTest {
  id: string;
  label: string;
  fsPath: string;
}

export async function discoverTests(root: string): Promise<DiscoveredTest[]> {
  const found = await vscode.workspace.findFiles(
    new vscode.RelativePattern(root, "**/*.{c,cc,cpp,cxx}"),
    "**/build*/**",
    500,
  );
  const tests: DiscoveredTest[] = [];
  for (const uri of found) {
    const relative = path.relative(root, uri.fsPath);
    if (!isTestSource(relative)) {
      continue;
    }
    tests.push({ id: relative, label: testItemLabel(relative), fsPath: uri.fsPath });
  }
  tests.sort((a, b) => a.id.localeCompare(b.id));
  return tests;
}

export function registerTestController(
  context: vscode.ExtensionContext,
  output: vscode.OutputChannel,
  executable: () => string,
  rootFor: () => string,
): void {
  const controller = vscode.tests.createTestController("clap-tests", "CLAP");
  context.subscriptions.push(controller);

  const refresh = async (): Promise<void> => {
    let root: string;
    try {
      root = rootFor();
    } catch {
      controller.items.replace([]);
      return;
    }
    const discovered = await discoverTests(root);
    controller.items.replace(
      discovered.map((test) => {
        const item = controller.createTestItem(test.id, test.label, vscode.Uri.file(test.fsPath));
        return item;
      }),
    );
  };

  context.subscriptions.push(
    vscode.commands.registerCommand("clap._testExplorerCount", async () => {
      await refresh();
      let count = 0;
      controller.items.forEach(() => {
        count += 1;
      });
      return count;
    }),
  );

  const watcher = vscode.workspace.createFileSystemWatcher("**/*.{c,cc,cpp,cxx}");
  context.subscriptions.push(watcher);
  watcher.onDidCreate(() => void refresh());
  watcher.onDidDelete(() => void refresh());
  watcher.onDidChange(() => undefined);
  context.subscriptions.push(
    vscode.workspace.onDidSaveTextDocument((document) => {
      try {
        const root = rootFor();
        const relative = path.relative(root, document.uri.fsPath);
        if (isTestSource(relative)) {
          void refresh();
        }
      } catch {
        // no workspace folder
      }
    }),
  );

  const runProfile = controller.createRunProfile(
    "Run",
    vscode.TestRunProfileKind.Run,
    (request) => void runTests(controller, request, output, executable, rootFor),
    true,
  );
  context.subscriptions.push(runProfile);
  void refresh();
}

async function runTests(
  controller: vscode.TestController,
  request: vscode.TestRunRequest,
  output: vscode.OutputChannel,
  executable: () => string,
  rootFor: () => string,
): Promise<void> {
  const run = controller.createTestRun(request);
  const queue: vscode.TestItem[] = [];
  const collect = (items: vscode.TestItemCollection): void => {
    items.forEach((item) => {
      queue.push(item);
    });
  };
  if (request.include) {
    request.include.forEach((item) => queue.push(item));
  } else {
    collect(controller.items);
  }
  let root: string;
  try {
    root = rootFor();
  } catch {
    queue.forEach((item) => run.errored(item, new vscode.TestMessage("No workspace folder open.")));
    run.end();
    return;
  }
  for (const item of queue) {
    if (!item.uri) {
      run.skipped(item);
      continue;
    }
    run.started(item);
    const started = Date.now();
    const result = await executeClapTest(executable(), root, item.uri.fsPath, output);
    const elapsed = Date.now() - started;
    if (result.output.trim()) {
      run.appendOutput(result.output.replace(/\n/g, "\r\n"), undefined, item);
    }
    if (result.code === 0) {
      run.passed(item, elapsed);
    } else {
      const message = new vscode.TestMessage(
        result.output.trim().split("\n").slice(-12).join("\n") || `exit code ${result.code}`,
      );
      run.failed(item, message, elapsed);
    }
  }
  run.end();
}

export function executeClapTest(
  executable: string,
  cwd: string,
  file: string,
  output: vscode.OutputChannel,
): Promise<{ code: number; output: string }> {
  return new Promise((resolve) => {
    const child = cp.spawn(executable, ["test", file], { cwd });
    let captured = "";
    child.stdout.on("data", (chunk) => {
      captured += chunk.toString();
    });
    child.stderr.on("data", (chunk) => {
      captured += chunk.toString();
    });
    child.on("error", (error) => {
      output.appendLine(`clap test failed to start: ${error.message}`);
      resolve({ code: 127, output: error.message });
    });
    child.on("close", (code) => {
      resolve({ code: code ?? 1, output: captured });
    });
  });
}
