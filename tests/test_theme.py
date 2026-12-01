from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PySide6.QtCore import QSettings
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from gx_items.theme import DEFAULT_COLOR, ROLE, THEME_COLOR_KEY, apply_theme, luminance, readable_color, theme_color


class StudioThemeTest(unittest.TestCase):
    def test_saved_color_and_original_default_apply_to_the_application(self):
        app = QApplication.instance() or QApplication([])
        self.addCleanup(app.setStyleSheet, app.styleSheet())
        self.addCleanup(app.setPalette, app.palette())
        with TemporaryDirectory() as folder:
            path = str(Path(folder) / "studio.ini")
            settings = QSettings(path, QSettings.Format.IniFormat)
            self.assertEqual(theme_color(settings).name(), DEFAULT_COLOR)
            settings.setValue(THEME_COLOR_KEY, "#214653")
            settings.sync()

            stored = QSettings(path, QSettings.Format.IniFormat)
            apply_theme(app, theme_color(stored))
            self.assertEqual(app.palette().color(ROLE.Window), QColor("#214653"))
            self.assertEqual(app.palette().color(ROLE.WindowText), QColor("#ffffff"))
            self.assertIn("#214653", app.styleSheet())
            surface = app.palette().color(ROLE.Base)
            status = readable_color(QColor("#74552b"), surface)
            self.assertGreaterEqual((luminance(status) + .05) / (luminance(surface) + .05), 4.5)

            stored.remove(THEME_COLOR_KEY)
            apply_theme(app, theme_color(stored))
            self.assertEqual(app.palette().color(ROLE.Window).name(), DEFAULT_COLOR)
            self.assertEqual(app.palette().color(ROLE.Highlight).name(), "#3974b2")
