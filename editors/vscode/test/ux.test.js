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
