# Security policy

## Supported versions

Only the latest PyPI release of `clap-compiler` receives security fixes.
The toolchain pin and dependency hashes are release artifacts — staying
current is the supported configuration.

## Reporting a vulnerability

Please do not open a public issue for security reports. Use GitHub's
private vulnerability reporting on the repository's Security tab, or
contact the maintainer through the email on their GitHub profile.

What counts as a security issue in this project:

- hash verification bypasses in toolchain or dependency downloads
- path traversal in archive extraction or vendor layout
- command injection through project configuration or file names
- credential or token leakage in any output, including `--json`

What does not count: compiler warnings, denial of service through
malformed source code you compile yourself (the compiler is the attack
surface there, not CLAP), or issues in the zig toolchain itself — report
those upstream.

You can expect an acknowledgement within a few days. This is a small
open-source project, not a company with an SLA.
