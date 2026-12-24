# Owner-run local check. Use an unlocked emulator and Docker Desktop in Linux mode.
[CmdletBinding()]
param(
    [switch]$FastBackendOnly,
    [string]$JdkHome = "$HOME\Documents\Codex\2026-09-27\re\work\android-tools\jdk\jdk-17.0.20.1+1",
    [string]$SdkHome = "$env:LOCALAPPDATA\Android\Sdk"
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$previousJava = $env:JAVA_HOME
$previousSdk = $env:ANDROID_HOME
$previousPath = $env:Path
$previousProof = $env:RISE_LOCAL_PROOF_DIR
Push-Location (Join-Path $root 'backend')
try {
    $env:RISE_LOCAL_PROOF_DIR = $null
    $suites = @('tests/unit', 'tests/contracts', 'tests/jobs/test_registry.py')
    if (-not $FastBackendOnly) {
        $suites += @('tests/integration/media', 'tests/integration/challenges/test_submissions_live.py',
                     'tests/security/media/test_media_security_matrix.py')
    }
    # Never share pytest's per-user directory across sandbox and owner sessions.
    $tempRoot = (Resolve-Path -LiteralPath ([IO.Path]::GetTempPath())).ProviderPath
    $runPath = Join-Path $tempRoot ("rise-h6b-" + [guid]::NewGuid().ToString('N'))
    $runDir = New-Item -ItemType Directory -Path $runPath
    try {
        $baseTemp = Join-Path $runDir.FullName 'pytest'
        & .\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider --basetemp $baseTemp -q @suites
        if ($LASTEXITCODE -ne 0) { throw 'Backend verification failed.' }
    } finally {
        $actual = Get-Item -LiteralPath $runDir.FullName -Force
        if ($actual.FullName -eq $runPath -and -not ($actual.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            Remove-Item -LiteralPath $actual.FullName -Recurse -Force
        }
    }
    if ($FastBackendOnly) { return }

    Set-Location -LiteralPath $root
    $env:JAVA_HOME = $JdkHome
    $env:ANDROID_HOME = $SdkHome
    $env:Path = "$JdkHome\bin;$SdkHome\platform-tools;$previousPath"
    & .\android\gradlew.bat -p android --console=plain :app:compileDebugKotlin :app:testDebugUnitTest
    if ($LASTEXITCODE -ne 0) { throw 'Android compilation or JVM tests failed.' }
    & .\android\gradlew.bat -p android --console=plain :app:connectedDebugAndroidTest
    if ($LASTEXITCODE -ne 0) { throw 'Android device verification failed.' }
} finally {
    $env:JAVA_HOME = $previousJava
    $env:ANDROID_HOME = $previousSdk
    $env:Path = $previousPath
    $env:RISE_LOCAL_PROOF_DIR = $previousProof
    Pop-Location
}
