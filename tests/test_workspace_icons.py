import unittest

from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from gx_items.studio_icons import studio_icon


class WorkspaceIconTests(unittest.TestCase):
    def test_workspace_icons_keep_color_when_selected(self):
        app = QApplication.instance() or QApplication([])
        shapes = {}
        for kind in ("monitor", "folder", "shortcut", "database", "table", "image",
                     "audio", "map", "model", "archive", "file", "font", "text"):
            with self.subTest(kind=kind):
                icon = studio_icon(kind)
                normal = icon.pixmap(QSize(16, 16), QIcon.Mode.Normal).toImage()
                selected = icon.pixmap(QSize(16, 16), QIcon.Mode.Selected).toImage()
                self.assertEqual(normal, selected)
                self.assertEqual(normal.pixelColor(0, 0).alpha(), 0)
                colors = set()
                for y in range(normal.height()):
                    for x in range(normal.width()):
                        pixel = normal.pixelColor(x, y)
                        if pixel.alpha() == 255 and pixel.hsvSaturation() > 40:
                            colors.add(pixel.name())
                self.assertGreaterEqual(len(colors), 2)
                shapes[kind] = bytes(normal.constBits())
        self.assertEqual(len(set(shapes.values())), len(shapes))

    def test_dialog_action_icons_have_dark_distinct_glyphs(self):
        from PySide6.QtWidgets import QStyle

        from gx_items.app import StudioStyle

        app = QApplication.instance() or QApplication([])
        style = StudioStyle("Fusion")
        glyphs = []
        for name in ("Ok", "Cancel", "Save", "Help", "Reset"):
            standard = getattr(QStyle.StandardPixmap, f"SP_Dialog{name}Button")
            glyph = style.standardIcon(standard).pixmap(QSize(16, 16)).toImage()
            with self.subTest(name=name):
                self.assertFalse(glyph.isNull())
                self.assertEqual(glyph.pixelColor(0, 0).alpha(), 0)
                dark_pixels = sum(glyph.pixelColor(x, y).alpha() == 255 and
                                  glyph.pixelColor(x, y).value() < 190
                                  for x in range(16) for y in range(16))
                self.assertGreater(dark_pixels, 5)
                glyphs.append(bytes(glyph.constBits()))
        self.assertEqual(len(set(glyphs)), len(glyphs))
