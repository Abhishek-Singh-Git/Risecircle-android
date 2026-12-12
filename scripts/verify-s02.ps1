# Run from a PowerShell prompt. This does not modify the user's PATH or Android Studio settings.
[CmdletBinding()]
param(
    [string]$JdkHome = $env:JAVA_HOME,
    [string]$SdkRoot = $env:ANDROID_HOME,
    [string]$Wheelhouse = $env:VERIFY_WHEELHOUSE,
    [switch]$DeviceOnly
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Bootstrap .venv per TESTING_STRATEGY.md first.' }
if (-not $SdkRoot) { $SdkRoot = Join-Path $env:LOCALAPPDATA 'Android\Sdk' }
if (-not $JdkHome) { throw 'Supply -JdkHome with the path to JDK 17.' }
if (-not (Test-Path -LiteralPath (Join-Path $JdkHome 'bin\javac.exe'))) { throw 'JDK not found.' }

$previousJava = $env:JAVA_HOME
$previousSdk = $env:ANDROID_HOME
$previousSdkRoot = $env:ANDROID_SDK_ROOT
$previousCli = $env:ANDROID_CLI_BIN
Push-Location -LiteralPath $root
try {
    $env:JAVA_HOME = (Resolve-Path -LiteralPath $JdkHome).Path
    $env:ANDROID_HOME = (Resolve-Path -LiteralPath $SdkRoot).Path
    $env:ANDROID_SDK_ROOT = $env:ANDROID_HOME
    $cli = Join-Path $HOME '.android\bin\android-cli.exe'
    if (Test-Path -LiteralPath $cli) { $env:ANDROID_CLI_BIN = $cli }
    $arguments = @('scripts/verify')
    if ($Wheelhouse -and -not $DeviceOnly) { $arguments += @('--wheelhouse', (Resolve-Path -LiteralPath $Wheelhouse).Path) }
    $report = Join-Path $root 'android\build\s02-verification.log'
    if ($DeviceOnly) {
        $arguments = @('-I', 'scripts/android_verify.py', '--device-only')
        $report = Join-Path $root 'android\build\s02-device.log'
    }
    # Gradle clean removes the build directory. Keep only the verifier's redacted summary.
    $lines = [System.Collections.Generic.List[string]]::new()
    $ErrorActionPreference = 'Continue'
    & $python @arguments 2>&1 | ForEach-Object {
        $line = "$_"
        if ($line -match '^(PASS |FAIL |Running clean |Running device |Starting disposable |Gradle diagnostic:|Failed task:)') {
            $lines.Add($line)
            Write-Host $line
        }
    }
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $report) | Out-Null
    $lines | Set-Content -LiteralPath $report -Encoding utf8
    Write-Host "Summary saved to $report"
    if ($code -ne 0) { throw "S02 verification stopped (exit $code). See TESTING_STRATEGY.md." }
} finally {
    Pop-Location
    $env:JAVA_HOME = $previousJava
    $env:ANDROID_HOME = $previousSdk
    $env:ANDROID_SDK_ROOT = $previousSdkRoot
    $env:ANDROID_CLI_BIN = $previousCli
}
