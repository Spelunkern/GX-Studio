from contextlib import closing
from pathlib import Path
from sqlite3 import connect
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from PySide6.QtWidgets import QApplication, QMainWindow

from gx_items import defs_tables as dt
from gx_items.defs_tables_view import DefsTableWindow
from gx_items.workspace import identity_trigger

app = QApplication.instance() or QApplication([])

SCHEMA = f"""
CREATE TABLE PS_GameDefs_StatusDefs (RowID INTEGER NOT NULL DEFAULT 0, Level INTEGER NOT NULL, Job INTEGER NOT NULL,
    HP INTEGER NOT NULL, SP INTEGER NOT NULL, MP INTEGER NOT NULL);
{identity_trigger("PS_GameDefs_StatusDefs")};
CREATE TABLE PS_GameDefs_ExpDefs (Level INTEGER PRIMARY KEY, Exp INTEGER NOT NULL) STRICT;
CREATE TABLE PS_GameDefs_ClassStats (Race INTEGER NOT NULL, Job INTEGER NOT NULL, BaseStr INTEGER NOT NULL,
    BaseDex INTEGER NOT NULL, BaseRec INTEGER NOT NULL, BaseInt INTEGER NOT NULL, BaseWis INTEGER NOT NULL,
    BaseLuc INTEGER NOT NULL, LevelStr INTEGER NOT NULL, LevelDex INTEGER NOT NULL, LevelRec INTEGER NOT NULL,
    LevelInt INTEGER NOT NULL, LevelWis INTEGER NOT NULL, LevelLuc INTEGER NOT NULL,
    StatPointsPerLevel INTEGER NOT NULL, SkillPointsPerLevel INTEGER NOT NULL, PRIMARY KEY (Race, Job)) STRICT;
INSERT INTO PS_GameDefs_StatusDefs(RowID,Level,Job,HP,SP,MP) VALUES (0,1,0,205,125,50),(0,2,0,250,130,55),(0,1,1,250,65,65);
INSERT INTO PS_GameDefs_ExpDefs VALUES (1,200),(2,400),(3,1000);
INSERT INTO PS_GameDefs_ClassStats VALUES (0,0,14,12,9,8,7,15,1,0,0,0,0,0,9,5);
"""


class FakeStudio(QMainWindow):
    def __init__(self, path):
        super().__init__()
        self.connection = SimpleNamespace(connected=True, editable=True, path=path)
        self.task = None

    def show_editor(self, editor):
        editor.show()

    def run_task(self, message, operation, done):
        done(operation())

    def backup_folder(self):
        return self.backups


class DefsTablesTest(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "rapture.sqlite"
        self.backups = Path(folder.name) / "backups"
        with closing(connect(self.path)) as database, database:
            database.executescript(SCHEMA)

    def test_read_and_validate(self):
        self.assertEqual(dt.read_rows(self.path, dt.EXP), [(1, 200), (2, 400), (3, 1000)])
        status = dt.read_rows(self.path, dt.STATUS)
        self.assertEqual(status[0], (1, 1, 0, 205, 125, 50))
        dt.check_rows(dt.STATUS, status)
        with self.assertRaises(ValueError):
            dt.check_rows(dt.EXP, [(1, 500), (2, 400)])
        with self.assertRaises(ValueError):
            dt.check_rows(dt.EXP, [(1, 5), (2, 9), (4, 9)])
        with self.assertRaises(ValueError):
            dt.check_rows(dt.STATUS, [(1, 2, 0, 1, 1, 1)])  # level 2 without level 1
        with self.assertRaises(ValueError):
            dt.check_rows(dt.CLASS, [(0, 0) + (40000,) + (0,) * 13])

    def test_save_keeps_row_ids_and_backs_up(self):
        baseline = dt.read_rows(self.path, dt.STATUS)
        edited = [baseline[0][:3] + (999,) + baseline[0][4:], *baseline[1:], (0, 3, 0, 300, 140, 60)]
        folder, rows = dt.save_rows(self.path, dt.STATUS, baseline, edited, self.backups)
        self.assertTrue((folder / "rapture.sqlite").exists())
        self.assertEqual(rows[0][3], 999)
        self.assertEqual(len(rows), 4)
        self.assertEqual([r[0] for r in rows], [1, 2, 3, 4])
        with self.assertRaises(ValueError):  # stale baseline
            dt.save_rows(self.path, dt.STATUS, baseline, edited, self.backups)

    def test_window_edits_adds_and_saves(self):
        studio = FakeStudio(self.path)
        studio.backups = self.backups
        window = DefsTableWindow(studio, dt.EXP)
        window.open()
        self.assertEqual(window.table.rowCount(), 3)
        window.table.item(0, 1).setText("300")
        window.table.item(1, 1).setText("not a number")  # reverted
        self.assertEqual(window.rows[1], (2, 400))
        window.add()
        self.assertEqual(window.rows[-1], (4, 1000))
        window.remove()
        window.add()
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Save)
        window.save()
        self.assertEqual(dt.read_rows(self.path, dt.EXP), [(1, 300), (2, 400), (3, 1000), (4, 1000)])
        status = DefsTableWindow(studio, dt.STATUS)
        status.open()
        self.assertEqual(status.table.rowCount(), 2)  # filtered to the first class
        status.filter.setCurrentIndex(1)
        self.assertEqual(status.table.rowCount(), 1)
        status.add()
        self.assertEqual(status.rows[-1][1:3], (2, 1))
        classes = DefsTableWindow(studio, dt.CLASS)
        classes.open()
        self.assertEqual(classes.table.rowCount(), 1)

    def test_per_level_formula(self):
        rows = dt.read_rows(self.path, dt.STATUS)
        out = dt.apply_per_level(rows, {0}, {"HP": (1000, 100), "MP": (50, 5)})
        self.assertEqual([r[3:] for r in out if r[2] == 0], [(1000, 125, 50), (1100, 130, 55)])
        self.assertEqual([r for r in out if r[2] == 1], [r for r in rows if r[2] == 1])  # other classes untouched
        with self.assertRaises(ValueError):
            dt.apply_per_level(rows, {0}, {"HP": (10, -100)})

    def test_formula_dialog_applies(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QCheckBox, QDialog
        studio = FakeStudio(self.path)
        studio.backups = self.backups
        window = DefsTableWindow(studio, dt.STATUS)
        window.open()

        def accept():
            dialog = next(w for w in app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
            dialog.findChildren(QCheckBox)[0].setChecked(True)  # HP, 100 per level from the shown level 1
            dialog.accept()

        QTimer.singleShot(0, accept)
        window.formula()
        self.assertEqual([r[3] for r in window.rows if r[2] == 0], [205, 305])
