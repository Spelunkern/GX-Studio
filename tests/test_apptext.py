from pathlib import Path
from string import Formatter
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

from gx_items.app import Window
from gx_items.apptext import CATALOG, LANGUAGE_KEY, LANGUAGES, apptext, set_language


class AppTextTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self):
        set_language(self.app, "en")

    def test_numbered_placeholders_survive_translation(self):
        formatter = Formatter()
        for text_id, translations in CATALOG.items():
            self.assertEqual(set(translations), set(LANGUAGES), text_id)
            english = translations["en"]
            if "{0}" not in english:
                continue
            fields = sorted(field for _, field, _, _ in formatter.parse(english) if field is not None)
            for locale, text in translations.items():
                self.assertEqual(
                    sorted(field for _, field, _, _ in formatter.parse(text) if field is not None),
                    fields, (text_id, locale),
                )

    def test_language_is_saved_and_applied_before_building_the_workspace(self):
        with TemporaryDirectory() as tmp:
            settings = QSettings(str(Path(tmp) / "studio.ini"), QSettings.Format.IniFormat)
            window = Window(settings=settings)
            menu = window.languages_menu
            self.assertEqual(window.menuBar().actions()[-1], menu.menuAction())
            self.assertIn("🇺🇸", menu.title())
            self.assertEqual([action.text() for action in menu.actions()],
                             [apptext(name, locale=code) for code, (_, name) in LANGUAGES.items()])
            with patch.object(QMessageBox, "information") as restart_notice:
                menu.actions()[1].trigger()
                restart_notice.assert_called_once()
            self.assertEqual(settings.value(LANGUAGE_KEY), "es")
            window.close()

            set_language(self.app, settings.value(LANGUAGE_KEY))
            window = Window(settings=settings)
            self.assertEqual(window.tree.headerItem().text(0), "Nombre de archivo")
            self.assertEqual(window.languages_menu.title(), "🇪🇸 Idiomas")
            window.close()
