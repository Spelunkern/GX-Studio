"""Independent client and server monster definitions."""

from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from sqlite3 import connect
from tempfile import mkdtemp

from .appmessage import Message, appmessage
from . import seed
from .catalog import Cursor, WORD, decode_game_text, read_file
from .fields import MAX_LOOT_GRADE
from .install import backup_sqlite, sync_folder
from .workspace import assert_safe_table, quote, read_database

TABLE = "PS_GameDefs_Mobs"
DROPS = "PS_GameDefs_MobItems"
U8, U16, U32 = 255, 65535, 4294967295
BODY = 31
NAME_BYTES = 255
ELEMENTS = (Message("neutral"), Message("fire"), Message("water"), Message("earth"), Message("wind"))
SCALES = ("0.6×", "1×", "1.3×", "1.6×", "2×", "5×", "0.4×")
RESPAWNS = (Message("5_seconds"), Message("30_seconds"), Message("1_minute"), Message("3_minutes"), Message("5_minutes"), Message("10_minutes"),
            Message("15_minutes"), Message("30_minutes"), Message("1_hour"), Message("4_hours"), Message("12_hours"), Message("24_hours"),
            Message("3_days"), Message("2_hours"), Message("immediate"), Message("7_days"))
CONDITIONS = (Message("disabled"), Message("always"), Message("always_2"), Message("20_40_hp"), Message("at_most_5_hp"), Message("below_20_hp"), Message("weakest_target"))


@dataclass(frozen=True, slots=True)
class MobField:
    key: str
    label: str
    group: str
    maximum: int = U32
    minimum: int = 0
    note: str = ""
    offset: int = 0
    width: int = 0
    choices: tuple[str, ...] = ()
    read_only: bool = False

    @property
    def is_text(self):
        return self.key in ("Name", "MobName")

    @property
    def range_text(self):
        return f"Max {NAME_BYTES} UTF-8 bytes" if self.is_text else f"{self.minimum:,}–{self.maximum:,}"

    def parse(self, value):
        if self.is_text:
            if not isinstance(value, str) or "\0" in value or len(value.encode("utf-8")) > NAME_BYTES:
                raise ValueError(appmessage("0_accepts_up_to_1_utf_8_bytes_and", f'{self.label}', f'{NAME_BYTES}'))
            return value
        digits = str(value).strip()
        if digits.isascii() and digits.isdecimal() and len(digits) <= 10:
            number = int(digits)
            if self.minimum <= number <= self.maximum:
                return number
        raise ValueError(appmessage("0_must_be_an_integer_in_1", f'{self.label}', f'{self.range_text}'))


def client(key, label, offset, width, note="", *, choices=()):
    maximum = len(choices) - 1 if choices else (1 << (width * 8)) - 1
    return MobField(key, label, "", maximum, offset=offset, width=width, note=note, choices=choices)


CLIENT_FIELDS = (
    MobField("Name", Message("name_in_the_client"), "", note=Message("localized_name_shown_in_game")),
    client("Model", Message("mon_model_index"), 0, 2, Message("index_in_monster_mon")),
    client("Level", Message("displayed_level"), 2, 2, Message("client_presentation_combat_level_comes_from_sqlite")),
    client("AI", Message("client_ai_metadata"), 4, 1, Message("stored_client_value_gx_world_controls_ai")),
    client("HP", Message("client_hp_metadata"), 5, 4, Message("live_hp_comes_from_gx_world")),
    client("Day", Message("visual_scale"), 9, 1, Message("native_day_byte_controls_model_scale"), choices=SCALES),
    client("Size", Message("client_targeting_size"), 10, 1, Message("used_for_client_targeting_and_approach_sqlite_controls_server")),
    client("Attrib", Message("displayed_element"), 11, 1, Message("combat_element_comes_from_sqlite"), choices=ELEMENTS),
    client("NormalTime", Message("walk_time_ms"), 12, 4, Message("client_interpolation")),
    client("NormalStep", Message("walk_step"), 16, 1),
    client("ChaseTime", Message("chase_time_ms"), 17, 4, Message("client_interpolation_gx_movement_packets_take_precedence")),
    client("ChaseStep", Message("chase_step_2"), 21, 1),
    *(field for i in range(3) for field in (
        client(f"AttackType{i + 1}", f"Attack {i + 1} metadata", 22 + i * 2, 1,
               Message("sqlite_selects_the_attack_skill")),
        client(f"AttackAnimation{i + 1}", f"Attack {i + 1} animation", 23 + i * 2, 1,
               Message("selects_a_clip_from_the_mon_model"),
               choices=(Message("default_attack"), "Attack 1" + (" / 2 for basic attacks" if i == 0 else ""),
                        Message("attack_2_2"), Message("attack_3"))),
    )),
    client("AttackPlus3", Message("legacy_attack_metadata"), 28, 1),
    client("QuestItemID", Message("client_quest_item_metadata"), 29, 2, Message("gx_world_controls_quest_drops")),
)

