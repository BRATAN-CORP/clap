const assert = require("node:assert/strict");
const test = require("node:test");

const { isTestSource, testItemLabel } = require("../out/testDiscovery.js");

test("test sources are discovered by directory and naming conventions", () => {
  for (const positive of [
    "tests/test_arithmetic.c",
    "tests/test_boolean.cpp",
    "test/widget_test.c",
    "src/test_math.cpp",
    "parser_test.c",
    "parser-test.c",
    "parser.test.c",
  ]) {
    assert.ok(isTestSource(positive), positive);
  }
});

test("ordinary sources and build output are not tests", () => {
  for (const negative of [
    "main.c",
    "src/util.cpp",
    "build/test_generated.c",
    "build-debug/tests/test_x.c",
    "README.md",
    "tests/helper.h",
  ]) {
    assert.ok(!isTestSource(negative), negative);
  }
});

test("windows-style separators are normalized", () => {
  assert.ok(isTestSource("tests\\test_win.c"));
  assert.ok(!isTestSource("build\\tests\\test_win.c"));
});

test("labels strip the extension", () => {
  assert.equal(testItemLabel("tests/test_math.cpp"), "test_math");
  assert.equal(testItemLabel("parser_test.c"), "parser_test");
});

test("scanTestCases finds doctest cases and ignores comments", () => {
  const { scanTestCases } = require("../out/testDiscovery.js");
  const source = [
    '#include <doctest/doctest.h>',
    'TEST_CASE("addition works") { CHECK(1 == 1); }',
    'TEST_CASE( "spaced case" ) { CHECK(1 == 1); }',
    'TEST_CASE_FIXTURE(fixture, "fixture case") { CHECK(1 == 1); }',
    '// TEST_CASE("commented out") {}',
    '/* TEST_CASE("block commented") {} */',
  ].join("\n");
  assert.deepEqual(scanTestCases(source), ["addition works", "spaced case", "fixture case"]);
  assert.deepEqual(scanTestCases("int main() { return 0; }"), []);

  const { scanTestCaseLocations } = require("../out/testDiscovery.js");
  const located = scanTestCaseLocations(source);
  assert.deepEqual(
    located.map((entry) => [entry.name, entry.line]),
    [["addition works", 2], ["spaced case", 3], ["fixture case", 4]],
  );
  // Comment-stripping must not shift line numbers of real cases.
  const padded = "// line1\n// line2\n" + source;
  assert.equal(scanTestCaseLocations(padded)[0].line, 4);
});

test("parseDoctestXml reports per-case success and failure details", () => {
  const { parseDoctestXml } = require("../out/testDiscovery.js");
  const xml = `<?xml version="1.0"?>
<doctest binary="/tmp/t" version="2.4.11">
  <TestSuite>
    <TestCase name="addition works" filename="/tmp/t.cpp" line="3">
      <OverallResultsAsserts successes="1" failures="0" test_case_success="true"/>
    </TestCase>
    <TestCase name="subtraction fails" filename="/tmp/t.cpp" line="4">
      <Expression success="false" type="CHECK" filename="/tmp/t.cpp" line="4">
        <Original>
          3 - 2 == 5
        </Original>
        <Expanded>
          1 == 5
        </Expanded>
      </Expression>
      <OverallResultsAsserts successes="0" failures="1" test_case_success="false"/>
    </TestCase>
  </TestSuite>
</doctest>`;
  const cases = parseDoctestXml(xml);
  assert.equal(cases.length, 2);
  assert.equal(cases[0].name, "addition works");
  assert.equal(cases[0].success, true);
  assert.equal(cases[1].success, false);
  assert.equal(cases[1].line, 4);
  assert.match(cases[1].failure, /3 - 2 == 5/);
  assert.match(cases[1].failure, /1 == 5/);
});

test("stripDoctestXml removes only the XML document", () => {
  const { stripDoctestXml } = require("../out/testDiscovery.js");
  const mixed = 'Checking and building 1 source file(s) with zig...\n<?xml version="1.0"?>\n<doctest>\n  <TestSuite/>\n</doctest>\n';
  assert.equal(stripDoctestXml(mixed), "Checking and building 1 source file(s) with zig...");
  assert.equal(stripDoctestXml("no xml here"), "no xml here");
});
