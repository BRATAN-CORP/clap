/** Pure test-discovery heuristics, separated so unit tests can run
 * outside the VS Code extension host (no `vscode` import).
 */

const TEST_FILE_PATTERN = /(^|[/\\])test(s)?[/\\].*\.(c|cc|cpp|cxx)$/i;
const TEST_NAME_PATTERN = /(^test_|_test\.|-test\.|\.test\.)/i;

export function isTestSource(relativePath: string): boolean {
  const normalized = relativePath.replace(/\\/g, "/");
  if (normalized.split("/").some((part) => part === "build" || part.startsWith("build"))) {
    return false;
  }
  const base = normalized.split("/").pop() ?? normalized;
  if (!/\.(c|cc|cpp|cxx)$/i.test(base)) {
    return false;
  }
  if (TEST_FILE_PATTERN.test(normalized)) {
    return true;
  }
  return TEST_NAME_PATTERN.test(base);
}

export function testItemLabel(relativePath: string): string {
  const base = relativePath.replace(/\\/g, "/").split("/").pop() ?? relativePath;
  return base.replace(/\.(c|cc|cpp|cxx)$/i, "");
}

