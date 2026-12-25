# Use one dedicated unlocked test emulator. Session data is disposable.
[CmdletBinding()]
param([switch]$SkipChecks)
$ErrorActionPreference = 'Stop'
$adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
$previousSerial = $env:ANDROID_SERIAL
$ports = @()
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $serial = & $adb get-serialno
    if ($LASTEXITCODE -ne 0 -or $serial -notmatch '^emulator-[0-9]+$') { throw 'Start one test emulator.' }
    $env:ANDROID_SERIAL = $serial
    & docker info --format '{{.OSType}}'
    if ($LASTEXITCODE -ne 0) { throw 'Start Docker Desktop in Linux mode.' }
    & uv sync --project backend --locked --inexact
    if ($LASTEXITCODE -ne 0) { throw 'Backend dependencies failed.' }
    if (-not $SkipChecks) { & .\scripts\verify-h2-h5.ps1 }
    foreach ($port in 8443,9443) {
        & $adb -s $serial reverse --no-rebind "tcp:$port" "tcp:$port"
        if ($LASTEXITCODE -ne 0) { throw "Cannot reserve emulator port $port" }
        $ports += $port
    }
    & .\backend\.venv\Scripts\python.exe -B -m quality.local_session
    if ($LASTEXITCODE -ne 0) { throw 'Local session failed.' }
} finally {
    foreach ($port in $ports) { & $adb -s $serial reverse --remove "tcp:$port" }
    $env:ANDROID_SERIAL = $previousSerial
    Pop-Location
}
