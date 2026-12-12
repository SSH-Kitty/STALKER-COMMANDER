"""Known errors data reaching ASSISTANT's findings and search."""

import unittest
from types import SimpleNamespace
from typing import ClassVar
from unittest import mock

from assistant import known_errors
from assistant.analyzers import dump_platform
from assistant.findings import CATEGORIES, FIX_CONFIRMED, FIX_MAYBE, Finding, Severity


def _crash(technical: str, severity: Severity = Severity.FATAL) -> Finding:
    return Finding(severity, "Game crash", "Game crash", "anomaly/appdata/logs/xray_x.log", technical=technical)


class KnownErrorsDataTests(unittest.TestCase):
    def test_every_entry_is_complete(self):
        for entry in known_errors.load():
            with self.subTest(entry=entry["id"]):
                self.assertIn(entry["confidence"], (FIX_CONFIRMED, FIX_MAYBE))
                self.assertIn(entry.get("platform", "any"), known_errors.PLATFORM_LABELS)
                if "category" in entry:
                    self.assertIn(entry["category"], CATEGORIES)
                for field in ("title", "fix"):
                    english = known_errors._english(entry, field)
                    self.assertTrue(english)
                    self.assertNotIn("{", english)
                    self.assertNotIn("...", english)
                    self.assertNotIn("…", english)
                self.assertTrue(entry["compiled"])

    def test_every_entry_is_translated(self):
        from commander_gui.i18n import LANGUAGE_INFO

        codes = {code for code, _native, _english in LANGUAGE_INFO}
        from commander_gui.locales import template

        for entry in known_errors.load():
            for field in ("title", "fix"):
                with self.subTest(entry=entry["id"], field=field):
                    if entry.get("source") == "commander":
                        # Shown through tr(): the locale files translate it.
                        self.assertIn(entry[field], template.TRANSLATIONS)
                        continue
                    self.assertIsInstance(entry[field], dict)
                    self.assertEqual(set(entry[field]), codes)

    def test_commander_errors_are_searchable_but_never_attached_to_findings(self):
        pasted = 'Traceback (most recent call last):\n  File "/x/commander_gui/ui/main_window.py", line 218, in paintEvent\nNameError: x'
        self.assertEqual(known_errors.search(pasted)[0]["id"], "commander-python-bug")
        crash = 'Fatal Python error: Aborted\n\nCurrent thread 0x01:\n  File "/x/commander_gui/main.py", line 416 in main'
        self.assertEqual(known_errors.search(crash)[0]["id"], "commander-crash")
        self.assertIn("commander-no-network", [e["id"] for e in known_errors.search("commander internet")])
        self.assertIsNone(known_errors.best_match(pasted))

    def test_text_falls_back_to_english(self):
        entry = {"title": {"en": "Crash", "de": "Absturz"}}
        with mock.patch.object(known_errors, "active_language", return_value="de"):
            self.assertEqual(known_errors.text(entry, "title"), "Absturz")
        with mock.patch.object(known_errors, "active_language", return_value="pl"):
            self.assertEqual(known_errors.text(entry, "title"), "Crash")
        self.assertEqual(known_errors.text({"title": "Plain"}, "title"), "Plain")


