import unittest

from gx_items.item_filters import PAGE_FILTERS


def passes(page, group, label, family, **fields):
    test = dict(PAGE_FILTERS[page][group][1])[label]
    return test(family, lambda name: fields.get(name, 0))


class ItemFilterTests(unittest.TestCase):
    def test_types_classes_and_factions(self):
        self.assertTrue(passes("Light Gears", 1, "Helmets", 66))
        self.assertFalse(passes("Light Gears", 1, "Helmets", 17))
        self.assertTrue(passes("Dark Weapons", 1, "Javelins", 59))
        self.assertTrue(passes("Light Weapons", 0, "Fighter", 1, Attackfighter=1))
        self.assertFalse(passes("Light Weapons", 0, "Priest", 1, Attackfighter=1))
        self.assertTrue(passes("Accessories", 0, "Fury", 23, Country=6))
        self.assertFalse(passes("Accessories", 0, "Fury", 23, Country=2))
        self.assertTrue(passes("Lapis", 0, "Helmet", 30, Country=1))
        self.assertTrue(passes("Consumables", 0, "Quest Items", 27))


if __name__ == "__main__":
    unittest.main()
