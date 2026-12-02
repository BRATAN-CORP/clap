$ErrorActionPreference = 'Stop'
$shim = Join-Path $env:ChocolateyInstall 'bin\clap.cmd'
if (Test-Path $shim) {
  Remove-Item -Force $shim
}
