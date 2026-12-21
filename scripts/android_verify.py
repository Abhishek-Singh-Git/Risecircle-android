"""S02 integration checks. Only the dedicated, disposable emulator may be targeted."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import tomllib
from contextlib import suppress
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1] / "android"
APK = ROOT / "app/build/outputs/apk"
PACKAGE = "dev.risecircle.shell"
PORT = 5582
SERIAL = f"emulator-{PORT}"
AVD = "RiseCircle_S02_37"
WINDOWS = os.name == "nt"
WRAPPER = ROOT / ("gradlew.bat" if WINDOWS else "gradlew")
SDK = Path(os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT", ""))
ADB = SDK / "platform-tools" / ("adb.exe" if WINDOWS else "adb")
EMULATOR = SDK / "emulator" / ("emulator.exe" if WINDOWS else "emulator")
IMAGE = "system-images;android-37.0;google_apis_playstore;x86_64"
WRAPPER_SHA = "b3a875ddc1f044746e1b1a55f645584505f4a10438c1afea9f15e92a7c42ec13"
UNIT = {
    "statusKeepsUnknownWritesSeparateFromOfflineReads",
    "shortSwipeNeverConfirmsAndStaggerIsBounded",
    "goldenWireContracts",
    "retryAfterAndBoundedReplay",
    "unsafeDropAndUnauthorizedAreNeverReplayed",
    "malformedAndRedirectFailClosed",
    "cancelledCallStops",
    "offlineReadsBoundAttemptsAndUnsafe503SendsOnce",
    "longRetryAfterAndRevocationStopSending",
    "safeReadRecoversAfterDisconnect",
    "rejectsInsecureProductionConfigAndNonLoopbackTrust",
    "decodesOldSupportedAndAdditiveFixtures",
    "onlyOneStartPerKey",
    "errorIsRedactedAndRetryGetsNewKey",
    "supersededWorkCannotPublish",
    "newOwnerRestoresOnlyBoundedDraft",
    "tenConcurrent401sTriggerOneRefreshPerGeneration",
    "lostRefreshResponseRequiresSignInWithoutResendingOldToken",
    "offlineLogoutClearsLocallyAndMarksPendingRemoteLogout",
    "authWireMatchesServerContracts",
    "authWireMatchesEveryStatusContract",
    "circlesWireMatchesServerContracts",
}
DEVICE = {
    "restoringAndSignOutRemoveMemberContentImmediately",
    "fiveTypedTabsAtDoubleFontReturnToTodayWithoutDuplicates",
    "denialDropsPrivateContentBeforeAnimationFinishes",
    "earlyReleaseCancelsAndLongHoldFiresOnlyOnce",
    "reducedMotionOffersButtonsAndSwipeCancellation",
    "expandedSurfaceAndSheetHaveExplicitExits",
    "paletteGuardsBodyAndActionContrast",
    "populatedUpgradeAndReopen",
    "freshIvTamperAndKeyLoss",
    "queuedIntentAcrossProcesses",
    "duplicateWorkAndGenerationSwitch",
    "savedBundleExcludesIntentMetadata",
    "emulatorToAsgiPostgresAndWorkerPath",
    "foundationRedisOutage",
    "recreationSeparatesAllThreeStateLifetimes",
    "rotationRetainsDraft",
    "backStackAndKeyedRetry",
    "keyedObserverCleansUp",
    "largeTextAndAccessibleRecovery",
    "interactionDoesNotBlockMainThread",
    "destroyedActivityIsReleased",
    "authScreensSignInSignUpOtpRecoveryAndBackNavigation",
    "restoreAfterKillRejectsLoggedOutProtectedState",
    "protectedDeepLinkBlockedWhenSignedOut",
    "circlesHubAndSafetyControlsRenderAndClearTransientSecrets",
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit("FAIL " + message)


def run(*args: str | Path, timeout: int = 90, optional: bool = False) -> str:
    # No child logs, device dumps, environment values or stack traces in evidence.
    result = subprocess.run(  # noqa: S603
        args,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
        check=False,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode and not optional:
        if args[0] == ADB and "instrument" in args:
            print(f"FAIL instrumentation command (exit {result.returncode})", flush=True)
            verify_instrumentation(result.stdout)
        if args[0] == WRAPPER:
            for marker in (
                "AccessDeniedException",
                "Could not resolve",
                "Plugin [id:",
                "Could not GET",
                "Compilation error",
                "Lint found errors",
            ):
                if marker in result.stdout:
                    print("Gradle diagnostic:", marker, flush=True)
            for name in re.findall(r"Execution failed for task '(:[\w:]+)'", result.stdout):
                print("Failed task:", name, flush=True)
        raise SystemExit(f"FAIL {Path(args[0]).name} (exit {result.returncode})")
    return result.stdout if not result.returncode else ""


def preflight() -> None:
    jar = ROOT / "gradle/wrapper/gradle-wrapper.jar"
    require(
        hashlib.sha256(jar.read_bytes()).hexdigest() == WRAPPER_SHA,
        "Gradle wrapper SHA-256",
    )
    props = (jar.with_suffix(".properties")).read_text()
    require(
        "distributionSha256Sum=b266d5ff6b90eada6dc3b20cb090e3731302e553a27c5d3e4df1f0d76beaff06"
        in props,
        "Gradle download pin",
    )
    versions = tomllib.loads((ROOT / "gradle/libs.versions.toml").read_text())["versions"]
    require(
        [versions[k] for k in ("minSdk", "compileSdk", "targetSdk")] == ["29", "37", "37"],
        "SDK pins",
    )
    require(
        (SDK / "platforms/android-37.0/android.jar").is_file()
        or (SDK / "platforms/android-37/android.jar").is_file(),
        "Android SDK 37 missing",
    )
    java = Path(os.environ.get("JAVA_HOME", "")) / "bin" / ("java.exe" if WINDOWS else "java")
    require(
        java.is_file() and 'version "17.' in run(java, "-version"),
        "set JAVA_HOME to JDK 17",
    )
    for directory, expected in [("test", UNIT), ("androidTest", DEVICE)]:
        files = (ROOT / "app/src" / directory).rglob("*.kt")
        names = set(
            re.findall(
                r"@Test\s+fun\s+(\w+)",
                "\n".join(f.read_text(encoding="utf-8") for f in files),
            )
        )
        require(expected == names, f"missing or unregistered Android {directory} case")
    print("PASS Android prerequisites, wrapper checksum and test registration", flush=True)


def dependency_snapshot() -> tuple[bytes, bytes, bytes]:
    lock = ROOT / "app/gradle.lockfile"
    checksums = ROOT / "gradle/verification-metadata.xml"
    schema = ROOT / "app/schemas/dev.risecircle.shell.core.storage.PrivateStore/2.json"
    require(
        all(p.is_file() for p in (lock, checksums, schema)),
        "S08 bootstrap files missing",
    )
    locked = lock.read_text(encoding="utf-8")
    document = ET.parse(checksums)  # noqa: S314
    verified = {
        (node.attrib["group"], node.attrib["name"], node.attrib["version"])
        for node in document.findall(".//{*}component")
        if any(
            item.attrib["name"].endswith((".jar", ".aar")) and item.find("{*}sha256") is not None
            for item in node.findall("{*}artifact")
        )
    }
    catalog = tomllib.loads((ROOT / "gradle/libs.versions.toml").read_text(encoding="utf-8"))
    for group, artifact, key in (
        ("com.squareup.retrofit2", "retrofit", "retrofit-core"),
        ("com.squareup.retrofit2", "converter-kotlinx-serialization", "retrofit-json"),
        ("com.squareup.okhttp3", "okhttp-android", "okhttp"),
        ("com.squareup.okhttp3", "mockwebserver", "mockwebserver"),
        ("org.jetbrains.kotlinx", "kotlinx-serialization-json-jvm", "wire-json"),
        ("androidx.room", "room-runtime-android", "room-runtime"),
        ("androidx.room", "room-compiler", "room-compiler"),
        ("androidx.datastore", "datastore-preferences-android", "datastore"),
        ("androidx.work", "work-runtime", "work-runtime"),
        ("androidx.hilt", "hilt-work", "work-hilt"),
        ("androidx.hilt", "hilt-compiler", "work-compiler"),
    ):
        version = catalog["versions"][catalog["libraries"][key]["version"]["ref"]]
        require(
            f"{group}:{artifact}:{version}=" in locked and (group, artifact, version) in verified,
            f"missing or drifted dependency {artifact}",
        )
    data = json.loads(schema.read_text(encoding="utf-8"))["database"]
    require(
        data["version"] == 2 and data["entities"][0]["tableName"] == "operations",
        "unexpected Room export",
    )
    return lock.read_bytes(), checksums.read_bytes(), schema.read_bytes()


def build() -> None:
    before = dependency_snapshot()
    print("Running clean Android lint, assembly and JVM tests", flush=True)
    run(
        WRAPPER,
        "--no-daemon",
        "--console=plain",
        "--stacktrace",
        "--dependency-verification",
        "strict",
        "clean",
        ":app:lintDebug",
        ":app:assembleDebug",
        ":app:testDebugUnitTest",
        ":app:assembleDebugAndroidTest",
        timeout=1800,
    )
    require(
        before == dependency_snapshot(),
        "lock, checksums or Room schema changed during build",
    )
    print(
        "PASS dependency locks, strict SHA-256 verification and Room schema stability",
        flush=True,
    )
    reports = (ROOT / "app/build/test-results/testDebugUnitTest").glob("TEST-*.xml")
    passed = set()
    for report in reports:
        for case in ET.parse(report).iter("testcase"):  # noqa: S314
            require(
                not any(case.find(tag) is not None for tag in ("skipped", "error", "failure")),
                "incomplete Android JVM test",
            )
            passed.add(case.attrib["name"])
    require(UNIT == passed, "Android JVM report coverage")
    aapt = SDK / "build-tools/36.0.0" / ("aapt2.exe" if WINDOWS else "aapt2")
    permissions = run(aapt, "dump", "permissions", APK / "debug/app-debug.apk")
    require(PACKAGE in permissions, "unexpected APK identity")
    require("android.permission.INTERNET" in permissions, "missing network permission")
    require(
        not re.search(
            r"android\.permission\.(CAMERA|RECORD_AUDIO|ACCESS_FINE_LOCATION|PACKAGE_USAGE_STATS)",
            permissions,
        ),
        "unexpected APK permission",
    )
    print(
        f"PASS Android lint, debug APKs, permission checks, {len(passed)} JVM tests",
        flush=True,
    )


def adb(*args: str | Path, optional: bool = False, timeout: int = 90) -> str:
    return run(ADB, "-s", SERIAL, *args, optional=optional, timeout=timeout).strip()


def screen(needle: str) -> str:
    for _ in range(8):
        data = adb("exec-out", "uiautomator", "dump", "/dev/tty", optional=True)
        if needle in data and PACKAGE in data:
            return data
        time.sleep(0.5)
    raise SystemExit("FAIL expected diagnostic UI state was not visible")


def process_restore() -> None:
    # Exercise an OS background kill, never force-stop or clear application data.
    launch = (
        "shell",
        "am",
        "start",
        "-W",
        "-a",
        "android.intent.action.MAIN",
        "-c",
        "android.intent.category.LAUNCHER",
        "-f",
        "0x10200000",
        "-n",
        PACKAGE + "/.MainActivity",
    )
    adb(*launch)
    # Never put the synthetic draft into a sign-in or recovery field.
    start = screen("Developer lab")
    lab = re.search(
        r'<node [^>]*(?:text|content-desc)="Developer lab"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
        start,
    )
    if lab is None:
        raise SystemExit("FAIL could not locate debug lab entry")
    left, top, right, bottom = map(int, lab.groups())
    adb("shell", "input", "tap", str((left + right) // 2), str((top + bottom) // 2))
    dump = screen("Sample draft")
    require("Lifecycle lab" in dump and "Welcome back" not in dump, "unexpected draft screen")
    field = re.search(
        r'<node [^>]*class="android.widget.EditText"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
        dump,
    )
    if field is None:
        raise SystemExit("FAIL could not locate the draft field")
    x, y, right, bottom = map(int, field.groups())
    adb("shell", "input", "tap", str((x + right) // 2), str((y + bottom) // 2))
    adb("shell", "input", "text", "mint37")
    screen("mint37")
    old = adb("shell", "pidof", PACKAGE)
    require(old.isdigit(), "original process not found")
    adb("shell", "input", "keyevent", "KEYCODE_HOME")
    time.sleep(2)
    for _ in range(10):
        adb("shell", "am", "kill", PACKAGE)
        time.sleep(1)
        if not adb("shell", "pidof", PACKAGE, optional=True):
            break
    else:
        raise SystemExit("FAIL OS did not stop the background process")
    adb(*launch)
    screen("mint37")
    new = adb("shell", "pidof", PACKAGE)
    require(new.isdigit() and new != old, "no new process detected")
    print("PASS background process kill, new PID and restored synthetic draft", flush=True)


def verify_instrumentation(report: str, expected: set[str] | None = None) -> None:
    expected = DEVICE if expected is None else expected
    # Raw am instrument status bundles are authoritative. Never log their free text.
    started: set[str] = set()
    passed: set[str] = set()
    invalid = False
    offset = 0
    for event in re.finditer(r"(?m)^INSTRUMENTATION_STATUS_CODE: (-?\d+)\s*$", report):
        bundle = report[offset : event.start()]
        offset = event.end()
        case = re.search(r"(?m)^INSTRUMENTATION_STATUS: test=(\w+)\s*$", bundle)
        code = int(event[1])
        if not case or case[1] not in expected:
            invalid = True
            print(f"FAIL unexpected instrumentation event (status {code})", flush=True)
            continue
        name = case[1]
        if code == 1 and name not in started:
            started.add(name)
        elif code == 0 and name in started and name not in passed:
            passed.add(name)
            print(f"PASS device {name}", flush=True)
        else:
            invalid = True
            kind = re.search(r"stack=(?:[\w.]+\.)?(\w+(?:Exception|Error))\b", bundle)
            source = re.search(
                r"\((ShellTest|RetentionTest|StorageTest|FoundationTest)\.kt:(\d+)\)", bundle
            )
            detail = f" {kind[1]}" if kind else ""
            causes = re.findall(r"(?m)^Caused by: (?:[\w.]+\.)?(\w+(?:Exception|Error))\b", bundle)
            if causes:
                detail += f" caused by {causes[-1]}"
            # Keep only a library frame, never the exception message or UI contents.
            frame = re.search(
                r"(?m)^\s*at (androidx\.(?:test\.espresso|compose\.ui\.test|lifecycle)"
                r"\.[\w.$]+)\(",
                bundle,
            )
            if frame:
                detail += f" in {frame[1]}"
            if source:
                detail += f" {source[1]}.kt:{source[2]}"
            print(f"FAIL device {name} (status {code}){detail}", flush=True)
    if "Process crashed" in report:
        print("FAIL instrumentation process crashed", flush=True)
    if "Unable to find instrumentation" in report:
        print("FAIL AndroidJUnitRunner unavailable", flush=True)
    if missing := expected - passed:
        print("FAIL no successful result for " + ", ".join(sorted(missing)), flush=True)
    require(
        not invalid and passed == expected,
        f"instrumentation {len(passed)}/{len(expected)} passed",
    )
    require(
        re.findall(r"(?m)^INSTRUMENTATION_CODE: (-?\d+)\s*$", report) == ["-1"]
        and "Process crashed" not in report
        and not re.search(
            r"FAILURES!!!|INSTRUMENTATION_FAILED|shortMsg=|INSTRUMENTATION_ABORTED",
            report,
        ),
        "instrumentation runner did not finish successfully",
    )


def _foundation_args(ready: dict[str, object]) -> list[str]:
    mapping = (
        ("riseAsgiOnePort", "asgi1_port"),
        ("riseAsgiTwoPort", "asgi2_port"),
        ("riseCertB64", "cert_der_b64"),
        ("riseTokenA", "token_a"),
        ("riseTokenB", "token_b"),
        ("riseOpDrop", "op_drop"),
        ("riseOpQueue", "op_queue"),
        ("riseOpRollback", "op_rollback"),
        ("riseOpSafety", "op_safety"),
    )
    extra: list[str] = []
    for android_key, json_key in mapping:
        extra.extend(["-e", android_key, str(ready[json_key])])
    return extra


def _wait_for_file(path: Path, proc: subprocess.Popen[bytes], timeout: int = 90) -> None:
    deadline = time.monotonic() + timeout
    while not path.is_file():
        require(proc.poll() is None, "foundation backend session stopped unexpectedly")
        require(time.monotonic() < deadline, f"timed out waiting for {path.name}")
        time.sleep(0.1)


def device_checks(foundation_python: str) -> None:
    require(ADB.is_file() and EMULATOR.is_file(), "platform-tools and emulator required")
    require(SERIAL not in run(ADB, "devices"), "emulator port 5582 in use")
    manager = SDK / "cmdline-tools/latest/bin" / ("avdmanager.bat" if WINDOWS else "avdmanager")
    require(manager.is_file(), "Android command-line tools missing")
    with (
        tempfile.TemporaryDirectory(prefix="rise-avd-") as avds,
        tempfile.TemporaryDirectory(prefix="rise-s09-session-") as session_dir,
    ):
        session_path = Path(session_dir)
        session = subprocess.Popen(  # noqa: S603 - fixed local session module
            [
                foundation_python,
                "-m",
                "quality.e2e.foundation.emulator_session",
                "--workdir",
                str(session_path),
            ],
            cwd=ROOT.parent,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            _wait_for_file(session_path / "ready.json", session, timeout=120)
            ready = json.loads((session_path / "ready.json").read_text(encoding="utf-8"))
            extra_args = _foundation_args(ready)
            print(
                "PASS disposable foundation stack (PostgreSQL, Redis, 2 TLS ASGI, 2 workers)",
                flush=True,
            )

            os.environ["ANDROID_AVD_HOME"] = avds
            result = subprocess.run(  # noqa: S603
                [manager, "create", "avd", "-n", AVD, "-k", IMAGE, "-d", "pixel_8"],
                input=b"no\n",
                capture_output=True,
                timeout=120,
                check=False,
            )
            require(
                result.returncode == 0,
                "create Pixel 8 AVD with API 37.0 Play Store x86_64 image",
            )
            print("Starting disposable Pixel 8 API 37", flush=True)
            emulator = subprocess.Popen(  # noqa: S603
                [
                    EMULATOR,
                    "-avd",
                    AVD,
                    "-port",
                    str(PORT),
                    "-no-snapshot",
                    "-no-window",
                    "-no-audio",
                    "-no-boot-anim",
                    "-gpu",
                    "software",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                for _ in range(150):
                    require(emulator.poll() is None, "emulator stopped during boot")
                    if adb("shell", "getprop", "sys.boot_completed", optional=True) == "1":
                        break
                    time.sleep(2)
                else:
                    raise SystemExit("FAIL emulator did not boot within five minutes")
                require(adb("emu", "avd", "name").partition("\n")[0] == AVD, "wrong emulator")
                require(
                    adb("shell", "getprop", "ro.build.version.sdk") == "37",
                    "incorrect device SDK",
                )
                print("PASS Pixel 8 API 37 boot and identity", flush=True)
                adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
                adb("shell", "wm", "dismiss-keyguard")
                for _ in range(30):
                    if "RUNNING_UNLOCKED" in adb(
                        "shell", "am", "get-started-user-state", "0", optional=True
                    ):
                        break
                    time.sleep(1)
                else:
                    raise SystemExit("FAIL emulator user did not unlock")
                for port in (ready["asgi1_port"], ready["asgi2_port"]):
                    adb("reverse", f"tcp:{port}", f"tcp:{port}")
                print("PASS adb reverse loopback tunnel to both ASGI instances", flush=True)
                for apk in (
                    "debug/app-debug.apk",
                    "androidTest/debug/app-debug-androidTest.apk",
                ):
                    require("Success" in adb("install", "-t", APK / apk), "debug install")
                print("PASS debug and test APK installation", flush=True)
                try:
                    report = adb(
                        "shell",
                        "am",
                        "instrument",
                        "-w",
                        "-r",
                        *extra_args,
                        PACKAGE + ".test/androidx.test.runner.AndroidJUnitRunner",
                        timeout=300,
                    )
                except subprocess.TimeoutExpired as exc:
                    print("FAIL instrumentation timed out after 300 seconds", flush=True)
                    if exc.stdout:
                        verify_instrumentation(exc.stdout.decode("utf-8", errors="replace"))
                    raise
                verify_instrumentation(report)
                print(
                    f"PASS {len(DEVICE)} emulator tests including foundation E2E and StrictMode",
                    flush=True,
                )
                (session_path / "outage.req").touch()
                _wait_for_file(session_path / "outage.ack", session, timeout=45)
                outage_report = adb(
                    "shell",
                    "am",
                    "instrument",
                    "-w",
                    "-r",
                    *extra_args,
                    "-e",
                    "risePhase",
                    "redisOutage",
                    "-e",
                    "class",
                    PACKAGE + ".FoundationTest#foundationRedisOutage",
                    PACKAGE + ".test/androidx.test.runner.AndroidJUnitRunner",
                    timeout=120,
                )
                verify_instrumentation(outage_report, {"foundationRedisOutage"})
                print("PASS emulator Redis outage fallback and worker restart", flush=True)

                reopened = adb(
                    "shell",
                    "am",
                    "instrument",
                    "-w",
                    "-r",
                    "-e",
                    "risePhase",
                    "reopen",
                    "-e",
                    "class",
                    PACKAGE + ".StorageTest#queuedIntentAcrossProcesses",
                    PACKAGE + ".test/androidx.test.runner.AndroidJUnitRunner",
                    timeout=120,
                )
                verify_instrumentation(reopened, {"queuedIntentAcrossProcesses"})
                print("PASS separate PID and account-scoped Room recovery", flush=True)

                (session_path / "finish.req").touch()
                _wait_for_file(session_path / "finish.ok", session, timeout=45)
                session.wait(timeout=30)
                require(session.returncode == 0, "foundation backend DB verification failed")
                print(
                    "PASS host PostgreSQL single-effect, receipt and RLS verification", flush=True
                )

                process_restore()
            finally:
                with suppress(SystemExit):
                    adb("reverse", "--remove-all", optional=True)
                if emulator.poll() is None:
                    if adb("emu", "avd", "name", optional=True).partition("\n")[0] == AVD:
                        adb("emu", "kill", optional=True)
                    elif WINDOWS and emulator.poll() is None:
                        # The Windows launcher spawns QEMU. Stop only this disposable tree.
                        run(
                            Path(os.environ["SYSTEMROOT"]) / "System32/taskkill.exe",
                            "/PID",
                            str(emulator.pid),
                            "/T",
                            "/F",
                            timeout=15,
                        )
                    else:
                        emulator.terminate()
                    try:
                        emulator.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        emulator.kill()
                        emulator.wait()
        finally:
            if session.poll() is None:
                (session_path / "abort.req").touch()
                try:
                    session.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    session.kill()
                    session.wait()


if __name__ == "__main__":
    try:
        preflight()
        foundation_python = os.environ.get("RISE_FOUNDATION_PYTHON", sys.executable)
        require(Path(foundation_python).is_file(), "missing foundation python executable")
        if sys.argv[1:] == ["--device-only"]:
            print(
                "Running device diagnostics only (existing APKs, no S09 verdict)",
                flush=True,
            )
            require(
                (APK / "debug/app-debug.apk").is_file()
                and (APK / "androidTest/debug/app-debug-androidTest.apk").is_file(),
                "build both debug APKs first",
            )
            test_apk = APK / "androidTest/debug/app-debug-androidTest.apk"
            require(
                all(
                    (ROOT / path).stat().st_mtime_ns <= test_apk.stat().st_mtime_ns
                    for path in ("gradle/libs.versions.toml", "app/build.gradle.kts")
                ),
                "test APK predates build configuration, rerun without -DeviceOnly",
            )
        else:
            require(len(sys.argv) == 1, "unexpected verifier arguments")
            build()
        device_checks(foundation_python)
    except (OSError, subprocess.TimeoutExpired, ET.ParseError) as exc:
        sys.exit(f"FAIL Android verification ({type(exc).__name__})")
