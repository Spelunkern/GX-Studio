# ReqIg is the native reuse group for consumables. GX does not apply a delay
# to group 0 or unassigned groups.
CONSUMABLES = frozenset((25, 27, 28, 29, 38, 41, 43, 44, 78, 79, 80, 94, 99, 100, 101, 102, 103))
REUSE_SECONDS = {0: 0, 1: 15, 2: 20, 3: 25, 4: 30, 5: 60, 6: 120, 10: 600, 11: 2}


def spell_group_label(group: int) -> str:
    return f"{group} · {REUSE_SECONDS.get(group, 0)} s"


# GX's item-specific aliases match internal/itemtype/consumable_skill.go.
# Item.SData stores only the low byte of Range.
_GX_SPELL_ITEMS = {
    256: (100095, 100096, 100097),
    257: (100092, 100093, 100094),
    258: (100098, 100099, 100100),
    259: (100101, 100102, 100103),
    260: (100104, 100105, 100106),
    262: (100114,),
    263: (100118, 100119, 100120),
    264: (100121, 100122, 100123),
    265: (100124, 100125, 100126),
    268: (44089, 44152, 44225),
    269: (44090, 44154, 44224),
    270: (44091, 44153, 44223),
    271: (100134,),
    272: (100135,),
    273: (44213, 44214),
    274: (44217, 44218, 44221, 100200),
    275: (44219, 44220, 44222, 100201),
    276: (44099, 44100, 44101),
    277: (44102, 44103, 44104),
    278: (44105, 44106, 44107),
    279: (44108, 44109, 44110),
    280: (100145, 100146, 100147),
    281: (100148, 100149, 100150),
    282: (100151, 100152, 100153),
    283: (100154, 100155, 100156),
    284: (100157, 100158, 100159),
    285: (100160, 100161, 100162),
    327: (100255,),
}
_GX_SPELL_BY_ITEM = {item: skill for skill, items in _GX_SPELL_ITEMS.items() for item in items}


def resolved_skill_id(item_id: int, native: int, rank: int, special: int) -> int:
    if 1 <= rank <= 3 and special in (0, 50):
        skill = _GX_SPELL_BY_ITEM.get(item_id, native)
        if skill & 0xff == native:
            return skill
    return native
