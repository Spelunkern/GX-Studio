from io import BytesIO
from pathlib import Path
from struct import pack_into, unpack_from
from tempfile import TemporaryDirectory
from unittest import TestCase

import numpy as np
from PIL import Image

from gx_items.wld import WorldLayout
from gx_items.wld_draft import WorldDraft, install_world_draft
from gx_items.wld_terrain import MaskSource, encode_mask, mask_directory, sculpt


class TerrainBrushTest(TestCase):
    def test_sculpt_preserves_unused_fan_samples_and_smooths(self):
        base = WorldLayout.new(b"FLD", 64)
        edited = sculpt(base, 16, 16, 13, 2, .4, "Raise")
        self.assertEqual(edited.sample(8, 8), (10100, 0))
        self.assertEqual(edited.sample(9, 8), (10000, 0))
        self.assertEqual(edited.sample(2, 2), (10000, 0))
        smooth = sculpt(edited, 16, 16, 16, 1, .2, "Smooth")
        self.assertLess(smooth.sample(8, 8)[0], edited.sample(8, 8)[0])
        flat = sculpt(smooth, 16, 16, 12, 1, .5, "Flatten", 5)
        self.assertEqual(flat.sample(8, 8)[0], 10250)
        lowered = sculpt(flat, 16, 16, 12, 1, .5, "Lower")
        self.assertEqual(lowered.sample(8, 8)[0], 10200)

    def test_paint_masks_applies_across_sections_and_installs_with_undo_history(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "90.wld"
            base = WorldLayout.new(b"FLD", 1536)
            masks = MaskSource(source, None)
            for i in range(2):
                base = base.add_record(base.sections["Terrain layers"])
                base = base.change(base.sections["Terrain layers"], i, 0, f"layer{i}.dds")
            brush = masks.add_base(base)
            painted = masks.paint(brush, 768, 400, 60, .8, .5, 1)
            self.assertEqual(painted.sample(384, 200)[1], 1)
            self.assertEqual(painted.sample(150, 150)[1], 0)
            for name in ("90_00_A1.dds", "90_01_A1.dds"):
                digest, raw = painted.terrain_masks[name]
                self.assertIsNone(digest)
                self.assertEqual(raw[:4], b"DDS ")
                self.assertEqual(unpack_from("<I", raw, 28)[0], 9)
                image = Image.open(BytesIO(raw))
                self.assertEqual(image.size, (256, 256))
                self.assertEqual(image.getchannel("A").getextrema(), (0, 204))
            draft = WorldDraft(root/"drafts", source, base, True)
            draft.append(painted)
            self.assertEqual(draft.current().terrain_masks, painted.terrain_masks)
            self.assertFalse(draft.move(-1).terrain_masks)
            self.assertEqual(draft.move(1).terrain_masks, painted.terrain_masks)
            installed, backup = install_world_draft(source, base, painted, True, root/"backups", draft)
            self.assertEqual(installed.raw, painted.raw)
            for name, (_, raw) in painted.terrain_masks.items():
                self.assertEqual((mask_directory(source)/name).read_bytes(), raw)
                self.assertEqual((backup/"installed"/"terrain"/name).read_bytes(), raw)
            self.assertTrue((backup/"history.sqlite").is_file())

    def test_uncompressed_mask_channels_match_dds_layout(self):
        rgba = np.array([[[10, 20, 30, 40], [50, 60, 70, 80]]], dtype=np.uint8)
        raw = encode_mask(rgba, 2)
        bgra = bytearray(encode_mask(rgba[:, :, [2, 1, 0, 3]], 2))
        pack_into("<3I", bgra, 92, 0xff0000, 0xff00, 0xff)
        for mask in (raw, bytes(bgra)):
            pixels, mips = MaskSource.decode(mask, 256)
            np.testing.assert_array_equal(pixels, rgba)
            self.assertEqual(mips, 2)
            self.assertTrue(pixels.flags.writeable)

    def test_fast_samples_preserve_low_strength_brush_progress(self):
        base = WorldLayout.new(b"FLD", 64)
        for i in range(2):
            base = base.add_record(base.sections["Terrain layers"])
            base = base.change(base.sections["Terrain layers"], i, 0, f"layer{i}.dds")
        fractions = np.zeros((base.side, base.side), dtype=np.float32)
        raised = base
        for _ in range(20):
            raised = sculpt(raised, 16, 16, 8, .01, .5, "Raise",
                            exposure=.25, fractions=fractions)
        self.assertEqual(raised.sample(8, 8)[0], 10002)

        with TemporaryDirectory() as temporary:
            masks = MaskSource(Path(temporary)/"90.wld", None)
            reference = masks.paint(base, 16, 16, 8, .01, .5, 1)
            edited, fractions = base, {}
            for _ in range(4):
                edited = masks.paint_dabs(edited, ((16, 16),), 8, .01, .5, 1, .25, fractions)
            with Image.open(BytesIO(reference.terrain_masks["90_00_A1.dds"][1])) as expected:
                with Image.open(BytesIO(edited.terrain_masks["90_00_A1.dds"][1])) as actual:
                    self.assertEqual(actual.getchannel("A").tobytes(), expected.getchannel("A").tobytes())

    def test_interrupted_mask_install_is_rolled_back_before_retry(self):
        from json import dumps

        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "91.wld"
            original = WorldLayout.new(b"FLD", 32)
            source.write_bytes(original.raw)
            masks = mask_directory(source)
            masks.mkdir(parents=True)
            name = "91_00_A0.dds"
            (masks / name).write_bytes(b"new mask")
            backup = root / "backups" / "WLD-91-interrupted"
            (backup / "previous" / "terrain").mkdir(parents=True)
            (backup / "installed" / "terrain").mkdir(parents=True)
            (backup / "previous" / source.name).write_bytes(original.raw)
            (backup / "installed" / source.name).write_bytes(original.raw)
            (backup / "previous" / "terrain" / name).write_bytes(b"old mask")
            (backup / "installed" / "terrain" / name).write_bytes(b"new mask")
            (backup / "world-pending.json").write_text(dumps({"source": str(source), "masks": [name]}))
            edited = original.set_sample(0, 0, 12000, 0)
            install_world_draft(source, original, edited, False, backup.parent)
            self.assertEqual((masks / name).read_bytes(), b"old mask")
            self.assertEqual(source.read_bytes(), edited.raw)
            self.assertTrue((backup / "world-rolled-back.json").exists())
