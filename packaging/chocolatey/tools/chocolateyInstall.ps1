$ErrorActionPreference = 'Stop'

$toolsDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$version = '0.41.0'
$wheelName = "clap_compiler-$version-py3-none-any.whl"
$wheelPath = Join-Path $toolsDir $wheelName
$url = 'https://files.pythonhosted.org/packages/2e/b6/d1bf8561c2084ff7ca0cb985b7d85c23e5ab955912e2b765a039a57230c3/clap_compiler-0.41.0-py3-none-any.whl'
$sha256 = '9e2c5d146732253bf0644f5444d3298233ec5ee337c7cad5314930a993b77df1'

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
