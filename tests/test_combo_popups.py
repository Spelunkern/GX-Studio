import unittest

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QComboBox, QWidget

from gx_items.app import StudioStyle


class ComboPopupTests(unittest.TestCase):
    def test_long_dropdown_uses_a_short_popup_anchored_to_its_field(self):
        app = QApplication.instance() or QApplication([])
        window = QWidget()
        window.setGeometry(60, 50, 480, 240)
        combo = QComboBox(window)
        style = StudioStyle("Fusion")
        combo.setStyle(style)
        combo.setGeometry(40, 40, 180, 28)
        combo.addItems([f"{i}: " + "Long model name " * 8 for i in range(150)])
        combo.setCurrentIndex(75)
        try:
            window.show()
            app.processEvents()
            combo.showPopup()
            app.processEvents()
            view = combo.view()
            popup = view.window().geometry()
            anchor = combo.mapToGlobal(QPoint(0, combo.height()))
            self.assertEqual(combo.maxVisibleItems(), 8)
            self.assertEqual(popup.width(), combo.width())
            self.assertLessEqual(abs(popup.x() - anchor.x()), 2)
            self.assertLessEqual(abs(popup.y() - anchor.y()), 2)
            self.assertTrue(view.verticalScrollBar().maximum() > 0)
            self.assertLessEqual(view.viewport().height(), view.sizeHintForRow(75) * 8 + 2)
            self.assertTrue(view.viewport().rect().intersects(view.visualRect(combo.model().index(75, 0))))
        finally:
            combo.hidePopup()
            window.close()
