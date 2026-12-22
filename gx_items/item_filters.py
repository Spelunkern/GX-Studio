"""List filters of Shaiya Studio's item pages (its header menus 180-187).

Each page has up to two independent groups; the first choice of a group shows
everything. Weapon and armor types follow shStudio's lists, with the second-set
helmets (66, 81) it leaves out of its own helmet filter.
"""
from collections.abc import Callable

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
    return title, (("All", None), *choices)


def _classes(names: tuple[str, ...]) -> Group:
    return _group("Class", *((name, _flag(field)) for name, (_, field) in zip(names, CLASSES)))


def _types(title: str, *choices: tuple) -> Group:
    return _group(title, *((name, _families(*families)) for name, *families in choices))


LIGHT = _classes(("Fighter", "Defender", "Ranger", "Archer", "Mage", "Priest"))
DARK = _classes(("Warrior", "Guardian", "Assassin", "Hunter", "Pagan", "Oracle"))
FACTION = _group("Faction", ("Light", _countries(0, 1, 2, 6)), ("Fury", _countries(3, 4, 5, 6)))

PAGE_FILTERS: dict[str, tuple[Group, ...]] = {
    "Light Gears": (LIGHT, _types(
        "Gear", ("Helmets", 16, 66, 72), ("Armors", 17, 67, 73), ("Pants", 18, 68, 74),
        ("Gauntlets", 20, 70, 76), ("Boots", 21, 71, 77))),
    "Dark Gears": (DARK, _types(
        "Gear", ("Caps", 31, 81, 87), ("Protectors", 32, 82, 88), ("Leggings", 33, 83, 89),
        ("Mufflers", 35, 85, 91), ("Walkers", 36, 86, 92))),
    "Light Weapons": (LIGHT, _types(
        "Weapon", ("One-Hand Swords", 1, 45), ("Two-Hand Swords", 2, 46), ("One-Hand Blunts", 7, 53),
        ("Two-Hand Blunts", 8, 55), ("Dual Swords", 5, 49), ("Spears", 6, 51), ("Bows", 13, 62),
        ("Crossbows", 14, 64), ("Daggers", 10, 58), ("Reverse Swords", 9, 57), ("Staffs", 12, 60),
        ("Knuckles", 15, 65), ("Shields", 19, 69, 75))),
    "Dark Weapons": (DARK, _types(
        "Weapon", ("One-Hand Axes", 3, 47), ("Two-Hand Axes", 4, 48), ("One-Hand Blunts", 7, 54),
        ("Two-Hand Blunts", 8, 56), ("Dual Axes", 5, 50), ("Spears", 6, 52), ("Bows", 13, 63),
        ("Javelins", 11, 59), ("Daggers", 10, 58), ("Reverse Swords", 9, 57), ("Staffs", 12, 61),
        ("Knuckles", 15, 65), ("Shields", 34, 84, 90))),
    "Accessories": (FACTION, _types(
        "Accessory", ("Amulets", 23, 96), ("Loops", 40, 97), ("Rings", 22, 37))),
    "Lapis": (_group("Linkable to", *((name, _flag(field)) for row in TARGET_ROWS for name, field in row)),),
    "Capes": (FACTION,),
    "Mounts": (FACTION,),
    "Consumables": (_group(
        "Goods", ("Quest Items", _families(27, 28, 29, 99)),
        ("Consumables", lambda family, value: family not in (27, 28, 29, 99))),),
}
