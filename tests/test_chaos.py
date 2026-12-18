from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from gx_items.chaos import Recipe, encode, parse, read, save


def sample():
    return {102001: (Recipe(80, 30006, 1, ((30005, 1), (30005, 2))), Recipe(50, 30007, 3, ((30006, 1),)))}


class ChaoticSquareTests(unittest.TestCase):
    def test_round_trip_and_backup(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "ChaoticSquare.ini"
            path.write_bytes(b"; old")
            raw = encode(sample())
            backup = save(path, b"; old", raw, root / "backups")
            self.assertEqual(parse(read(path)), sample())
            self.assertEqual((backup / "ChaoticSquare.ini").read_bytes(), b"; old")
            with self.assertRaises(ValueError):
                save(path, b"; old", raw, root / "backups")

    def test_positional_lists_like_the_server(self):
        squares = parse(b"[a]\nItemID=102001\nSuccessRate=80\nMaterialType=30,0\nMaterialTypeID=5,0\n"
                        b"MaterialCount=4,0\nCreateType=30\nCreateTypeID=6\nCreateCount=1\n")
        self.assertEqual(squares, {102001: (Recipe(80, 30006, 1, ((30005, 4),)),)})

    def test_limits(self):
        recipe = sample()[102001][0]
        for squares in ({102001: (recipe,) * 11}, {102001: (Recipe(80, 30006, 1, ()),)},
                        {102001: (Recipe(80, 0, 1, ((30005, 1),)),)}):
            with self.assertRaises(ValueError):
                encode(squares)


if __name__ == "__main__":
    unittest.main()
