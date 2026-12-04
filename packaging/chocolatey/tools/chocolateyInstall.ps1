$ErrorActionPreference = 'Stop'

$toolsDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$version = '0.84.0'
$wheelName = "clap_compiler-$version-py3-none-any.whl"
$wheelPath = Join-Path $toolsDir $wheelName
\$url = 'https://files.pythonhosted.org/packages/24/5f/1b9dbde3ed586ef660c685e8fda7f3ec87f2c229def6ec4a2580a6e4a602/clap_compiler-0.84.0-py3-none-any.whl'
\$sha256 = '432f8c35388646aad8c56e32e83390a18753e6cc3bfd2e4a9e5ad33a343335a8'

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