DB_FIELDS = (
    MobField("MobName", Message("server_name"), "General"),
    MobField("Level", Message("combat_level"), "General", U16, 1),
    MobField("HP", Message("maximum_hp"), "General", U32, 1),
    MobField("MP", Message("maximum_mp"), "General"),
    MobField("SP", Message("maximum_sp"), "General"),
    MobField("AI", Message("ai_code"), "General", U8, note=Message("gx_world_uses_this_code_to_select_a_combat")),
    MobField("Size", Message("server_reach_size"), "General", U8),
    MobField("Attrib", Message("combat_element"), "General", 4, choices=ELEMENTS),
    MobField("Day", Message("legacy_day_value"), "General", U8, note=Message("gx_world_does_not_use_this_column"), read_only=True),
    MobField("Exp", Message("experience_reward"), "Rewards"),
    MobField("Money1", Message("base_gold"), "Rewards", note=Message("gold_base_plus_a_random_amount_below_the_random")),
    MobField("Money2", Message("random_gold_range"), "Rewards", note=Message("the_highest_combined_payout_must_fit_in_4_294")),
    MobField("QuestItemID", Message("quest_drop_index"), "Rewards", 2147483647,
             note=Message("0_disables_it_native_ranges_select_item_families_27")),
    *(MobField(key, label, "Combat stats", U16) for key, label in (
        ("Dex", Message("dexterity")), ("Wis", Message("wisdom")), ("Luc", Message("luck")), ("Defense", Message("defense")), ("Magic", Message("magic")),
    )),
    MobField("NormalTime", Message("walk_time_ms"), "Movement"),
    MobField("NormalStep", Message("walk_step"), "Movement", U16),
    MobField("ChaseTime", Message("chase_time_ms"), "Movement"),
    MobField("ChaseStep", Message("chase_step_2"), "Movement", U16),
    MobField("ChaseRange", Message("acquisition_radius"), "Movement", 2147483647),
    *(field for n in (1, 2, 3) for field in (
        MobField(f"AttackType{n}", Message("npc_skill_id"), f"Attack {n}", U16, note=Message("0_uses_a_basic_attack_npc_skills_use_the")),
        MobField(f"AttackTime{n}", "Cooldown (ms)" if n < 3 else "Cooldown / shield defense", f"Attack {n}"),
        MobField(f"Attackrange{n}", Message("attack_range_3"), f"Attack {n}", U16),
        MobField(f"Attack{n}", "Base damage" if n < 3 else "Recovery amount", f"Attack {n}", U16),
        MobField(f"Attackplus{n}", "Damage variance" if n < 3 else "Obelisk flag", f"Attack {n}",
                 U16 if n < 3 else 1, choices=() if n < 3 else (Message("off"), Message("on"))),
        MobField(f"Attackattrib{n}", "Attack element" if n < 3 else "Faction", f"Attack {n}",
                 4 if n < 3 else 2, choices=ELEMENTS if n < 3 else (Message("none"), Message("light"), Message("fury"))),
        MobField(f"Attackok{n}", Message("activation_condition"), f"Attack {n}", 6, choices=CONDITIONS),
        MobField(f"Attackspecial{n}", "Legacy special code" if n < 3 else "Respawn Time", f"Attack {n}",
                 U8 if n < 3 else 15, choices=() if n < 3 else RESPAWNS, read_only=n < 3),
    )),
    *(MobField(f"ResistState{i}", f"State {i}", "Immunities", 1, choices=(Message("off"), Message("immune"))) for i in range(1, 16)),
    *(MobField(f"ResistSkill{i}", f"Immune skill ID {i}", "Immunities", U16) for i in range(1, 7)),
)
CLIENT_BY_KEY = {field.key: field for field in CLIENT_FIELDS}
DB_BY_KEY = {field.key: field for field in DB_FIELDS}


# Identical column names alone do not imply identical client and server semantics.
SYNC_FIELDS = {
    "Name": "MobName",
    **{key: key for key in (
        "Level", "AI", "HP", "Size", "Attrib", "NormalTime", "NormalStep", "ChaseTime", "ChaseStep", "QuestItemID",
    )},
}
SYNC_BY_SQL = {sql: client for client, sql in SYNC_FIELDS.items()}


