"""Edit the server's WorldDrops.ini without rewriting unrelated sections."""

import ast
from dataclasses import dataclass
from decimal import Decimal
import json
from pathlib import Path
import re

from .appmessage import appmessage
from .fields import MAX_LOOT_GRADE
from .install import save_model_table

MAX_INDEX = (1 << 63) - 1
FIELDS = ("Description", "Grade", "MinLevel", "MaxLevel", "DropChance")
_TOKEN = re.compile(r'/\*.*?\*/|"(?:[^"\\]|\\.)*"', re.S)
_SECTION = re.compile(r"[ \t]*\[([^\]]+)\]")
_FIELD = re.compile(r"[ \t]*([^=;#/][^=]*?)\s*=\s*")
_VALUE = re.compile(r'"(?:[^"\\]|\\.)*"|(?:(?!//|;).)*')


def unsigned(text, maximum):
    if not re.fullmatch(r"[0-9]+", text) or not 0 <= int(text) <= maximum:
        raise ValueError(appmessage("expected_a_whole_number_from_0_to_0", f'{maximum}'))
    return int(text)


@dataclass(frozen=True, slots=True)
class WorldDrop:
    index: int
    description: str
    grade: int
    min_level: int
    max_level: int
    chance: str

    def values(self):
        chance = self.chance.strip()
        if (not re.fullmatch(r"(?:[0-9]+(?:\.[0-9]{0,8})?|\.[0-9]{1,8})", chance)
                or not 0 <= Decimal(chance) <= 100):
            raise ValueError(appmessage("chance_must_be_0_100_with_up_to_eight"))
        if not 1 <= self.index <= MAX_INDEX or not 1 <= self.grade <= MAX_LOOT_GRADE:
            raise ValueError(appmessage("use_a_positive_rule_id_and_grade_1_0", f'{MAX_LOOT_GRADE}'))
        if not 1 <= self.min_level <= self.max_level <= 65535:
            raise ValueError(appmessage("use_an_ordered_level_range_from_1_to_65535"))
        return (json.dumps(self.description, ensure_ascii=False), str(self.grade),
                str(self.min_level), str(self.max_level), chance)


class WorldDrops:
    def __init__(self, raw: bytes):
        self.raw = raw
        self.text = raw.decode("utf-8-sig")
        self.newline = "\r\n" if "\r\n" in self.text else "\n"
        visible = _TOKEN.sub(
            lambda m: m[0] if m[0].startswith('"') else re.sub(r"[^\r\n]", " ", m[0]), self.text,
        )
        self.sections = {}
        section = None
        offset = 0
        for line in visible.split("\n"):
            if hit := _SECTION.match(line):
                if section is not None:
                    section[1] = offset
                section = None
                name = hit[1].strip()
                if name.upper().startswith("DROP_"):
                    index = unsigned(name[5:], MAX_INDEX)
                    if not index or index in self.sections:
                        raise ValueError(appmessage("invalid_or_duplicate_world_drop_section_0", f'{name}'))
                    section = self.sections[index] = [offset, len(visible), {}]
            elif section is not None and (field := _FIELD.match(line.rstrip("\r\n"))):
                name = field[1].strip().upper()
                value = _VALUE.match(line.rstrip("\r\n"), field.end())
                length = len(value[0].rstrip())
                section[2][name] = (offset + value.start(), offset + value.start() + length)
            offset += len(line) + 1
        self.rules = {}
        for index, (_, _, spans) in sorted(self.sections.items()):
            def value(key):
                start, end = spans.get(key.upper(), (0, 0))
                return self.text[start:end]

            description = value("Description")
            if description.startswith('"'):
                try:
                    description = ast.literal_eval(description)
                except (ValueError, SyntaxError) as error:
                    raise ValueError(appmessage("invalid_description_in_drop_0", f'{index}')) from error
            try:
                rule = WorldDrop(index, description, unsigned(value("Grade"), MAX_LOOT_GRADE),
                                 unsigned(value("MinLevel"), 65535), unsigned(value("MaxLevel"), 65535),
                                 value("DropChance"))
                rule.values()
            except ValueError as error:
                raise ValueError(appmessage("drop_0_1", f'{index}', f'{error}')) from error
            self.rules[index] = rule

    @classmethod
    def open(cls, path: Path):
        return cls(path.read_bytes())

    def encode(self, rules):
        text = self.text
        newline = self.newline
        for index, (start, end, spans) in sorted(self.sections.items(), key=lambda row: row[1][0], reverse=True):
            rule = rules.get(index)
            if rule is None:
                text = text[:start] + text[end:]
            elif rule != self.rules[index]:
                changes = []
                for field, value, old in zip(FIELDS, rule.values(), self.rules[index].values()):
                    if value == old:
                        continue
                    if span := spans.get(field.upper()):
                        changes.append((*span, value))
                    else:
                        line = ("" if text[:end].endswith("\n") else newline) + f"{field}={value}{newline}"
                        changes.append((end, end, line))
                for a, b, value in sorted(changes, reverse=True):
                    text = text[:a] + value + text[b:]
        for index in sorted(rules.keys() - self.rules.keys()):
            rule = rules[index]
            if text and not text.endswith("\n"):
                text += newline
            if text and not text.endswith(newline * 2):
                text += newline
            text += f"[Drop_{index}]{newline}" + "".join(
                f"{field}={value}{newline}" for field, value in zip(FIELDS, rule.values())
            )
        raw = text.encode("utf-8-sig" if self.raw.startswith(b"\xef\xbb\xbf") else "utf-8")
        if WorldDrops(raw).rules != rules:
            raise ValueError(appmessage("could_not_verify_the_staged_world_drop_rules"))
        return raw

    def save(self, path, rules, backups):
        return save_model_table(path, self, self.encode(rules), backups,
                                format_name="WorldDrops", read=Path.read_bytes)
