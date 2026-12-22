from dataclasses import dataclass
from pathlib import Path

from .appmessage import Message, appmessage
from . import seed
from .catalog import Cursor, MAX_BYTES, Scalar, WORD, decode_game_text, read_file
from .fields import CLASSES, Field
from .npc_skills import SKILL_BYTES, SKILL_RANKS

APPEARANCE = "Appearance"
REQUIREMENTS = "Requirements"
CAST = "Cast and Target"
DAMAGE = "Damage and Healing"
EFFECTS = "Effects"
LEGACY = "Legacy"
SkillKey = tuple[int, int]
SkillEdits = dict[SkillKey, dict[str, Scalar]]


def skill_field(name, label, section, offset, size=1, *, signed=False, client=False):
    return Field(name, label, section, offset, size, "" if client else name, signed=signed)


SKILL_FIELDS = (
    Field("Name", Message("name_2"), APPEARANCE, 0, 0, "SkillName"),
    Field("Description", Message("description"), APPEARANCE, 1, 0),
    skill_field("Icon", Message("icon"), APPEARANCE, 1, 2, client=True),
    skill_field("Animation", Message("animation"), APPEARANCE, 3, client=True),
    skill_field("VisualCode", Message("skill_catalog_visual_effect"), APPEARANCE, 4, 2, client=True),
    skill_field("Sound", Message("sound"), APPEARANCE, 6, 2, client=True),
    skill_field("ReqLevel", Message("skill_catalog_required_character_level"), REQUIREMENTS, 8, 2),
    skill_field("Country", Message("faction_2"), REQUIREMENTS, 10),
    *(skill_field(key, label, REQUIREMENTS, 11 + i) for i, (label, key) in enumerate(CLASSES)),
    skill_field("Grow", Message("skill_catalog_legacy_growth"), LEGACY, 17),
    skill_field("SkillPoint", Message("skill_points"), REQUIREMENTS, 18),
    skill_field("TypeShow", Message("skill_catalog_category"), REQUIREMENTS, 19),
    skill_field("TypeAttack", Message("skill_catalog_attack_type"), CAST, 20),
    skill_field("TypeEffect", Message("effect"), EFFECTS, 21),
    skill_field("TypeDetail", Message("skill_catalog_effect_detail"), EFFECTS, 22, 2),
    *(skill_field(f"NeedWeapon{i + 1}", f"Weapon {i + 1}", REQUIREMENTS, 24 + i) for i in range(15)),
    skill_field("Shield", Message("shield"), REQUIREMENTS, 39),
    skill_field("SP", Message("skill_catalog_sp_cost"), CAST, 40, 2),
    skill_field("MP", Message("skill_catalog_mp_cost"), CAST, 42, 2),
    skill_field("ReadyTime", Message("skill_catalog_cast_time_0_25_s_units"), CAST, 44),
    skill_field("ResetTime", Message("skill_catalog_cooldown_seconds"), CAST, 45, 2),
    skill_field("AttackRange", Message("skill_catalog_cast_range"), CAST, 47),
    skill_field("StateType", Message("skill_catalog_status_type"), EFFECTS, 48),
    skill_field("AttrType", Message("element"), DAMAGE, 49),
    skill_field("Disable", Message("skill_catalog_legacy_disable_flag"), LEGACY, 50, 2, signed=True),
    skill_field("PrevSkillID", Message("skill_catalog_linked_cooldown_skill_id"), REQUIREMENTS, 52, 2),
    skill_field("SuccessType", Message("skill_catalog_success_type"), CAST, 54),
    skill_field("SuccessValue", Message("skill_catalog_success_value"), CAST, 55),
    skill_field("TargetType", Message("target"), CAST, 56),
    skill_field("ApplyRange", Message("skill_catalog_effect_radius"), CAST, 57),
    skill_field("MultiAttack", Message("skill_catalog_multi_hit"), CAST, 58),
    skill_field("KeepTime", Message("skill_catalog_duration"), EFFECTS, 59, 2),
    skill_field("Weapon1", Message("skill_catalog_passive_weapon_1"), EFFECTS, 61),
    skill_field("Weapon2", Message("skill_catalog_passive_weapon_2"), EFFECTS, 62),
    skill_field("Weaponvalue", Message("skill_catalog_passive_weapon_bonus"), EFFECTS, 63),
    skill_field("Bag", Message("bag_2"), EFFECTS, 64),
    skill_field("Arrow", Message("skill_catalog_aggro"), EFFECTS, 65, 2),
    skill_field("DamageType", Message("skill_catalog_damage_type"), DAMAGE, 67),
    skill_field("TimeDamageType", Message("skill_catalog_periodic_damage_type"), DAMAGE, 74),
    *(skill_field(f"{key}{pool}", f"{label} {pool}", DAMAGE, offset + i * 2, 2, signed=signed)
      for key, label, offset, signed in (("Damage", "Damage", 68, False),
                                          ("TimeDamage", "Periodic damage", 75, False),
                                          ("AddDamage", "Extra damage", 81, False),
                                          ("Heal", "Healing", 96, True),
                                          ("TimeHeal", "Periodic healing", 102, True))
      for i, pool in enumerate(("HP", "SP", "MP"))),
    *(skill_field(f"Ability{kind}{i + 1}", f"Ability {i + 1} {label}", EFFECTS, offset + i * 3, size, signed=signed)
      for i in range(3) for kind, label, offset, size, signed in (("Type", "type", 87, 1, False),
                                                                   ("Value", "value", 88, 2, True))),
    skill_field("DefenceType", Message("skill_catalog_defense_type"), EFFECTS, 108),
    skill_field("DefenceValue", Message("skill_catalog_defense_value"), EFFECTS, 109),
    skill_field("LimitHP", Message("skill_catalog_hp_threshold"), EFFECTS, 110),
    skill_field("FixRange", Message("skill_catalog_duration_mode"), EFFECTS, 111),
    skill_field("ChangeType", Message("skill_catalog_transformation_type"), EFFECTS, 112, 2),
    skill_field("ChangeLevel", Message("skill_catalog_transformation_value"), EFFECTS, 114, 2),
)
SKILL_FIELDS_BY_NAME = {field.name: field for field in SKILL_FIELDS}
SKILL_SQL_FIELDS = tuple(field for field in SKILL_FIELDS if field.column)


