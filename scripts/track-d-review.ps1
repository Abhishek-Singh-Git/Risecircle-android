# Optional, after the owner's successful debug build. Use only the dedicated test AVD.
# Reinstalls both debug APKs without clearing app data. No camera, screen recording or live sign-in.
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$android = Join-Path (Split-Path -Parent $PSScriptRoot) 'android'
$adbPath = (Get-Command adb.exe -CommandType Application).Source
$serial = & $adbPath -e get-serialno
if ($LASTEXITCODE -ne 0 -or $serial -notmatch '^emulator-[0-9]+$') {
    throw 'Start only the Pixel_6_API_37 emulator and unlock it.'
}
$avd = & $adbPath -s $serial emu avd name
if ($LASTEXITCODE -ne 0 -or $avd -notcontains 'Pixel_6_API_37') {
    throw 'Expected the test AVD Pixel_6_API_37.'
}
$app = Join-Path $android 'app\build\outputs\apk\debug\app-debug.apk'
$test = Join-Path $android 'app\build\outputs\apk\androidTest\debug\app-debug-androidTest.apk'
foreach ($apk in @($app, $test)) {
    if (-not (Test-Path -LiteralPath $apk -PathType Leaf)) { throw "Missing debug APK $apk" }
}
foreach ($apk in @($app, $test)) {
    & $adbPath -s $serial install -r -t $apk
    if ($LASTEXITCODE -ne 0) { throw "Could not install $apk" }
}

$testName = 'dev.risecircle.shell.TrackDVisualReviewTest'
$runner = 'dev.risecircle.shell.test/androidx.test.runner.AndroidJUnitRunner'
$result = & $adbPath -s $serial shell am instrument -w -e class $testName -e riseReview synthetic $runner
if ($LASTEXITCODE -ne 0 -or -not ($result -match 'OK \(1 test\)')) {
    $result
    throw 'Review test failed. No captures were imported.'
}

# Copy binary output directly. Windows PowerShell text redirection can damage PNG/ZIP bytes.
$folder = Join-Path $android 'build\track-d-review'
[void][System.IO.Directory]::CreateDirectory($folder)
$file = Join-Path $folder ("synthetic-{0}.zip" -f (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
$process = New-Object System.Diagnostics.Process
$process.StartInfo.FileName = $adbPath
$process.StartInfo.Arguments = "-s $serial exec-out run-as dev.risecircle.shell cat cache/track-d-review.zip"
$process.StartInfo.UseShellExecute = $false
$process.StartInfo.CreateNoWindow = $true
$process.StartInfo.RedirectStandardOutput = $true
try {
    [void]$process.Start()
    $stream = [System.IO.File]::Open($file, [System.IO.FileMode]::CreateNew)
    try { $process.StandardOutput.BaseStream.CopyTo($stream) } finally { $stream.Dispose() }
    $process.WaitForExit()
    if ($process.ExitCode -ne 0) { throw 'Could not read the synthetic capture archive.' }
} finally { $process.Dispose() }

Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [System.IO.Compression.ZipFile]::OpenRead($file)
try {
    if ($archive.Entries.Count -ne 24) { throw 'Incomplete review archive.' }
    foreach ($page in 'SignIn', 'Today', 'Circle', 'Rankings', 'Blocker', 'Receipt') {
        foreach ($mode in 'light', 'dark') {
            foreach ($scale in '100', '200') {
                $name = "$page-$mode-$scale.png"
                $entry = $archive.GetEntry($name)
                if ($null -eq $entry -or $entry.Length -eq 0) { throw "Missing image $name" }
            }
        }
    }
} finally { $archive.Dispose() }
Write-Output "24 synthetic Compose captures ready for visual review in $file"
