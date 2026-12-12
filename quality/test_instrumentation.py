"""Host parser regression checks only. Real emulator checks remain required."""

import contextlib
import io
import runpy
import unittest
from pathlib import Path

runner = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/android_verify.py"))
verify = runner["verify_instrumentation"]
cases = sorted(runner["DEVICE"])


def event(name: str, code: int) -> str:
    return f"INSTRUMENTATION_STATUS: test={name}\nINSTRUMENTATION_STATUS_CODE: {code}\n"


events = "".join(event(name, 1) + event(name, 0) for name in cases)
end = "INSTRUMENTATION_CODE: -1\n"


class InstrumentationReportTest(unittest.TestCase):
    def test_raw_success_without_summary(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            verify(events + end)

    def test_incomplete_duplicate_or_aborted(self) -> None:
        for report in (
            events,
            events + "INSTRUMENTATION_CODE: 0",
            events + end + end,
            events + "INSTRUMENTATION_RESULT: shortMsg=Process crashed.\n" + end,
            events + "FAILURES!!!\n" + end,
            events.replace(event(cases[0], 1), "") + end,
            events.replace(cases[0], cases[1]) + end,
            events + event(cases[0], 0) + end,
            events + event("unknown", 0) + end,
            "OK (7 tests)\n" + end,
        ):
            with self.subTest(report=report), contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit):
                    verify(report)

    def test_failure_error_ignore_and_assumption_are_redacted(self) -> None:
        for code in (-1, -2, -3, -4):
            output = io.StringIO()
            failure = (
                "INSTRUMENTATION_STATUS: stack=java.lang.AssertionError: PRIVATE\n"
                " at dev.risecircle.shell.ShellTest.test(ShellTest.kt:42)\n"
                "Caused by: java.lang.RuntimeException: PRIVATE\n"
                " at androidx.test.espresso.Espresso.onIdle(Espresso.java:20)\n"
                "Caused by: java.lang.IllegalStateException: PRIVATE\n"
            )
            report = events.replace(event(cases[0], 0), failure + event(cases[0], code))
            with self.subTest(code=code), contextlib.redirect_stdout(output):
                with self.assertRaises(SystemExit):
                    verify(report + end)
                self.assertIn(f"FAIL device {cases[0]}", output.getvalue())
                self.assertIn("AssertionError caused by IllegalStateException", output.getvalue())
                self.assertIn("androidx.test.espresso.Espresso.onIdle", output.getvalue())
                self.assertIn("ShellTest.kt:42", output.getvalue())
                self.assertNotIn("PRIVATE", output.getvalue())


if __name__ == "__main__":
    unittest.main()
