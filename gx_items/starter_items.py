"""Starter items: what a new character receives, edited in PS_GameDefs_BaseItemsDefs.

The rules below mirror the GX server (server/internal/world/starter_items.go):
a granted item may be equipped in any slot its kind fits or carried in a bag,
and each part of its identity (lapis, recreation, enchant) is kept only while
it is valid for that item. An invalid part is simply 0, so the editor limits
every control to what the selected item can really hold.
"""

from contextlib import closing
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from sqlite3 import connect
from tempfile import mkdtemp

from .appmessage import Message, appmessage
from .install import backup_sqlite, sync_folder
from .workspace import assert_safe_table, quote, read_database

TABLE = "PS_GameDefs_BaseItemsDefs"
COLUMNS = ("RowID", "Family", "Job", "ItemID", "Type", "TypeID", "Count", "Bag", "Slot",
           "Gem1", "Gem2", "Gem3", "Gem4", "Gem5", "Gem6", "Craftname")
RACES = (Message("human"), Message("elf"), Message("deatheater"), Message("vail"))
CLASSES = ((Message("fighter"), Message("defender"), Message("ranger"), Message("archer"), Message("mage"), Message("priest")),
           (Message("fighter"), Message("defender"), Message("ranger"), Message("archer"), Message("mage"), Message("priest")),
           (Message("warrior"), Message("guardian"), Message("assassin"), Message("hunter"), Message("pagan"), Message("oracle")),
           (Message("warrior"), Message("guardian"), Message("assassin"), Message("hunter"), Message("pagan"), Message("oracle")))
PLAYABLE_MASKS = (0x23, 0x1c, 0x34, 0x0b)
EQUIPMENT_SLOTS = (Message("helmet"), Message("upper_armor"), Message("lower_armor"), Message("gloves"), Message("boots"), Message("weapon"), Message("shield"),
                   Message("cape"), Message("necklace"), Message("left_ring"), Message("right_ring"), Message("left_bracelet"), Message("right_bracelet"), Message("vehicle"))
BAGS = 5
BAG_SLOTS = 24
GEM_TYPE = 30
MOUNT_TYPE = 42
DEFAULT_ENCHANT_CAP = 20
MAX_ENCHANT_CAP = 49
STATS = (Message("strength"), Message("dexterity"), Message("starter_items_reaction"), Message("starter_items_intelligence"), Message("wisdom"), Message("luck"), Message("starter_items_health"), Message("starter_items_mana"), Message("starter_items_stamina"))
# Real item type each equipment slot takes (0: any weapon), as in the server.
SLOT_TYPES = {0: 16, 1: 17, 2: 18, 3: 20, 4: 21, 5: 0, 6: 19, 7: 24, 8: 23, 9: 22, 10: 22, 11: 25, 12: 25}
ONE_HANDED = (1, 3, 7, 9)
REAL_GROUPS = ((1, 45), (2, 46), (3, 47), (4, 48), (5, 49, 50), (6, 51, 52), (7, 53, 54), (8, 55, 56), (9, 57),
               (10, 58), (11, 59), (12, 60, 61), (13, 62, 63), (14, 64), (15, 65), (16, 31, 66, 72, 81, 87),
               (17, 32, 67, 73, 82, 88), (18, 33, 68, 74, 83, 89), (19, 34, 69, 75, 84, 90),
               (20, 35, 70, 76, 85, 91), (21, 36, 71, 77, 86, 92), (22, 37), (23, 38), (24, 39), (40, 41),
               (25, 44, 100), (27, 28, 29))
REAL_TYPE = {kind: index + 1 for index, group in enumerate(REAL_GROUPS) for kind in group}
CLASS_FLAGS = ("Attackfighter", "Defensefighter", "Patrolrogue", "Shootrogue", "Attackmage", "Defensemage")


def playable(race, job):
    return race < len(PLAYABLE_MASKS) and job < 6 and bool(PLAYABLE_MASKS[race] & (1 << job))


