import os
from pathlib import Path
from struct import pack
import tempfile
import unittest
from unicodedata import normalize

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from gx_items import seed, utf8_text
from gx_items.cash_catalog import CashCatalog
from gx_items.catalog import Catalog
from gx_items.fields import FIELDS_BY_NAME
from gx_items.monster_data import BODY, MonsterCatalog
from gx_items.npcquest_data import NPC, QUEST_FIELDS, NPC_FIELDS, NPCQuestCatalog, Quest, QuestData, empty_fields
from gx_items.skill_catalog import SKILL_BYTES, SKILL_RANKS, SkillCatalog
from gx_items.utf8_view import Utf8Dialog

from tests.test_items import fixture, string


def legacy_files(encoding, name, description):
    name, description = name.encode(encoding) + b"\0", description.encode(encoding) + b"\0\xff"
    header = seed.SIGNATURE.ljust(seed.HEADER_SIZE, b"\0")
    rank = bytes((1,)) + bytes(SKILL_BYTES - 1)
    skills = pack("<I", 1) + string(name) + string(description) + rank
    skills += (string(b"") * 2 + bytes(SKILL_BYTES)) * (SKILL_RANKS - 1)
    npcs = {(1, 1): NPC(empty_fields((*NPC_FIELDS[:2], ("MerchantType", NPC_FIELDS[0][1]), *NPC_FIELDS[2:])), "@N@", "@D@")}
    empty = pack("<13I", *(0,) * 13) + bytes(256 * 256 * 8) + pack("<I", 0)
    quests = NPCQuestCatalog(empty)
    raw = quests.encode(QuestData(npcs, {1: Quest(empty_fields(QUEST_FIELDS), "@N@", ("@D@",) * 8)}, {}))
    raw = raw.replace(string(b"@N@"), string(name)).replace(string(b"@D@"), string(description))
    return {
        "Item/Item.SData": seed.encode_like(header, pack("<II", 1, 1) + string(name) + string(description) + fixture()[-81:]),
        "Character/Skill.SData": skills,
        "Monster/NpcSkill.SData": skills,
        "Monster/Monster.SData": pack("<I", 1) + string(name) + bytes(range(BODY)),
        "Item/Cash.SData": pack("<I", 1) + pack("<4I", 0, 0, 0, 0) + bytes(24 * 5) + string(name) + string(b"code") + string(description),
        "Npc/NpcQuest.SData": raw,
        "WorldMap.INI": b"[Map]\r\nOld = " + name[:-1] + b"\r\nNew = " + "Город".encode() + b"\r\n",
    }


class Utf8TextTest(unittest.TestCase):
    def folder(self, files):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name) / "Данные"
        for name, raw in files.items():
            path = root / "data" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        return root / "data", root / "backups"

    def test_converts_every_catalog_and_keeps_the_rest(self):
        for encoding, page, name, description in (
            ("cp1251", None, "Меч дракона", "Увеличивает силу"),
            ("cp1250", "cp1250", "Miecz Księgi", "Żółta łąka"),
            ("gbk", "gbk", "龙之剑", "增加力量"),
            ("cp1258", "cp1258", "Kiêìm rôÌng".encode("latin-1").decode("cp1258"), "Sức mạnh".replace("ứ", "ư\u0301").replace("ạ", "a\u0323")),
        ):
            with self.subTest(encoding):
                files = legacy_files(encoding, name, description)
                data, backups = self.folder(files)
                found, problems, checked = utf8_text.scan(data)
                self.assertEqual((len(found), problems, checked), (7, [], 7))
                backup = utf8_text.apply(found, page, backups)
                self.assertEqual(utf8_text.scan(data), ([], [], 7))
                for file, raw in files.items():
                    self.assertEqual((backup / file).read_bytes(), raw)
                    expected = seed.decode(raw)[0]
                    before, after = (string(text.encode(encoding) + end) for text, end in ((name, b"\0"), (description, b"\0\xff"))), []
                    for old, (text, end) in zip(before, ((name, b"\0"), (description, b"\0\xff"))):
                        after.append((old, string(normalize("NFC", text).encode() + end)))
                    if file.endswith(".SData"):
                        for old, new in after:
                            expected = expected.replace(old, new)
                        self.assertEqual(seed.decode((data / file).read_bytes())[0], expected, file)
                    self.assertEqual((data / file).read_bytes().startswith(seed.SIGNATURE), raw.startswith(seed.SIGNATURE))
                shown = normalize("NFC", name)
                item = Catalog.open(data / "Item/Item.SData")
                self.assertEqual(item.value(item.items[1001], FIELDS_BY_NAME["Name"]), shown)
                self.assertEqual(CashCatalog.open(data / "Item/Cash.SData").products[0].name, shown)
                self.assertEqual(MonsterCatalog.open(data / "Monster/Monster.SData").row(0)["Name"], shown)
                self.assertEqual(NPCQuestCatalog.open(data / "Npc/NpcQuest.SData").data.quests[1].name, shown)
                self.assertEqual(len(SkillCatalog.open(data / "Character/Skill.SData").records), 1)
                self.assertEqual((data / "WorldMap.INI").read_text(encoding="utf-8"), f"[Map]\nOld = {shown}\nNew = Город\n")

    def test_choosing_a_language_keeps_leftover_korean(self):
        self.assertEqual(utf8_text.decode("안녕하세요".encode("cp949"), "cp1251"), "안녕하세요")
        self.assertEqual(utf8_text.decode("Księga".encode("cp1250"), "cp1250"), "Księga")

    def test_refuses_changed_files_and_reports_unreadable_ones(self):
        data, backups = self.folder({**legacy_files("cp1251", "Меч дракона", "Описание"), "Old/Item.SData": b"\1\0\0\0\2"})
        found, problems, _ = utf8_text.scan(data)
        self.assertEqual([name for name, _ in problems], ["Old/Item.SData"])
        (data / "Item/Cash.SData").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed on disk"):
            utf8_text.apply(found, None, backups)
        self.assertFalse(backups.exists())

    def test_dialog_previews_the_chosen_language(self):
        app = QApplication.instance() or QApplication([])
        data, backups = self.folder({"WorldMap.INI": "Name = Księga łąki".encode("cp1250")})
        dialog = Utf8Dialog(None, data, backups)
        child = dialog.tree.topLevelItem(0).child(0)
        self.assertNotEqual(child.text(0), "Name = Księga łąki")
        dialog.language.setCurrentIndex(dialog.language.findData("cp1250"))
        self.assertEqual((child.text(0), child.text(1)), ("Name = Księga łąki", "Central European"))
        self.assertEqual(len(dialog.selected()), 1)
        dialog.tree.topLevelItem(0).setCheckState(0, dialog.tree.topLevelItem(0).checkState(0).Unchecked)
        self.assertFalse(dialog.apply_button.isEnabled())
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