class AttachFixesTests(unittest.TestCase):
    def test_matching_crash_gets_the_known_fix(self):
        finding = _crash("[error]Arguments     : Can't open section 'head_damage_actor'")
        known_errors.attach_fixes([finding])
        self.assertEqual(len(finding.fixes), 1)
        self.assertEqual(finding.fixes[0].confidence, FIX_CONFIRMED)

    def test_generic_engine_crash_takes_the_known_title(self):
        from assistant import knowledge

        finding = _crash("[error]Arguments     : Can't open section 'up_gr_firstab_vityaz'")
        finding.title = knowledge.XRAY_FATAL_GENERIC[0] + " (fatal error)"
        known_errors.attach_fixes([finding])
        self.assertIn("Vityaz", finding.title)
        specific = _crash("[error]Arguments     : Can't open section 'up_gr_firstab_vityaz'")
        specific.title = "Game crash: a mod setting is missing ('up_gr_firstab_vityaz')."
        known_errors.attach_fixes([specific])
        self.assertTrue(specific.title.startswith("Game crash: a mod setting"))

    def test_linux_only_fix_is_not_offered_for_a_windows_dump(self):
        technical = "[error]Expression    : D3DX11GetImageInfoFromMemory(S->pointer(),S->length(), 0, &IMG, 0)"
        entry = known_errors.best_match(technical, "linux")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["platform"], "linux")
        windows = known_errors.best_match(technical, "windows")
        self.assertTrue(windows is None or windows["platform"] != "linux")

    def test_unknown_system_never_confirms_a_one_system_fix(self):
        technical = "[error]Expression    : D3DX11GetImageInfoFromMemory(S->pointer(),S->length(), 0, &IMG, 0)"
        linux, unknown = _crash(technical), _crash(technical)
        known_errors.attach_fixes([linux], "linux")
        known_errors.attach_fixes([unknown], "")  # hand-made ZIP: no wine-prefix/ or windows/ folder
        self.assertEqual(linux.fixes[0].confidence, FIX_CONFIRMED)
        self.assertEqual(unknown.fixes[0].confidence, "maybe")
        self.assertTrue(unknown.fixes[0].text.startswith("Linux only: "))
        both = _crash("[error]Arguments     : Can't open section 'up_gr_firstab_vityaz'")
        known_errors.attach_fixes([both], "")
        self.assertEqual(both.fixes[0].confidence, FIX_CONFIRMED)  # Windows and Linux fixes stay green

    def test_notes_and_unmatched_findings_are_left_alone(self):
        note = _crash("Can't open section 'head_damage_actor'", Severity.INFO)
        unknown = _crash("something no entry knows about")
        known_errors.attach_fixes([note, unknown])
        self.assertEqual(note.fixes, [])
        self.assertEqual(unknown.fixes, [])


class RealLogLineTests(unittest.TestCase):
    """Lines copied from real crash logs must reach the right entry."""

    CASES: ClassVar[dict[str, str]] = {
        "[error]Arguments     : Attemped to override section 'wpn_g36k', which doesn't exist.": "duplicate-section-override",
        "[error]Arguments     : [DLTX] Section 'wpn_tt33_modern' has cyclical dependencies.": "duplicate-section-override",
        "[error]Arguments     : Can't open section 'up_gr_firstab_vityaz'. Please attach [*.ini_log] file": "vityaz-mod-missing",
        "[error]Arguments     : Can't find model file 'anomaly_weapons\\wpn_mosin\\wpn_mosin_hud.ogf'.": "3dss-gimp-broken",
        "[error]Arguments     : Can't find model file 'dynamics\\weapons\\wpn_x\\wpn_x_hud.ogf'.": "model-file-missing",
        "[error]Arguments     : Can't find variable scope_status in [wpn_sv98]": "scope-status-debug-weapon",
        "[error]Arguments     : Can't find variable class in [wpn_mp9]": "missing-variable",
        "[error]Description   : The GPU device instance has been suspended.": "gpu-suspended-shaders",
        "[error]Expression    : !NET.empty()\n[error]Function      : CAI_Stalker::net_Export": "stalker-net-export",
        "[error]Expression    : mapData.RowPitch == int(pTheora->Width(false)*4)": "afterglow-ending-crash",
        "The code execution cannot proceed because d3dx11_43.dll was not found.": "directx-runtime-missing",
        "err:module:import_dll Library d3dx9_43.dll (which is needed by L\"AnomalyDX9.exe\") not found": "directx-runtime-missing",
        "[error]Description   : gameplay\\dialogs_hidden_threat.xml": "dltx-minimod-dialogs",
        "[error]Function      : CCharacterInfo::InitSpecificCharacter": "npc-character-mod",
        "[error]Arguments     : bad node in heap": "bad-node-in-heap",
    }

    def test_each_line_finds_its_entry(self):
        for line, expected in self.CASES.items():
            with self.subTest(expected=expected):
                entry = known_errors.best_match(line)
                self.assertIsNotNone(entry)
                self.assertEqual(entry["id"], expected)


class DumpPlatformTests(unittest.TestCase):
    def test_platform_comes_from_the_dump_folders(self):
        def dump(*sources):
            return SimpleNamespace(files=[SimpleNamespace(source=s) for s in sources])

        self.assertEqual(dump_platform(dump("anomaly", "wine-prefix")), "linux")
        self.assertEqual(dump_platform(dump("anomaly", "windows")), "windows")
        self.assertEqual(dump_platform(dump("anomaly", "gamma")), "")


if __name__ == "__main__":
    unittest.main()
