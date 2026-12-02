# Chocolatey packaging draft

This unpublished draft downloads the exact PyPI wheel, verifies its SHA-256 through Chocolatey's checksum handling, extracts the wheel, and installs a small `clap.cmd` launcher. It depends on Chocolatey's Python, CMake, and Ninja packages because extracting a wheel bypasses pip dependency installation.

The package uses Chocolatey's `Install-BinFile`/`Uninstall-BinFile` helpers around a small `tools\clap.cmd` launcher; this should still be validated in a real Chocolatey test environment before publication. Publication requires a Chocolatey account/API key; no credentials are stored here.
