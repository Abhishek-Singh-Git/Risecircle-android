# Focused local H2/H5 verification with Docker Desktop and one unlocked emulator.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$oldJava = $env:JAVA_HOME
$oldSdk = $env:ANDROID_HOME
$oldPath = $env:Path
Push-Location (Join-Path $root 'backend')
try {
    & .\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q tests/contracts/test_wire.py tests/integration/challenges/test_challenges_live.py tests/integration/disputes/test_disputes_live.py -k "openapi or attempt_criteria or test_challenges_live or test_disputes_live"
    if ($LASTEXITCODE -ne 0) { throw 'H2/H5 backend checks failed' }
    Set-Location -LiteralPath $root
    $env:JAVA_HOME = "$HOME\Documents\Codex\2026-09-27\re\work\android-tools\jdk\jdk-17.0.20.1+1"
    $env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
    $env:Path = "$env:JAVA_HOME\bin;$env:ANDROID_HOME\platform-tools;$oldPath"
    # Regenerate only BuildConfig from current debug fields, even after a stale cache hit.
    & .\android\gradlew.bat -p android --console=plain --no-configuration-cache :app:generateDebugBuildConfig --rerun :app:testDebugUnitTest --tests "*TrackDPhaseThreeTest.logCriteriaMatchExactUnitsAndRejectMissingTargets" --tests "*TrackDPhaseThreeTest.discoverAppealByAttemptAndRejectWrongCase" --tests "*AndroidContractInventoryTest" --tests "*ChallengesViewModelTest"
    if ($LASTEXITCODE -ne 0) { throw 'H2/H5 JVM checks failed' }
    $suite = "dev.risecircle.shell"
    $cases = "$suite.TrackDPhaseThreeUiTest#invitationFiltersGoalsByExactUnit,$suite.DisputesJourneyTest"
    & .\android\gradlew.bat -p android --console=plain "-Pandroid.testInstrumentationRunnerArguments.class=$cases" :app:connectedDebugAndroidTest
    if ($LASTEXITCODE -ne 0) { throw 'H2/H5 device checks failed' }
} finally {
    $env:JAVA_HOME = $oldJava
    $env:ANDROID_HOME = $oldSdk
    $env:Path = $oldPath
    Pop-Location
}
