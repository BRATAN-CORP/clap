#!/usr/bin/env node
const crypto = require('crypto');
const fs = require('fs');
const https = require('https');
const path = require('path');

const version = require('../package.json').version;
const url = 'https://files.pythonhosted.org/packages/62/fa/4c7b0c04bad1cfb386355f31100edf64837cc63a1219cfcc0d737cd062eb/clap_compiler-0.173.0-py3-none-any.whl';
const expectedSha256 = '3b2cd1b0536f21faf50416ae87feba576f538104f7cfcdadf2dd4370d1b93ed4';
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
