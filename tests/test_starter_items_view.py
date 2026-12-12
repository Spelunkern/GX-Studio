from contextlib import closing
from pathlib import Path
from sqlite3 import connect
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from PySide6.QtWidgets import QApplication

from gx_items import starter_items as si
from gx_items.starter_items_view import StarterItemsWindow
from tests.test_starter_items import CATALOG, SCHEMA

app = QApplication.instance() or QApplication([])


from PySide6.QtWidgets import QMainWindow


class FakeStudio(QMainWindow):
    pass


class StarterWindowTest(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "rapture.sqlite"
        with closing(connect(self.path)) as database, database:
            database.executescript(SCHEMA)
            database.execute("INSERT INTO PS_GameDefs_BaseItemsDefs(RowID,Family,Job,ItemID,Type,TypeID,Count) "
                             "VALUES(0,0,0,1001,1,1,1)")
        studio = FakeStudio()
        studio.connection = SimpleNamespace(connected=True, editable=True, path=self.path)
        studio.task = None
        studio.client_data = studio.server_data = None
        self.window = StarterItemsWindow(studio)
        self.window.database = self.path
        self.window.baseline = si.read_starter_rows(self.path)
        self.window.rows = list(self.window.baseline)
        self.window.catalog = dict(CATALOG)
        self.window.caps = (15, 10)
        self.window.combos.setCurrentRow(0)
        self.window.refresh_combos()
        self.window.show_combo()

    def test_controls_follow_what_the_item_can_hold(self):
        w = self.window
        w.table.setCurrentCell(0, 0)
        self.assertEqual(w.stat_spins[0].maximum(), 10)
        self.assertTrue(w.enchant.isEnabled())
        self.assertEqual(w.enchant.maximum(), 15)
        w.stat_spins[0].setValue(10)
        w.stat_spins[1].setValue(4)
        w.stat_spins[2].setValue(3)
        self.assertEqual(w.rows[0].craft, "10040300000000000000")
        self.assertFalse(w.stat_spins[3].isEnabled())  # three distinct stats reached
        w.enchant.setValue(7)
        self.assertEqual(w.rows[0].craft[-2:], "07")
        w.mode.setCurrentIndex(1)
        w.equip_slot.setCurrentIndex(5)
        self.assertEqual((w.rows[0].bag, w.rows[0].slot), (0, 5))
        self.assertTrue(w.changed())

    def test_changing_the_item_drops_what_it_cannot_hold(self):
        w = self.window
        w.table.setCurrentCell(0, 0)
        w.stat_spins[0].setValue(5)
        w.set_gem(0, 30001)
        self.assertEqual(w.rows[0].gems[0], 1)
        w.stage(0, w.replace_item(w.rows[0], 1002))  # no recreation, still two sockets
        self.assertEqual(w.rows[0].craft, "")
        w.stage(0, w.replace_item(w.rows[0], 25001))
        self.assertEqual(w.rows[0].gems, (0,) * 6)

    def test_window_keeps_qt_methods_and_reorders_rows(self):
        w = self.window
        w.move(30, 40)  # the Studio positions editors with QWidget.move
        self.assertEqual((w.x(), w.y()), (30, 40))
        w.rows.append(si.StarterRow(0, 0, 25, 1, count=10))
        w.show_combo()
        w.table.setCurrentCell(0, 0)
        w.shift_row(1)
        self.assertEqual([r.type for r in w.rows], [25, 1])
