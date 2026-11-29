from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from gx_items.wld import WorldLayout
from gx_items.wld_lightmaps import LightmapStroke
from gx_items.wld_terrain import MaskSource


class LightmapBrushTest(TestCase):
    def test_rgb_brush_spans_sector_seam_and_preserves_untouched_pixels(self):
        with TemporaryDirectory() as folder:
            data = WorldLayout.new(b"FLD", 2048)
            source = MaskSource(Path(folder)/"9.wld", None)
            stroke = LightmapStroke(source, data, (20, 80, 180), 64, 1)
            tiles = stroke.paint(1024, 512, .1)
            self.assertEqual(set(tiles), {"9_00_L.dds", "9_01_L.dds"})
            for name, x in (("9_00_L.dds", 255), ("9_01_L.dds", 0)):
                changed, _ = source.decode(tiles[name][1], 256)
                self.assertEqual(tuple(changed[128, x]), (20, 80, 180, 255))
                self.assertEqual(tuple(changed[0, 0]), (255, 255, 255, 255))
            self.assertFalse(data.terrain_masks)
