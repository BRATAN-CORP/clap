#!/usr/bin/env node
const fs = require('fs');
const path = require('path');
const { runPython } = require('./python');

const root = path.join(__dirname, '..');
const wheels = fs.readdirSync(path.join(root, 'vendor')).filter((name) => name.endsWith('.whl'));
if (wheels.length !== 1) {
  throw new Error('expected exactly one bundled clap-compiler wheel; run npm run prepare:package before npm pack');
}
const extracted = path.join(root, 'vendor', 'extracted');
fs.rmSync(extracted, { recursive: true, force: true });
fs.mkdirSync(extracted, { recursive: true });
const result = runPython(['-m', 'zipfile', '-e', path.join(root, 'vendor', wheels[0]), extracted], { stdio: 'inherit' });
if (result.error || result.status !== 0) {
  throw new Error('failed to extract the bundled Python wheel');
}
