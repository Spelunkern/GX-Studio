import unittest

from gx_items.hidden_boxes import TEXTURE, is_hidden_box


class HiddenBoxTests(unittest.TestCase):
    def test_collision_boxes_are_recognised_by_name(self):
        for name in ("G1_Cbox_64.SMOD", "g1_cbox_512.smod", "c_box.smod", "A1_C_Box_01.SMOD", "Box_C.SMOD"):
            self.assertTrue(is_hidden_box(name), name)
        for name in ("transcbox_R1Dun2_3F.SMOD", "Box_C_01_wood.SMOD", "out_fruitbox01.SMOD"):
            self.assertFalse(is_hidden_box(name), name)
        self.assertTrue(TEXTURE.is_file())


if __name__ == "__main__":
    unittest.main()
