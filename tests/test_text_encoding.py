import unittest
from struct import pack

from gx_items.catalog import Catalog, decode_game_text
from gx_items.fields import FIELDS_BY_NAME
from gx_items.npcquest_data import text_bytes
from gx_items.svmap import read_area_text

from tests.test_items import fixture, string

RUSSIAN = ("Меч дракона", "МЕЧ", "Щит", "Привет, воин!", "Ёж", "Зелье «Жизнь» — №5", "Увеличивает силу на 10% (Lv 3)")


class TextEncodingTest(unittest.TestCase):
    def test_russian_reads_from_utf8_and_windows_1251(self):
        for text in RUSSIAN:
            for encoding in ("utf-8", "cp1251"):
                with self.subTest(text=text, encoding=encoding):
                    self.assertEqual(decode_game_text(text.encode(encoding) + b"\0tail"), text)

    def test_other_languages_read_from_their_code_page(self):
        for encoding, texts in {
            "cp1252": ("Espada ñ", "Poção de ações", "ATENÇÃO", "Größe", "Épée à deux mains", "É", "Lâmina “GX”", "Ääni"),
            "cp1251": ("Захисний обладунок",),
            "cp949": ("안녕하세요", "검", "퀘스트 완료!", "Lv 3 검사"),
            "cp932": ("ドラゴンの剣", "こんにちは"),
            "cp874": ("ดาบมังกร", "สวัสดีนักรบ"),
            "cp1253": ("Σπαθί του δράκου",),
            "cp1254": ("Ejderha Kılıcı", "Güçlü savaşçı", "Işık"),
        }.items():
            for text in texts:
                with self.subTest(text=text, encoding=encoding):
                    self.assertEqual(decode_game_text(text.encode(encoding)), text)

    def test_editing_one_russian_text_keeps_the_other_bytes(self):
        name, description = "Меч дракона".encode("cp1251") + b"\0", "Описание меча".encode("cp1251") + b"\0"
        catalog = Catalog(pack("<II", 1, 1) + string(name) + string(description) + fixture()[-81:])
        item = catalog.items[1001]
        self.assertEqual(catalog.value(item, FIELDS_BY_NAME["Name"]), "Меч дракона")
        same = {"Name": "Меч дракона", "Description": "Описание меча"}
        self.assertEqual(catalog.encode({1001: same}), catalog.raw)
        output = catalog.encode({1001: {"Description": "Новое описание"}})
        self.assertIn(string(name), output)
        self.assertIn("Новое описание".encode("utf-8"), output)
        self.assertEqual(text_bytes("Меч дракона", name), name)

    def test_area_names_in_windows_1251(self):
        self.assertEqual(read_area_text("1\tСтарый город\r\n".encode("cp1251")), {1: "Старый город"})
        self.assertEqual(read_area_text("\ufeff1\tСтарый город\r\n".encode("utf-8")), {1: "Старый город"})


if __name__ == "__main__":
    unittest.main()
