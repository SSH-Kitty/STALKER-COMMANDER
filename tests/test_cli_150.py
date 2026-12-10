"""stalker-gamma-cli 1.45-1.50: what COMMANDER reads from its output."""

import os
import unittest

from commander_gui import cloudflare
from commander_gui.integrity import (
    anomaly_status,
    build_findings,
    is_expected_gamma_overlay_corrupt,
    is_gamma_overlay_corrupt_line,
)
from commander_gui.ui.install_page import _anomaly_check_ran, _full_install_args


class AnomalyCheck147Test(unittest.TestCase):
    """1.47 prints paths relative to Anomaly and three new verdicts."""

    def test_new_verdicts(self):
        self.assertEqual(anomaly_status("bin/AnomalyDX11AVX.exe     | CHANGED BY GAMMA"), "OK")
        self.assertEqual(anomaly_status("fsgame.ltx     | CHANGED BY GAME"), "OK")
        self.assertEqual(
            anomaly_status("db/mods/x.db0 | UNREADABLE (The process cannot access the file)"),
            "UNREADABLE",
        )
        self.assertEqual(anomaly_status("db/x.db0   | NOT FOUND"), "NOT FOUND")

    def test_relative_overlay_paths_still_expected(self):
        # A minimal install has no Stalker_GAMMA repo, so GAMMA's exes stay CORRUPT.
        line = "bin/AnomalyDX11AVX.exe     | CORRUPT"
        self.assertTrue(is_expected_gamma_overlay_corrupt(line, "/games/anomaly"))
        self.assertTrue(is_gamma_overlay_corrupt_line(line))
        self.assertFalse(is_expected_gamma_overlay_corrupt("bin/xrCore.dll | CORRUPT", "/games/anomaly"))
        self.assertFalse(is_expected_gamma_overlay_corrupt("/other/bin/AnomalyDX11AVX.exe | CORRUPT", "/games/anomaly"))

    def test_missing_files_are_a_verdict_not_a_failed_check(self):
        out = "bin/a.dll     | NOT FOUND\nfoo | OK\n1 of 2 file(s) failed: 1 missing"
        self.assertTrue(_anomaly_check_ran(1, out, 2))
        self.assertFalse(_anomaly_check_ran(1, "Unhandled exception", 2))

    def test_unreadable_files_get_their_own_finding(self):
        found = build_findings(
            anomaly_checked=True,
            anomaly_problem_lines=["db/x.db0 | UNREADABLE (in use)"],
        )
        self.assertEqual([f.items for f in found if f.level == "warn"], [["db/x.db0"]])


class MirrorTest(unittest.TestCase):
    def test_one_switch_for_both_mirrors(self):
        args = _full_install_args(False, False, False, False, anomaly_mirror=True)
        self.assertIn("--use-anomaly-mirror", args)
        self.assertIn("--use-git-repo-mirror", args)
        offline = _full_install_args(False, False, False, False, offline_archive="/a.tar", anomaly_mirror=True)
        self.assertNotIn("--use-git-repo-mirror", offline)


class CloudflareTest(unittest.TestCase):
    UA = "Mozilla/5.0 (X11; Linux x86_64; rv:155.0) Gecko/20100101 Firefox/155.0"

    def tearDown(self):
        cloudflare.set_clearance("", "")

    def test_bad_user_agent_is_never_kept(self):
        cloudflare.set_clearance("cf_clearance=x", self.UA)
        cloudflare.set_clearance("cf_clearance=x", "Mozilla/5.0 (iPhone)")
        self.assertEqual(cloudflare.env(), {})

    @unittest.skipIf(os.name == "nt", "uses sh")
    def test_clearance_reaches_cli_runs(self):
        from commander_gui.cli_runner import CliWorker

        cloudflare.set_clearance("cf_clearance=x", self.UA)
        worker, result = CliWorker(), {}
        worker.finished.connect(lambda rc, out: result.update(out=out))
        worker.setup(["sh", "-c", 'echo "$STALKER_GAMMA_CF_COOKIE|$STALKER_GAMMA_USER_AGENT"'])
        worker.run()
        self.assertEqual(result["out"].strip(), f"cf_clearance=x|{self.UA}")


if __name__ == "__main__":
    unittest.main()
