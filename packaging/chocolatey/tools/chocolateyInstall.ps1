$ErrorActionPreference = 'Stop'

$toolsDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$version = '0.216.0'
$wheelName = "clap_compiler-$version-py3-none-any.whl"
$wheelPath = Join-Path $toolsDir $wheelName
\$url = 'https://files.pythonhosted.org/packages/b8/be/fdaca2b5b9abe6353f58ccca860fb4b7e614f447e7444f14ee564f9e3aab/clap_compiler-0.216.0-py3-none-any.whl'
\$sha256 = '53c1ec70c2e4c9c5e5a93647d983a9e1cc8a262d6dd94edd6c353fbc8afbb1ae'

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
