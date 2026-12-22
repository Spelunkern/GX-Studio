from dataclasses import dataclass
from .appmessage import Message, appmessage

MAX_LOOT_GRADE = 5000


@dataclass(frozen=True, slots=True)
class Field:
    name: str
    label: str
    section: str
    offset: int
    size: int = 1
    column: str = ""
    sql_max: int | None = None
    signed: bool = False

    def numeric_limits(self) -> tuple[int, int]:
        bits = 8 * self.size - int(self.signed)
        return (-(1 << bits) if self.signed else 0,
                self.sql_max if self.sql_max is not None else (1 << bits) - 1)

    def parse(self, value: str) -> str | int:
        if not self.size:
            try:
                encoded = value.encode("utf-8", errors="strict")
            except UnicodeEncodeError as error:
                raise ValueError(appmessage("this_text_contains_characters_that_cannot_be_encoded_in")) from error
            if "\0" in value or len(encoded) > 65535:
                raise ValueError(appmessage("enter_utf_8_text_up_to_65_535_bytes"))
            return value
        minimum, maximum = self.numeric_limits()
        value = value.strip()
        digits = value[1:] if self.signed and value.startswith("-") else value
        if not digits.isascii() or not digits.isdecimal() or len(digits) > 10:
            raise ValueError(appmessage("enter_an_integer_from_0_to_1", f'{minimum:,}', f'{maximum:,}'))
        number = int(value)
        if not minimum <= number <= maximum:
            raise ValueError(appmessage("enter_an_integer_from_0_to_1", f'{minimum:,}', f'{maximum:,}'))
        return number

    def sql_value(self, value: str | int) -> str | int:
        if self.name == "Count" and isinstance(value, int) and value > 1:
            return 255
        return value


IDENTITY = "Identity"
VISUAL = "Appearance"
REQUIREMENTS = "Requirements"
COMBAT = "Combat"
BONUSES = "Bonuses"
OTHER = "Shop and other"
CLASSES = (
    (Message("fighter"), "Attackfighter"), (Message("defender"), "Defensefighter"),
    (Message("fields_rogue"), "Patrolrogue"), (Message("archer"), "Shootrogue"),
    (Message("mage"), "Attackmage"), (Message("priest"), "Defensemage"),
)
STATS = ("Str", "Dex", "Rec", "Int", "Wis", "Luc")
COMBAT_WORDS = (
    (Message("fields_base_attack"), "Attack", "Effect1"), (Message("fields_attack_variance"), "AttackAdd", "Effect2"),
    (Message("defense"), "Def", "Effect3"), (Message("fields_magic_resistance"), "Resist", "Effect4"),
)
BONUS_WORDS = (
    (Message("hp"), "RecoveryHP", "ConstHP"), (Message("sp"), "RecoverySP", "ConstSP"),
    (Message("mp"), "RecoveryMP", "ConstMP"),
    *((stat.upper(), stat, "Const" + stat) for stat in STATS),
)
FIELDS = (
    Field("Name", Message("name_2"), IDENTITY, 0, 0, "ItemName"),
    Field("Description", Message("description"), IDENTITY, 1, 0),
    Field("Model", Message("model"), VISUAL, 2),
    Field("Icon", Message("icon"), VISUAL, 3),
    Field("MinLevel", Message("fields_required_level"), REQUIREMENTS, 4, 2, "Reqlevel"),
    Field("Country", Message("faction_2"), REQUIREMENTS, 6, 1, "Country"),
    *(Field(name, label, REQUIREMENTS, 7 + i, 1, name) for i, (label, name) in enumerate(CLASSES)),
    Field("Grow", Message("fields_grow_flag"), REQUIREMENTS, 13, 1, "Grow"),
    *(Field("Req" + stat, "Required " + stat.upper(), REQUIREMENTS, 16 + i * 2, 2,
            "Reqluc" if stat == "Luc" else "Req" + stat, None if stat == "Luc" else 32767)
      for i, stat in enumerate(STATS)),
    Field("ReqVG", Message("fields_vg_parameter"), REQUIREMENTS, 28, 2, "ReqVg", 32767),
    Field("ReqOG", Message("fields_character_restrictions"), REQUIREMENTS, 30, 1, "ReqOg"),
    Field("ReqIg", Message("fields_ig_parameter"), REQUIREMENTS, 31, 1, "ReqIg"),
    Field("Range", Message("fields_range_low_byte_of_skill_id"), COMBAT, 32, 1, "Range"),
    Field("AttackTime", Message("fields_attack_tier_skill_level"), COMBAT, 33, 1, "AttackTime"),
    Field("Attribute", Message("element"), COMBAT, 34, 1, "Attrib"),
    Field("Special", Message("fields_special_effect"), COMBAT, 35, 1, "Special"),
    Field("Slot", Message("fields_sockets"), COMBAT, 36, 1, "Slot"),
    Field("Quality", Message("fields_durability"), COMBAT, 37, 2, "Quality"),
    *(Field(name, label, COMBAT, 39 + i * 2, 2, column, 32767)
      for i, (label, name, column) in enumerate(COMBAT_WORDS)),
    *(Field(name, label, BONUSES, 47 + i * 2, 2, column, 32767)
      for i, (label, name, column) in enumerate(BONUS_WORDS)),
    Field("Speed", Message("fields_movement_speed"), BONUSES, 65, 1, "Speed"),
    Field("Exp", Message("fields_flat_damage_absorption"), BONUSES, 66, 1, "Exp"),
    Field("Type2", Message("fields_client_flag_2"), OTHER, 14),
    Field("Type3", Message("fields_client_flag_3"), OTHER, 15),
    Field("BuyPrice", Message("fields_buy_price"), OTHER, 67, 4, "Buy", 2147483647),
    Field("SellPrice", Message("fields_sell_price"), OTHER, 71, 4, "Sell", 2147483647),
    Field("Grade", Message("fields_loot_group"), OTHER, 75, 2, "Grade"),
    Field("Drop", Message("fields_loot_limit_selector"), OTHER, 77, 2, "Drop"),
    Field("Server", Message("fields_server_flag"), OTHER, 79, 1, "Server"),
    Field("Count", Message("fields_native_stack_flag"), OTHER, 80, 1, "Count"),
)
FIELDS_BY_NAME = {field.name: field for field in FIELDS}


# A native free placeholder, like the many "???177" records of Item.SData:
# hidden, no properties and every value zero, still stackable.
PLACEHOLDER_NAME = "???177"
PLACEHOLDER_SETTINGS = {"Name": PLACEHOLDER_NAME, "Description": "???", "Icon": 1,
                        "Type2": 100, "Type3": 100, "Count": 255}


def placeholder_values() -> dict[str, str | int]:
    """Field values that turn an item into a native placeholder."""
    return {field.name: PLACEHOLDER_SETTINGS.get(field.name, "" if not field.size else 0) for field in FIELDS}
