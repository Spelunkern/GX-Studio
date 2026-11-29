from json import dumps
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from gx_items.svmap import PORTAL, ServerMap
from gx_items.wld import I32, WorldLayout
from gx_items.wld_draft import WorldDraft, install_world_draft
from gx_items.wld_portals import PortalPair, matching_svmap


BOX = (1, 2, 3, 7, 8, 9)
PORTAL_A = (4, 5, 6, 0, 1, 80, 19, 120, 2, 140)
PORTAL_B = (4, 5, 6, 2, 20, 80, 35, 15, 2, 18)


class PairedPortalsTest(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.wld = self.root / "7.wld"
        self.svmap = self.root / "7.SVMAP"
        # Empty size-8 map with uninterpreted bytes following the parsed sections.
        self.server_raw = I32.pack(8) + bytes(8) + I32.pack(1) + bytes(24) + b"retained"
        self.svmap.write_bytes(self.server_raw)
        self.original = WorldLayout.new(b"FLD", 64)
        self.wld.write_bytes(self.original.raw)
        self.pair = PortalPair(self.svmap.resolve())

    def test_pair_edits_undo_redo_and_verified_install(self):
        self.assertTrue(matching_svmap(self.wld, None).samefile(self.svmap))
        draft = WorldDraft(self.root / "draft", self.wld, self.original, False)
        first, index = self.pair.update(self.original, "add", -1, BOX, PORTAL_A)
        self.assertEqual(index, 0)
        draft.append(first)
        second, _ = self.pair.update(first, "add", -1, BOX, PORTAL_B)
        draft.append(second)
        reordered, index = self.pair.update(second, "up", 1)
        self.assertEqual(index, 0)
        draft.append(reordered)
        self.assertEqual(self.pair.server(draft.move(-1)).portals, (PORTAL_A, PORTAL_B))
        self.assertEqual(self.pair.server(draft.move(1)).portals, (PORTAL_B, PORTAL_A))
        final, _ = self.pair.update(draft.current(), "remove", 1)
        draft.append(final)
        final = final.set_sample(0, 0, 12345, 0)
        installed, backup = install_world_draft(self.wld, self.original, final, False, self.root / "backups", draft)
        self.assertEqual(installed.record(installed.sections["Portals"], 0)[:6], BOX)
        self.assertEqual(installed.sample(0, 0)[0], 12345)
        server = ServerMap.open(self.svmap)
        self.assertEqual(server.portals, (PORTAL_B,))
        self.assertEqual(server.raw[:server.portal_offset], self.server_raw[:server.portal_offset])
        self.assertEqual(server.raw[server.portal_offset+4+PORTAL.size:], self.server_raw[server.portal_offset+4:])
        self.assertEqual((backup / "previous" / "server" / self.svmap.name).read_bytes(), self.server_raw)
        self.assertEqual((backup / "previous" / self.wld.name).read_bytes(), self.original.raw)

    def test_mismatch_and_concurrent_server_changes_block_install(self):
        client_only = self.original.add_record(self.original.sections["Portals"])
        with self.assertRaisesRegex(ValueError, "Portal counts differ"):
            self.pair.records(client_only)
        edited, _ = self.pair.update(self.original, "add", -1, BOX, PORTAL_A)
        self.svmap.write_bytes(self.server_raw + b"changed")
        with self.assertRaisesRegex(ValueError, "SVMAP changed"):
            install_world_draft(self.wld, self.original, edited, False, self.root / "backups")
        self.assertEqual(self.wld.read_bytes(), self.original.raw)


    def test_recovery_restores_server_file_after_interrupted_install(self):
        edited, _ = self.pair.update(self.original, "add", -1, BOX, PORTAL_A)
        root = self.root / "backups"
        backup = root / "WLD-7-interrupted"
        for version, client, server in (("previous", self.original.raw, self.server_raw),
                                        ("installed", edited.raw, edited.server_edit[2])):
            folder = backup / version
            (folder / "server").mkdir(parents=True)
            (folder / self.wld.name).write_bytes(client)
            (folder / "server" / self.svmap.name).write_bytes(server)
        self.svmap.write_bytes(edited.server_edit[2])
        (backup / "world-pending.json").write_text(dumps({
            "source": str(self.wld), "masks": [], "server": str(self.svmap),
        }))
        install_world_draft(self.wld, self.original, self.original, False, root)
        self.assertEqual(self.svmap.read_bytes(), self.server_raw)
        self.assertEqual(self.wld.read_bytes(), self.original.raw)
        self.assertTrue((backup / "world-rolled-back.json").is_file())
