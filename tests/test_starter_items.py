from contextlib import closing
from pathlib import Path
from sqlite3 import connect
from tempfile import TemporaryDirectory
from unittest import TestCase

from gx_items import starter_items as si

SCHEMA = """CREATE TABLE "PS_GameDefs_BaseItemsDefs" ("RowID" INTEGER NOT NULL DEFAULT 0,"Family" INTEGER NOT NULL,
"Job" INTEGER NOT NULL,"ItemID" INTEGER NOT NULL,"Type" INTEGER NOT NULL,"TypeID" INTEGER NOT NULL,
"Count" INTEGER NOT NULL,"Bag" INTEGER,"Slot" INTEGER,"Gem1" INTEGER NOT NULL DEFAULT 0,
"Gem2" INTEGER NOT NULL DEFAULT 0,"Gem3" INTEGER NOT NULL DEFAULT 0,"Gem4" INTEGER NOT NULL DEFAULT 0,
"Gem5" INTEGER NOT NULL DEFAULT 0,"Gem6" INTEGER NOT NULL DEFAULT 0,"Craftname" TEXT COLLATE NOCASE);
CREATE TRIGGER "PS_GameDefs_BaseItemsDefs_identity" AFTER INSERT ON "PS_GameDefs_BaseItemsDefs" WHEN NEW."RowID"=0 BEGIN UPDATE "PS_GameDefs_BaseItemsDefs" SET "RowID"=(SELECT COALESCE(MAX("RowID"),0)+1 FROM "PS_GameDefs_BaseItemsDefs" WHERE _rowid_<>NEW._rowid_) WHERE _rowid_=NEW._rowid_; END;"""

SWORD = {"Slot": 2, "Server": 3, "ReqWis": 10}
CATALOG = {
    1001: SWORD, 1002: {"Slot": 2}, 16001: {"Slot": 1, "Server": 2, "ReqWis": 20}, 25001: {},
    30001: {"Slot": 1, "Reqlevel": 1}, 30002: {"Slot": 1, "Reqlevel": 1}, 30003: {"Slot": 1, "Reqlevel": 1},
    30010: {"Slot": 1, "Attackfighter": 1},
}


class StarterRulesTest(TestCase):
    def test_gems_keep_only_what_links(self):
        row = si.StarterRow(0, 0, 1, 1, gems=(1, 10, 1, 2, 99, 3))
        self.assertEqual(si.normalize(row, CATALOG).gems, (1, 0, 0, 2, 0, 0))

    def test_craft_is_clamped_per_section(self):
        item = CATALOG[1001]
        check = lambda kind, it, craft: si.valid_craft(kind, it, craft, 15, 10)
        self.assertEqual(check(1, item, "05000007000000000012"), "05000007000000000012")
        self.assertEqual(check(1, item, "11000007000000000012"), "00000007000000000012")
        self.assertEqual(check(1, item, "00000000000010000000"), "")
        self.assertEqual(check(1, item, "01020304000000000000"), "01020300000000000000")
        self.assertEqual(check(1, item, "05000000000000000016"), "05000000000000000000")
        armor = CATALOG[16001]
        self.assertEqual(check(16, armor, "00000000000000000008"), "00000000000000000008")
        self.assertEqual(check(16, armor, "00000000000000000011"), "")
        self.assertEqual(check(16, armor, "00000000000000000058"), "")  # the old 50-based value
        self.assertEqual(check(1, CATALOG[1002], "05000000000000000005"), "")
        self.assertEqual(check(1, item, "5"), "")

    def test_limits_describe_the_controls(self):
        limits = si.craft_limits(1, SWORD, 15, 10)
        self.assertEqual((limits.maximum, limits.stats, limits.distinct, limits.enchant_low, limits.enchant_high),
                         (10, 6, 3, 1, 15))
        self.assertEqual(si.craft_limits(16, CATALOG[16001], 15, 10).enchant_high, 10)
        self.assertFalse(si.craft_limits(1, CATALOG[1002], 15, 10).recreatable)

    def test_stacks_carry_no_identity(self):
        row = si.StarterRow(0, 0, 1, 1, count=3, gems=(1,) * 6, craft="05000000000000000005")
        out = si.normalize(row, CATALOG)
        self.assertEqual((out.gems, out.craft), ((0,) * 6, ""))

    def test_slot_rules(self):
        self.assertEqual(si.slot_failure(16, 0, {}), "")
        self.assertEqual(si.slot_failure(42, 13, {}), "")
        self.assertNotEqual(si.slot_failure(1, 0, {}), "")
        self.assertNotEqual(si.slot_failure(16, 14, {}), "")
        self.assertNotEqual(si.slot_failure(2, 5, {6: 19}), "")  # two-handed with a shield
        self.assertEqual(si.slot_failure(1, 5, {6: 19}), "")

    def test_placement_problems_flag_taken_and_unfit_rows(self):
        rows = [si.StarterRow(0, 0, 25, 1, bag=1, slot=0), si.StarterRow(0, 0, 25, 1, bag=1, slot=0),
                si.StarterRow(0, 0, 1, 1, bag=0, slot=0), si.StarterRow(0, 0, 16, 1, bag=0, slot=0)]
        self.assertEqual(set(si.placement_problems(rows)), {1, 2})

    def test_caps_come_from_the_ini(self):
        with TemporaryDirectory() as folder:
            (Path(folder) / "ItemEnchant.ini").write_text("[Enchant]\nMaxLevel=12\nDefenseMaxLevel=7\n")
            self.assertEqual(si.enchant_caps(folder), (12, 7))
        self.assertEqual(si.enchant_caps(None), (20, 20))


