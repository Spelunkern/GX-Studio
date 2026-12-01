from struct import pack
import unittest

from gx_items.costume_view import CostumeCatalog


class CostumeCatalogTest(unittest.TestCase):
    def test_explicit_id_and_untouched_face_round_trip(self):
        raw = pack("<I14H", 2, 7, 12, 13, 14, 15, 432, 16, 3, 0, 2, 4, 6, 8, 10)
        catalog = CostumeCatalog(raw)
        edited = dict(catalog.rows)
        edited[7] = (7, 300, 13, 14, 15, catalog.rows[7][5], 16)
        reopened = CostumeCatalog(catalog.encode(edited))
        self.assertEqual(reopened.rows, edited)
        self.assertEqual(reopened.rows[7][5], 432)
        with self.assertRaises(ValueError):
            CostumeCatalog(raw[:-1])
