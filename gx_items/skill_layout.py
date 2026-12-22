import re

from .appmessage import Message

from .fields import CLASSES
from .item_view import ELEMENTS, FACTIONS
from .skill_catalog import LEGACY, SKILL_FIELDS, SKILL_FIELDS_BY_NAME

TOON, NOSS = range(2)
WEAPONS = (Message("1h_sword"), Message("2h_sword"), Message("1h_axe"), Message("2h_axe"), Message("dual_swords"), Message("spear"), Message("1h_blunt"), Message("2h_blunt"),
           Message("reverse_sword"), Message("dagger"), Message("javelin"), Message("staff"), Message("bow"), Message("crossbow"), Message("knuckles"), Message("shield"))
CLASS_FIELDS = tuple(key for _, key in CLASSES)
WEAPON_FIELDS = (*(f"NeedWeapon{i}" for i in range(1, 16)), "Shield")
FAMILIES = {
    0: Message("none"), 1: Message("weapon_power_up"), 2: Message("backpack"), 4: Message("passive_defense"), 5: Message("interpretation"),
    6: Message("potential_defense"), 8: Message("weapon_mastery"), 10: Message("defense_power_up"), 21: Message("unique_hit_attack"),
    22: Message("multiple_hit_attack"), 23: Message("eraser"), 25: Message("hp_mp_sp_reduction"), 27: Message("energy_drain"), 41: Message("healing"),
    42: Message("dispel"), 43: Message("sacrifice"), 61: Message("periodical_debuff"), 62: Message("subtracting_debuff"), 63: Message("flite"),
    64: Message("stun"), 65: Message("immobilize"), 66: Message("sleep"), 67: Message("prevent_attack"), 68: Message("remove_attribute"), 69: Message("taunt"),
    72: Message("provoke"), 74: Message("energy_blackhole"), 75: Message("mental_storm_confusion"), 76: Message("soul_menace"),
    77: Message("mental_storm_distortion"), 81: Message("periodical_heal"), 82: Message("buff_noss"), 83: Message("damage_reflection"),
    84: Message("fire_thorn"), 85: Message("block_magic_attack"), 86: Message("block_shooting_attack"), 87: Message("health_assistant"),
    88: Message("stealth"), 90: Message("evolution_degeneration"), 91: Message("ability_exchange"), 92: Message("untouchable"), 93: Message("detection"),
    94: Message("elemental_attack"), 95: Message("elemental_protection"), 96: Message("dance_of_death"), 97: Message("mass_ambush"),
    98: Message("etain_shield"), 101: Message("trap"), 102: Message("fire_bush"), 121: Message("resurrection"), 122: Message("soul_burn"),
    123: Message("scouting"), 125: Message("town_portal"), 126: Message("mental_impact"), 1062: Message("cure_of_goddess"),
}
STATS = {
    0: Message("none"), 1: Message("health_base"), 2: Message("mana_base"), 3: Message("stamina_base"), 4: Message("strength_str"),
    5: Message("reaction_rec"), 6: Message("intelligence_int"), 7: Message("wisdom_wis"), 8: Message("dexterity_dex"), 9: Message("luck_luc"),
    10: Message("health_regain"), 11: Message("stamina_regain"), 12: Message("mana_regain"), 13: Message("sp_cost_reduction"), 14: Message("mp_cost_reduction"),
    15: Message("attack_range"), 16: Message("attack_speed"), 17: Message("movement_speed"), 18: Message("critical_attack_rate"), 19: Message("spell_cooldown_time"),
    20: Message("physical_attack_rate"), 21: Message("shooting_attack_rate"), 22: Message("magic_attack_rate"), 23: Message("physical_attack_power"),
    24: Message("shooting_attack_power"), 25: Message("magic_attack_power"), 26: Message("physical_defense"), 27: Message("shooting_defense"),
    28: Message("magic_resistance"), 29: Message("physical_evasion_rate"), 30: Message("shooting_evasion_rate"), 31: Message("magic_evasion_rate"),
    32: Message("disable_physical_attack"), 33: Message("disable_shooting_attack"), 34: Message("disable_magic_attack"),
    35: Message("experience_gain_rate"), 38: Message("experience_loss_rate"), 39: Message("warehouse_recall"), 44: Message("gold_drop_rate"),
    47: Message("47_kill_bonus"), 48: Message("48_damage_absorption"),
}
REFLECT_FIELDS = {f"AbilityValue{i + 1}": label for i, label in enumerate((Message("physical"), Message("ranged"), Message("magic")))}
COMBOS = {field: dict(enumerate(options)) for field, options in {
    "Country": FACTIONS,
    "Grow": (Message("easy_or_higher"), Message("normal_or_higher"), Message("difficult_or_higher"), Message("ultimate")),
    "TypeShow": (Message("noss_other"), Message("passive"), Message("basic"), Message("combat"), Message("special_2")),
    "TypeAttack": (Message("passive"), Message("physical_attack"), Message("shooting_attack"), Message("magic_attack")),
    "TypeEffect": (Message("buff_noss_2"), Message("basic_damage"), Message("healing_dispel"), Message("debuff"), Message("buff"), Message("fixed_damage"), Message("other")),
    "TargetType": (Message("default"), Message("field_trap"), Message("caster"), Message("selected_target"), Message("party"), Message("party_nearby_allies"),
                   Message("enemies_near_caster"), Message("enemies_near_target_selected_ally"), Message("raid_healing_or_buff")),
    "AttrType": ELEMENTS,
    "StateType": (Message("none"), Message("sleep"), Message("stun"), Message("silence"), Message("darkness"), Message("immobilize"), Message("slow"), Message("flat_damage"),
                  Message("death_s_touch"), Message("hp_damage_over_time"), Message("sp_damage_over_time"), Message("mp_damage_over_time"),
                  Message("mental_smasher"), Message("lower_attack_or_defense"), Message("slump_shot"), Message("misfortunate")),
    "FixRange": (Message("seconds"), Message("hours_persists_on_death"), Message("seconds_persists_on_death")),
    "DefenceType": (Message("none"), Message("melee_attacks"), Message("ranged_attacks"), Message("magical_attacks")),
    "DamageType": (Message("fixed_damage_2"), Message("attack_power_plus_bonus"), Message("attack_power_multiplier"), Message("caster_pool_percentage"),
                   Message("target_pool_percentage_reduction"), Message("target_pool_percentage_damage"),
                   Message("skill_layout_6_attack_rec_multiplier"), Message("skill_layout_7_attack_rec_fixed_bonus")),
}.items()}
COMBOS.update({f"AbilityType{i}": STATS for i in range(1, 4)})
COMBOS["TypeDetail"] = FAMILIES
COMBOS["TimeDamageType"] = {
    0: Message("skill_layout_0_fixed_periodic_damage"),
    3: Message("skill_layout_3_current_pool_multiplier"),
    4: Message("skill_layout_4_max_pool_percentage"),
    5: Message("skill_layout_5_current_pool_percentage"),
    12: Message("skill_layout_12_doubling_poison"),
}
OPTION_HELP = {
    "TypeDetail": {
        74: Message("forced_movement_toward_the_caster_attacks_and_spells_are"),
        75: Message("forced_running_in_random_directions_attacks_and_spells_are"),
        76: Message("forced_running_away_from_the_caster_s_position_at"),
        77: Message("warps_the_affected_player_s_view_of_the_world"),
        84: Message("pulses_damage_around_the_caster_as_used_by_fire"),
        96: Message("bypasses_spell_preparation_and_chain_requirements_while_active_reuse"),
        97: Message("conceals_nearby_allies_and_the_caster_movement_attacks_and"),
        98: Message("blocks_the_damage_and_status_of_incoming_debuff_skills"),
        126: Message("selects_the_caster_once_for_the_player_or_makes"),
    },
    "DamageType": {
        6: Message("adds_effective_rec_multiplied_by_hp_damage_to_a"),
        7: Message("adds_effective_rec_and_the_hp_damage_value_to"),
    },
    "TimeDamageType": {
        12: Message("for_detail_61_the_time_damage_fields_set_the"),
    },
}
for slot in range(1, 4):
    OPTION_HELP[f"AbilityType{slot}"] = {48: "Adds the listed amount of flat damage absorption."}

