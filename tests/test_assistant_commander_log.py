"""ASSISTANT tags COMMANDER's own errors as COMMANDER, not as a generic tool."""

import unittest
from pathlib import Path

from assistant.analyzers.commander_log import analyze_commander_log, analyze_crash_log
from assistant.analyzers.generic import scan_generic
from assistant.findings import CATEGORY_COMMANDER, CATEGORY_SYSTEM, Severity


def _traceback(path: str, error: str) -> list[str]:
    return [
        "2026-10-28 03:00:00,000 ERROR Unhandled exception:",
        "Traceback (most recent call last):",
        f'  File "{path}", line 218, in paintEvent',
        "    rect.translated(0, -_TAB_TEXT_LIFT),",
        error,
    ]


class AssistantCommanderLogTest(unittest.TestCase):
    def test_traceback_through_commander_code_is_a_commander_bug(self):
        for path in (
            "/home/u/COMMANDER 1.3.0/commander_gui/ui/main_window.py",
            r"C:\Program Files\COMMANDER\_internal\commander_gui\ui\main_window.py",
            "Steamdeck/gamepad.py",
        ):
            with self.subTest(path=path):
                lines = _traceback(path, "NameError: name '_TAB_TEXT_LIFT' is not defined")
                (finding,) = scan_generic("commander/commander.log", "x", lines)
                self.assertEqual(finding.category, CATEGORY_COMMANDER)
                self.assertEqual(finding.severity, Severity.ERROR)
                self.assertIn(".py, line 218", finding.detail)
                self.assertNotIn("\\", finding.detail)

    def test_ctrl_c_is_a_note_and_other_tracebacks_stay_generic(self):
        (stopped,) = scan_generic(
            "c.log", "x", _traceback("/x/commander_gui/main.py", "KeyboardInterrupt")
        )
        self.assertEqual(stopped.severity, Severity.INFO)
        (other,) = scan_generic(
            "launcher.log", "x", _traceback("/usr/lib/protonfixes/fix.py", "OSError: boom")
        )
        self.assertEqual(other.category, CATEGORY_SYSTEM)

    def test_crash_log_is_a_commander_crash_not_a_game_segfault(self):
        lines = [
            "Fatal Python error: Segmentation fault",
            "",
            "Current thread 0x01 [python] (most recent call first):",
            '  File "/x/commander_gui/ui/common.py", line 1380 in dir_size',
            '  File "/x/commander_gui/main.py", line 416 in main',
        ]
        self.assertEqual(scan_generic("commander/crash.log", "x", lines), [])
        (crash,) = analyze_crash_log("commander/crash.log", "x", lines)
        self.assertEqual((crash.severity, crash.category), (Severity.FATAL, CATEGORY_COMMANDER))
        self.assertIn("commander_gui/ui/common.py, line 1380", crash.detail)

    def test_only_a_crash_near_the_last_start_counts_as_a_crash(self):
        crash = ["Fatal Python error: Aborted", "", "Current thread 0x01 (most recent call first):"]
        lines = [
            *crash,  # written before COMMANDER dated its runs
            "COMMANDER run started 2026-11-01 10:00",
            *crash,
            "COMMANDER run started 2026-12-10 09:00",
            *crash,
            "COMMANDER run started 2026-12-12 13:44",
        ]
        undated, old, fresh = analyze_crash_log("commander/crash.log", "x", lines)
        self.assertEqual(undated.severity, Severity.INFO)
        self.assertEqual(old.severity, Severity.INFO)
        self.assertIn("2026-11-01 10:00", old.title)
        self.assertEqual(fresh.severity, Severity.FATAL)
        self.assertIn("2026-12-10 09:00", fresh.title)

    def test_commander_log_network_and_unclean_shutdown(self):
        lines = [
            "2026-11-24 01:03:08,887 WARNING network: github.com/a/releases/latest failed: OSError: no network",
            "2026-11-24 01:03:09,887 WARNING network: github.com/rel/b failed: HTTP 404 Not Found",
            "2026-11-24 01:04:00,000 WARNING previous run ended without a clean shutdown (killed or crashed)",
        ]
        network, missing, unclean = analyze_commander_log("commander/commander.log", "x", lines)
        self.assertEqual((network.severity, network.count), (Severity.WARNING, 1))
        self.assertIn("github.com", network.title)
        # A 404 is a missing file, not the player's internet.
        self.assertIn("could not find b on github.com", missing.title)
        self.assertNotIn("internet connection, VPN", missing.suggestion)
        self.assertEqual(unclean.severity, Severity.INFO)

    def test_a_traceback_copied_into_diagnostics_is_listed_once(self):
        import tempfile
        import zipfile

        from assistant.analyzers import run_analysis
        from assistant.dump import DumpArchive

        log = "\n".join(_traceback("/x/commander_gui/ui/main_window.py", "NameError: x"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "commander-log-dump.zip"
            with zipfile.ZipFile(path, "w") as zf:
                zf.writestr("MANIFEST.txt", "COMMANDER log dump\n")
                zf.writestr("commander/commander.log", log)
                zf.writestr("report/diagnostics.txt", "COMMANDER App Log\n" + log)
            findings = run_analysis(DumpArchive.open(path))
        bugs = [f for f in findings if f.category == CATEGORY_COMMANDER]
        self.assertEqual([f.arcname for f in bugs], ["commander/commander.log"])


if __name__ == "__main__":
    unittest.main()
