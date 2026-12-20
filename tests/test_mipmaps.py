import struct
import tempfile
import unittest
from pathlib import Path

import numpy as np

from gx_items import mipmaps


def build(kind, size=16, levels=1):
    pixels = np.zeros((size, size, 4), np.uint8)
    pixels[..., 0] = np.arange(size)[None, :] * 16
    pixels[..., 1] = np.arange(size)[:, None] * 16
    pixels[..., 3] = 255
    header = bytearray(128)
    header[:4] = b"DDS "
    struct.pack_into("<IIIIII", header, 4, 124, 0x1007 | (0x20000 if levels > 1 else 0), size, size, 0, 0)
    struct.pack_into("<I", header, 28, levels)
    struct.pack_into("<I", header, 76, 32)
    if kind == "raw":
        struct.pack_into("<II", header, 80, 0x41, 0)
        struct.pack_into("<IIIII", header, 88, 32, 0xFF0000, 0xFF00, 0xFF, 0xFF000000)
        data = pixels[..., [2, 1, 0, 3]].tobytes()
    else:
        struct.pack_into("<I", header, 80, 4)
        header[84:88] = {"dxt1": b"DXT1", "dxt3": b"DXT3", "dxt5": b"DXT5"}[kind]
        data = mipmaps.encode(kind, pixels)
    struct.pack_into("<I", header, 108, 0x1000)
    return bytes(header) + data


class MipmapTests(unittest.TestCase):
    def test_complete_each_format(self):
        for kind in ("dxt1", "dxt3", "dxt5", "raw"):
            with self.subTest(kind):
                raw = build(kind)
                fixed = mipmaps.complete(raw)
                layout = mipmaps.read_layout(fixed)
                self.assertEqual((layout.declared, layout.expected), (5, 5))
                self.assertEqual(len(fixed), 128 + sum(layout.level_size(i) for i in range(5)))
                self.assertEqual(fixed[128:128 + len(raw) - 128], raw[128:])
                self.assertEqual(mipmaps.complete(fixed), fixed)

    def test_scan_and_apply_keep_a_backup(self):
        with tempfile.TemporaryDirectory() as folder:
            data, backups = Path(folder) / "data", Path(folder) / "backups"
            (data / "Monster" / "DDS").mkdir(parents=True)
            (data / "Interface").mkdir()
            (data / "Effect").mkdir()
            (data / "world" / "dungeon").mkdir(parents=True)
            raw = build("dxt3")
            (data / "Monster/DDS/a.dds").write_bytes(raw)
            (data / "Monster/DDS/b.dds").write_bytes(mipmaps.complete(raw))
            (data / "Interface/c.dds").write_bytes(raw)
            (data / "Effect/d.dds").write_bytes(raw)
            (data / "world/dungeon/e.dds").write_bytes(mipmaps.complete(raw))
            missing, skipped, checked = mipmaps.scan(data)
            self.assertEqual((missing, skipped, checked), ([("Monster/DDS/a.dds", 4, 64 + 16 + 16 + 16)], [], 3))
            backup = mipmaps.apply(data, ["Monster/DDS/a.dds"], backups)
            self.assertEqual((backup / "Monster/DDS/a.dds").read_bytes(), raw)
            self.assertEqual(mipmaps.scan(data)[0], [])


if __name__ == "__main__":
    unittest.main()
