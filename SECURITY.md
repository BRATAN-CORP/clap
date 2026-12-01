# Security policy

## Supported versions

CLAP is still in the `0.x` line. Security fixes are applied to the newest release on `main`; older prereleases are not individually maintained.

## Reporting a vulnerability

Please do not open a public issue for a vulnerability. Use GitHub's private vulnerability reporting for this repository if it is available, or contact the maintainer through the email address attached to the repository commits.

Include:

- the affected version or commit;
- the platform and toolchain backend;
- a minimal reproduction;
- whether the issue involves archive extraction, command execution, cache poisoning, or credential/data exposure.

## Supply-chain model

CLAP's private toolchain downloads are pinned by version, exact archive size, and SHA-256 digest. Archive members are checked for path traversal, and archive links are rejected. Bugs in this verification path are security issues and should be reported privately.
