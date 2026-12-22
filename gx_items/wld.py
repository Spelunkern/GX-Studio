"""Lossless editing of Shaiya FLD and DUN world layouts."""

from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from struct import Struct

from .appmessage import Message, appmessage
from .catalog import decode_text

I32 = Struct("<i")
U16 = Struct("<H")
F32 = Struct("<f")
NUMBERS = {"i": I32, "f": F32, "byte": Struct("<B"), "short": Struct("<h")}
FIELD_SIZES = {"text": 256, **{kind: field.size for kind, field in NUMBERS.items()}}
BOX_DATA = Struct("<6f")
BOX = ("Min X", "Min Y", "Min Z", "Max X", "Max Y", "Max Z")
BASIS = tuple(f"{vector} {axis}" for vector in ("Position", "Forward", "Up") for axis in "XYZ")


def fields(kind, *names):
    return tuple((name, kind) for name in names)


NAME = fields("text", Message("filename"))


@dataclass(frozen=True, slots=True)
class Section:
    name: str
    fields: tuple
    start: int
    end: int
    counted: bool
    offsets: tuple[int, ...] | None = None
    owners: tuple[int, ...] = ()

    @property
    def record_size(self):
        return sum(FIELD_SIZES[kind] for _, kind in self.fields)

    @property
    def offset(self):
        return self.start + (4 if self.counted else 0)

    @property
    def count(self):
        return len(self.offsets) if self.offsets is not None else (self.end - self.offset) // self.record_size