@dataclass(frozen=True, slots=True)
class StarterRow:
    """One BaseItemsDefs row. bag/slot None means the server places it automatically."""
    family: int
    job: int
    type: int
    type_id: int
    count: int = 1
    bag: int | None = None
    slot: int | None = None
    gems: tuple = (0, 0, 0, 0, 0, 0)
    craft: str = ""
    row_id: int = 0

    @property
    def item_id(self):
        return self.type * 1000 + self.type_id

    @property
    def placed(self):
        return self.bag is not None and self.slot is not None


def real_type(kind):
    return REAL_TYPE.get(kind, 0)


def rolls_stats_only(kind):
    rt = real_type(kind)
    return 1 <= rt <= 15 or rt in (22, 23, 25)


def item_value(item, name):
    value = (item or {}).get(name)
    return int(value) if isinstance(value, (int, float)) else 0


def gem_fits_kind(gem, kind):
    """The target families a lapis can link to (ReqLevel weapons, Country type 16, class flags 17-22, Grow 23, ReqStr 25)."""
    rt = real_type(kind)
    if 1 <= rt <= 15:
        return item_value(gem, "Reqlevel") != 0
    if rt == 16:
        return item_value(gem, "Country") != 0
    if 17 <= rt <= 22:
        return bool(item_value(gem, CLASS_FLAGS[rt - 17]))
    if rt == 23:
        return item_value(gem, "Grow") != 0
    if rt == 25:
        return item_value(gem, "ReqStr") != 0
    return False


def sockets_left(item, gems, catalog):
    used = sum(item_value(catalog.get(GEM_TYPE * 1000 + g), "Slot") for g in gems if g)
    return item_value(item, "Slot") - used


def can_link(item, kind, gems, gem_id, catalog):
    gem = catalog.get(GEM_TYPE * 1000 + gem_id)
    return (gem is not None and gem_id not in gems and gem_fits_kind(gem, kind)
            and item_value(gem, "Slot") <= sockets_left(item, gems, catalog))


def valid_gems(item, kind, gems, catalog):
    """Gems in position order, each kept only while it can still be linked."""
    kept = [0] * 6
    for index, gem_id in enumerate(gems):
        if gem_id and can_link(item, kind, kept, gem_id, catalog):
            kept[index] = gem_id
    return tuple(kept)


@dataclass(frozen=True, slots=True)
class CraftLimits:
    """What an item's recreation and enchant can hold, for the editor's controls."""
    recreatable: bool = False
    maximum: int = 0
    stats: int = 0
    distinct: int = 0
    enchant_low: int = 0
    enchant_high: int = 0

    @property
    def enchantable(self):
        return self.recreatable and self.enchant_high >= max(self.enchant_low, 1)


def craft_limits(kind, item, weapon_cap, armor_cap):
    wis, server = item_value(item, "ReqWis"), item_value(item, "Server")
    if item is None or server == 0 or not 0 < wis < 100:
        return CraftLimits()
    pool = 6 if rolls_stats_only(kind) else 9
    cap = weapon_cap if 1 <= real_type(kind) <= 15 else armor_cap
    return CraftLimits(True, wis, pool, min(server, pool), 1, cap)


def parse_craft(craft):
    text = (craft or "").rstrip(" ")
    if len(text) != 20 or not text.isascii() or not text.isdigit():
        return None
    return [int(text[i:i + 2]) for i in range(0, 20, 2)]


def format_craft(values):
    return "" if not any(values) else "".join(f"{min(max(v, 0), 99):02d}" for v in values)


def valid_craft(kind, item, craft, weapon_cap, armor_cap):
    """The Craftname the item can carry; every invalid section is zeroed."""
    pairs, limits = parse_craft(craft), craft_limits(kind, item, weapon_cap, armor_cap)
    if pairs is None or not limits.recreatable:
        return ""
    distinct = 0
    for stat in range(9):
        if stat >= limits.stats or pairs[stat] > limits.maximum:
            pairs[stat] = 0
        elif pairs[stat]:
            distinct += 1
            if distinct > limits.distinct:
                pairs[stat] = 0
    if pairs[9] and not limits.enchant_low <= pairs[9] <= limits.enchant_high:
        pairs[9] = 0
    return format_craft(pairs)