COMBOS["Weapon1"] = COMBOS["Weapon2"] = {0: Message("none"), **dict(enumerate(WEAPONS[:-1], 1)), 19: Message("shield")}
COMBOS["ChangeType"] = {0: Message("none"), 10: Message("skill_layout_evolution_1"), 11: Message("skill_layout_evolution_2"), 12: Message("skill_layout_evolution_3"),
                        100: Message("skill_layout_disguise"), 101: Message("skill_layout_degeneration"), 102: Message("skill_layout_monster_copy")}

LIST_FIELDS = (
    ("ID", Message("id"), 78), ("Name", Message("name_2"), 135), ("StateType", Message("state"), 50), ("TypeDetail", Message("type"), 156),
    ("DamageType", Message("dmg_type"), 66), ("Description", Message("desc"), 250),
)

RANK_LABELS = {
    "ReqLevel": Message("lvl"), "SkillPoint": Message("pts"), "SP": Message("cost_sp"), "MP": Message("cost_mp"), "ReadyTime": Message("cast"),
    "ResetTime": Message("reset"), "Chance": Message("chance"), "AttrType": Message("element"), "TargetType": Message("target"), "AttackRange": Message("dist"),
    "ApplyRange": Message("range"), "MultiAttack": Message("hits"), "KeepTime": Message("keep_time"), "Weaponvalue": Message("incr_speed"),
    "LimitHP": Message("hp_limit"), "DefenceValue": Message("defence"), "Description": Message("text"), "Arrow": Message("taunt"),
    "TimeDamageType": Message("periodic_type"), "PrevSkillID": Message("prev_skill"), "ChangeLevel": Message("monster_id"), "ChangeType": Message("form"), "DamageHP": Message("hp_damage"),
    **{f"AbilityValue{i}": f"Stat. {i}" for i in range(1, 4)},
}


