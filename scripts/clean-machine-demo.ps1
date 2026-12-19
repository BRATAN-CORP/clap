[CmdletBinding()]
param(
    [string]$Python = 'python',
    [string]$Version = '0.206.0'
)

$ErrorActionPreference = 'Stop'
$workspace = Join-Path ([IO.Path]::GetTempPath()) ('clap-first-run-' + [guid]::NewGuid())
$previousCache = $env:CLAP_CACHE
$previousZigCache = $env:ZIG_GLOBAL_CACHE_DIR
$demoPython = Join-Path $workspace 'venv\Scripts\python.exe'

function Invoke-DemoPython {
    & $demoPython @args
    if ($LASTEXITCODE -ne 0) {
        throw "Python exited with code ${LASTEXITCODE}: $($args -join ' ')"
    }
}

New-Item -ItemType Directory -Path $workspace | Out-Null
Push-Location $workspace
try {
    $env:CLAP_CACHE = Join-Path $workspace 'clap-cache'
    $env:ZIG_GLOBAL_CACHE_DIR = Join-Path $workspace 'zig-cache'
    & $Python -m venv venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the temporary Python environment.' }
    Invoke-DemoPython -m pip --isolated install --no-cache-dir --index-url https://pypi.org/simple "clap-compiler==$Version"
    Invoke-DemoPython -m clap_compiler --version
    Invoke-DemoPython -m clap_compiler bootstrap
    Invoke-DemoPython -m clap_compiler doctor --probe

    @'
#include <stdio.h>
int main(void) { puts("hello from C"); return 0; }
'@ | Set-Content -Encoding ASCII main.c
    @'
#include <iostream>
int main() { std::cout << "hello from C++\n"; }
'@ | Set-Content -Encoding ASCII main.cpp
    Invoke-DemoPython -m clap_compiler run main.c
    Invoke-DemoPython -m clap_compiler run main.cpp

    New-Item -ItemType Directory -Path cmake-demo | Out-Null
    @'
cmake_minimum_required(VERSION 3.20)
project(clap_first_run C)
add_executable(clap-first-run main.c)
'@ | Set-Content -Encoding ASCII cmake-demo/CMakeLists.txt
    (Get-Content -Raw main.c).Replace('hello from C', 'hello from CMake') |
        Set-Content -Encoding ASCII cmake-demo/main.c
    Invoke-DemoPython -m clap_compiler run cmake-demo
    Write-Host 'Windows first-run demo passed.'
} finally {
    Pop-Location
    $env:CLAP_CACHE = $previousCache
    $env:ZIG_GLOBAL_CACHE_DIR = $previousZigCache
    Remove-Item -LiteralPath $workspace -Recurse -Force
}