def slot_failure(kind, slot, equipped):
    """Why the item cannot sit in equipment slot `slot`, or "". equipped maps slot -> item type."""
    rt = real_type(kind)
    if not 0 <= slot < len(EQUIPMENT_SLOTS):
        return "That is not an equipment slot."
    if slot == 5:
        if not 1 <= rt <= 15:
            return "Only weapons fit the weapon slot."
        if 6 in equipped and rt not in ONE_HANDED:
            return "Two-handed weapons cannot be worn with a shield."
    elif slot == 6:
        if rt != 19:
            return "Only shields fit the shield slot."
        if 5 in equipped and real_type(equipped[5]) not in ONE_HANDED:
            return "A shield cannot be worn with a two-handed weapon."
    elif slot == 13:
        if kind != MOUNT_TYPE:
            return "Only vehicles fit the vehicle slot."
    elif slot in SLOT_TYPES and rt != SLOT_TYPES[slot]:
        return f"This item does not fit the {EQUIPMENT_SLOTS[slot].lower()} slot."
    return ""


def normalize(row, catalog, weapon_cap=DEFAULT_ENCHANT_CAP, armor_cap=DEFAULT_ENCHANT_CAP):
    """The row as the server would grant it: invalid gems and craft sections zeroed."""
    item = catalog.get(row.item_id)
    if row.count != 1:
        return replace(row, gems=(0,) * 6, craft="")
    return replace(row, gems=valid_gems(item, row.type, row.gems, catalog),
                   craft=valid_craft(row.type, item, row.craft, weapon_cap, armor_cap))


def placement_problems(rows):
    """Messages for rows whose position the server would move to a bag."""
    problems, taken, equipped = {}, set(), {}
    for index, row in enumerate(rows):
        if not row.placed:
            continue
        if (row.bag, row.slot) in taken:
            problems[index] = "That position is already used."
        elif row.bag == 0:
            why = slot_failure(row.type, row.slot, equipped)
            if why:
                problems[index] = why
        elif not 1 <= row.bag <= BAGS or not 0 <= row.slot < BAG_SLOTS:
            problems[index] = "That is not a bag position."
        if index not in problems:
            taken.add((row.bag, row.slot))
            if row.bag == 0:
                equipped[row.slot] = row.type
    return problems


def enchant_caps(game_folder):
    """Weapon and armor enchant caps from ItemEnchant.ini (default 20)."""
    values = {}
    path = None
    if game_folder is not None:
        for child in Path(game_folder).iterdir() if Path(game_folder).is_dir() else ():
            if child.name.casefold() == "itemenchant.ini":
                path = child
    if path is not None:
        section = ""
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].casefold()
            elif section == "enchant" and "=" in line:
                key, value = line.split("=", 1)
                if value.strip().isdecimal():
                    values[key.strip().casefold()] = min(int(value.strip()), MAX_ENCHANT_CAP)
    base = values.get("maxlevel", DEFAULT_ENCHANT_CAP)
    return values.get("weaponmaxlevel", base), values.get("defensemaxlevel", base)


def has_identity_columns(database):
    names = {row[1] for row in database.execute(f"PRAGMA table_info({quote(TABLE)})")}
    return set(COLUMNS) <= names


def row_from_record(record):
    values = dict(zip(COLUMNS, record))
    bag, slot = values["Bag"], values["Slot"]
    placed = bag is not None and slot is not None
    return StarterRow(values["Family"], values["Job"], values["Type"], values["TypeID"], values["Count"],
                      bag if placed else None, slot if placed else None,
                      tuple(int(values[f"Gem{i}"] or 0) for i in range(1, 7)),
                      (values["Craftname"] or "").strip(), values["RowID"])


