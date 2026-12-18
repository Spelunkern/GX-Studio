import unittest

from gx_items.costume_view import CostumeCatalog


class CostumeCatalogTest(unittest.TestCase):
    def test_round_trip(self):
        raw = b"; c\r\n[Costume_7]\r\nUpper = 1\r\nHands = 2\r\nLower = 3\r\nFeet = 4\r\nHelmet = 5\r\n"
        catalog = CostumeCatalog(raw)
        self.assertEqual(catalog.rows, {7: (7, 1, 2, 3, 4, 5)})
        edited = {**catalog.rows, 9: (9, 300, 0, 0, 0, 6)}
        self.assertEqual(CostumeCatalog(catalog.encode(edited)).rows, edited)
        for bad in (b"[Costume_1]\nUpper = 1\n", raw + raw, b"Upper = 1\n"):
            with self.assertRaises(ValueError):
                CostumeCatalog(bad)
