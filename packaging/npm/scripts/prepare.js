#!/usr/bin/env node
const crypto = require('crypto');
const fs = require('fs');
const https = require('https');
const path = require('path');

const version = require('../package.json').version;
const url = 'https://files.pythonhosted.org/packages/d7/d6/0b85ba74cf94e8c660a42f4f724446e73671acbdc276eb53d2953e54226d/clap_compiler-0.181.0-py3-none-any.whl';
const expectedSha256 = '49f3e6d48cd06658a766d356ffe4bec25b09e52a2749cf2faf57270a243c6b67';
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
