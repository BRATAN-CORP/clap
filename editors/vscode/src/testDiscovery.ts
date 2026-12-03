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


/** Statically scan doctest TEST_CASE declarations in a source file.
 *
 * Heuristic by design: discovery must not require a build, so this matches
 * the ordinary `TEST_CASE("name")` / `TEST_CASE_FIXTURE(..., "name")` spellings
 * and ignores macro-generated or commented-out declarations.
 */
const TEST_CASE_PATTERN = /TEST_CASE(?:_FIXTURE)?\s*\(\s*(?:[^,"()]+\s*,\s*)?"([^"\n]+)"/g;

export interface ScannedTestCase {
  name: string;
  /** 1-based line of the TEST_CASE declaration in the original source. */
  line: number;
}

export function scanTestCaseLocations(source: string): ScannedTestCase[] {
  const cases: ScannedTestCase[] = [];
  const withoutComments = source
    .replace(/\/\*[\s\S]*?\*\//g, (match) => match.replace(/[^\n]/g, " "))
    .replace(/(^|[^:])\/\/[^\n"]*/g, "$1");
  for (const match of withoutComments.matchAll(TEST_CASE_PATTERN)) {
    const index = match.index ?? 0;
    const line = (withoutComments.slice(0, index).match(/\n/g) ?? []).length + 1;
    cases.push({ name: match[1], line });
  }
  return cases;
}

export function scanTestCases(source: string): string[] {
  return scanTestCaseLocations(source).map((entry) => entry.name);
}

export interface DoctestCaseResult {
  name: string;
  success: boolean;
  failure?: string;
  line?: number;
}

/** Parse doctest's `--reporters=xml` output into per-test-case results.
 *
 * The XML is machine-generated with a stable shape: each <TestCase> carries
 * an <OverallResultsAsserts test_case_success="true|false"/> element, and a
 * failing case contains one or more <Expression> elements whose
 * Original/Expanded bodies explain the failure.
 */
export function parseDoctestXml(xml: string): DoctestCaseResult[] {
  const results: DoctestCaseResult[] = [];
  const casePattern = /<TestCase\s+name="([^"]*)"(?:[^>]*)>([\s\S]*?)<\/TestCase>/g;
  for (const match of xml.matchAll(casePattern)) {
    const [, rawName, body] = match;
    const name = unescapeXml(rawName);
    const success = /test_case_success="true"/.test(body);
    let failure: string | undefined;
    let line: number | undefined;
    const lineMatch = body.match(/<Expression[^>]*\sline="(\d+)"/);
    if (lineMatch) {
      line = Number(lineMatch[1]);
    }
    if (!success) {
      const original = body.match(/<Original>\s*([\s\S]*?)\s*<\/Original>/);
      const expanded = body.match(/<Expanded>\s*([\s\S]*?)\s*<\/Expanded>/);
      const parts: string[] = [];
      if (original) {
        parts.push(`CHECK( ${original[1].trim()} )`);
      }
      if (expanded) {
        parts.push(`expanded: ${expanded[1].trim()}`);
      }
      const exception = body.match(/<Exception[^>]*>([\s\S]*?)<\/Exception>/);
      if (exception) {
        parts.push(`exception: ${exception[1].trim()}`);
      }
      failure = parts.join("\n") || "assertion failed";
    }
    results.push({ name, success, failure, line });
  }
  return results;
}

function unescapeXml(value: string): string {
  return value
    .replace(/&quot;/g, '"')
    .replace(/&apos;/g, "'")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&amp;/g, "&");
}

/** Remove the doctest XML document from mixed compiler/test output so the
 * Test Results panel shows human-readable build output instead of raw XML;
 * per-case details already surface through the test items themselves.
 */
export function stripDoctestXml(output: string): string {
  const start = output.indexOf("<?xml");
  const end = output.indexOf("</doctest>");
  if (start === -1 || end === -1 || end < start) {
    return output;
  }
  return (output.slice(0, start) + output.slice(end + "</doctest>".length)).trim();
}