def plan_client_import(catalog, staged, rows, mob_ids, *, include_names=False):
    changes, skipped = [], []
    for mob_id in mob_ids:
        if not 1 <= mob_id < len(catalog.records) or mob_id not in rows:
            continue
        client = catalog.row(mob_id) | staged.get(mob_id, {})
        server = rows[mob_id]
        for key, sql_key in SYNC_FIELDS.items():
            if key == "Name" and not include_names:
                continue
            before, stored = client[key], server.get(sql_key)
            if before == stored:
                continue
            field = CLIENT_BY_KEY[key]
            try:
                after = field.parse(stored)
            except ValueError:
                skipped.append((mob_id, field.label, stored, field.range_text))
                continue
            if after != before:
                changes.append((mob_id, key, before, after))
    return changes, skipped


class MonsterCatalog:
    def __init__(self, raw):
        self.raw = raw
        plain, self.writable = seed.decode(raw)
        reader = Cursor(plain, "Monster.SData")
        count = reader.word()
        if count > min(U16 + 1, (len(plain) - reader.position) // (BODY + 4)):
            raise ValueError(appmessage("invalid_monster_sdata_record_count"))
        self.records = tuple((reader.string(), reader.take(BODY)) for _ in range(count))
        if reader.position != len(plain):
            raise ValueError(appmessage("unexpected_trailing_bytes_in_monster_sdata"))

    read = staticmethod(read_file)

    @classmethod
    def open(cls, path):
        return cls(cls.read(path))

    def row(self, mob_id):
        name, body = self.records[mob_id]
        return {"Name": decode_game_text(name), **{
            field.key: int.from_bytes(body[field.offset:field.offset + field.width], "little")
            for field in CLIENT_FIELDS if field.width
        }}

    def encode(self, edits):
        if not edits:
            return self.raw
        if not self.writable:
            raise ValueError(appmessage("this_monster_sdata_encryption_header_is_read_only"))
        for mob_id in edits:
            if not 0 <= mob_id < len(self.records):
                raise ValueError(appmessage("unknown_client_mobid_0", f'{mob_id}'))
        output = bytearray(WORD.pack(len(self.records)))
        expected = {}
        for mob_id, (name, payload) in enumerate(self.records):
            if mob_id in edits:
                body = bytearray(payload)
                expected[mob_id] = self.row(mob_id)
                for key, value in edits[mob_id].items():
                    field = CLIENT_BY_KEY[key]
                    value = field.parse(value)
                    expected[mob_id][key] = value
                    if not field.width:
                        if value != decode_game_text(name):
                            name = value.encode("utf-8")
                    else:
                        start = field.offset
                        body[start:start + field.width] = value.to_bytes(field.width, "little")
                payload = bytes(body)
            output.extend(WORD.pack(len(name)))
            output.extend(name)
            output.extend(payload)
        raw = seed.encode_like(self.raw, bytes(output))
        checked = MonsterCatalog(raw)
        if any(checked.row(mob_id) != row for mob_id, row in expected.items()):
            raise ValueError(appmessage("monster_sdata_failed_round_trip_verification"))
        return raw


def mob_rows(database):
    columns = ", ".join(f"m.{quote(field.key)}" for field in DB_FIELDS)
    sql = f'SELECT m."MobID", {columns} FROM "{TABLE}" AS m WHERE m."MobID" BETWEEN 1 AND ?'
    result = database.execute(sql, (U16,)).fetchall()
    counts = Counter(row[0] for row in result)
    return {row[0]: dict(zip(DB_BY_KEY, row[1:])) for row in result if counts[row[0]] == 1}


def read_mobs(path):
    with closing(read_database(path)) as database:
        return mob_rows(database)


def drop_rate_max(slot):
    return 100 if slot < 7 else 1_000_000


def drop_rows(database):
    if not database.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name=? COLLATE NOCASE", (DROPS,)).fetchone():
        return None
    rows = {}
    for mob, slot, grade, rate in database.execute(
        f'SELECT "MobID", "ItemOrder", "Grade", "DropRate" FROM "{DROPS}" WHERE "ItemOrder" BETWEEN 1 AND 9 '
        'ORDER BY "MobID", "ItemOrder", "Grade", "DropRate"',
    ):
        rows.setdefault(mob, {}).setdefault(slot, []).append((grade, rate))
    return rows


def read_monster_db(path):
    with closing(read_database(path)) as database:
        database.execute("BEGIN")
        return mob_rows(database), drop_rows(database)


def save_mobs(path, baseline, edits, backup_root, *, drop_baseline=None, drop_edits=None):
    if not edits and not drop_edits:
        raise ValueError(appmessage("no_sqlite_edits_to_save"))
    if drop_edits and drop_baseline is None:
        raise ValueError(appmessage("reload_the_sqlite_drop_table_before_saving"))
    path = path.resolve(strict=True)
    with closing(connect(path.as_uri() + "?mode=rw", uri=True, timeout=5)) as database, database:
        database.execute("PRAGMA trusted_schema=OFF")
        database.execute("PRAGMA foreign_keys=ON")
        database.execute("PRAGMA synchronous=FULL")
        database.execute("BEGIN IMMEDIATE")
        assert_safe_table(database, TABLE)
        current = mob_rows(database)
        current_drops = drop_rows(database)
        if drop_edits:
            assert_safe_table(database, DROPS)
            for mob_id, slots in drop_edits.items():
                if mob_id not in current:
                    raise ValueError(appmessage("mob_0_is_missing_from_sqlite", f'{mob_id}'))
                for slot, (grade, rate) in slots.items():
                    previous = drop_baseline.get(mob_id, {}).get(slot, [])
                    stored = current_drops.get(mob_id, {}).get(slot, [])
                    if len(stored) > 1 or stored != previous:
                        raise ValueError(appmessage("mob_0_drop_slot_1_changed_or_is_duplicated", f'{mob_id}', f'{slot}'))
                    if not (1 <= slot <= 9 and 0 <= grade <= MAX_LOOT_GRADE and 0 <= rate <= drop_rate_max(slot)):
                        raise ValueError(appmessage("invalid_grade_or_chance_for_mob_0_drop_slot", f'{mob_id}', f'{slot}'))
        changes = {}
        for mob_id, patch in edits.items():
            old, stored = baseline.get(mob_id), current.get(mob_id)
            if old is None or stored is None or any(old[field] != stored[field] for field in patch):
                raise ValueError(appmessage("mob_0_changed_in_sqlite_reload_the_sqlite_data", f'{mob_id}'))
            fields = {}
            for name, value in patch.items():
                field = DB_BY_KEY[name]
                if field.read_only:
                    raise ValueError(appmessage("0_is_read_only", f'{name}'))
                fields[name] = field.parse(value)
            combined = stored | fields
            if fields.keys() & {"Money1", "Money2"} and combined["Money1"] + max(0, combined["Money2"] - 1) > U32:
                raise ValueError(appmessage("mob_0_the_highest_gold_payout_exceeds_1", f'{mob_id}', f'{U32:,}'))
            changes[mob_id] = fields
        backup_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        folder = Path(mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-Mobs-"), dir=backup_root))
        backup = folder / "rapture.sqlite"
        backup_sqlite(path, backup,
                      lambda copy: mob_rows(copy) == current and (not drop_edits or drop_rows(copy) == current_drops))
        sync_folder(folder)
        sync_folder(backup_root)
        for mob_id, fields in changes.items():
            values = ", ".join(f"{quote(name)} = ?" for name in fields)
            result = database.execute(f'UPDATE "{TABLE}" SET {values} WHERE "MobID" = ?', (*fields.values(), mob_id))
            if result.rowcount != 1:
                raise ValueError(appmessage("could_not_save_mob_0", f'{mob_id}'))
            current[mob_id] |= fields
        for mob_id, slots in (drop_edits or {}).items():
            for slot, (grade, rate) in slots.items():
                existing = current_drops.setdefault(mob_id, {})
                if slot in existing:
                    result = database.execute(
                        f'UPDATE "{DROPS}" SET "Grade"=?, "DropRate"=? WHERE "MobID"=? AND "ItemOrder"=?',
                        (grade, rate, mob_id, slot),
                    )
                    if result.rowcount != 1:
                        raise ValueError(appmessage("could_not_save_mob_0_drop_slot_1", f'{mob_id}', f'{slot}'))
                else:
                    database.execute(
                        f'INSERT INTO "{DROPS}" ("MobID", "ItemOrder", "Grade", "DropRate") VALUES (?, ?, ?, ?)',
                        (mob_id, slot, grade, rate),
                    )
                existing[slot] = [(grade, rate)]
        if mob_rows(database) != current:
            raise ValueError(appmessage("could_not_verify_the_sqlite_mob_edits"))
        if drop_edits and drop_rows(database) != current_drops:
            raise ValueError(appmessage("could_not_verify_the_sqlite_drop_edits"))
    return (current, current_drops), backup
