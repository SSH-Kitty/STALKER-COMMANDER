"""ASSISTANT's Overview (look 4): log re-read, fix labels and the table filter."""

import tempfile
import unittest
import zipfile
from pathlib import Path

from PySide6.QtWidgets import QApplication, QLabel

from assistant.dump import DumpArchive
from assistant.findings import (
    CATEGORY_GAME,
    FIX_CONFIRMED,
    FIX_MAYBE,
    Finding,
    Fix,
    Severity,
)


class ReadTextTests(unittest.TestCase):
    def test_big_file_keeps_its_end_and_counts_the_skipped_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "dump.zip"
            with zipfile.ZipFile(path, "w") as zf:
                zf.writestr("commander/launcher.log", "".join(f"line {n}\n" for n in range(1, 101)))
            dump = DumpArchive.open(path)
            entry = dump.files[0]
            text, skipped = dump.read_text(entry)
            self.assertEqual((text.count("\n"), skipped), (100, 0))
            text, skipped = dump.read_text(entry, limit=40)
            self.assertTrue(text.endswith("line 100\n"))
            self.assertEqual(text.splitlines()[0], f"line {skipped + 1}")


class OverviewWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _finding(self, title, severity=Severity.ERROR, **kwargs):
        return Finding(severity, CATEGORY_GAME, title, "commander/launcher.log", **kwargs)

    def test_fixes_show_their_labels_and_the_suggestion_last(self):
        from assistant.ui.widgets import MeaningPanel

        panel = MeaningPanel()
        panel.set_finding(
            self._finding(
                "Crash",
                fixes=[Fix("Run Verify.", FIX_CONFIRMED), Fix("Remove mods.", FIX_MAYBE)],
                suggestion="Update GAMMA.",
            )
        )
        badges = [
            label.property("kind")
            for label in panel.findChildren(QLabel, "fixBadge")
        ]
        self.assertEqual(badges, [FIX_CONFIRMED, FIX_MAYBE, "suggested"])
        # A finding that needs no action shows its advice without a label.
        panel.set_finding(self._finding("Fine", Severity.INFO, suggestion="Nothing to fix."))
        self.assertEqual(panel.findChildren(QLabel, "fixBadge"), [])

    def test_search_hides_rows_and_moves_the_selection(self):
        from assistant.ui.widgets import FindingTable

        table = FindingTable()
        shown = []
        table.selected.connect(shown.append)
        findings = [self._finding("Download failed"), self._finding("Prefix mismatch")]
        table.set_findings(findings)
        self.assertIs(shown[-1], findings[0])
        table.set_filter("prefix")
        self.assertTrue(table.isRowHidden(0))
        self.assertIs(shown[-1], findings[1])
        table.set_filter("nothing like this")
        self.assertIsNone(shown[-1])

    def test_right_click_on_a_finding_offers_its_actions_and_looks_it_up(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QMenu

        from assistant.ui.main_window import MainWindow

        window = MainWindow()
        finding = self._finding(
            "Bug", excerpt='Traceback (most recent call last):\n  File "/x/commander_gui/a.py", line 1, in f\nNameError: x'
        )
        window.finding_table.set_findings([finding])
        window._finding_menu(QPoint(5, window.finding_table.rowViewportPosition(0) + 5))
        menu = window.findChildren(QMenu)[-1]
        actions = [a for a in menu.actions() if not a.isSeparator()]
        self.assertEqual(len(actions), 4)
        actions[-1].trigger()  # Look up in known errors
        self.assertEqual(window.known_errors._matches[0]["id"], "commander-python-bug")
        menu.close()
        window.deleteLater()


class KnownErrorsTests(unittest.TestCase):
    def test_shipped_file_loads_and_every_pattern_compiles(self):
        from assistant import known_errors

        entries = known_errors.load()
        self.assertTrue(entries)
        for entry in entries:
            self.assertIn(entry["confidence"], (FIX_CONFIRMED, FIX_MAYBE))
            self.assertEqual(len(entry["compiled"]), len(entry["patterns"]))

    def test_pasted_crash_finds_the_specific_entry_before_the_generic_one(self):
        from assistant import known_errors

        pasted = (
            "FATAL ERROR\n\n[error]Expression    : <no expression>\n"
            "[error]Arguments     : Can't open section 'head_damage_actor'\n"
        )
        ids = [entry["id"] for entry in known_errors.search(pasted)]
        self.assertEqual(ids[0], "head-damage-engine-overlay")
        self.assertIn("missing-section-after-update", ids)
        # Typed words must all appear somewhere in the entry.
        self.assertTrue(known_errors.search("texture d3dx11"))
        self.assertEqual(known_errors.search("texture nonsenseword"), [])

    def test_oleh_sound_crash_beats_the_generic_lua_entry(self):
        from assistant import known_errors

        pasted = (
            "[error]Function      : CScriptEngine::lua_pcall_failed\n"
            "LUA error: scope_zoom_sounds.script:108: \n\n"
            "Oleh's Weapon Sounds: oleh_sound_utils.script is missing or outdated, update MSIG\n"
        )
        ids = [entry["id"] for entry in known_errors.search(pasted)]
        self.assertEqual(ids[:2], ["oleh-sound-utils-outdated", "lua-pcall-failed"])


if __name__ == "__main__":
    unittest.main()