def rank_title(name: str) -> str:
    return re.sub(r"\s*\bLvl?\s*\d*$", "", name.strip().removesuffix("...").rstrip(), flags=re.IGNORECASE).strip()


def pools(label: str, prefix: str):
    return label, tuple(f"{prefix}{pool}" for pool in ("HP", "SP", "MP"))


ABILITIES = (Message("abilities_2"), tuple(f"AbilityValue{i}" for i in range(1, 4)))
BASE_DAMAGE = pools(Message("skill_layout_base_damage"), "Damage")
EXTRA_DAMAGE = pools(Message("skill_layout_add_damage"), "AddDamage")
PERIODIC_DAMAGE = pools(Message("skill_layout_time_damage"), "TimeDamage")
HEAL = pools(Message("heal"), "Heal")
PERIODIC_HEAL = pools(Message("skill_layout_heal_over_time"), "TimeHeal")
REFLECTION = (Message("reflection"), tuple(REFLECT_FIELDS))
WEAPON_PASSIVES = frozenset((1, 8, 10))
STAT_FAMILIES = frozenset((4, 6, 21, 22, 62, 64, 65, 67, 82, 91))
DETAIL_COLUMNS = {
    21: (ABILITIES, BASE_DAMAGE), 22: ("MultiAttack", ABILITIES, BASE_DAMAGE),
    25: (BASE_DAMAGE, EXTRA_DAMAGE), 27: (BASE_DAMAGE,), 41: (HEAL,), 61: (BASE_DAMAGE, "TimeDamageType", PERIODIC_DAMAGE),
    62: (BASE_DAMAGE, ABILITIES), 63: (BASE_DAMAGE, PERIODIC_DAMAGE),
    64: (ABILITIES, "DamageHP"), 65: (ABILITIES, "DamageHP"), 66: ("DamageHP",), 67: (BASE_DAMAGE, ABILITIES),
    69: ("Arrow",), 72: ("Arrow",), 74: (BASE_DAMAGE,), 81: (PERIODIC_HEAL,), 82: (ABILITIES,),
    83: (REFLECTION,), 84: (BASE_DAMAGE, "Arrow"), 85: ("DefenceValue",), 86: ("DefenceValue",),
    90: ("ChangeType", "ChangeLevel"), 91: (ABILITIES,), 101: (BASE_DAMAGE,), 102: ("DamageHP",), 126: ("DamageHP",),
}


def rank_columns(family: int, effect: int, state: int, *, noss: bool):
    requirements = ("ReqLevel", "SkillPoint") if noss else ("ReqLevel", "SkillPoint", "PrevSkillID")
    casting = ("SP", "MP", "ReadyTime", "ResetTime")
    ranges = ("TargetType", "AttackRange", "ApplyRange")
    if family in WEAPON_PASSIVES:
        return (*requirements, "Weaponvalue")
    if family == 2:
        return (*requirements, "Bag")
    if family in (4, 5, 6):
        extras = {4: (ABILITIES,), 5: ("Description",), 6: (ABILITIES, "LimitHP")}
        return (*requirements, *extras[family])
    duration = family in (72, 101, 102) or state in (1, 2, 3, 4, 5, 6, 9, 10, 11) or (effect in (3, 4) and family != 69)
    extra = DETAIL_COLUMNS.get(family, ())
    if noss:
        return (*requirements, *casting, "Chance", *ranges, *extra, "KeepTime", "FixRange")
    return (*requirements, *casting, "Chance", "AttrType", *ranges, *extra, *(("KeepTime",) if duration else ()))


def column_label(name: str) -> str:
    return RANK_LABELS[name] if name in RANK_LABELS else SKILL_FIELDS_BY_NAME[name].label


def additional_rank_fields(columns):
    visible = {field for column in columns for field in ((column,) if isinstance(column, str) else column[1])}
    visible.update(("Name", "Description", "SuccessValue"))
    return tuple(field.name for field in SKILL_FIELDS if field.name not in visible and field.section != LEGACY)
