from contextlib import closing
from pathlib import Path
from sqlite3 import connect
from struct import pack, pack_into
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from gx_items import seed
from gx_items.catalog import Catalog
from gx_items.consumable_fields import spell_group_label
from gx_items.fields import FIELDS_BY_NAME
from gx_items.gx_connection import connect_gx, detect_server_data, read_catalog, update_item
from gx_items.lapis_fields import choices_for_lapis
from gx_items.npc_skills import NPCSkill, read_npc_skills, skill_icon_location
from gx_items.workspace import COLUMNS, Workspace, quote


def string(raw: bytes) -> bytes:
    return pack("<I", len(raw)) + raw


def fixture() -> bytes:
    body = bytearray(81)
    body[:4] = bytes((1, 1, 4, 2))
    return pack("<II", 1, 1) + string(b"Test") + string(b"") + body


def setup_database(path: Path):
    with closing(connect(path)) as database, database:
        columns = ", ".join(map(quote, COLUMNS))
        database.execute(f'CREATE TABLE PS_GameDefs_Items (ItemID, Type, TypeID, {columns})')
        database.execute(
            "INSERT INTO PS_GameDefs_Items (ItemID, Type, TypeID, ItemName, Count) "
            "VALUES (1001, 1, 1, 'Test', 1)"
        )


