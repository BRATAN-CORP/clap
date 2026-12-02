const { spawnSync } = require('child_process');

function pythonCandidates() {
  if (process.platform === 'win32') {
    return [
      { command: 'py', prefix: ['-3'] },
      { command: 'python', prefix: [] },
    ];
  }
  return [
    { command: 'python3', prefix: [] },
    { command: 'python', prefix: [] },
  ];
}

function findPython() {
  for (const candidate of pythonCandidates()) {
    const result = spawnSync(candidate.command, [...candidate.prefix, '--version'], { stdio: 'ignore' });
    if (!result.error && result.status === 0) {
      return candidate;
    }
  }
  throw new Error('Python 3.10+ is required but was not found as python3, python, or py -3');
}

function runPython(args, options = {}) {
  const python = findPython();
  return spawnSync(python.command, [...python.prefix, ...args], options);
}

module.exports = { findPython, runPython };
