const assert = require("node:assert/strict");
const cp = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");

const { terminateProcessTree } = require("../out/processes.js");

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

test("terminateProcessTree kills a detached Unix process group", { skip: process.platform === "win32" }, async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "clap-process-test-"));
  const childPidPath = path.join(dir, "child.pid");
  const script = `
    const cp = require('child_process');
    const fs = require('fs');
    const child = cp.spawn('sleep', ['30']);
    fs.writeFileSync(${JSON.stringify(childPidPath)}, String(child.pid));
    setTimeout(() => {}, 30000);
  `;
  const parent = cp.spawn(process.execPath, ["-e", script], {
    detached: true,
    stdio: "ignore",
  });

  const deadline = Date.now() + 3000;
  while (!fs.existsSync(childPidPath) && Date.now() < deadline) {
    await sleep(25);
  }
  assert.ok(fs.existsSync(childPidPath), "grandchild pid was written");
  const grandchildPid = Number(fs.readFileSync(childPidPath, "utf8"));

  terminateProcessTree(parent);
  await new Promise((resolve) => parent.once("close", resolve));
  await sleep(100);

  assert.throws(() => process.kill(grandchildPid, 0), /ESRCH/);
  fs.rmSync(dir, { recursive: true, force: true });
});
