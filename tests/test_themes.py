from unittest import TestCase

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from gx_items import themes

app = QApplication.instance() or QApplication([])


def luminance(color):
    channels = []
    for value in (color.redF(), color.greenF(), color.blueF()):
        channels.append(value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(a, b):
    high, low = sorted((luminance(QColor(a)), luminance(QColor(b))), reverse=True)
    return (high + 0.05) / (low + 0.05)


class ThemeTest(TestCase):
    def test_every_theme_is_complete_and_valid(self):
        for theme in themes.THEMES.values():
            for name in theme.__slots__:
                value = getattr(theme, name)
                self.assertTrue(value, (theme.name, name))
                if name != "name":
                    self.assertTrue(QColor(value).isValid(), (theme.name, name, value))

    def test_classic_is_the_default_and_unknown_names_fall_back(self):
        self.assertEqual(themes.DEFAULT_THEME, "Classic")
        self.assertIs(themes.resolve(None), themes.CLASSIC)
        self.assertIs(themes.resolve("Nonexistent"), themes.CLASSIC)

    def test_classic_keeps_the_original_look(self):
        palette = themes.build_palette(themes.CLASSIC)
        self.assertEqual(palette.color(QPalette.ColorRole.Window).name(), "#eeece7")
        self.assertEqual(palette.color(QPalette.ColorRole.Highlight).name(), "#3974b2")
        self.assertEqual(palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text).name(), "#827f78")
        sheet = themes.build_stylesheet(themes.CLASSIC)
        for original in ("QMenuBar { background: #eeece7; border-bottom: 1px solid #c9c6be; }",
                         "QMenuBar::item:selected { background: #d9e5f0; color: #202020; }",
                         "QTableView, QTreeWidget { background: #f8f6f1; border: 1px solid #bdbab2; }",
                         "QTabBar::tab:selected { background: #f8f6f1; border-bottom-color: #f8f6f1; }",
                         "QLineEdit, QPlainTextEdit { selection-background-color: #3974b2; }",
                         "#itemEditor QLineEdit:focus, #itemEditor QPlainTextEdit:focus { border-color: #638bb2; }",
                         "QWidget#inventoryIconPopup { background: #a89f91; }"):
            self.assertIn(original, sheet)

    def test_text_stays_readable_in_every_new_theme(self):
        # Classic keeps its original colors; the others meet WCAG contrast.
        pairs = (("window_text", "window", 4.5), ("text", "base", 4.5), ("highlighted_text", "highlight", 4.5),
                 ("hover_text", "hover", 4.5), ("ok", "base", 3), ("bad", "base", 3),
                 ("read_only", "base", 3), ("muted", "base", 3))
        for theme in themes.THEMES.values():
            if theme is themes.CLASSIC:
                continue
            for text, ground, minimum in pairs:
                ratio = contrast(getattr(theme, text), getattr(theme, ground))
                self.assertGreaterEqual(ratio, minimum, (theme.name, text, ground, round(ratio, 2)))

    def test_applying_a_theme_changes_the_application_palette(self):
        old = themes.current().name
        self.addCleanup(lambda: themes.apply_theme(app, old))
        themes.apply_theme(app, "Dark")
        self.assertEqual(themes.current().name, "Dark")
        self.assertEqual(app.palette().color(QPalette.ColorRole.Window).name(), "#2b2d31")

    def test_the_available_themes(self):
        self.assertEqual(list(themes.THEMES), ["Classic", "Dark", "Blue"])
