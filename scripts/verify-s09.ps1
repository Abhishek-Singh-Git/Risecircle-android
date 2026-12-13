# Run the full S09 checkpoint locally on Windows (requires Docker Desktop Linux containers, JDK 17, Android SDK 37).
[CmdletBinding()]
param(
    [string]$JdkHome = $env:JAVA_HOME,
    [string]$SdkRoot = $env:ANDROID_HOME,
    [string]$Wheelhouse = $env:VERIFY_WHEELHOUSE
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not $JdkHome) { $JdkHome = Join-Path $HOME 'Documents\Codex\2026-09-27\re\work\android-tools\jdk\jdk-17.0.20.1+1' }
if (-not $SdkRoot) { $SdkRoot = Join-Path $env:LOCALAPPDATA 'Android\Sdk' }
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Bootstrap .venv per TESTING_STRATEGY.md first.' }
if (-not (Test-Path -LiteralPath (Join-Path $JdkHome 'bin\javac.exe'))) { throw 'Supply -JdkHome for JDK 17.' }
if ((& docker info --format '{{.OSType}}' 2>$null) -ne 'linux') {
    throw 'Start Docker Desktop with Linux containers before running S09 verification.'
}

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
    if ($Wheelhouse) { $arguments += @('--wheelhouse', (Resolve-Path -LiteralPath $Wheelhouse).Path) }
    $report = Join-Path $root 'android\build\s09-verification.log'
    $lines = [System.Collections.Generic.List[string]]::new()
    $ErrorActionPreference = 'Continue'
    & $python @arguments 2>&1 | ForEach-Object {
        $line = "$_"
        if ($line -match '^(PASS |FAIL |Running clean |Starting disposable |Gradle diagnostic:|Failed task:)') {
            $lines.Add($line)
            Write-Host $line
        }
    }
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $report) | Out-Null
    $lines | Set-Content -LiteralPath $report -Encoding utf8
    Write-Host "Summary saved to $report"
    if ($code -ne 0) { throw "S09 verification stopped (exit $code). See TESTING_STRATEGY.md." }
} finally {
    Pop-Location
    $env:JAVA_HOME = $previousJava
    $env:ANDROID_HOME = $previousSdk
    $env:ANDROID_SDK_ROOT = $previousSdkRoot
    $env:ANDROID_CLI_BIN = $previousCli
}
