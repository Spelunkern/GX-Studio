from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from gx_items.world_drops import WorldDrop, WorldDrops


class WorldDropsTest(unittest.TestCase):
    def test_round_trip_and_preserve_ini_metadata(self):
        raw = (
            b'\xef\xbb\xbf; header\r\n/* [Drop_2] */\r\n[Drop_1]\r\n'
            b'Description="rarities; rare // items" ; note\r\n'
            b'Grade=34 // grade note\r\nMinLevel=20\r\nMaxLevel=69\r\nDropChance=0.0001\r\n'
            b'CustomKey=1\r\n\r\n[Other]\r\nValue=2\r\n'
        )
        source = WorldDrops(raw)
        self.assertEqual(source.encode(source.rules), raw)
        desired = {
            1: replace(source.rules[1], grade=5000, chance=".00000001"),
            2: WorldDrop(2, 'Rune "A" \\ special', 5000, 1, 65535, "100"),
        }
        with TemporaryDirectory() as folder:
            path = Path(folder) / "WorldDrops.ini"
            path.write_bytes(raw)
            saved, backup = source.save(path, desired, path.parent / "backups")
            self.assertEqual(saved.rules, desired)
            self.assertEqual(backup.read_bytes(), raw)
            self.assertIn(b"Grade=5000 // grade note\r\n", saved.raw)
            self.assertIn(b"CustomKey=1\r\n\r\n[Other]\r\nValue=2\r\n", saved.raw)
            self.assertTrue(saved.raw.startswith(b"\xef\xbb\xbf"))
            with self.assertRaisesRegex(ValueError, "changed on disk"):
                source.save(path, {}, path.parent / "backups")
            self.assertEqual(WorldDrops(saved.encode({2: desired[2]})).rules, {2: desired[2]})

    def test_validation_matches_world_limits(self):
        rule = WorldDrop(1, "", 1, 1, 10, "0")
        for invalid in (
            replace(rule, grade=0), replace(rule, grade=5001), replace(rule, max_level=65536),
            replace(rule, min_level=11), replace(rule, chance="0.000000001"),
            replace(rule, chance="100.00000001"), replace(rule, chance="1e-8"),
        ):
            with self.subTest(rule=invalid), self.assertRaises(ValueError):
                invalid.values()
