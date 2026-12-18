import unittest

import numpy as np

from gx_items import wing_data
from gx_items.model_render import read_animation


class WingTests(unittest.TestCase):
    def test_table_covers_every_family_class_and_sex(self):
        self.assertEqual(set(wing_data.PLACEMENTS), {(f, j, s) for f in range(4) for j in range(6) for s in range(2)})
        self.assertEqual({row[0] for row in wing_data.PLACEMENTS.values()}, {4})

    def test_matrix_applies_rotation_before_the_bone_pose(self):
        pose = np.stack([np.eye(4, dtype=np.float32)] * 5)
        pose[4, 3, :3] = (1, 2, 3)
        matrix = wing_data.wing_matrix(pose, 1, 2, 0)  # rotX 180, rotZ 90, small offsets
        point = np.array([1, 0, 0, 1], dtype=np.float32) @ matrix
        self.assertTrue(np.isfinite(point).all())
        self.assertAlmostEqual(float(matrix[3, 0]) - 1, -0.0, delta=.2)
        self.assertIsNone(wing_data.wing_matrix(pose[:3], 1, 2, 0))

    def test_matrix_matches_the_original_client(self):
        # Game.exe 0x43aee0 run with an identity bone, human fighter male.
        matrix = wing_data.wing_matrix(np.stack([np.eye(4, dtype=np.float32)] * 5), 0, 0, 0)
        want = [[0, 1, 0, 0], [.985, 0, .174, 0], [.174, 0, -.985, 0], [.080, 0, -.169, 1]]
        np.testing.assert_allclose(matrix, want, atol=1e-3)

    def test_ani_v2_prefix_is_skipped(self):
        import struct
        body = struct.pack("<IIH", 0, 10, 1) + struct.pack("<i", -1) + np.eye(4, dtype="<f4").tobytes() + struct.pack("<II", 0, 0)
        plain, prefixed = read_animation(body), read_animation(b"ANI_V2" + body)
        self.assertEqual((prefixed.start, prefixed.end, len(prefixed.bones)), (plain.start, plain.end, 1))


if __name__ == "__main__":
    unittest.main()
