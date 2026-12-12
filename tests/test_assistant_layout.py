"""ASSISTANT must fit a 1280 px wide screen (Steam Deck) at every font size."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch


class AssistantFitsScreenTests(unittest.TestCase):
    def _window(self, font_size: int, language: str = "en"):
        from PySide6.QtWidgets import QApplication

        from commander_gui.config import gui_settings_path
        from commander_gui.i18n import set_active_language

        app = QApplication.instance() or QApplication([])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp.name})
        env.start()
        self.addCleanup(env.stop)
        path = gui_settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"font_size": font_size, "language": language}))
        set_active_language(language)
        self.addCleanup(set_active_language, "en")
        from assistant.ui.main_window import MainWindow
        from assistant.ui.theme import apply_theme

        apply_theme(app)
        window = MainWindow()
        self.addCleanup(window.close)
        for tab in window._tabs.buttons():
            tab.setVisible(True)  # as after opening a dump
        window.resize(1280, 800)
        window.show()
        app.processEvents()
        return window

    def test_largest_font_fits_1280_in_long_languages(self):
        for language in ("en", "de", "ru"):
            with self.subTest(language=language):
                window = self._window(22, language)
                self.assertLessEqual(window.minimumSizeHint().width(), 1280)

    def test_buttons_never_run_past_the_window_edge(self):
        from PySide6.QtWidgets import QApplication

        window = self._window(22)
        app = QApplication.instance()
        for width, tabs_appear in ((1280, False), (1700, False), (1280, False), (1280, True)):
            with self.subTest(width=width, tabs_appear=tabs_appear):
                if tabs_appear:  # opening a dump shows the tabs without resizing the window
                    for tab in window._tabs.buttons():
                        tab.setVisible(False)
                    window.resize(1700, 800)
                    for _ in range(3):
                        app.processEvents()
                    window.resize(width, 800)
                    for _ in range(3):
                        app.processEvents()
                    self.assertGreaterEqual(window._actions_wrap._row.indexOf(window._actions), 0)
                    for tab in window._tabs.buttons():
                        tab.setVisible(True)
                else:
                    window.resize(width, 800)
                for _ in range(3):
                    app.processEvents()
                actions = window._actions
                right = actions.mapTo(window, actions.rect().topRight()).x()
                self.assertLessEqual(right, window.width())
                self.assertGreaterEqual(actions.width(), actions.minimumSizeHint().width())

    def test_default_font_keeps_one_top_row(self):
        window = self._window(13)
        wrap = window._actions_wrap
        self.assertGreaterEqual(wrap._row.indexOf(window._actions), 0)  # buttons stay in row 1
        self.assertEqual(window._actions_row.contentsMargins().top(), 0)  # no extra gap


if __name__ == "__main__":
    unittest.main()
