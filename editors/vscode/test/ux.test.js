const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

test("extension exposes one-click build and run editor title actions", () => {
  const root = path.join(__dirname, "..");
  const manifest = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8"));
  const commands = new Map(manifest.contributes.commands.map((item) => [item.command, item]));
  assert.equal(commands.get("clap.build").icon, "$(tools)");
  assert.equal(commands.get("clap.run").icon, "$(play)");
  const titleMenus = manifest.contributes.menus["editor/title"];
  assert.ok(titleMenus.some((item) => item.command === "clap.build" && item.group === "navigation@1"));
  assert.ok(titleMenus.some((item) => item.command === "clap.run" && item.group === "navigation@2"));
  assert.match(titleMenus[0].when, /resourceExtname/);
  assert.match(titleMenus[0].when, /clap\.toml/);
});

test("extension contributes a complete getting-started walkthrough", () => {
  const root = path.join(__dirname, "..");
  const manifest = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8"));
  const walkthrough = manifest.contributes.walkthroughs.find((item) => item.id === "clap.gettingStarted");
  assert.ok(walkthrough);
  assert.equal(walkthrough.steps.length, 5);
  const commandIds = new Set(manifest.contributes.commands.map((item) => item.command));
  for (const step of walkthrough.steps) {
    const media = step.media.markdown;
    assert.ok(fs.existsSync(path.join(root, media)), `${media} exists`);
    for (const match of step.description.matchAll(/command:([A-Za-z0-9.]+)/g)) {
      assert.ok(commandIds.has(match[1]), `${match[1]} is registered`);
    }
  }
  assert.ok(walkthrough.steps.some((step) => step.completionEvents?.includes("onCommand:clap.build")));
});

test("status bar exposes running-state cancellation", () => {
  const root = path.join(__dirname, "..");
  const source = fs.readFileSync(path.join(root, "src", "extension.ts"), "utf8");
  assert.match(source, /sync~spin/);
  assert.match(source, /status\.command = "clap\.cancel"/);
  assert.match(source, /showRunningStatus\(kind\)/);
});

test("successful builds offer explicit run and test follow-through", () => {
  const root = path.join(__dirname, "..");
  const source = fs.readFileSync(path.join(root, "src", "extension.ts"), "utf8");
  assert.match(source, /CLAP build completed\./);
  assert.match(source, /"Run Tests"/);
  assert.match(source, /runClap\("run", root\)/);
  assert.match(source, /runClap\("test", root\)/);
});

test("run commands can use an interactive integrated terminal", () => {
  const root = path.join(__dirname, "..");
  const manifest = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8"));
  assert.equal(manifest.contributes.configuration.properties["clap.runInTerminal"].default, true);
  const source = fs.readFileSync(path.join(root, "src", "extension.ts"), "utf8");
  assert.match(source, /createTerminal\(\{ name: terminalName, cwd: root \}\)/);
  assert.match(source, /terminalName = kind === "watchRun" \? "CLAP Watch" : "CLAP Run"/);
  assert.match(source, /kind === "watchRun"/);
  assert.match(source, /terminal\.sendText/);
  assert.match(source, /terminal\.show\(false\)/);
  assert.match(source, /terminals\.find/);
});
