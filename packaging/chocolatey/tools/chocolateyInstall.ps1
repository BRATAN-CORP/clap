$ErrorActionPreference = 'Stop'

$toolsDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$version = '0.88.0'
$wheelName = "clap_compiler-$version-py3-none-any.whl"
$wheelPath = Join-Path $toolsDir $wheelName
\$url = 'https://files.pythonhosted.org/packages/f1/0c/d805ccd8b294e49b3f0634a286f2e15751af65a048167a6bb8a684231762/clap_compiler-0.88.0-py3-none-any.whl'
\$sha256 = '8c0e2ededec0e81fd4788b9860da029b3e9f5593656c9407a38bf84f6eee3422'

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
