"""Synergy.ini, the item set bonuses read by GX World and by the client."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import re
from tempfile import mkdtemp

from .appmessage import Message, appmessage
from .install import replace_file, sync_folder

FILE_NAME = "Synergy.ini"
MAX_SETS = 200
MAX_TIERS = 13
KEYS = ("STR", "DEX", "REC", "INT", "WIS", "LUC", "HP", "MP", "SP",
        "AtkFL", "AtkSH", "AtkMG", "DefFL", "DefSH", "DefMG")
LABELS = (Message("str"), Message("dex"), Message("rec"), Message("int"), Message("wis"), Message("luc"), Message("hp"), Message("mp"), Message("sp"), Message("phys_attack"),
          Message("ranged_attack"), Message("magic_attack_2"), Message("phys_defense"), Message("ranged_def"), Message("magic_def"))
NO_BONUS = (0,) * len(KEYS)


@dataclass(frozen=True, slots=True)
class ItemSet:
    name: str = ""
    tiers: tuple = (NO_BONUS,) * MAX_TIERS
    items: tuple = ()


def _items(sections, section):
    result = []
    for text in sections.get(section, {}).get("ITEMS", "").split(","):
        if not (text := text.strip()):
            continue
        if not re.fullmatch(r"[0-9]+", text) or not (1 <= int(text) // 1000 <= 255 and 1 <= int(text) % 1000 <= 255):
            raise ValueError(appmessage("0_items_1_is_not_an_item_id", f'{section}', f'{text!r}'))
        result.append(int(text))
    return tuple(result)


def _fields(text):
    sections, section = {}, None
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m[0].count("\n"), text, flags=re.S)
    for line in text.split("\n"):
        line = line.strip()
        if line.startswith("["):
            section = sections.setdefault(line[1:].split("]")[0].strip().upper(), {})
        elif section is not None and "=" in line and not line.startswith((";", "//", "#")):
            key, value = line.split("=", 1)
            section[key.strip().upper()] = value.split("//")[0].split(";")[0].strip()
    return sections


def _number(sections, section, key, limit):
    text = sections.get(section, {}).get(key.upper(), "")
    if not text:
        return 0
    if not re.fullmatch(r"[0-9]+", text) or int(text) > limit:
        raise ValueError(appmessage("0_1_must_be_a_number_from_0_to", f'{section}', f'{key}', f'{limit}'))
    return int(text)


def parse(raw: bytes):
    """Sets that have a name or a bonus, by number. Mirrors the game's reader."""
    sections = _fields(raw.decode("utf-8-sig", "replace"))
    strings = sections.get("SETITEM_STRING", {})
    main, sub = strings.get("MAINSTRING", "").upper(), strings.get("SUBSTRING", "").upper()
    sets = {}
    if not main or not sub:
        return sets
    count = _number(sections, "SETITEM_MAX", "SetItem_Max", MAX_SETS)
    used = _number(sections, "SETITEM_MAX", "Effect_Max", MAX_TIERS)
    for number in range(1, count + 1):
        name = sections.get(f"{main}_{number}", {}).get("NAME", "")
        tiers = tuple(
            tuple(_number(sections, f"{main}_{number}_{sub}_{tier + 1}", key, 0xffff) for key in KEYS)
            if tier < used else NO_BONUS for tier in range(MAX_TIERS)
        )
        items = _items(sections, f"{main}_{number}")
        if name or items or any(bonus != NO_BONUS for bonus in tiers):
            sets[number] = ItemSet(name, tiers, items)
    pieces = [item for item_set in sets.values() for item in item_set.items]
    if len(pieces) != len(set(pieces)):
        raise ValueError(appmessage("an_item_can_belong_to_one_set_only"))
    return sets


def encode(sets) -> bytes:
    lines = ["; Item set bonuses, shared by GX World and the client. Edit with GX Studio.",
             "[SetItem_String]", "MainString = SetItem", "SubString = Effect", "",
             "[SetItem_Max]", f"SetItem_Max = {MAX_SETS}", f"Effect_Max = {MAX_TIERS}"]
    for number, item_set in sorted(sets.items()):
        if not 1 <= number <= MAX_SETS:
            raise ValueError(appmessage("set_numbers_go_from_1_to_0", f'{MAX_SETS}'))
        name = item_set.name.strip()
        if any(token in name for token in (";", "//", "/*", "\n", "\r", "\0")):
            raise ValueError(appmessage("set_0_the_name_cannot_contain_or_line_breaks", f'{number}'))
        if name or item_set.items:
            lines += ["", f"[SetItem_{number}]"]
            if name:
                lines.append(f"Name = {name}")
            if item_set.items:
                lines.append("Items = " + ",".join(map(str, item_set.items)))
        for tier, bonus in enumerate(item_set.tiers, 1):
            if bonus == NO_BONUS:
                continue
            if any(not 0 <= value <= 0xffff for value in bonus):
                raise ValueError(appmessage("set_0_bonuses_go_from_0_to_65535", f'{number}'))
            lines += ["", f"[SetItem_{number}_Effect_{tier}]"]
            lines += [f"{key} = {value}" for key, value in zip(KEYS, bonus) if value]
    raw = ("\r\n".join(lines) + "\r\n").encode("utf-8")
    kept = {n: ItemSet(s.name.strip(), s.tiers, s.items) for n, s in sets.items()
            if s.name.strip() or s.items or any(b != NO_BONUS for b in s.tiers)}
    if parse(raw) != kept:
        raise ValueError(appmessage("could_not_verify_the_staged_item_sets"))
    return raw


def read(path: Path):
    """The file's bytes, or None while it does not exist."""
    return path.read_bytes() if path.is_file() else None


def save(paths, before, raw: bytes, backups: Path) -> Path:
    """Write the server and client copies together; a failure restores both."""
    if [read(path) for path in paths] != list(before):
        raise ValueError(appmessage("synergy_ini_changed_on_disk_reload_before_saving"))
    backups.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = Path(mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-Synergy-"), dir=backups))
    for label, original in zip(("server", "client"), before):
        if original is not None:
            replace_file(folder / f"{label}-{FILE_NAME}", original, allow_create=True)
    sync_folder(backups)
    written = []
    try:
        for path, original in zip(paths, before):
            replace_file(path, raw, allow_create=original is None)
            written.append((path, original))
        if any(read(path) != raw for path in paths):
            raise ValueError(appmessage("could_not_verify_the_saved_files_backup_folder_0", f'{folder}'))
    except BaseException:
        for path, original in written:
            if original is None:
                path.unlink(missing_ok=True)
            else:
                replace_file(path, original)
        raise
    return folder
