# S08 only. Generate missing Gradle inputs once, then run the clean Android gate.
[CmdletBinding()]
param(
    [string]$JdkHome = $env:JAVA_HOME,
    [string]$SdkRoot = $env:ANDROID_HOME
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not $JdkHome) { $JdkHome = Join-Path $HOME 'Documents\Codex\2026-09-27\re\work\android-tools\jdk\jdk-17.0.20.1+1' }
if (-not $SdkRoot) { $SdkRoot = Join-Path $env:LOCALAPPDATA 'Android\Sdk' }
$python = Join-Path $root '.venv\Scripts\python.exe'
$java = Join-Path $JdkHome 'bin\javac.exe'
if (!(Test-Path -LiteralPath $java)) { throw 'Supply -JdkHome for JDK 17.' }
if (!(Test-Path -LiteralPath $python)) { throw 'Missing repository bootstrap Python.' }
$env:JAVA_HOME = (Resolve-Path -LiteralPath $JdkHome).Path
$env:ANDROID_HOME = (Resolve-Path -LiteralPath $SdkRoot).Path
$env:ANDROID_SDK_ROOT = $env:ANDROID_HOME
$cli = Join-Path $HOME '.android\bin\android-cli.exe'
if (Test-Path -LiteralPath $cli) { $env:ANDROID_CLI_BIN = $cli }

Push-Location -LiteralPath (Join-Path $root 'android')
try {
    $lock = 'app\gradle.lockfile'
    $metadata = 'gradle\verification-metadata.xml'
    $schema = 'app\schemas\dev.risecircle.shell.core.storage.PrivateStore\2.json'
    if (!(Test-Path -LiteralPath $metadata)) { throw 'Missing reviewed S08 checksums.' }
    function Get-RiseArtifactHashes([string]$path) {
        [xml]$xml = Get-Content -Raw -LiteralPath $path
        $pins = @{}
        foreach ($component in $xml.SelectNodes("//*[local-name()='component']")) {
            foreach ($artifact in $component.SelectNodes("*[local-name()='artifact']")) {
                $id = $component.GetAttribute('group') + '/' + $artifact.GetAttribute('name')
                $hashes = $artifact.SelectNodes("*[local-name()='sha256']")
                if ($hashes.Count -eq 1 -and !$hashes[0].HasChildNodes) {
                    $pins[$id] = $hashes[0].GetAttribute('value')
                }
            }
        }
        return $pins
    }
    $seed = Get-RiseArtifactHashes $metadata
    if ($seed.Count -lt 50) { throw 'Incomplete S08 seed metadata.' }
    if (!(Test-Path -LiteralPath $lock)) {
        Write-Host 'Resolving the initial lock and transitive checksums'
        # No test suite or device runs here. Resolve build tools as well as app dependencies.
        & .\gradlew.bat --no-daemon --console=plain --write-locks --write-verification-metadata sha256 `
            :app:dependencies :app:compileDebugUnitTestKotlin :app:compileDebugAndroidTestKotlin `
            :app:lintAnalyzeDebug :app:assembleDebug :app:assembleDebugAndroidTest
        if ($LASTEXITCODE -ne 0) { throw 'S08 dependency bootstrap failed. Do not approve an unexpected checksum.' }
    }
    if (!(Test-Path -LiteralPath $lock)) { throw 'Gradle did not write the app lock.' }
    if (!(Test-Path -LiteralPath $schema)) {
        & .\gradlew.bat --no-daemon --console=plain --dependency-verification strict :app:kspDebugKotlin
        if ($LASTEXITCODE -ne 0) { throw 'Room export failed.' }
    }
    $resolved = Get-RiseArtifactHashes $metadata
    foreach ($id in $seed.Keys) {
        if ($resolved[$id] -ne $seed[$id]) { throw "Checksum conflict for $id" }
    }
    Write-Host "Verified $($seed.Count) existing SHA256 pins"
    foreach ($path in @($lock,$metadata,$schema)) {
        $hash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
        Write-Host "SHA256 $path $hash"
    }
} finally { Pop-Location }
Push-Location -LiteralPath $root
try {
    $summary = Join-Path $env:TEMP 'rise-s08-verification.log'
    & $python scripts/verify --android-only | Tee-Object -FilePath $summary
    if ($LASTEXITCODE -ne 0) { throw "S08 checks stopped. Summary at $summary" }
    Write-Host "Summary saved to $summary"
} finally { Pop-Location }
