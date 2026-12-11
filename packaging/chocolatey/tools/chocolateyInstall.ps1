$ErrorActionPreference = 'Stop'

$toolsDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$version = '0.150.0'
$wheelName = "clap_compiler-$version-py3-none-any.whl"
$wheelPath = Join-Path $toolsDir $wheelName
\$url = 'https://files.pythonhosted.org/packages/40/b7/f8c2755acfe2029e09ddce36e697a72ba83838a9585b1faa398209c92df9/clap_compiler-0.150.0-py3-none-any.whl'
\$sha256 = '75fb6bce9547456abac50b14552aa796c22076afe154693fe0276a81e658ee8e'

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
