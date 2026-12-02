# Chocolatey packaging draft

This unpublished draft downloads the exact PyPI wheel, verifies its SHA-256 through Chocolatey's checksum handling, extracts the wheel, and installs a small `clap.cmd` launcher. It depends on Chocolatey's Python, CMake, and Ninja packages because extracting a wheel bypasses pip dependency installation.

The manual `bin\clap.cmd` shim is a draft choice that should be validated in a real Chocolatey test environment before publication. Publication requires a Chocolatey account/API key; no credentials are stored here.
