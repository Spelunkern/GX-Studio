"""List filters of Shaiya Studio's item pages (its header menus 180-187).

Each page has up to two independent groups; the first choice of a group shows
everything. Weapon and armor types follow shStudio's lists, with the second-set
helmets (66, 81) it leaves out of its own helmet filter.
"""
from collections.abc import Callable

from .appmessage import Message

from .fields import CLASSES
from .lapis_fields import TARGET_ROWS

Test = Callable[[int, Callable[[str], int]], bool]
Group = tuple[str, tuple[tuple[str, Test | None], ...]]


def _families(*families: int) -> Test:
    return lambda family, value: family in families


def _flag(field: str) -> Test:
    return lambda family, value: bool(value(field))


def _countries(*countries: int) -> Test:
    return lambda family, value: value("Country") in countries


def _group(title: str, *choices: tuple[str, Test]) -> Group:
    return title, ((Message("all"), None), *choices)


def _classes(names: tuple[str, ...]) -> Group:
    return _group(Message("class"), *((name, _flag(field)) for name, (_, field) in zip(names, CLASSES)))


def _types(title: str, *choices: tuple) -> Group:
    return _group(title, *((name, _families(*families)) for name, *families in choices))


LIGHT = _classes((Message("fighter"), Message("defender"), Message("ranger"), Message("archer"), Message("mage"), Message("priest")))
DARK = _classes((Message("warrior"), Message("guardian"), Message("assassin"), Message("hunter"), Message("pagan"), Message("oracle")))
FACTION = _group(Message("faction_2"), (Message("light"), _countries(0, 1, 2, 6)), (Message("fury"), _countries(3, 4, 5, 6)))

PAGE_FILTERS: dict[str, tuple[Group, ...]] = {
    "Light Gears": (LIGHT, _types(
        Message("item_filters_gear"), (Message("item_filters_helmets"), 16, 66, 72), (Message("item_filters_armors"), 17, 67, 73), (Message("pants"), 18, 68, 74),
        (Message("gauntlets"), 20, 70, 76), (Message("boots"), 21, 71, 77))),
    "Dark Gears": (DARK, _types(
        Message("item_filters_gear"), (Message("item_filters_caps"), 31, 81, 87), (Message("item_filters_protectors"), 32, 82, 88), (Message("item_filters_leggings"), 33, 83, 89),
        (Message("item_filters_mufflers"), 35, 85, 91), (Message("item_filters_walkers"), 36, 86, 92))),
    "Light Weapons": (LIGHT, _types(
        Message("weapon"), (Message("item_filters_one_hand_swords"), 1, 45), (Message("item_filters_two_hand_swords"), 2, 46), (Message("item_filters_one_hand_blunts"), 7, 53),
        (Message("item_filters_two_hand_blunts"), 8, 55), (Message("dual_swords"), 5, 49), (Message("item_filters_spears"), 6, 51), (Message("item_filters_bows"), 13, 62),
        (Message("item_filters_crossbows"), 14, 64), (Message("item_filters_daggers"), 10, 58), (Message("item_filters_reverse_swords"), 9, 57), (Message("item_filters_staffs"), 12, 60),
        (Message("knuckles"), 15, 65), (Message("item_filters_shields"), 19, 69, 75))),
    "Dark Weapons": (DARK, _types(
        Message("weapon"), (Message("item_filters_one_hand_axes"), 3, 47), (Message("item_filters_two_hand_axes"), 4, 48), (Message("item_filters_one_hand_blunts"), 7, 54),
        (Message("item_filters_two_hand_blunts"), 8, 56), (Message("item_filters_dual_axes"), 5, 50), (Message("item_filters_spears"), 6, 52), (Message("item_filters_bows"), 13, 63),
        (Message("item_filters_javelins"), 11, 59), (Message("item_filters_daggers"), 10, 58), (Message("item_filters_reverse_swords"), 9, 57), (Message("item_filters_staffs"), 12, 61),
        (Message("knuckles"), 15, 65), (Message("item_filters_shields"), 34, 84, 90))),
    "Accessories": (FACTION, _types(
        Message("item_filters_accessory"), (Message("item_filters_amulets"), 23, 96), (Message("item_filters_loops"), 40, 97), (Message("item_filters_rings"), 22, 37))),
    "Lapis": (_group(Message("item_filters_linkable_to"), *((name, _flag(field)) for row in TARGET_ROWS for name, field in row)),),
    "Capes": (FACTION,),
    "Mounts": (FACTION,),
    "Consumables": (_group(
        Message("item_filters_goods"), (Message("item_filters_quest_items"), _families(27, 28, 29, 99)),
        (Message("consumables"), lambda family, value: family not in (27, 28, 29, 99))),),
}
