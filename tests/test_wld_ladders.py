from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from gx_items.svmap import ServerMap
from gx_items.wld import I32, WorldLayout
from gx_items.wld_ladders import ladder_base, ladder_points, with_ladders
from gx_items.wld_objects import add_objects
from gx_items.wld_portals import ServerLayoutPair
from gx_items.world_assets import WORLD_VERTEX, WorldPart


def part(low, high):
    vertices = np.zeros(2, dtype=WORLD_VERTEX)
    vertices["position"] = (low, high)
    return (WorldPart("t.tga", vertices.reshape(1, 2), np.zeros((0, 3), "<u2")),)


# Model extents by file name: a ladder, a wide wall panel and a short step.
MODELS = {"Ladder.SMOD": ((-.5, 0, -.1), (.5, 10, .1)),
          "Panel.SMOD": ((-6, 0, -.1), (6, 5, .1)),
          "Step.SMOD": ((-.5, 0, -.1), (.5, 1, .1))}


def read(name):
    return name


class LadderPointsTest(TestCase):
    def setUp(self):
        patcher = patch("gx_items.wld_ladders.read_smod", lambda name: part(*MODELS[Path(name).name]))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_only_tall_narrow_models_are_ladders_and_the_base_follows_the_placement(self):
        layout = WorldLayout.new(b"FLD", 64)
        layout = add_objects(layout, "Objects", "Ladder.SMOD", ((10, 3, 20),))
        layout = add_objects(layout, "Objects", "Panel.SMOD", ((1, 1, 1),))
        layout = add_objects(layout, "Objects", "Step.SMOD", ((2, 2, 2),))
        layout = add_objects(layout, "Objects", "Ladder.SMOD", ((30, 4, 40),), (90,))
        points = ladder_points(layout, read)
        self.assertEqual(len(points), 2)
        self.assertEqual(points[0], (10, 3, 20))
        self.assertAlmostEqual(points[1][0], 30, places=4)
        self.assertEqual((points[1][1], points[1][2]), (4, 40))

    def test_rule_matches_the_client_thresholds(self):
        up, forward = (0, 1, 0), (0, 0, 1)
        self.assertIsNone(ladder_base((0, 0, 0), forward, up, (0, 0, 0), (1, 1.9, 1)))
        self.assertIsNone(ladder_base((0, 0, 0), forward, up, (0, 0, 0), (3, 2.5, 1)))
        self.assertIsNone(ladder_base((0, 0, 0), (0, 1, 0), (0, 0, 1), (0, 0, 0), (1, 5, 1)))
        self.assertEqual(ladder_base((1, 2, 3), forward, up, (-1, 0, -1), (1, 5, 1)), (1, 2, 3))


class LinkedSvmapTest(TestCase):
    def setUp(self):
        patcher = patch("gx_items.wld_ladders.read_smod", lambda name: part(*MODELS[Path(name).name]))
        patcher.start()
        self.addCleanup(patcher.stop)
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.svmap = Path(folder.name) / "7.svmap"
        self.svmap.write_bytes(I32.pack(8) + bytes(8) + I32.pack(4) + I32.pack(1) + bytes(12) + bytes(20) + b"tail")
        self.pair = ServerLayoutPair(self.svmap.resolve())

    def test_every_object_edit_rewrites_the_svmap_ladder_list(self):
        layout = WorldLayout.new(b"FLD", 64)
        layout = with_ladders(add_objects(layout, "Objects", "Ladder.SMOD", ((10, 3, 20), (11, 4, 21))),
                              self.pair, read)
        path, _, raw = layout.server_edit
        self.assertEqual(path, self.pair.path)
        server = ServerMap.read(raw)
        self.assertEqual(server.ladders, ((10, 3, 20), (11, 4, 21)))
        self.assertEqual((server.size, server.cell_size, server.tail), (8, 4, b"tail"))
        removed = with_ladders(layout.remove_record(layout.sections["Objects instances"], 0), self.pair, read)
        self.assertEqual(ServerMap.read(removed.server_edit[2]).ladders, ((11, 4, 21),))
        unchanged = with_ladders(removed, self.pair, read)
        self.assertIs(unchanged, removed)