class StarterDatabaseTest(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "rapture.sqlite"
        with closing(connect(self.path)) as database, database:
            database.executescript(SCHEMA)
            database.executemany(
                "INSERT INTO PS_GameDefs_BaseItemsDefs(RowID,Family,Job,ItemID,Type,TypeID,Count) VALUES(0,?,?,?,?,?,?)",
                [(0, 0, 1001, 1, 1, 1), (0, 0, 25001, 25, 1, 10), (1, 2, 1001, 1, 1, 1)])

    def test_edits_replace_only_the_changed_combination_and_back_up(self):
        baseline = si.read_starter_rows(self.path)
        self.assertEqual([r.row_id for r in baseline], [1, 2, 3])
        edited = [si.StarterRow(0, 0, 1, 1, bag=0, slot=5, gems=(1, 2, 0, 0, 0, 0), craft="05000000000000000005"),
                  si.StarterRow(0, 0, 16, 1, bag=0, slot=0),
                  *[r for r in baseline if (r.family, r.job) != (0, 0)]]
        folder, rows = si.save_starter_rows(self.path, baseline, edited, self.root / "backups")
        self.assertTrue((folder / "rapture.sqlite").is_file())
        mine = [r for r in rows if (r.family, r.job) == (0, 0)]
        self.assertEqual([(r.type, r.type_id, r.bag, r.slot) for r in mine], [(1, 1, 0, 5), (16, 1, 0, 0)])
        self.assertEqual((mine[0].gems, mine[0].craft), ((1, 2, 0, 0, 0, 0), "05000000000000000005"))
        other = [r for r in rows if (r.family, r.job) == (1, 2)]
        self.assertEqual(other, [r for r in baseline if (r.family, r.job) == (1, 2)])

    def test_changed_database_is_refused(self):
        baseline = si.read_starter_rows(self.path)
        with closing(connect(self.path)) as database, database:
            database.execute("UPDATE PS_GameDefs_BaseItemsDefs SET Count=5 WHERE RowID=2")
        with self.assertRaisesRegex(ValueError, "changed in SQLite"):
            si.save_starter_rows(self.path, baseline, baseline[:1], self.root / "backups")

    def test_old_schema_asks_for_the_server_upgrade(self):
        with closing(connect(self.path)) as database, database:
            database.execute('ALTER TABLE PS_GameDefs_BaseItemsDefs DROP COLUMN "Craftname"')
        with self.assertRaisesRegex(ValueError, "predates"):
            si.read_starter_rows(self.path)
