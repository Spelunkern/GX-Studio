from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from gx_items.install import create_file, save_model_table
from gx_items.wld import F32, WorldLayout


class WorldLayoutTest(TestCase):
    def test_create_and_edit_field(self):
        layout = WorldLayout.new(b"FLD", 256)
        self.assertEqual(layout.sample(14, 72), (10000, 0))
        altered = layout.set_sample(14, 72, 12500, 4)
        self.assertEqual(altered.sample(14, 72), (12500, 4))
        self.assertEqual(altered.sample(14, 73), (10000, 0))
        section = altered.sections["Trees instances"]
        altered = altered.add_record(section)
        section = altered.sections[section.name]
        self.assertEqual(altered.record(section, 0), (0, 0, 0, 0, 0, 0, 1, 0, 1, 0))
        altered = altered.change(section, 0, 1, 30.5)
        self.assertEqual(altered.record(section, 0)[1], 30.5)
        altered = altered.add_record(section, copy_index=0)
        section = altered.sections[section.name]
        self.assertEqual(altered.record(section, 0), altered.record(section, 1))
        altered = altered.remove_record(section, 0)
        self.assertEqual(altered.sections[section.name].count, 1)

    def test_dungeon_sky_and_opaque_bytes(self):
        dungeon = WorldLayout.new(b"DUN")
        sky = dungeon.add_sky()
        self.assertEqual(sky.raw[:dungeon.footer], dungeon.raw)
        sky = sky.change(sky.sections["Sky"], 0, 0, "Night")
        self.assertEqual(WorldLayout(sky.raw).record(sky.sections["Sky"], 0), ("Night", "", ""))
        with self.assertRaises(ValueError):
            sky.change(sky.sections["Sky"], 0, 0, "../Night")
        with self.assertRaises(ValueError):
            WorldLayout(sky.raw[:-1])

        tail = b"unidentified native footer"
        source = WorldLayout(dungeon.raw + tail)
        fog = source.sections["Fog"]
        changed = source.change(fog, 0, 4, 600)
        self.assertEqual(changed.raw, source.raw[:fog.end - 4] + F32.pack(600) + tail)

    def test_no_overwrite_and_verified_backup(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "test.wld"
            original = WorldLayout.new(b"DUN")
            create_file(path, original.raw)
            with self.assertRaises(FileExistsError):
                create_file(path, b"replacement")
            edited = original.add_sky()
            saved, backup = save_model_table(
                path, original, edited.raw, root / "backups", format_name="WLD", read=Path.read_bytes,
            )
            self.assertEqual(backup.read_bytes(), original.raw)
            self.assertEqual(saved.raw, edited.raw)
            with self.assertRaises(ValueError):
                save_model_table(path, original, edited.raw, root / "backups", format_name="WLD", read=Path.read_bytes)

    def test_portal_target_and_packed_parameters_keep_native_offsets(self):
        layout = WorldLayout.new(b"DUN")
        layout = layout.add_record(layout.sections["Portals"])
        portal = layout.sections["Portals"]
        self.assertEqual(portal.record_size, 556)
        changed = layout.change(portal, 0, 9, 255)
        changed = changed.change(portal, 0, 10, -8)
        changed = changed.change(portal, 0, 12, 42.5)
        self.assertEqual(changed.raw[portal.offset + 540:portal.offset + 544], b"\xff\xf8\xff\x00")
        self.assertEqual(F32.unpack_from(changed.raw, portal.offset + 544)[0], 42.5)
        self.assertEqual(changed.raw[portal.end:], layout.raw[portal.end:])

    def test_draft_reopens_with_undo_and_backs_up_installation(self):
        from gx_items.wld_draft import WorldDraft, install_world_draft

        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "1.wld"
            original = WorldLayout.new(b"FLD")
            source.write_bytes(original.raw)
            draft = WorldDraft(root / "drafts", source, original, False)
            edited = original.set_sample(0, 0, 12000, 3)
            draft.append(edited)
            reopened = WorldDraft(root / "drafts", source, original, False)
            self.assertEqual(reopened.current().raw, edited.raw)
            self.assertEqual(reopened.move(-1).raw, original.raw)
            self.assertEqual(reopened.move(1).raw, edited.raw)
            self.assertEqual(source.read_bytes(), original.raw)
            installed, backup = install_world_draft(source, original, edited, False, root / "backups", reopened)
            self.assertEqual(installed.raw, edited.raw)
            self.assertEqual((backup / "previous" / source.name).read_bytes(), original.raw)
            self.assertEqual((backup / "installed" / source.name).read_bytes(), edited.raw)
            self.assertTrue((backup / "history.sqlite").is_file())
            with self.assertRaises(ValueError):
                install_world_draft(source, original, edited, False, root / "backups", reopened)

    def test_discard_draft_clears_redo_without_touching_source(self):
        from gx_items.wld_draft import WorldDraft

        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "new.wld"
            original = WorldLayout.new(b"FLD")
            draft = WorldDraft(root / "drafts", source, original, True)
            draft.append(original.set_sample(0, 0, 12000, 3))
            draft.move(-1)
            self.assertTrue(draft.has_edits())
            draft.discard()
            reopened = WorldDraft(root / "drafts", source, original, True)
            self.assertFalse(reopened.has_edits())
            self.assertEqual(reopened.current().raw, original.raw)
            self.assertIsNone(reopened.move(1))
            replacement = WorldLayout.new(b"FLD", 1024)
            self.assertEqual(WorldDraft(root / "drafts", source, replacement, True).current().size, 1024)
            self.assertFalse(source.exists())

    def test_audio_box_links_can_change_size_without_touching_following_records(self):
        original = WorldLayout.new(b"FLD")
        added = original.set_sound_zone(0, (1, 2, 3, 10, 20, 30), (5, 16))
        edited = added.set_sound_zone(0, (0, 2, 3, 12, 20, 30), (16,))
        result = edited.set_sound_zone(1, (30, 30, 30, 40, 40, 40), (7, 8))
        section = result.sections["Sound zones"]
        self.assertEqual(section.count, 2)
        self.assertEqual(result.record(section, 0), (0, 2, 3, 12, 20, 30))
        self.assertEqual(result.sound_links(0), (16,))
        self.assertEqual(result.sound_links(1), (7, 8))
        self.assertEqual(result.raw[result.sound_zone_end:], original.raw[original.sound_zone_end:])