class WorldLayout:
    def __init__(self, raw, terrain_masks=None, server_edit=None):
        self.raw = raw
        self.server_edit = server_edit
        self.terrain_masks = terrain_masks or {}
        self.sections = {}
        self.offset = 0
        self.kind = self.take(4).rstrip(b"\0")
        self.size = 0
        if self.kind == b"FLD":
            self.size = self.word()
            if not 2 <= self.size <= 8192:
                raise ValueError(appmessage("invalid_fld_map_size"))
            self.side = self.size // 2 + 1
            self.heights = self.offset
            self.take(self.side ** 2 * 2)
            self.texture_map = self.offset
            self.take(self.side ** 2)
            self.section(Message("terrain_layers"), fields("text", Message("texture")) + fields("f", Message("tile_size_gx"))
                         + fields("text", Message("sound")))
        elif self.kind != b"DUN":
            raise ValueError(appmessage("expected_a_fld_or_dun_world"))
        self.section(Message("layout"), NAME, counted=False)
        for name in ("Buildings", "Shapes", "Trees", "Grass", "VANI A", "VANI B", "Dungeons"):
            self.group(name)
        self.section(Message("mani_assets"), NAME)
        self.section(Message("mani_instances"), fields("i", Message("building"), Message("animation")) + fields("f", *BASIS))
        self.section(Message("effect_library"), NAME, counted=False)
        self.section(Message("effects"), fields("f", *BASIS) + fields("i", Message("effect")))
        self.take(12)
        self.group("Objects")
        self.section(Message("music_assets"), NAME)
        self.section(Message("music_zones"), fields("f", *BOX, Message("yaw")) + fields("i", Message("asset"), Message("unknown")))
        self.section(Message("sound_assets"), NAME)
        self.sound_zone_start = self.offset
        sound_zones, sound_links, zone_owners = [], [], []
        for zone in range(self.count(28)):
            sound_zones.append(self.offset)
            self.take(24)
            for _ in range(self.count(4)):
                sound_links.append(self.offset)
                zone_owners.append(zone)
                self.take(4)
        self.sound_zone_end = self.offset
        self.indexed(Message("sound_zones"), fields("f", *BOX), sound_zones)
        self.indexed(Message("sound_zone_links"), fields("i", Message("sound_index")), sound_links, zone_owners)
        self.section(Message("sounds"), fields("i", Message("asset")) + fields("f", Message("wld_x"), Message("wld_y"), Message("wld_z"), Message("radius")))
        self.section(Message("blockers"), fields("f", *BOX, Message("yaw")))
        self.section(Message("portals"), fields("f", *BOX) + fields("i", Message("parameter_3"))
                     + fields("text", Message("name_2"), Message("comment")) + fields("byte", Message("flag_1"))
                     + fields("short", Message("parameter_2_2")) + fields("byte", Message("flag_2"))
                     + fields("f", Message("target_x"), Message("target_y"), Message("target_z")))
        self.section(Message("spawn_areas"), fields("i", Message("parameter_1")) + fields("f", *BOX)
                     + fields("i", Message("parameter_2_2"), Message("parameter_3_2"), Message("parameter_4")))
        self.section(Message("named_areas"), fields("f", *BOX, Message("radius")) + fields("text", Message("text"), Message("comment"))
                     + fields("i", Message("mode"), Message("unknown")))
        self.npc_start = self.offset
        remaining = self.count(12)
        npcs, points, npc_owners = [], [], []
        while remaining:
            index = len(npcs)
            npcs.append(self.offset)
            self.take(24)
            patrol = self.count(12)
            if patrol >= remaining:
                raise ValueError(appmessage("npc_patrol_exceeds_the_remaining_wld_records"))
            for _ in range(patrol):
                points.append(self.offset)
                npc_owners.append(index)
                self.take(12)
            remaining -= patrol + 1
        self.npc_end = self.offset
        self.indexed(Message("npc_placements"), fields("i", Message("type"), Message("type_id"))
                     + fields("f", Message("wld_x"), Message("wld_y"), Message("wld_z"), Message("orientation")), npcs)
        self.indexed(Message("npc_patrol"), fields("f", Message("wld_x"), Message("wld_y"), Message("wld_z")), points, npc_owners)
        if self.kind == b"FLD":
            self.section(Message("sky"), fields("text", Message("sky"), Message("cloud_a"), Message("cloud_b")), counted=False)
        self.take(24)
        self.section(Message("fog"), fields("f", Message("red"), Message("green"), Message("blue"), Message("start"), Message("end")), counted=False)
        self.footer = self.offset
        if self.kind == b"DUN" and self.raw[self.offset:self.offset + 4] == b"GXSK":
            self.take(4)
            self.section(Message("sky"), fields("text", Message("sky"), Message("cloud_a"), Message("cloud_b")), counted=False)
            if self.offset != len(self.raw):
                raise ValueError(appmessage("invalid_gxsk_footer_length"))

    @classmethod
    def open(cls, path):
        return cls(Path(path).read_bytes())

    @classmethod
    def new(cls, kind, size=256):
        if kind not in (b"FLD", b"DUN"):
            raise ValueError(appmessage("expected_a_fld_or_dun_world"))
        if kind == b"FLD" and (not 2 <= size <= 8192 or size % 2):
            raise ValueError(appmessage("field_size_must_be_even_and_between_2_and"))
        raw = kind + b"\0"
        if kind == b"FLD":
            raw += I32.pack(size) + U16.pack(10000) * (size // 2 + 1) ** 2 + bytes((size // 2 + 1) ** 2 + 4)
        raw += bytes(256 + 7 * 8 + 8 + 256 + 4 + 12 + 8 + 10 * 4)
        if kind == b"FLD":
            raw += bytes(3 * 256)
        return cls(raw + bytes(24) + Struct("<5f").pack(128, 128, 128, 150, 200))

    def take(self, size):
        end = self.offset + size
        if size < 0 or end > len(self.raw):
            raise ValueError(appmessage("truncated_wld_at_byte_0", f'{self.offset}'))
        start, self.offset = self.offset, end
        return self.raw[start:end]

    def word(self):
        return I32.unpack(self.take(4))[0]

    def count(self, minimum_size):
        count = self.word()
        if not 0 <= count <= (len(self.raw) - self.offset) // minimum_size:
            raise ValueError(appmessage("invalid_wld_record_count_at_byte_0", f'{self.offset - 4}'))
        return count

    def section(self, name, layout, *, counted=True):
        start = self.offset
        section = Section(name, layout, start, start, counted)
        count = self.count(section.record_size) if counted else 1
        self.take(count * section.record_size)
        self.sections[name] = Section(name, layout, start, self.offset, counted)

    def indexed(self, name, layout, offsets, owners=()):
        self.sections[name] = Section(name, layout, 0, 0, False, tuple(offsets), tuple(owners))

    def group(self, name):
        self.section(f"{name} assets", NAME)
        self.section(f"{name} instances", fields("i", Message("asset")) + fields("f", *BASIS))

    def record(self, section, index):
        values = []
        offset = self.record_offset(section, index)
        for _, kind in section.fields:
            if kind == "text":
                values.append(decode_text(self.raw[offset:offset + 256]))
                offset += 256
            else:
                number = NUMBERS[kind]
                values.append(number.unpack_from(self.raw, offset)[0])
                offset += number.size
        return tuple(values)

    @staticmethod
    def record_offset(section, index):
        if not 0 <= index < section.count:
            raise IndexError(index)
        return section.offsets[index] if section.offsets is not None else section.offset + index * section.record_size

    def change(self, section, index, column, value):
        offset = self.record_offset(section, index)
        field = section.fields[column]
        offset += sum(FIELD_SIZES[kind] for _, kind in section.fields[:column])
        if value == self.record(section, index)[column]:
            return self
        kind = field[1]
        if kind == "text":
            data = value.encode("utf-8")
            if b"\0" in data or len(data) >= 256:
                raise ValueError(appmessage("text_must_fit_in_255_utf_8_bytes"))
            if section.name == "Sky" and self.kind == b"DUN" and (
                value in (".", "..") or any(char in value for char in "/\\:")
            ):
                raise ValueError(appmessage("dungeon_sky_entries_must_be_filenames"))
            data = data.ljust(256, b"\0")
        elif kind == "f":
            if not isfinite(value) or abs(value) > 3.402823466e38:
                raise ValueError(appmessage("expected_a_finite_single_precision_number"))
            data = F32.pack(value)
        else:
            low, high = {"i": (-2 ** 31, 2 ** 31 - 1), "short": (-32768, 32767), "byte": (0, 255)}[kind]
            if not low <= value <= high:
                raise ValueError(appmessage("expected_an_integer_from_0_to_1", f'{low}', f'{high}'))
            data = NUMBERS[kind].pack(value)
        return self.patch(offset, offset + len(data), data)

    def patch(self, start, end, replacement):
        return type(self)(self.raw[:start] + replacement + self.raw[end:], self.terrain_masks, self.server_edit)

    def sound_links(self, index):
        section = self.sections["Sound zone links"]
        return tuple(self.record(section, row)[0] for row, owner in enumerate(section.owners) if owner == index)

    def set_sound_zone(self, index, bounds, links):
        section = self.sections["Sound zones"]
        payload = BOX_DATA.pack(*bounds) + I32.pack(len(links)) + b"".join(I32.pack(link) for link in links)
        if index == section.count:
            raw = I32.pack(index + 1) + self.raw[self.sound_zone_start + 4:self.sound_zone_end] + payload
            return self.patch(self.sound_zone_start, self.sound_zone_end, raw)
        start = self.record_offset(section, index)
        end = section.offsets[index + 1] if index + 1 < section.count else self.sound_zone_end
        return self.patch(start, end, payload)

    def sample(self, x, z):
        index = self.sample_index(x, z)
        return U16.unpack_from(self.raw, self.heights + index * 2)[0], self.raw[self.texture_map + index]

    def sample_index(self, x, z):
        if self.kind != b"FLD" or not (0 <= x < self.side and 0 <= z < self.side):
            raise ValueError(appmessage("terrain_sample_is_outside_the_field"))
        return z * self.side + x

    def set_sample(self, x, z, height, layer):
        index = self.sample_index(x, z)
        if not 0 <= height <= 65535 or not 0 <= layer <= 255:
            raise ValueError(appmessage("terrain_height_must_fit_in_16_bits_and_the"))
        raw = bytearray(self.raw)
        U16.pack_into(raw, self.heights + index * 2, height)
        raw[self.texture_map + index] = layer
        return type(self)(bytes(raw), self.terrain_masks, self.server_edit)

    def add_sky(self):
        if self.kind != b"DUN" or "Sky" in self.sections or self.footer != len(self.raw):
            raise ValueError(appmessage("this_world_cannot_accept_a_gxsk_footer"))
        return self.patch(self.footer, self.footer, b"GXSK" + bytes(768))

    def add_record(self, section, *, copy_index=None):
        if not section.counted:
            raise ValueError(appmessage("this_section_has_a_fixed_record_count"))
        if copy_index is None:
            record = bytearray(section.record_size)
            if ("Forward Z", "f") in section.fields:
                end = section.record_size - (4 if section.name == "Effects" else 0)
                F32.pack_into(record, end - 16, 1)
                F32.pack_into(record, end - 8, 1)
            if section.name == "Terrain layers":
                F32.pack_into(record, 256, 8)
        else:
            offset = self.record_offset(section, copy_index)
            record = self.raw[offset:offset + section.record_size]
        return self.patch(section.start, section.end,
                          I32.pack(section.count + 1) + self.raw[section.offset:section.end] + record)

    def remove_record(self, section, index):
        if not section.counted:
            raise ValueError(appmessage("this_section_has_a_fixed_record_count"))
        offset = self.record_offset(section, index)
        return self.patch(section.start, section.end, I32.pack(section.count - 1)
                          + self.raw[section.offset:offset] + self.raw[offset + section.record_size:section.end])
