from .appmessage import Message

from .equipment_models import ARMOR_TYPES, CAPE_TYPES, WEAPON_TYPES
from .fields import CLASSES

StatRow = tuple[tuple[str, str], ...]
REQUIREMENTS = ((Message("level"), "MinLevel"), (Message("faction_2"), "Country"))
STATS = (
    ((Message("str"), "Str"), (Message("dex"), "Dex"), (Message("rec"), "Rec")),
    ((Message("luc"), "Luc"), (Message("int"), "Int"), (Message("wis"), "Wis")),
)
POOLS = ((Message("hp"), "RecoveryHP"), (Message("sp"), "RecoverySP"), (Message("mp"), "RecoveryMP"))
PRICES = ((Message("buy"), "BuyPrice"), (Message("sell"), "SellPrice"), (Message("restrict"), "ReqOG"))
CRAFT = ((Message("oj_rolls"), "Server"), (Message("oj_max"), "ReqWis"), (Message("drop_group"), "Grade"))
ACCESSORIES = (22, 23, 37, 38, 40, 41)
HIDDEN_EQUIPMENT_FIELDS = frozenset(("Count", "Drop", "Quality", "Special"))
ATTACK_SPEED_NAMES = (
    Message("none"), Message("ext_slow"), Message("very_slow"), Message("slow"), Message("a_bit_slow"),
    Message("normal"), Message("a_bit_fast"), Message("fast"), Message("very_fast"), Message("ext_fast"),
)


def profile(family: int) -> str:
    if family in WEAPON_TYPES:
        return "shield" if WEAPON_TYPES[family] == 19 else "weapon"
    if family in ARMOR_TYPES:
        return "chest" if ARMOR_TYPES[family] == "upper" else "armor"
    if family in CAPE_TYPES:
        return "cape"
    if family in ACCESSORIES:
        return "accessory"
    if family == 42:
        return "mount"
    if family in (120, 121, 125, 150):
        return "costume"
    return ""


def rows_for(family: int) -> tuple[tuple[str, tuple[StatRow, ...]], ...]:
    kind = profile(family)
    if not kind:
        return ()
    if kind == "mount":
        return (
            (Message("characteristics_2"), (((Message("seats"), "AttackTime"), (Message("speed"), "Speed"), (Message("cooldown"), "ReqIg")),)),
            (Message("prices"), (PRICES,)),
        )
    if kind == "costume":
        return (
            (Message("characteristics_2"), (
                ((Message("base_atk"), "Attack"), (Message("max_atk"), "AttackAdd")),
                ((Message("def"), "Def"), (Message("resist"), "Resist"), (Message("absorb"), "Exp")),
                ((Message("atk_speed_2"), "AttackTime"), (Message("equipment_movement_speed"), "Speed")),
            )),
            (Message("bonuses"), (*STATS, POOLS)),
            ("", (CRAFT, PRICES)),
        )
    if kind == "weapon":
        combat = (
            ((Message("attack_2"), "Attack"), (Message("equipment_fields_up_to"), "AttackAdd"), (Message("elem"), "Attribute")),
            ((Message("range"), "Range"), (Message("atk_speed"), "AttackTime"), (Message("equipment_movement_speed"), "Speed")),
            ((Message("absorb"), "Exp"), (Message("slots"), "Slot")),
        )
    else:
        combat = (
            ((Message("def"), "Def"), (Message("resist"), "Resist"), (Message("absorb"), "Exp")),
            ((Message("atk_speed_2"), "AttackTime"), (Message("equipment_movement_speed"), "Speed"), (Message("slots"), "Slot")),
        )
        if kind == "chest":
            combat += (((Message("elem"), "Attribute"), (Message("cloak_fit"), "ReqVG")),)
        if family in (22, 23, 40):
            combat = (((Message("base_atk"), "Attack"), (Message("max_atk"), "AttackAdd")), *combat)
    return (
        (Message("characteristics_2"), combat),
        (Message("bonuses"), (*STATS, POOLS)),
        ("", (CRAFT, ((Message("enchant_id"), "ReqLuc"),), PRICES)),
    )


def editable_fields(family: int) -> set[str] | None:
    sections = rows_for(family)
    if not sections:
        return None
    fields = {"Name", "Description", "Icon", "ReqDex", *(name for _, name in CLASSES), *(name for _, name in REQUIREMENTS)}
    fields.update(name for _, rows in sections for row in rows for _, name in row)
    if profile(family) == "mount":
        fields.add("Range")
    elif profile(family) != "accessory":
        fields.add("Model")
    return fields


def choices_for(family: int, name: str) -> tuple[tuple[int, str], ...]:
    kind = profile(family)
    if not kind:
        return ()
    if name == "Slot":
        return tuple((i, str(i)) for i in range(7))
    if name == "ReqVG" and kind == "chest":
        return ((0, "Default (1)"), *((i, str(i)) for i in range(1, 9)))
    if name == "AttackTime" and kind == "weapon":
        return tuple(enumerate(ATTACK_SPEED_NAMES))
    if name == "AttackTime" and kind == "mount":
        return ((1, "Driver only"), (2, "Two riders"))
    if name == "Speed" and kind == "mount":
        return ((4, "4 · 7 units/s"), (5, "5 · 8 units/s"))
    return ()
