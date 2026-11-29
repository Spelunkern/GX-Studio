from unittest import TestCase

from gx_items.wld import WorldLayout
from gx_items.wld_objects import GROUPS, add_objects


class WorldObjectPlacementTest(TestCase):
    def test_group_add_reuses_asset_indices_without_touching_other_groups(self):
        base = WorldLayout.new(b"FLD", 64)
        points = ((10, 2, 15), (12, 2.5, 16), (8, 3, 14))
        for _, _, group, _ in GROUPS:
            with self.subTest(group=group):
                first = add_objects(base, group, "Model.SMOD", points)
                result = add_objects(first, group, "model.smod", (points[0],))
                assets = result.sections[f"{group} assets"]
                entries = result.sections[f"{group} instances"]
                self.assertEqual(assets.count, 1)
                self.assertEqual(result.record(assets, 0), ("Model.SMOD",))
                self.assertEqual(entries.count, 4)
                self.assertEqual(tuple(result.record(entries, i)[:4] for i in range(3)),
                                 tuple((0, *point) for point in points))
                for _, _, other, _ in GROUPS:
                    if other != group:
                        self.assertEqual(result.sections[f"{other} instances"].count, 0)

    def test_group_stores_individual_preview_yaw(self):
        layout = WorldLayout.new(b"FLD", 64)
        layout = add_objects(layout, "Trees", "tree.smod", ((2, 3, 4), (5, 6, 7)), (0, 90))
        section = layout.sections["Trees instances"]
        self.assertEqual(layout.record(section, 0)[4:7], (0, 0, 1))
        forward = layout.record(section, 1)[4:7]
        self.assertAlmostEqual(forward[0], 1)
        self.assertAlmostEqual(forward[2], 0)
