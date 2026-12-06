import unittest

from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from gx_items.workspace_icons import workspace_icon


class WorkspaceIconTests(unittest.TestCase):
    def test_workspace_icons_keep_color_when_selected(self):
        app = QApplication.instance() or QApplication([])
        shapes = {}
        for kind in ("monitor", "folder", "shortcut", "database", "table", "image",
                     "audio", "map", "model", "archive", "file", "font", "text"):
            with self.subTest(kind=kind):
                icon = workspace_icon(kind)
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
