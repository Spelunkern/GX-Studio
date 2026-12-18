from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from gx_items.item_sets import NO_BONUS, ItemSet, encode, parse, read, save


def sample():
    tiers = [NO_BONUS] * 13
    tiers[1] = (20,) + NO_BONUS[1:]
    return {7: ItemSet("Dread", tuple(tiers), (22200, 23200))}


class ItemSetTests(unittest.TestCase):
    def test_round_trip_and_both_copies(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            paths = (root / "server.ini", root / "client.ini")
            paths[0].write_bytes(b"old")
            raw = encode(sample())
            backup = save(paths, [b"old", None], raw, root / "backups")
            self.assertEqual([read(p) for p in paths], [raw, raw])
            self.assertEqual(parse(raw), sample())
            self.assertEqual((backup / "server-SetItem.ini").read_bytes(), b"old")
            with self.assertRaises(ValueError):
                save(paths, [b"old", None], raw, root / "backups")

    def test_failed_second_write_restores_the_first(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            paths = (root / "server.ini", root / "missing" / "client.ini")
            paths[0].write_bytes(b"old")
            with self.assertRaises(Exception):
                save(paths, [b"old", None], encode(sample()), root / "backups")
            self.assertEqual(paths[0].read_bytes(), b"old")

    def test_bad_name(self):
        with self.assertRaises(ValueError):
            encode({1: ItemSet("a;b")})