def read_starter_rows(path):
    with closing(read_database(path)) as database:
        if not database.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name=? COLLATE NOCASE",
                                (TABLE,)).fetchone():
            raise ValueError(appmessage("the_database_has_no_0_table", f'{TABLE}'))
        if not has_identity_columns(database):
            raise ValueError(appmessage("the_database_predates_starter_item_identity_start_the_current"))
        columns = ", ".join(quote(name) for name in COLUMNS)
        return [row_from_record(r) for r in database.execute(f"SELECT {columns} FROM {quote(TABLE)} ORDER BY RowID")]


def check_row(row):
    if not (playable(row.family, row.job) and 1 <= row.type <= 255 and 1 <= row.type_id <= 255
            and 1 <= row.count <= 65535 and len(row.gems) == 6 and all(0 <= g <= 255 for g in row.gems)):
        raise ValueError(appmessage("invalid_starter_row_for_race_0_class_1_item", f'{row.family}', f'{row.job}', f'{row.item_id}'))
    if row.craft and parse_craft(row.craft) is None:
        raise ValueError(appmessage("item_0_craftname_must_be_20_digits", f'{row.item_id}'))
    if (row.bag is None) != (row.slot is None):
        raise ValueError(appmessage("item_0_bag_and_slot_are_set_together", f'{row.item_id}'))
    if row.placed and not (0 <= row.bag <= BAGS and 0 <= row.slot < BAG_SLOTS):
        raise ValueError(appmessage("item_0_position_out_of_range", f'{row.item_id}'))


def save_starter_rows(path, baseline, edited, backup_root):
    """Replace the rows of every race/class combination that changed, atomically, after a backup."""
    keys = {(r.family, r.job) for r in (*baseline, *edited)}
    changed = [k for k in sorted(keys)
               if [r for r in baseline if (r.family, r.job) == k] != [r for r in edited if (r.family, r.job) == k]]
    if not changed:
        raise ValueError(appmessage("no_starter_item_edits_to_save"))
    for row in edited:
        check_row(row)
    path = path.resolve(strict=True)
    columns = ", ".join(quote(name) for name in COLUMNS)

    def current_rows(database):
        return [row_from_record(r) for r in database.execute(f"SELECT {columns} FROM {quote(TABLE)} ORDER BY RowID")]

    with closing(connect(path.as_uri() + "?mode=rw", uri=True, timeout=5)) as database, database:
        database.execute("PRAGMA trusted_schema=OFF")
        database.execute("PRAGMA synchronous=FULL")
        database.execute("BEGIN IMMEDIATE")
        assert_safe_table(database, TABLE)
        if not has_identity_columns(database):
            raise ValueError(appmessage("the_database_predates_starter_item_identity_start_the_current_2"))
        stored = current_rows(database)
        if stored != list(baseline):
            raise ValueError(appmessage("the_starter_items_changed_in_sqlite_reload_them_and"))
        backup_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        folder = Path(mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-StarterItems-"), dir=backup_root))
        backup_sqlite(path, folder / "rapture.sqlite", lambda copy: current_rows(copy) == stored)
        sync_folder(folder)
        sync_folder(backup_root)
        for family, job in changed:
            database.execute(f"DELETE FROM {quote(TABLE)} WHERE Family=? AND Job=?", (family, job))
            for row in edited:
                if (row.family, row.job) != (family, job):
                    continue
                database.execute(
                    f"INSERT INTO {quote(TABLE)}(RowID,Family,Job,ItemID,Type,TypeID,Count,Bag,Slot,"
                    "Gem1,Gem2,Gem3,Gem4,Gem5,Gem6,Craftname) VALUES(0,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (row.family, row.job, row.item_id, row.type, row.type_id, row.count, row.bag, row.slot,
                     *row.gems, row.craft or None))
        final = current_rows(database)
        for key in changed:
            if ([replace(r, row_id=0) for r in final if (r.family, r.job) == key] !=
                    [replace(r, row_id=0) for r in edited if (r.family, r.job) == key]):
                raise ValueError(appmessage("could_not_save_the_starter_items"))
    return folder, read_starter_rows(path)
