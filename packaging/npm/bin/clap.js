#!/usr/bin/env node
const path = require('path');
const { runPython } = require('../scripts/python');

const extracted = path.join(__dirname, '..', 'vendor', 'extracted');
const separator = process.platform === 'win32' ? ';' : ':';
const env = { ...process.env };
env.PYTHONPATH = extracted + (env.PYTHONPATH ? separator + env.PYTHONPATH : '');
const result = runPython(['-m', 'clap_compiler', ...process.argv.slice(2)], {
  stdio: 'inherit',
  env,
});
if (result.error) {
  console.error(result.error.message);
  process.exit(1);
}
process.exit(result.status === null ? 1 : result.status);
