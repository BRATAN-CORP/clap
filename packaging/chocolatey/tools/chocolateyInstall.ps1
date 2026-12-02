$ErrorActionPreference = 'Stop'

$toolsDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$version = '0.42.0'
$wheelName = "clap_compiler-$version-py3-none-any.whl"
$wheelPath = Join-Path $toolsDir $wheelName
$url = 'https://files.pythonhosted.org/packages/2b/81/13ec5e4e3c7c35236dc1fc8067810b9a3e1a9a1e52a03b12a574a79bc619/clap_compiler-0.42.0-py3-none-any.whl'
$sha256 = 'c927ea10f91605b8c04ebf2cf3707143d3dba821050dc87de96062b74be435f7'

Get-ChocolateyWebFile `
  -PackageName 'clap-compiler' `
  -FileFullPath $wheelPath `
  -Url64bit $url `
  -Checksum64 $sha256 `
  -ChecksumType64 'sha256'

$zipPath = Join-Path $toolsDir 'clap-compiler.zip'
Copy-Item -Path $wheelPath -Destination $zipPath -Force
$payload = Join-Path $toolsDir 'payload'
if (Test-Path $payload) {
  Remove-Item -Recurse -Force $payload
}
Expand-Archive -Path $zipPath -DestinationPath $payload

$shim = Join-Path $env:ChocolateyInstall 'bin\clap.cmd'
$shimContent = @"
@echo off
set `"PYTHONPATH=$payload;%PYTHONPATH%`"
python -m clap_compiler %*
"@
Set-Content -Path $shim -Value $shimContent -Encoding ASCII
