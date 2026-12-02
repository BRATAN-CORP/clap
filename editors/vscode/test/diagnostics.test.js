const assert = require("node:assert/strict");
const test = require("node:test");

const { parseCompilerDiagnostics, stripAnsi } = require("../out/diagnostics.js");

test("parses GCC and Clang style diagnostics", () => {
  assert.deepEqual(parseCompilerDiagnostics([
    "/workspace/main.c:3:7: error: expected ';' after expression",
    "src/util.c:8:2: warning: unused variable",
    "src/util.h:4: note: expanded from macro",
  ].join("\n")), [
    {
      file: "/workspace/main.c",
      line: 3,
      column: 7,
      severity: "error",
      message: "expected ';' after expression",
    },
    {
      file: "src/util.c",
      line: 8,
      column: 2,
      severity: "warning",
      message: "unused variable",
    },
    {
      file: "src/util.h",
      line: 4,
      column: 1,
      severity: "note",
      message: "expanded from macro",
    },
  ]);
});

test("fatal errors are errors and ANSI color does not obscure fields", () => {
  const text = "\u001b[1mmain.c:10:5: \u001b[31mfatal error:\u001b[0m missing header";
  assert.deepEqual(parseCompilerDiagnostics(text), [
    {
      file: "main.c",
      line: 10,
      column: 5,
      severity: "error",
      message: "missing header",
    },
  ]);
  assert.equal(stripAnsi("\u001b[31merror\u001b[0m"), "error");
});

test("ignores linker noise and malformed lines", () => {
  assert.deepEqual(
    parseCompilerDiagnostics("/usr/bin/ld: undefined reference\nnot a diagnostic\n"),
    [],
  );
});


test("parses MSVC diagnostics with optional columns and diagnostic codes", () => {
  assert.deepEqual(parseCompilerDiagnostics([
    "C:\\src\\main.c(3,7): error C2065: 'missing': undeclared identifier",
    "C:\\src\\util.c(8): warning C4101: 'unused': unreferenced local variable",
    "C:\\src\\main.c(2,1): fatal error C1083: Cannot open include file",
  ].join("\n")), [
    {
      file: "C:\\src\\main.c",
      line: 3,
      column: 7,
      severity: "error",
      message: "C2065: 'missing': undeclared identifier",
    },
    {
      file: "C:\\src\\util.c",
      line: 8,
      column: 1,
      severity: "warning",
      message: "C4101: 'unused': unreferenced local variable",
    },
    {
      file: "C:\\src\\main.c",
      line: 2,
      column: 1,
      severity: "error",
      message: "C1083: Cannot open include file",
    },
  ]);
});
