import unittest

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QApplication

from gx_items.app import workspace_icon


class WorkspaceIconTests(unittest.TestCase):
    def test_white_glyph_uses_workspace_colors(self):
        app = QApplication.instance() or QApplication([])
        glyph = QPixmap(16, 16)
        glyph.fill(Qt.GlobalColor.transparent)
        painter = QPainter(glyph)
        painter.fillRect(QRect(4, 4, 8, 8), Qt.GlobalColor.white)
        painter.end()

        palette = app.palette()
        palette.setColor(QPalette.ColorRole.Text, QColor("#272522"))
        palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#fcfaf5"))
        icon = workspace_icon(QIcon(glyph), palette)

        for mode, color in ((QIcon.Mode.Normal, "#272522"), (QIcon.Mode.Selected, "#fcfaf5")):
            image = icon.pixmap(QSize(16, 16), mode).toImage()
            self.assertEqual(image.pixelColor(8, 8).name(), color)
            self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
