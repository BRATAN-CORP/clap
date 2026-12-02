# Chocolatey package

This package downloads the exact PyPI wheel, verifies its SHA-256 through Chocolatey's checksum handling, extracts the wheel, and installs a small `clap.cmd` launcher. It depends on Chocolatey's Python, CMake, and Ninja packages because extracting a wheel bypasses pip dependency installation.

The package uses Chocolatey's `Install-BinFile`/`Uninstall-BinFile` helpers around a small `tools\clap.cmd` launcher. A GitHub Actions release job refreshes the pinned wheel URL and SHA-256 from the verified PyPI release, builds the `.nupkg`, and publishes it to Chocolatey Community Repository. The job requires the `CHOCOLATEY_API_KEY` secret in the GitHub Actions `chocolatey` environment.

To publish manually, build with `choco pack` and push the generated package with `choco push --source https://push.chocolatey.org/`. Do not commit the API key.
