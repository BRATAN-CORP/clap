# CLAP installer for Windows — rustup-style one-liner:
#   irm https://bratan-corp.github.io/clap/install.ps1 | iex
# Downloads the self-contained portable build (Python included — nothing
# else to install), unpacks it under %LOCALAPPDATA%\Programs\clap and puts
# it on the user PATH. No admin rights needed. Delete the folder to uninstall.
$ErrorActionPreference = "Stop"

$repo = "BRATAN-CORP/clap"
$dest = Join-Path $env:LOCALAPPDATA "Programs\clap"

Write-Host "Fetching latest CLAP release..."
$release = Invoke-RestMethod "https://api.github.com/repos/$repo/releases/latest"
$asset = $release.assets | Where-Object { $_.name -eq "clap-portable.zip" } | Select-Object -First 1
if (-not $asset) { throw "clap-portable.zip not found in the latest release." }

$tmp = Join-Path $env:TEMP "clap-portable.zip"
Write-Host "Downloading $($asset.name) ($([math]::Round($asset.size/1MB,1)) MB)..."
Invoke-WebRequest $asset.browser_download_url -OutFile $tmp

if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
New-Item -ItemType Directory -Force -Path $dest | Out-Null
Expand-Archive $tmp -DestinationPath $dest -Force
Remove-Item $tmp

$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($userPath -notlike "*$dest*") {
    [Environment]::SetEnvironmentVariable("Path", "$userPath;$dest", "User")
    $env:Path = "$env:Path;$dest"
    Write-Host "Added $dest to your user PATH."
}

Write-Host ""
& (Join-Path $dest "clap.exe") --version
Write-Host ""
Write-Host "Done. Open a NEW terminal, then:  clap init hello ; cd hello ; clap run"
Write-Host "The first build downloads the pinned compiler — everything after is instant."