@dataclass(frozen=True, slots=True)
class SkillRecord:
    start: int
    description: int
    body: int

    @property
    def end(self):
        return self.body + SKILL_BYTES


class SkillCatalog:
    filename = "Skill.SData"

    def __init__(self, raw: bytes):
        self.raw = raw
        self.plain, self.writable = seed.decode(raw)
        cursor = Cursor(self.plain)
        groups = cursor.word()
        if not 1 <= groups <= min(65535, (len(self.plain) - 4) // (SKILL_RANKS * (SKILL_BYTES + 8))):
            raise ValueError(appmessage("invalid_group_count_in_0", f'{self.filename}'))
        self.records: dict[SkillKey, SkillRecord] = {}
        for skill_id in range(1, groups + 1):
            for _ in range(SKILL_RANKS):
                start = cursor.position
                cursor.string()
                description = cursor.position
                cursor.string()
                body = cursor.position
                rank = cursor.take(SKILL_BYTES)[0]
                if not rank:
                    continue
                key = skill_id, rank
                if key in self.records:
                    raise ValueError(appmessage("duplicate_skill_0_rank_1", f'{skill_id}', f'{rank}'))
                self.records[key] = SkillRecord(start, description, body)
        if cursor.position != len(self.plain):
            raise ValueError(appmessage("unexpected_bytes_after_the_0_catalog", f'{self.filename}'))

    @classmethod
    def open(cls, path: Path):
        return cls(read_file(path))

    def value(self, key: SkillKey, field: Field) -> Scalar:
        record = self.records[key]
        if field.size:
            start = record.body + field.offset
            return int.from_bytes(self.plain[start:start + field.size], "little", signed=field.signed)
        start, end = (record.start, record.description) if not field.offset else (record.description, record.body)
        return decode_game_text(self.plain[start + WORD.size:end])

    def encode(self, edits: SkillEdits) -> bytes:
        if not edits:
            return self.raw
        if not self.writable:
            raise ValueError(appmessage("this_encrypted_file_is_read_only"))
        output = bytearray()
        offset = 0
        verified = {}
        for key in sorted(edits, key=lambda key: self.records[key].start):
            record = self.records[key]
            output.extend(self.plain[offset:record.start])
            body = bytearray(self.plain[record.body:record.end])
            strings = [self.plain[record.start:record.description], self.plain[record.description:record.body]]
            for name, raw in edits[key].items():
                field = SKILL_FIELDS_BY_NAME[name]
                value = field.parse(str(raw))
                if value == self.value(key, field):
                    continue
                if isinstance(value, int):
                    body[field.offset:field.offset + field.size] = value.to_bytes(field.size, "little", signed=field.signed)
                else:
                    _, nul, suffix = strings[field.offset][WORD.size:].partition(b"\0")
                    data = value.encode("utf-8") + nul + suffix
                    strings[field.offset] = WORD.pack(len(data)) + data
                verified[(key, field)] = value
            output.extend(b"".join((*strings, body)))
            offset = record.end
        if not verified:
            return self.raw
        output.extend(self.plain[offset:])
        raw = seed.encode_like(self.raw, bytes(output))
        if len(raw) > MAX_BYTES:
            raise ValueError(appmessage("the_0_catalog_exceeds_16_mib", f'{self.filename}'))
        parsed = type(self)(raw)
        if parsed.records.keys() != self.records.keys() or any(parsed.value(key, field) != value
                                                              for (key, field), value in verified.items()):
            raise ValueError(appmessage("0_failed_round_trip_verification", f'{self.filename}'))
        return raw

    def sql_rows(self):
        return {key: tuple(self.value(key, field) for field in SKILL_SQL_FIELDS) for key in self.records}


class NPCSkillCatalog(SkillCatalog):
    filename = "NpcSkill.SData"

    def __init__(self, raw: bytes):
        super().__init__(raw)
        for skill_id, rank in self.records:
            if rank > SKILL_RANKS:
                raise ValueError(appmessage("npc_skill_0_has_invalid_rank_1_gx_stores", f'{skill_id}', f'{rank}', f'{SKILL_RANKS}'))
