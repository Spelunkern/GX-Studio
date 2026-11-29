from unittest import TestCase

from gx_items.svmap import NPC
from gx_items.wld import WorldLayout
from gx_items.wld_actors import sync_npc


class WorldActorPairTest(TestCase):
    def test_npc_sync_preserves_unrelated_records_and_patrols(self):
        layout = WorldLayout.new(b"DUN")
        near = NPC(1, 30, ((10, 2, 10, .5), (11, 3, 12, .8)))
        far = NPC(1, 30, ((90, 2, 90, .2),))
        moved = NPC(2, 42, ((30, 5, 40, .25), (33, 5, 43, .5)))
        layout = sync_npc(layout, None, near)
        layout = sync_npc(layout, None, far)
        layout = sync_npc(layout, near, moved)
        self.assertEqual(layout.record(layout.sections["NPC placements"], 0), (2, 42, 30, 5, 40, .25))
        self.assertEqual(layout.record(layout.sections["NPC patrol"], 0), (33, 5, 43))
        removed = sync_npc(layout, moved, None)
        self.assertEqual(removed.sections["NPC placements"].count, 1)
        self.assertEqual(removed.record(removed.sections["NPC placements"], 0)[:5], (1, 30, 90, 2, 90))
        self.assertEqual(removed.sections["NPC patrol"].count, 0)

    def test_duplicate_client_placements_are_not_guessed(self):
        npc = NPC(1, 30, ((20, 2, 20, 0),))
        layout = WorldLayout.new(b"FLD", 64)
        layout = sync_npc(sync_npc(layout, None, npc), None, npc)
        with self.assertRaisesRegex(ValueError, "Several WLD NPC"):
            sync_npc(layout, npc, None)
