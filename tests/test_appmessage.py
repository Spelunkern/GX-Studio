from pathlib import Path
from string import Formatter
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox, QTreeWidgetItem

from gx_items.app import Window
from gx_items.appmessage import CATALOG, LANGUAGE_KEY, LANGUAGES, appmessage, Message, display_message, set_language
from gx_items.item_controls import NameColorCombo
from gx_items.wld import WorldLayout
from gx_items.wld_view import WorldLayoutView


class AppMessageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self):
        set_language(self.app, "en")

    def test_references_use_ids_and_preserve_untranslated_text(self):
        set_language(self.app, "es")
        with patch.dict(CATALOG, {
            "test.action": {"en": "Set", "es": "Asignar"},
            "test.group": {"en": "Set", "es": "Conjunto"},
            "test.new": {"en": "  Original {0}…\n"},
        }):
            self.assertEqual(display_message(Message("test.action")), "Asignar")
            self.assertEqual(display_message(Message("test.group")), "Conjunto")
            self.assertEqual(display_message("Set"), "Set")
            self.assertEqual(appmessage("test.new", 3), "  Original 3…\n")

    def test_numbered_placeholders_survive_translation(self):
        formatter = Formatter()
        for text_id, translations in CATALOG.items():
            self.assertIn("en", translations, text_id)
            self.assertLessEqual(set(translations), set(LANGUAGES), text_id)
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
                             [appmessage(name, locale=code) for code, (_, name) in LANGUAGES.items()])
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


    def test_internal_labels_translate_without_changing_editor_keys(self):
        set_language(self.app, "es")
        with TemporaryDirectory() as tmp:
            settings = QSettings(str(Path(tmp) / "studio.ini"), QSettings.Format.IniFormat)
            settings.setValue(LANGUAGE_KEY, "es")
            window = Window(settings=settings)
            self.addCleanup(window.close)
            self.assertEqual(window.item_window.tabs.tabText(0), "Equipo de la Luz")
            self.assertEqual(window.npc_skill_window.tabs.tabText(0), "Habilidades de monstruos")
            self.assertEqual(window.item_window.save.shortcut().toString(), "Ctrl+S")
            view = WorldLayoutView(window)
            view.load(WorldLayout.new(b"FLD", 16))
            index = view.sections.findData("Terrain layers")
            view.sections.setCurrentIndex(index)
            self.assertEqual(view.sections.currentText(), "Capas de terreno")
            self.assertEqual(view.section.name, "Terrain layers")
            with self.assertRaisesRegex(ValueError, appmessage("expected_a_fld_or_dun_world")):
                WorldLayout.new(b"BAD")

    def test_visible_color_and_encryption_labels_use_the_selected_language(self):
        set_language(self.app, "es")
        colors = NameColorCombo(10)
        self.assertEqual(colors.itemText(0), "Blanco (predeterminado)")
        self.assertEqual(colors.itemText(1), "Azul claro")
        self.assertEqual(colors.currentText(), "Violeta oscuro")
        self.assertEqual(colors.currentData(), 10)

        with TemporaryDirectory() as tmp:
            settings = QSettings(str(Path(tmp) / "studio.ini"), QSettings.Format.IniFormat)
            settings.setValue(LANGUAGE_KEY, "es")
            window = Window(settings=settings)
            self.addCleanup(window.close)
            node = QTreeWidgetItem()
            for status, expected in (
                ("Encrypted", "Cifrado"),
                ("Unencrypted", "Sin cifrar"),
                ("Unknown", "Desconocido"),
                ("Invalid header", "Cabecera no válida"),
            ):
                with patch("gx_items.app.file_envelope", return_value=status):
                    window.update_encryption(node, Path("Item.SData"))
                self.assertEqual(node.text(4), expected)
                self.assertEqual(node.toolTip(4), expected)

    def test_combat_labels_and_attribute_abbreviations(self):
        for code, defense in dict(es="Defensa", pt="Defesa", de="Abwehr", fr="Défense",
                                  tr="Savunma", ru="Защита").items():
            set_language(self.app, code)
            for field in ("Def", "Defense", "Defence"):
                self.assertEqual(display_message(Message(field.lower())), defense)
            for stat in ("Str", "Dex", "Rec", "Int", "Wis", "Luc"):
                self.assertEqual(display_message(Message(stat.lower()+"_2")), stat)

    def test_initial_capitals_in_translated_labels(self):
        for text_id, row in CATALOG.items():
            if row["en"].lstrip("&+−«“( ")[:1].isupper():
                for code, text in row.items():
                    self.assertFalse(text.lstrip("&+−«“( ")[:1].islower(), (text_id, code, text))
