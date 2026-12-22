"""Convert the game text of a data folder to UTF-8.

Only visible text changes: identifiers, numbers, encryption and any bytes
kept after a text's NUL stay as they are.
"""
from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import re
from unicodedata import normalize

from .appmessage import appmessage
from . import seed
from .cash_catalog import HEADER, SLOT, SLOTS, CashCatalog
from .catalog import BODY_SIZE, MAX_BYTES, WORD, Catalog, Cursor, read_file
from .install import replace_file
from .legacy_text import code_page
from .monster_data import BODY, MonsterCatalog
from .npcquest_data import NPCQuestCatalog
from .skill_catalog import SKILL_BYTES, SKILL_RANKS, NPCSkillCatalog, SkillCatalog

LANGUAGES = (
    ("Detect automatically", None),
    ("Western (English, Spanish, Portuguese, French, German)", "cp1252"),
    ("Cyrillic (Russian, Ukrainian, Bulgarian)", "cp1251"),
    ("Central European (Polish, Czech, Hungarian, Romanian)", "cp1250"),
    ("Turkish", "cp1254"),
    ("Greek", "cp1253"),
    ("Vietnamese", "cp1258"),
    ("Thai", "cp874"),
    ("Korean", "cp949"),
    ("Japanese", "cp932"),
    ("Simplified Chinese", "gbk"),
    ("Traditional Chinese", "cp950"),
)
PAGE_NAMES = {page: name.partition(" (")[0] for name, page in LANGUAGES}


def item_texts(cursor):
    for _ in range(cursor.word()):
        for _ in range(cursor.word()):
            cursor.string()
            cursor.string()
            cursor.take(BODY_SIZE)


def skill_texts(cursor):
    for _ in range(cursor.word() * SKILL_RANKS):
        cursor.string()
        cursor.string()
        cursor.take(SKILL_BYTES)


def monster_texts(cursor):
    for _ in range(cursor.word()):
        cursor.string()
        cursor.take(BODY)


def cash_texts(cursor):
    for _ in range(cursor.word()):
        cursor.take(HEADER.size + SLOTS * SLOT.size)
        for _ in range(3):
            cursor.string()


CATALOGS = {
    "item.sdata": (Catalog, item_texts),
    "skill.sdata": (SkillCatalog, skill_texts),
    "npcskill.sdata": (NPCSkillCatalog, skill_texts),
    "monster.sdata": (MonsterCatalog, monster_texts),
    "cash.sdata": (CashCatalog, cash_texts),
    "npcquest.sdata": (NPCQuestCatalog, None),
}


class TextCursor(Cursor):
    def __init__(self, data, filename):
        super().__init__(data, filename)
        self.spans = []

    def string(self):
        text = super().string()
        self.spans.append((self.position - len(text), self.position))
        return text


def is_utf8(text: bytes) -> bool:
    try:
        text.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def visible(text: bytes) -> bytes:
    return text.partition(b"\0")[0]


def resolve_page(text: bytes, page: str | None) -> str:
    """The code page used for one text when the user picked a language."""
    detected = code_page(text)
    if page is None:
        return detected
    # Translated clients often keep some of the original Korean text.
    if detected in ("cp949", "cp932") and page.startswith("cp125"):
        return detected
    try:
        text.decode(page)
    except UnicodeDecodeError:
        return detected
    return page


def decode(text: bytes, page: str | None) -> str:
    # Vietnamese stores tone marks apart from their letters.
    return normalize("NFC", text.decode(resolve_page(text, page), errors="replace"))


