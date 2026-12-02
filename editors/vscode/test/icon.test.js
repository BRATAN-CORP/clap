const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

test("extension manifest references a valid PNG icon", () => {
  const root = path.join(__dirname, "..");
  const manifest = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8"));
  assert.equal(manifest.icon, "media/icon.png");
  const icon = fs.readFileSync(path.join(root, manifest.icon));
  assert.deepEqual([...icon.subarray(1, 4)], [80, 78, 71]);
  assert.equal(icon.readUInt32BE(16), 512);
  assert.equal(icon.readUInt32BE(20), 512);
});


test("packages the required Twemoji attribution", () => {
  const root = path.join(__dirname, "..");
  const notice = fs.readFileSync(path.join(root, "NOTICE"), "utf8");
  assert.match(notice, /Twemoji/);
  assert.match(notice, /CC-BY 4\.0/);
  const ignore = fs.readFileSync(path.join(root, ".vscodeignore"), "utf8");
  assert.doesNotMatch(ignore, /^NOTICE$/m);
});
