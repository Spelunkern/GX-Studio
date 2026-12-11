import unittest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication, QMenu

from gx_items.app import close_popups_when_inactive


class PopupFocusTests(unittest.TestCase):
    def test_leaving_the_application_closes_open_menus(self):
        app = QApplication.instance() or QApplication([])
        menu = QMenu()
        menu.addAction("Filter")
        menu.popup(QPoint(10, 10))
        app.processEvents()
        close_popups_when_inactive(Qt.ApplicationState.ApplicationActive)
        self.assertTrue(menu.isVisible())
        close_popups_when_inactive(Qt.ApplicationState.ApplicationInactive)
        self.assertFalse(menu.isVisible())


if __name__ == "__main__":
    unittest.main()
