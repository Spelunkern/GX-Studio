import unittest

from gx_items.aura_view import AuraCatalog


class AuraTests(unittest.TestCase):
    def test_saving_keeps_comments_and_adds_sections(self):
        catalog = AuraCatalog(b"; note\r\n\r\n[Aura_1]\r\nEffect = Aura1.EFT\r\n")
        raw = catalog.encode({1: "Aura2.EFT", 3: "Aura4.EFT"})
        self.assertTrue(raw.startswith(b"; note\r\n"))
        self.assertEqual(AuraCatalog(raw).rows, {1: "Aura2.EFT", 3: "Aura4.EFT"})

    def test_paths_are_rejected(self):
        with self.assertRaises(ValueError):
            AuraCatalog(b"[Aura_1]\nEffect = ../x.eft\n")


if __name__ == "__main__":
    unittest.main()
