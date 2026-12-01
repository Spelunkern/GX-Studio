from types import SimpleNamespace
import unittest

from gx_items.drops_view import selection_slots, spawn_groups
from gx_items.svmap import MonsterArea


class DropsEditorTest(unittest.TestCase):
    def test_native_spawn_groups_deduplicate_mobs_and_keep_area_numbers(self):
        server_map = SimpleNamespace(monsters=(
            MonsterArea((), ((9, 3), (9, 2), (0, 1), (10, 0), (11, 1))),
            MonsterArea((), ((99, 0),)),
            MonsterArea((), ((9, 1), (20, 2))),
        ))
        self.assertEqual(spawn_groups(server_map), ((1, {9, 11}), (3, {9, 20})))

    def test_group_distinguishes_mixed_and_duplicate_slots(self):
        baseline = {
            9: {1: [(101, 6)], 2: [(8, 3), (9, 4)], 8: [(23, 5)]},
            11: {1: [(102, 6)], 8: [(23, 5)]},
        }
        rows, mixed = selection_slots([9, 11], baseline, {})
        self.assertEqual(mixed, {1})
        self.assertEqual(rows[2], [(8, 3), (9, 4)])
        self.assertEqual(rows[8], [(23, 5)])
        rows, mixed = selection_slots([9, 11], baseline, {11: {1: (101, 6)}})
        self.assertFalse(mixed)
        self.assertEqual(rows[1], [(101, 6)])
