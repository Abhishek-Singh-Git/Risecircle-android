param([Parameter(Mandatory)][string]$ApiCertificate, [Parameter(Mandatory)][string]$ProofCertificate)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$env:JAVA_HOME = "$HOME\Documents\Codex\2026-09-27\re\work\android-tools\jdk\jdk-17.0.20.1+1"
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
$env:Path = "$env:JAVA_HOME\bin;$env:ANDROID_HOME\platform-tools;$env:Path"
& .\android\gradlew.bat -p android --console=plain --no-configuration-cache "-Prise.debugOrigin=https://127.0.0.1:8443" "-Prise.debugApiCert=$ApiCertificate" "-Prise.debugProofCert=$ProofCertificate" :app:generateDebugBuildConfig --rerun :app:assembleDebug
if ($LASTEXITCODE -ne 0) { throw 'Local APK build failed' }
& adb -s $env:ANDROID_SERIAL install -r .\android\app\build\outputs\apk\debug\app-debug.apk
if ($LASTEXITCODE -ne 0) { throw 'Debug install failed. Existing app data was not cleared.' }
& adb -s $env:ANDROID_SERIAL shell am start -W -n dev.risecircle.shell.local/dev.risecircle.shell.MainActivity
if ($LASTEXITCODE -ne 0) { throw 'Could not open RiseCircle' }