class ItemCatalogTest(unittest.TestCase):
    def test_consumable_spell_groups_use_seconds_and_preserve_legacy_codes(self):
        self.assertEqual(spell_group_label(11), "11 · 2 s")
        self.assertEqual(spell_group_label(10), "10 · 600 s")
        self.assertEqual(spell_group_label(7), "7 · 0 s")

    def test_npc_skill_preview_uses_rank_one_and_keeps_atlas_coordinates(self):
        record = bytearray(116)
        record[0], record[21], record[54], record[55] = 1, 3, 1, 8
        pack_into("<H", record, 1, 1017)
        skill = string(b"  Faint  ") + string(b"Stuns targets.") + record
        padding = (string(b"") + string(b"") + bytes(116)) * 8
        raw = pack("<I", 1) + skill + padding
        self.assertEqual(read_npc_skills(raw), {1: NPCSkill("Faint", "Stuns targets.", 1017, 3, 1, 8)})
        self.assertEqual(skill_icon_location(1017), ("icon_skill2_dds.png", 1, 0))
        self.assertIsNone(skill_icon_location(0))
        with self.assertRaises(ValueError):
            read_npc_skills(raw[:-1])

    def test_lapis_cost_tiers_use_gx_base_percent_and_native_price_codes(self):
        lapis = dict(choices_for_lapis(30, "ReqIg"))
        self.assertEqual(tuple(lapis), (*range(30, 41), *range(96, 101)))
        self.assertEqual(lapis[30], "49% · 1,000 gold")
        self.assertEqual(lapis[33], "25% · 22,965 gold")
        self.assertEqual(lapis[96], "1% · 2,500,000 gold")
        lapisia = dict(choices_for_lapis(95, "ReqIg"))
        self.assertEqual(lapisia[96], "2,500,000 gold")

    def test_lapisia_editors_write_native_success_code(self):
        from PySide6.QtWidgets import QApplication, QWidget
        from gx_items.gx_connection import SQL_FIELDS
        from gx_items.item_view import ItemDialog, ItemIcons, ItemModel
        from gx_items.sqlite_view import SQLiteItemDialog

        app = QApplication.instance() or QApplication([])
        parent = QWidget()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "Item.SData"
            native = bytearray(fixture()[-81:])
            native[0] = 95
            native[35] = 9
            source.write_bytes(pack("<I", 95) + bytes(4 * 94) + pack("<I", 1)
                               + string(b"Lapisia") + string(b"") + native)
            workspace = Workspace(source)
            item = workspace.catalog.items[95001]
            model = ItemModel(workspace, {}, ItemIcons(root), parent)
            dialog = ItemDialog(parent, model, item)
            success = dialog.controls["Special"]
            self.assertEqual(success.currentData(), 9)
            self.assertEqual(success.itemText(success.findData(71)), "Guaranteed 100% (71)")
            success.setCurrentIndex(success.findData(71))
            dialog.accept()
            self.assertEqual(dialog.result_edits, {"Special": 71})
            saved = Catalog(workspace.catalog.encode({95001: dialog.result_edits}))
            self.assertEqual(saved.value(saved.items[95001], FIELDS_BY_NAME["Special"]), 71)

        record = dict.fromkeys(SQL_FIELDS)
        record["Special"] = 71
        dialog = SQLiteItemDialog(parent, 95001, record, editable=True)
        success = dialog.lapisia_success
        self.assertEqual(success.currentData(), 71)
        success.setCurrentIndex(success.findData(0))
        dialog.accept()
        self.assertEqual(dialog.changes, {"Special": 0})
        app.processEvents()

    def test_compatible_seed_envelope(self):
        original = fixture()
        encrypted = seed.encode_like(seed.SIGNATURE.ljust(64, b"\0"), original)
        # Cross-checked against GX's Go SEED implementation.
        self.assertEqual(encrypted[64:80].hex(), "2ea483e137e5f20d66af8c069b005998")
        catalog = Catalog(encrypted)
        self.assertEqual(catalog.encode({}), encrypted)
        edited = Catalog(catalog.encode({1001: {"Name": "Lâmina GX"}}))
        self.assertTrue(edited.encrypted)
        self.assertEqual(edited.value(edited.items[1001], FIELDS_BY_NAME["Name"]), "Lâmina GX")
        self.assertEqual(edited.encode({1001: {"Name": "Test"}}), encrypted)

    def test_patch_preserves_untouched_record_bytes(self):
        raw = fixture()
        first = raw[8:]
        reserved = string(b"") + string(b"") + bytes(81)
        original = pack("<II", 1, 2) + first + reserved
        output = Catalog(original).encode({1001: {"Icon": 23}})
        icon = 8 + 4 + 4 + 4 + 3
        self.assertEqual(output, original[:icon] + bytes((23,)) + original[icon + 1:])

    def test_all_items_includes_identified_empty_records_and_uncategorized_families(self):
        from types import SimpleNamespace

        from PySide6.QtCore import QPersistentModelIndex, Qt
        from PySide6.QtWidgets import QApplication, QWidget
        from gx_items.item_view import ItemIcons, ItemModel, PAGES

        app = QApplication.instance() or QApplication([])
        parent = QWidget()

        def record(family, type_id, name=b"", level=0):
            body = bytearray(81)
            body[:2] = bytes((family, type_id))
            pack_into("<H", body, 4, level)
            body[6] = 2 if level else 0
            return string(name) + string(b"") + body

        padding = string(b"") * 2 + bytes(81)
        raw = (pack("<II", 26, 3) + record(1, 2) + record(1, 1, b"Sword", 1) + padding
               + pack("<I", 0) * 24 + pack("<I", 1) + record(26, 1, b"???"))
        model = ItemModel(SimpleNamespace(catalog=Catalog(raw)), {}, ItemIcons(Path(".")), parent)
        self.assertEqual(PAGES[-1][0], "All Items")
        model.set_page(len(PAGES) - 1, "", False)

        def ids():
            return [model.item(model.index(row, 0)).item_id for row in range(model.rowCount())]

        self.assertEqual(ids(), [1001, 1002, 26001])
        selected = QPersistentModelIndex(model.index(0, 0))
        model.sort(0, Qt.SortOrder.DescendingOrder)
        self.assertEqual(ids(), [26001, 1002, 1001])
        self.assertEqual(selected.row(), 2)
        model.sort(2, Qt.SortOrder.AscendingOrder)
        self.assertEqual(ids(), [1002, 26001, 1001])
        model.set_filter("1/2", False)
        self.assertEqual(ids(), [1002])
        model.set_page(next(i for i, page in enumerate(PAGES) if page[0] == "Light Weapons"), "", False)
        self.assertEqual(ids(), [1001])
        model.edits[1001] = {"MinLevel": 0}
        model.refresh(model.workspace.catalog.items[1001])
        self.assertEqual(ids(), [])
        model.set_filter("", True)
        self.assertEqual(ids(), [1002, 1001])
        app.processEvents()

    def test_consumable_editor_displays_resolved_skill_without_changing_native_range(self):
        from PySide6.QtWidgets import QApplication, QWidget
        from gx_items.item_view import ItemDialog, ItemIcons, ItemModel

        app = QApplication.instance() or QApplication([])
        parent = QWidget()
        body = bytearray(81)
        body[:2] = bytes((44, 102))
        body[32:34] = bytes((21, 1))
        raw = pack("<I", 44) + pack("<I", 0) * 43 + pack("<I", 1) + string(b"Potion") + string(b"") + body
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "Item.SData"
            path.write_bytes(raw)
            workspace = Workspace(path)
            item = workspace.catalog.items[44102]
            model = ItemModel(workspace, {}, ItemIcons(root), parent)
            self.assertEqual(model.display_value(item, "SkillID"), 277)
            self.assertEqual(model.value(item, "Range"), 21)
            dialog = ItemDialog(parent, model, item)
            self.assertEqual(dialog.controls["Range"].text(), "277")
            dialog.controls["Name"].setText("Continual Healing Potion")
            dialog.accept()
            self.assertEqual(dialog.result_edits, {"Name": "Continual Healing Potion"})
            self.assertEqual(workspace.catalog.value(item, FIELDS_BY_NAME["Range"]), 21)
            app.processEvents()

    def test_utf8_edit_preserves_untouched_legacy_text(self):
        legacy_name = b"Espada \xf1\0"
        original = pack("<II", 1, 1) + string(legacy_name) + string(b"") + fixture()[-81:]
        catalog = Catalog(original)
        self.assertEqual(catalog.value(catalog.items[1001], FIELDS_BY_NAME["Name"]), "Espada ñ")
        self.assertEqual(catalog.encode({}), original)
        description = "Descripción · 日本語 · ⚔️"
        output = catalog.encode({1001: {"Description": description}})
        reopened = Catalog(output)
        self.assertIn(string(legacy_name), output)
        self.assertIn(string(description.encode("utf-8")), output)
        self.assertEqual(reopened.value(reopened.items[1001], FIELDS_BY_NAME["Description"]), description)
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            catalog.encode({1001: {"Name": "Invalid \ud800"}})

    def test_export_copies_committed_wal_and_updates_only_mapped_changes(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            item_file = root / "Item.SData"
            item_file.write_bytes(fixture())
            sqlite = root / "source.sqlite"
            setup_database(sqlite)
            with closing(connect(sqlite)) as writer:
                writer.execute("PRAGMA journal_mode=WAL")
                with writer:
                    writer.execute("CREATE TABLE example (value TEXT)")
                    writer.execute("INSERT INTO example VALUES ('committed in WAL')")
                source = Workspace(item_file, sqlite)
                result = source.export(root, {1001: {"Name": "Espada", "Count": 3, "Icon": 7}})
                output = Workspace(result / "data/Item/Item.SData", result / "rapture.sqlite")
                self.assertEqual(output.sql_rows[1001]["ItemName"], "Espada")
                self.assertEqual(output.sql_rows[1001]["Count"], 255)
                with closing(connect(result / "rapture.sqlite")) as copy:
                    self.assertEqual(copy.execute("SELECT value FROM example").fetchone(), ("committed in WAL",))
                self.assertEqual(writer.execute("SELECT ItemName FROM PS_GameDefs_Items").fetchone(), ("Test",))
                self.assertEqual(item_file.read_bytes(), fixture())

    def test_stale_sqlite_leaves_no_partial_export(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            item_file = root / "Item.SData"
            item_file.write_bytes(fixture())
            sqlite = root / "source.sqlite"
            setup_database(sqlite)
            source = Workspace(item_file, sqlite)
            with closing(connect(sqlite)) as writer, writer:
                writer.execute("UPDATE PS_GameDefs_Items SET ItemName = 'Changed elsewhere'")
            with self.assertRaisesRegex(ValueError, "SQLite changed"):
                source.export(root, {1001: {"Name": "Draft"}})
            self.assertEqual(set(root.iterdir()), {item_file, sqlite})

    def test_detected_database_and_ambiguous_installations(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "runtime.sqlite"
            setup_database(path)
            with patch("gx_items.gx_connection.running_databases",
                       return_value={path: {"gx_world", "gx_login"}}):
                status = connect_gx()
                self.assertTrue(status.editable)
                self.assertEqual(status.path, path.resolve())
            with patch("gx_items.gx_connection.running_databases",
                       return_value={path: {"gx_world"}, path.with_suffix(".db"): {"gx_login"}}):
                self.assertEqual(connect_gx().status, "Select database")

    def test_selected_server_uses_its_configured_runtime_and_never_its_seed(self):
        with TemporaryDirectory() as directory:
            server = Path(directory).resolve() / "GX Server"
            game = server / "datos ñ" / "game"
            game.mkdir(parents=True)
            (server / ".local").mkdir()
            (server / ".local" / "runtime.env").write_text(
                "RAPTURE_DATA_DIR=datos ñ\nRAPTURE_DB_PATH=runtime/active.sqlite\n", encoding="utf-8",
            )
            database = server / "runtime" / "active.sqlite"
            database.parent.mkdir()
            seed_database = game.parent / "rapture.sqlite"
            setup_database(seed_database)
            with patch("gx_items.gx_connection.running_databases", return_value={}) as detected, \
                    patch("gx_items.gx_connection.gx_processes", return_value=()):
                self.assertEqual(connect_gx(server_folder=server).status, "Disconnected")
                detected.assert_called_with(game.parent)
                setup_database(database)
                self.assertEqual(connect_gx(server_folder=server).path, database)
                self.assertEqual(detect_server_data(database), game.parent)
                self.assertEqual(connect_gx(seed_database, server).path, seed_database)

    def test_direct_sql_update_rejects_stale_edits(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "runtime.sqlite"
            setup_database(path)
            before = read_catalog(path)[1001]
            name = "Espada ñ 日本語 ⚔️"
            backups = path.parent / "backups"
            backup = update_item(path, 1001, before, {"ItemName": name, "Range": 300}, backups=backups)
            self.assertEqual(read_catalog(backup / "rapture.sqlite")[1001], before)
            with self.assertRaisesRegex(ValueError, "changed in SQLite"):
                update_item(path, 1001, before, {"ItemName": "Stale", "Count": 42}, backups=backups)
            self.assertEqual(list(backups.iterdir()), [backup])
            after = read_catalog(path)[1001]
            self.assertEqual((after["ItemName"], after["Range"], after["Count"]), (name, 300, 1))


class CashSectionTests(unittest.TestCase):
    def test_costumes_and_pets_sections_accept_any_product(self):
        from gx_items.cash_catalog import BAGS, EMPTY_BUNDLE, Product, validate_products
        self.assertEqual(BAGS[5:], ("Costumes", "Pets"))
        bundle = ((100001, 1),) + EMPTY_BUNDLE[1:]
        for bag in (5, 6):
            validate_products((Product(1, bag, 0, 10, bundle, "Any", "ANY", ""),), for_database=True)
        with self.assertRaises(ValueError):
            validate_products((Product(1, 7, 0, 10, bundle, "Any", "ANY", ""),))


class NullifyItemTests(unittest.TestCase):
    def test_nullified_item_matches_a_native_placeholder(self):
        from gx_items.fields import placeholder_values
        from gx_items.install import item_rows
        source = bytearray(fixture())
        # A real item: requirements, combat, prices and stack set.
        body_at = len(source) - 81
        pack_into("<H", source, body_at + 28, 7)
        source[body_at + 35], source[body_at + 80] = 17, 255
        pack_into("<I", source, body_at + 67, 5000)
        catalog = Catalog(Catalog(bytes(source)).encode({1001: placeholder_values()}))
        item = catalog.items[1001]
        value = lambda name: catalog.value(item, FIELDS_BY_NAME[name])
        self.assertEqual((value("Name"), value("Description"), value("Icon")), ("???177", "???", 1))
        self.assertEqual((value("Type2"), value("Type3"), value("Count")), (100, 100, 255))
        for name in ("Special", "ReqVG", "BuyPrice", "Model", "MinLevel"):
            self.assertEqual(value(name), 0, name)
        from gx_items.fields import FIELDS
        row = dict(zip(("Type", "TypeID", *(f.column for f in FIELDS if f.column)), item_rows(catalog)[1001]))
        self.assertEqual((row["ItemName"], row["Count"]), ("???177", 255))
        self.assertTrue(all(v == 0 for k, v in row.items() if k not in ("ItemName", "Count", "Type", "TypeID")))


class EmptyGradeTests(unittest.TestCase):
    def test_empty_grade_clears_filtered_items_and_preserves_other_edits(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication, QMessageBox

        from gx_items.app import Window
        from gx_items.item_view import PAGES

        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, database = root / "Item.SData", root / "rapture.sqlite"
            setup_database(database)
            names = ("Visible", "?Hidden", "Other grade", "Pending")
            grades = (12, 12, 8, 0)
            raw = pack("<II", 1, len(names))
            with closing(connect(database)) as db, db:
                db.execute('DELETE FROM "PS_GameDefs_Items"')
                for index, (name, grade) in enumerate(zip(names, grades), 1):
                    body = bytearray(fixture()[-81:])
                    body[1] = index
                    pack_into("<H", body, FIELDS_BY_NAME["MinLevel"].offset, 1)
                    pack_into("<H", body, FIELDS_BY_NAME["Grade"].offset, grade)
                    raw += string(name.encode()) + string(b"") + body
                    db.execute("INSERT INTO PS_GameDefs_Items (ItemID, Type, TypeID, ItemName, Grade) "
                               "VALUES (?, 1, ?, ?, ?)", (1000 + index, index, name, grade))
            source.write_bytes(raw)
            settings = QSettings(str(root / "studio.ini"), QSettings.Format.IniFormat)
            window = Window(settings=settings, legacy=True)
            self.addCleanup(window.close)
            editor = window.item_window
            workspace = Workspace(source, database)
            editor.load_workspace(workspace)
            self.addCleanup(editor.edits.clear)
            editor.edits[1001] = {"Name": "Visible edited"}
            editor.edits[1004] = {"Grade": 12}
            editor.search.setText("visible")
            editor.tabs.setCurrentIndex(next(i for i, page in enumerate(PAGES) if page[0] == "Grades"))
            grade_model = editor.grade_model
            self.assertEqual(grade_model.grades, [12])
            self.assertEqual(len(grade_model.groups[12]), 1)
            root_index = grade_model.index(0, 0)
            self.assertIsNone(grade_model.grade(root_index))
            self.assertEqual(grade_model.grade(grade_model.index(0, 0, root_index)), 12)

            with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel):
                editor.empty_grade(12)
            self.assertEqual(editor.edits, {1001: {"Name": "Visible edited"}, 1004: {"Grade": 12}})

            with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes) as confirm:
                editor.empty_grade(12)
            self.assertIn("all 3 items", confirm.call_args.args[2])
            self.assertEqual(editor.edits, {1001: {"Name": "Visible edited", "Grade": 0}, 1002: {"Grade": 0}})
            self.assertEqual(grade_model.grades, [])
            self.assertEqual(source.read_bytes(), raw)
            with closing(connect(database)) as db:
                self.assertEqual(db.execute("SELECT Grade FROM PS_GameDefs_Items ORDER BY ItemID").fetchall(),
                                 [(12,), (12,), (8,), (0,)])
            export = workspace.export(root, editor.edits)
            catalog = Catalog.open(export / "data/Item/Item.SData")
            self.assertEqual([catalog.value(item, FIELDS_BY_NAME["Grade"]) for item in catalog.items.values()],
                             [0, 0, 8, 0])
            with closing(connect(export / "rapture.sqlite")) as db:
                self.assertEqual(db.execute("SELECT Grade FROM PS_GameDefs_Items ORDER BY ItemID").fetchall(),
                                 [(0,), (0,), (8,), (0,)])