@dataclass
class TextFile:
    name: str
    path: Path
    raw: bytes
    plain: bytes
    spans: list  # Position of every text
    catalog: type | None

    @classmethod
    def read(cls, name: str, path: Path, raw: bytes | None = None):
        raw = read_file(path) if raw is None else raw
        if path.suffix.casefold() == ".ini":
            utf16 = raw.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\0" in raw
            spans = [] if utf16 else [match.span() for match in re.finditer(rb"[^\r\n]+", raw)]
            return cls(name, path, raw, raw, spans, None)
        catalog, texts = CATALOGS[path.name.casefold()]
        document = catalog(raw)
        plain, writable = seed.decode(raw)
        if texts is None:
            spans = document.spans
        else:
            cursor = TextCursor(plain, path.name)
            texts(cursor)
            if cursor.position != len(plain):
                raise ValueError(appmessage("unexpected_bytes_after_the_0_catalog", f'{path.name}'))
            spans = cursor.spans
        file = cls(name, path, raw, plain, spans, catalog)
        if not writable and file.legacy():
            raise ValueError(appmessage("this_encrypted_file_is_read_only"))
        return file

    def texts(self):
        return [visible(self.plain[start:end]) for start, end in self.spans]

    def legacy(self):
        return [text for text in self.texts() if not is_utf8(text)]

    def convert(self, page: str | None) -> bytes:
        output, offset, expected = bytearray(), 0, []
        for start, end in self.spans:
            text, nul, suffix = self.plain[start:end].partition(b"\0")
            if is_utf8(text):
                expected.append(text)
                continue
            text = decode(text, page)
            if "\ufffd" in text:
                raise ValueError(appmessage("0_some_text_could_not_be_read_choose_another", f'{self.name}'))
            expected.append(text.encode("utf-8"))
            data = expected[-1] + nul + suffix
            if self.catalog is None:
                output += self.plain[offset:start] + data
            else:
                output += self.plain[offset:start - WORD.size] + WORD.pack(len(data)) + data
            offset = end
        output += self.plain[offset:]
        raw = bytes(output) if self.catalog is None else seed.encode_like(self.raw, bytes(output))
        if len(raw) > MAX_BYTES:
            raise ValueError(appmessage("0_would_exceed_the_gx_limit_of_16_mib", f'{self.name}'))
        if TextFile.read(self.name, self.path, raw).texts() != expected:
            raise ValueError(appmessage("0_failed_verification", f'{self.name}'))
        return raw


def scan(data: Path, server_quest: Path | None = None):
    """Returns the files with text outside UTF-8, the unreadable ones and the number checked."""
    paths = []
    for folder, folders, names in os.walk(data):
        folders.sort()
        paths += [path for name in sorted(names)
                  if (path := Path(folder, name)).name.casefold() in CATALOGS or path.suffix.casefold() == ".ini"]
    entries = [(path.relative_to(data).as_posix(), path) for path in paths]
    if server_quest is not None and server_quest.is_file() and server_quest.resolve() not in {path.resolve() for path in paths}:
        entries.append((f"Server/{server_quest.name}", server_quest))
    found, problems = [], []
    for name, path in entries:
        try:
            file = TextFile.read(name, path)
        except (OSError, ValueError) as error:
            problems.append((name, str(error)))
            continue
        if file.legacy():
            found.append(file)
    return found, problems, len(entries)


def apply(files, page: str | None, backups: Path) -> Path:
    """Converts every file in memory, backs up the originals and then replaces them."""
    results = [(file, file.convert(page)) for file in files]
    for file, _ in results:
        if read_file(file.path) != file.raw:
            raise ValueError(appmessage("0_changed_on_disk_rescan_before_converting", f'{file.name}'))
    folder = backups / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    for file, _ in results:
        target = folder.joinpath(*file.name.split("/"))
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        replace_file(target, file.raw, allow_create=True)
        if target.read_bytes() != file.raw:
            raise ValueError(appmessage("could_not_verify_the_backup_of_0_in_1", f'{file.name}', f'{folder}'))
    replaced = []
    try:
        for file, raw in results:
            replace_file(file.path, raw)
            replaced.append(file)
    except OSError:
        for file in replaced:
            replace_file(file.path, file.raw)
        raise
    return folder
