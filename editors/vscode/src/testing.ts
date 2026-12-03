import * as cp from "child_process";
import * as path from "path";
import * as vscode from "vscode";
import {
  isTestSource,
  parseDoctestXml,
  scanTestCaseLocations,
  stripDoctestXml,
  testItemLabel,
} from "./testDiscovery";
import { promises as fs } from "fs";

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
      await Promise.all(
        discovered.map(async (test) => {
          const item = controller.createTestItem(test.id, test.label, vscode.Uri.file(test.fsPath));
          let source = "";
          try {
            source = await fs.readFile(test.fsPath, "utf8");
          } catch {
            source = "";
          }
          const lines = source.split("\n");
          const scanned = scanTestCaseLocations(source);
          for (const entry of scanned) {
            const child = controller.createTestItem(
              `${test.id}::${entry.name}`,
              entry.name,
              vscode.Uri.file(test.fsPath),
            );
            const lineIndex = Math.min(Math.max(entry.line - 1, 0), lines.length - 1);
            child.range = new vscode.Range(
              new vscode.Position(lineIndex, 0),
              new vscode.Position(lineIndex, lines[lineIndex]?.length ?? 0),
            );
            item.children.add(child);
          }
          // Deliberately no range on the file item itself: parent rows in the
          // Testing tree expand/collapse rather than navigate, and a range
          // would make VS Code render child failures at the first TEST_CASE
          // line — a passing case would look failed.
          return item;
        }),
      ),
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
    vscode.commands.registerCommand("clap._testExplorerCaseCount", async () => {
      await refresh();
      let count = 0;
      controller.items.forEach((item) => {
        item.children.forEach(() => {
          count += 1;
        });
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
  const byFile = new Map<string, vscode.TestItem[]>();
  for (const item of queue) {
    const fileItem = item.children.size > 0 || !item.parent ? item : item.parent;
    const key = fileItem.id.split("::")[0];
    const group = byFile.get(key) ?? [];
    group.push(item);
    byFile.set(key, group);
  }
  for (const items of byFile.values()) {
    const first = items[0];
    const fileItem = first.children.size > 0 || !first.parent ? first : first.parent;
    if (!fileItem.uri) {
      items.forEach((item) => run.skipped(item));
      continue;
    }
    const fileCases: vscode.TestItem[] = [];
    fileItem.children.forEach((child) => fileCases.push(child));
    const granular = fileCases.length > 0;
    const statefulItems = granular ? items.filter((item) => item.children.size === 0) : items;
    statefulItems.forEach((item) => run.started(item));
    const started = Date.now();
    const leafSelection = items.filter((item) => item.children.size === 0);
    const partial =
      granular &&
      leafSelection.length > 0 &&
      leafSelection.length < fileCases.length &&
      items.every((item) => item.children.size === 0);
    const filterArgs = partial
      ? [`-tc=${leafSelection.map((item) => item.label).join(",")}`]
      : [];
    const result = await executeClapTest(
      executable(),
      root,
      fileItem.uri.fsPath,
      output,
      granular ? ["--reporters=xml", ...filterArgs] : filterArgs,
    );
    const elapsed = Date.now() - started;
    const displayOutput = granular ? stripDoctestXml(result.output) : result.output;
    if (displayOutput.trim()) {
      run.appendOutput(displayOutput.replace(/\n/g, "\r\n"), undefined, fileItem);
    }
    if (!granular) {
      for (const item of items) {
        if (result.code === 0) {
          run.passed(item, elapsed);
        } else {
          const message = new vscode.TestMessage(
            result.output.trim().split("\n").slice(-12).join("\n") || `exit code ${result.code}`,
          );
          run.failed(item, message, elapsed);
        }
      }
      continue;
    }
    const cases = parseDoctestXml(result.output);
    const caseByName = new Map(cases.map((entry) => [entry.name, entry]));
    const selectedIds = new Set(leafSelection.map((item) => item.id));
    for (const child of fileCases) {
      if (partial && !selectedIds.has(child.id)) {
        continue;
      }
      const found = caseByName.get(child.label);
      if (!found) {
        run.errored(child, new vscode.TestMessage("test case did not report a result"));
        continue;
      }
      if (found.success) {
        run.passed(child, elapsed);
      } else {
        const message = new vscode.TestMessage(found.failure ?? "assertion failed");
        if (found.line) {
          message.location = new vscode.Location(
            fileItem.uri,
            new vscode.Position(found.line - 1, 0),
          );
        }
        run.failed(child, message, elapsed);
      }
    }
  }
  run.end();
}

export function executeClapTest(
  executable: string,
  cwd: string,
  file: string,
  output: vscode.OutputChannel,
  programArgs: string[] = [],
): Promise<{ code: number; output: string }> {
  return new Promise((resolve) => {
    const argv = ["test", file];
    if (programArgs.length > 0) {
      argv.push("--", ...programArgs);
    }
    const child = cp.spawn(executable, argv, { cwd });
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
