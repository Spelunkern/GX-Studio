import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QMainWindow

from gx_items.item_boxes import DIRECT, GRADE, INDEPENDENT, SCALE, WEIGHTED, Box, encode, parse, read, save
from gx_items.item_boxes_view import ItemBoxesWindow


def sample():
    return (Box(1, 'Pocket "A"; // x', WEIGHTED, GRADE, ((111, 1000), (112, 0))),
            Box(9, "Gift", INDEPENDENT, DIRECT, ((30006, SCALE // 2), (30013, 100 * SCALE))))


class ItemBoxTests(unittest.TestCase):
    def test_round_trip_and_backup(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "ItemBoxes.ini"
            path.write_bytes(b"; old")
            raw = encode(sample())
            self.assertIn(b"Reward1=30006, 0.5\n", raw)
            backup = save(path, b"; old", raw, root / "backups")
            self.assertEqual(parse(read(path)), sample())
            self.assertEqual((backup / "ItemBoxes.ini").read_bytes(), b"; old")
            with self.assertRaises(ValueError):
                save(path, b"; old", raw, root / "backups")

    def test_limits(self):
        for boxes in ((Box(1),), (Box(1, rewards=((5, 1001),)),), (Box(1, rewards=((5, 0),)),),
                      (Box(1, item_type=GRADE, rewards=((5001, 1),)),), (sample()[0], sample()[0])):
            with self.assertRaises(ValueError):
                encode(boxes)
        with self.assertRaises(ValueError):
            parse(b"[Box_1]\nBoxType=1\nItemType=2\nReward2=5, 1\n")


class ItemBoxWindowTests(unittest.TestCase):
    def test_shows_rewards_and_keeps_odds_between_draws(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])
        studio = QMainWindow()
        studio.task = studio.server_data = None
        window = ItemBoxesWindow(studio)
        window.use_items({30006: ("Lapis", 0, 0, 111, 30), 100001: ("Pocket", 42, 1, 0, 100)})
        window.boxes = (Box(1, "P", WEIGHTED, GRADE, ((111, 750), (112, 250))),)
        window.refresh()
        window.move(QPoint(10, 10))
        window.show()
        app.processEvents()
        self.assertIn("Pocket", window.opened_by.text())
        self.assertIn("no items", window.rewards.item(1, 0).text())
        window.set_box_type(INDEPENDENT)
        self.assertEqual(window.boxes[0].rewards, ((111, 75 * SCALE), (112, 25 * SCALE)))
        window.set_box_type(WEIGHTED)
        self.assertEqual(window.boxes[0].rewards, ((111, 750), (112, 250)))
        window.close()


if __name__ == "__main__":
    unittest.main()
