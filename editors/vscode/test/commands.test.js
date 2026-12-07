const assert = require("node:assert/strict");
const path = require("node:path");
const test = require("node:test");

const { commandArguments, commandKinds, displayCommand, inspectSummary, parseAddIncludeHint } = require("../out/commands.js");

test("every public command kind has arguments", () => {
  assert.deepEqual(commandKinds, [
    "bootstrap",
    "build",
    "analyze",
    "doctor",
    "run",
    "test",
    "coverage",
    "inspect",
    "deps",
    "sync",
    "toolchainInfo",
    "configure",
    "clean",
    "dist",
    "install",
    "update",
  ]);
  for (const kind of commandKinds) {
    assert.ok(commandArguments(kind, "/workspace").length > 0, kind);
  }
});

test("analyze drives the deep static analyzer through the build action", () => {
  assert.deepEqual(commandArguments("analyze", "/workspace"), ["build", "--analyze"]);
  assert.deepEqual(commandArguments("analyze", "/workspace", "release"), ["build", "--analyze", "--profile", "release"]);
});


test("watchRun reruns the program on source changes", () => {
  assert.deepEqual(commandArguments("watchRun", "/workspace"), ["run", "--watch"]);
  assert.deepEqual(commandArguments("watchRun", "/workspace", "release"), ["run", "--watch", "--profile", "release"]);
});



test("update reports stale dependency pins without a profile argument", () => {
  assert.deepEqual(commandArguments("update", "/workspace"), ["update"]);
  assert.deepEqual(commandArguments("update", "/workspace", "linux-x86_64-musl"), ["update"]);
});

test("dist packages the release matrix", () => {
  assert.deepEqual(commandArguments("dist", "/workspace"), ["dist"]);
  assert.deepEqual(commandArguments("dist", "/workspace", "windows-x86_64"), ["dist", "--profile", "windows-x86_64"]);
});

test("build regenerates a workspace compilation database", () => {
  assert.deepEqual(commandArguments("build", "/workspace"), [
    "build",
    "--compile-commands-output",
    path.join("/workspace", "compile_commands.json"),
  ]);
});

test("test writes a workspace JUnit report", () => {
  assert.deepEqual(commandArguments("test", "/workspace"), [
    "test",
    "--junit-xml",
    path.join("/workspace", "test-results.xml"),
  ]);
});

test("coverage writes workspace report artifacts", () => {
  assert.deepEqual(commandArguments("coverage", "/workspace"), [
    "test",
    "--coverage-report",
    path.join("/workspace", "coverage"),
    "--junit-xml",
    path.join("/workspace", "test-results.xml"),
  ]);
});

test("configure targets the current workspace without shell interpolation", () => {
  assert.deepEqual(commandArguments("configure", "/workspace with spaces"), [
    "vscode",
    "/workspace with spaces",
  ]);
  assert.equal(displayCommand("clap", ["vscode", "/workspace with spaces"]), 'clap vscode "/workspace with spaces"');
});

test("inspectSummary reads the stable nested inspect schema", () => {
  assert.deepEqual(
    inspectSummary({ project: { sources: ["main.c", "util.c"], output: "/workspace/main" } }),
    { count: 2, output: "/workspace/main" },
  );
  assert.deepEqual(inspectSummary({ project: null }), { count: 0, output: undefined });
});


test("profile argument is forwarded to build/run/test when set", () => {
  const build = commandArguments("build", "/workspace", "release");
  assert.deepEqual(build.slice(-2), ["--profile", "release"]);
  const run = commandArguments("run", "/workspace", "linux-x86_64-musl");
  assert.deepEqual(run, ["run", "--profile", "linux-x86_64-musl"]);
  const plain = commandArguments("run", "/workspace");
  assert.deepEqual(plain, ["run"]);
});

test("parseAddIncludeHint extracts the hint from clap add --json output", () => {
  assert.equal(parseAddIncludeHint(JSON.stringify({ include_hint: "cJSON.h", pinned: true })), "cJSON.h");
  assert.equal(parseAddIncludeHint(JSON.stringify({ include_hint: "nlohmann/json.hpp" })), "nlohmann/json.hpp");
});

test("parseAddIncludeHint returns undefined when no hint exists", () => {
  assert.equal(parseAddIncludeHint(JSON.stringify({ pinned: true })), undefined);
  assert.equal(parseAddIncludeHint(JSON.stringify({ include_hint: "" })), undefined);
  assert.equal(parseAddIncludeHint("not json at all"), undefined);
  assert.equal(parseAddIncludeHint(""), undefined);
});
