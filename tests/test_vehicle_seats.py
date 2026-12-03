from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from gx_items.install import replace_file
from gx_items.mon_catalog import MonCatalog
from gx_items.vehicle_seats import Seats, VehicleBones, save_vehicle_tables, vehicle_race
from test_mon_catalog import mon_bytes


class VehicleSeatsTests(unittest.TestCase):
    def test_updates_only_selected_race_and_preserves_other_lines(self):
        original = b"; comment\r\n[Human]\r\n 1 = 25, 27\r\n\r\n[Elf]\r\n0=20\r\n"
        bones = VehicleBones(original)
        self.assertEqual(bones.encode(bones.values), original)
        self.assertEqual(vehicle_race(Path("VEHICLE_Vi_01.MON")), "Vail")
        self.assertEqual(bones.values["Elf", 0], Seats(20))
        after = bones.encode({**bones.values, ("Human", 1): Seats(24), ("Human", 2): Seats(28, 29)})
        self.assertEqual(after, original.replace(b" 1 = 25, 27\r\n", b"2=28,29\r\n1=24,-1\r\n"))
        with self.assertRaisesRegex(ValueError, "different"):
            Seats(2, 2).validate(3)
        with self.assertRaisesRegex(ValueError, "range"):
            Seats(3).validate(3)

    def test_saves_both_tables_and_rolls_back_a_second_write_failure(self):
        raw = mon_bytes(b"MO2")
        catalog = MonCatalog(raw)
        records = (replace(catalog.records[0], name=b"Mount"),)
        original = b"[Human]\n0=25,-1\n"
        bones = VehicleBones(original)
        seats = {("Human", 0): Seats(5, 12)}
        with TemporaryDirectory() as temp:
            root = Path(temp)
            mon, ini = root / "Vehicle_Hu_01.MON", root / "bones.ini"
            mon.write_bytes(raw)
            ini.write_bytes(original)

            def fail_once(path, contents, **flags):
                if path == ini and contents != original:
                    raise OSError("Simulated write failure.")
                return replace_file(path, contents, **flags)

            with patch("gx_items.vehicle_seats.replace_file", side_effect=fail_once):
                with self.assertRaisesRegex(ValueError, "Simulated write failure"):
                    save_vehicle_tables(mon, catalog, records, b"MO2", ini, bones, seats, root / "backups")
            self.assertEqual(mon.read_bytes(), raw)
            self.assertEqual(ini.read_bytes(), original)
            saved, backup = save_vehicle_tables(mon, catalog, records, b"MO2", ini, bones, seats, root / "backups")
            self.assertEqual(saved.records, records)
            self.assertEqual(VehicleBones(ini.read_bytes()).values, seats)
            self.assertEqual((backup / mon.name).read_bytes(), raw)
            self.assertEqual((backup / ini.name).read_bytes(), original)
            with self.assertRaisesRegex(ValueError, "changed on disk"):
                save_vehicle_tables(mon, saved, records, b"MO2", ini, bones, seats, root / "backups")
