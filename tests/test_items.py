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

    def test_item_visual_editors_save_linked_rows(self):
        from PySide6.QtWidgets import QApplication, QPushButton
        from gx_items.item_view import ItemDialog, ItemIcons, ItemModel
        from gx_items.costume_view import CostumeCatalog, CostumeDialog
        from gx_items.monster_data import MonsterCatalog

        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as directory:
            root = Path(directory)
            item_dir = root / "Item"
            item_dir.mkdir()
            source = item_dir / "Item.SData"
            native = bytearray(fixture()[-81:])
            native[:4] = bytes((120, 1, 4, 1))
            skin = bytearray(native)
            skin[:4] = bytes((149, 1, 1, 1))
            source.write_bytes(pack("<I", 149) + bytes(4 * 119) + pack("<I", 1)
                               + string(b"Wolf") + string(b"") + native + bytes(4 * 28)
                               + pack("<I", 1) + string(b"Weapon Skin") + string(b"") + skin)
            monster = root / "Monster"
            monster.mkdir()
            mob_path = monster / "Monster.SData"
            mob_path.write_bytes(pack("<I", 4008) + (string(b"") + bytes(31)) * 4008)
            (monster / "monster.MON").write_bytes(b"MO2" + pack("<I", 0))
            dual = item_dir / "DualLayerClothes.SData"
            dual.write_bytes(pack("<I14H", 2, 1, 59, 0, 0, 0, 0, 0, 2, 60, 0, 0, 0, 0, 0))
            workspace = Workspace(source)
            model = ItemModel(workspace, {}, ItemIcons(root), None)
            dialog = ItemDialog(None, model, workspace.catalog.items[120001], backups=root / "backups")
            self.assertEqual(dialog.pet_visual.mob_id, 4004)
            dialog.controls["Model"].setText("7")
            dialog.controls["Model"].editingFinished.emit()
            self.assertEqual(dialog.pet_visual.mob_id, 4007)
            dialog.pet_visual.scale.setCurrentIndex(4)
            dialog.accept()
            self.assertEqual(MonsterCatalog.open(mob_path).row(4007)["Day"], 4)
            self.assertEqual(dialog.result_edits["Model"], 7)

            dialog = ItemDialog(None, model, workspace.catalog.items[149001], backups=root / "backups")

            def select_and_save(editor):
                editor.selection.setCurrentIndex(editor.selection.findData(2))
                editor.parts[1].setValue(62)
                editor.save_button.click()
                return editor.result()

            with patch.object(CostumeDialog, "exec", select_and_save):
                next(button for button in dialog.findChildren(QPushButton)
                     if button.text() == "Edit Weapon Skin…").click()
            self.assertEqual(dialog.controls["Model"].text(), "2")
            dialog.accept()
            saved = Catalog(workspace.catalog.encode({149001: dialog.result_edits}))
            self.assertEqual(saved.value(saved.items[149001], FIELDS_BY_NAME["Model"]), 2)
            self.assertEqual(CostumeCatalog.open(dual).rows[2][1], 62)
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

        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication, QWidget
        from gx_items.item_view import ItemIcons, ItemModel, ItemsFilter, PAGES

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
        proxy = ItemsFilter(model, parent)
        self.assertEqual(PAGES[-1][0], "All Items")
        proxy.page = len(PAGES) - 1
        model.set_columns(PAGES[proxy.page][2])

        def ids():
            return [model.items[proxy.mapToSource(proxy.index(row, 0)).row()].item_id
                    for row in range(proxy.rowCount())]

        proxy.sort(0, Qt.SortOrder.AscendingOrder)
        self.assertEqual(ids(), [1001, 1002, 26001])
        proxy.search = "1/2"
        proxy.invalidate()
        self.assertEqual(ids(), [1002])
        proxy.search = ""
        proxy.page = next(i for i, page in enumerate(PAGES) if page[0] == "Light Weapons")
        proxy.invalidate()
        self.assertEqual(ids(), [1001])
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
