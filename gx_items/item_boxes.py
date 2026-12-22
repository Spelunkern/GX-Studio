"""ItemBoxes.ini, the rewards GX World draws when a box item is opened."""

import ast
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
import re
from tempfile import mkdtemp

from .appmessage import appmessage
from .install import replace_file, sync_folder

FILE_NAME = "ItemBoxes.ini"
BOX_EFFECT = 42  # Items.Special of a box; its ReqVg is the box number
WEIGHTED, INDEPENDENT = 1, 2  # BoxType
GRADE, DIRECT = 1, 2  # ItemType
MAX_INDEX = 32767
MAX_WEIGHT = 1000
MAX_GRADE = 5000
QUEST_TYPES = (27, 28, 29)  # never drawn by grade
SCALE = 100_000_000  # units of one percent
_QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"')


@dataclass(frozen=True, slots=True)
class Box:
    index: int
    description: str = ""
    box_type: int = WEIGHTED
    item_type: int = DIRECT
    rewards: tuple = ()  # (grade or item id, weight or percent units)


def units(text):
    """A percentage with up to eight decimals as whole units."""
    text = text.strip()
    if not re.fullmatch(r"(?:[0-9]+(?:\.[0-9]{0,8})?|\.[0-9]{1,8})", text) or Decimal(text) > 100:
        raise ValueError(appmessage("a_chance_must_be_0_100_with_up_to"))
    return int(Decimal(text) * SCALE)


def percent(value):
    return f"{value // SCALE}.{value % SCALE:08d}".rstrip("0").rstrip(".")


def _check(box):
    where = f"Box {box.index}"
    if not 1 <= box.index <= MAX_INDEX or box.box_type not in (WEIGHTED, INDEPENDENT) \
            or box.item_type not in (GRADE, DIRECT) or not box.rewards:
        raise ValueError(appmessage("0_check_the_number_types_and_add_at_least", f'{where}'))
    limit = MAX_WEIGHT if box.box_type == WEIGHTED else 100 * SCALE
    for reward, chance in box.rewards:
        if not 1 <= reward <= (MAX_GRADE if box.item_type == GRADE else 2**31 - 1) or not 0 <= chance <= limit:
            raise ValueError(appmessage("0_a_reward_or_its_chance_is_out_of", f'{where}'))
    if box.box_type == WEIGHTED and not any(chance for _, chance in box.rewards):
        raise ValueError(appmessage("0_give_at_least_one_reward_a_weight_above", f'{where}'))


def parse(raw: bytes):
    """Boxes in number order. Mirrors the game's reader."""
    text = re.sub(r'"(?:[^"\\\n]|\\.)*"|/\*.*?\*/',
                  lambda m: m[0] if m[0][0] == '"' else "\n" * m[0].count("\n"),
                  raw.decode("utf-8-sig"), flags=re.S)
    sections, section = {}, None
    for line in text.split("\n"):
        line = line.strip()
        if line.startswith("["):
            name = line[1:].split("]")[0].strip().upper()
            if not re.fullmatch(r"BOX_[0-9]+", name):
                section = None
                continue
            section = sections.setdefault(int(name[4:]), {})
        elif section is not None and "=" in line and not line.startswith((";", "//", "#")):
            key, value = (part.strip() for part in line.split("=", 1))
            if value.startswith('"'):
                if not (quoted := _QUOTED.match(value)):
                    raise ValueError(appmessage("unclosed_quote_0", f'{line}'))
                value = ast.literal_eval(quoted[0])
            else:
                value = value.split("//")[0].split(";")[0].strip()
            section[key.upper()] = value
    boxes = []
    for index, keys in sorted(sections.items()):
        def number(text):
            if not re.fullmatch(r"[0-9]+", text):
                raise ValueError(appmessage("box_0_1_is_not_a_whole_number", f'{index}', f'{text!r}'))
            return int(text)

        box_type = number(keys.get("BOXTYPE", ""))
        rewards = []
        while (entry := keys.get(f"REWARD{len(rewards) + 1}")) is not None:
            parts = [part for part in re.split(r"[(),\s]+", entry) if part]
            if len(parts) != 2:
                raise ValueError(appmessage("box_0_each_reward_needs_an_item_and_a", f'{index}'))
            rewards.append((number(parts[0]), number(parts[1]) if box_type == WEIGHTED else units(parts[1])))
        if sum(key.startswith("REWARD") for key in keys) != len(rewards):
            raise ValueError(appmessage("box_0_reward_keys_must_be_consecutive_from_reward1", f'{index}'))
        box = Box(index, keys.get("DESCRIPTION", ""), box_type, number(keys.get("ITEMTYPE", "")), tuple(rewards))
        _check(box)
        boxes.append(box)
    return tuple(boxes)


def encode(boxes) -> bytes:
    boxes = tuple(sorted(boxes, key=lambda box: box.index))
    if len({box.index for box in boxes}) != len(boxes):
        raise ValueError(appmessage("two_boxes_have_the_same_number"))
    lines = ["; Box index matches ReqVg. BoxType 1 picks one reward by weight (0-1000).",
             "; BoxType 2 rolls each reward by literal percentage. ItemType 1 is grade, 2 is ItemID."]
    for box in boxes:
        _check(box)
        if not box.description.isprintable() and box.description:
            raise ValueError(appmessage("box_0_the_description_cannot_contain_line_breaks_or", f'{box.index}'))
        quoted = box.description.replace("\\", "\\\\").replace('"', '\\"')
        lines += ["", f"[Box_{box.index}]", f'Description="{quoted}"', f"BoxType={box.box_type}",
                  f"ItemType={box.item_type}"]
        lines += [f"Reward{n}={reward}, {chance if box.box_type == WEIGHTED else percent(chance)}"
                  for n, (reward, chance) in enumerate(box.rewards, 1)]
    raw = ("\n".join(lines) + "\n").encode("utf-8")
    if parse(raw) != boxes:
        raise ValueError(appmessage("could_not_verify_the_staged_boxes"))
    return raw


def read(path: Path):
    """The file's bytes, or None while it does not exist."""
    return path.read_bytes() if path.is_file() else None


def save(path: Path, before, raw: bytes, backups: Path) -> Path:
    if read(path) != before:
        raise ValueError(appmessage("0_changed_on_disk_reload_before_saving", f'{FILE_NAME}'))
    backups.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = Path(mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-ItemBoxes-"), dir=backups))
    if before is not None:
        replace_file(folder / FILE_NAME, before, allow_create=True)
    sync_folder(backups)
    replace_file(path, raw, allow_create=before is None)
    if read(path) != raw:
        raise ValueError(appmessage("could_not_verify_the_saved_file_backup_folder_0", f'{folder}'))
    return folder
