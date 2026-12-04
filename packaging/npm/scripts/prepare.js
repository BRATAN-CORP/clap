#!/usr/bin/env node
const crypto = require('crypto');
const fs = require('fs');
const https = require('https');
const path = require('path');

const version = require('../package.json').version;
const url = 'https://files.pythonhosted.org/packages/32/20/3b881ad73b4d83d0c2c77c722f756b8791570b6472855e5d27703a753a48/clap_compiler-0.95.0-py3-none-any.whl';
const expectedSha256 = 'de986ba5cb3cbf186cf487069a35b46fba84a4ae32c1397ec02a43b55db753f9';
const vendor = path.join(__dirname, '..', 'vendor');
const output = path.join(vendor, `clap_compiler-${version}-py3-none-any.whl`);

function download(target) {
  return new Promise((resolve, reject) => {
    https.get(url, (response) => {
      if (response.statusCode >= 300 && response.statusCode < 400 && response.headers.location) {
        response.resume();
        reject(new Error(`unexpected redirect to ${response.headers.location}`));
        return;
      }
      if (response.statusCode !== 200) {
        response.resume();
        reject(new Error(`download failed with HTTP ${response.statusCode}`));
        return;
      }
      const file = fs.createWriteStream(target);
      response.pipe(file);
      file.on('finish', () => file.close(resolve));
      file.on('error', reject);
    }).on('error', reject);
  });
}

(async () => {
  fs.mkdirSync(vendor, { recursive: true });
  const temporary = `${output}.tmp`;
  await download(temporary);
  const digest = crypto.createHash('sha256').update(fs.readFileSync(temporary)).digest('hex');
  if (digest !== expectedSha256) {
    fs.unlinkSync(temporary);
    throw new Error(`wheel SHA-256 mismatch: got ${digest}, expected ${expectedSha256}`);
  }
  fs.renameSync(temporary, output);
  console.log(`prepared ${path.basename(output)} (${digest})`);
})().catch((error) => {
  console.error(error.message);
  process.exit(1);
});
