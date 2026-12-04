$ErrorActionPreference = 'Stop'

$toolsDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$version = '0.79.0'
$wheelName = "clap_compiler-$version-py3-none-any.whl"
$wheelPath = Join-Path $toolsDir $wheelName
\$url = 'https://files.pythonhosted.org/packages/ab/31/6393ca0cbd690f66b6c8cc607ee820adca736de46970009bde2bc052c4a6/clap_compiler-0.79.0-py3-none-any.whl'
\$sha256 = '2a19aad3565b6dbc242e0070504d1e57c7a0ec31ef3bb461f758fb3bf2d9d062'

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

Install-BinFile -Name 'clap' -Path (Join-Path $toolsDir 'clap.cmd')
