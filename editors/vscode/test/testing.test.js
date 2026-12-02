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
