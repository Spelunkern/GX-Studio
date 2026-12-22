"""Paired client and server records for the live Portals module."""

from hashlib import sha256
from math import isfinite

from .appmessage import appmessage
from .equipment_models import ModelAssets
from .svmap import BOUNDS, ServerMap
from .wld import I32, WorldLayout


def matching_svmap(source, server_data):
    if not source.stem.isascii() or not source.stem.isdecimal():
        return None
    name = f"{source.stem}.svmap"
    if server_data is not None:
        match = ModelAssets(server_data).resolve(f"maps/{name}")
        if match is not None:
            return match.resolve()
    match = ModelAssets(source.parent).resolve(name)
    return match.resolve() if match is not None else None


class ServerLayoutPair:
    def __init__(self, path):
        self.path = path
        self.original = ServerMap.open(path)
        self.digest = sha256(self.original.raw).hexdigest()
        self.current = self.original

    def server(self, layout):
        edit = layout.server_edit
        if edit is None:
            return self.original
        path, digest, raw = edit
        if (path, digest) != (self.path, self.digest):
            raise ValueError(appmessage("the_linked_svmap_changed_on_disk_the_paired_draft"))
        if raw is not self.current.raw:
            self.current = ServerMap.read(raw, self.path.name)
        return self.current


class PortalPair(ServerLayoutPair):
    def records(self, layout):
        server = self.server(layout)
        section = layout.sections["Portals"]
        if section.count != len(server.portals):
            raise ValueError(appmessage("portal_counts_differ_0_client_1_server_open_a", f'{section.count}', f'{len(server.portals)}'))
        if section.count > 256:
            raise ValueError(appmessage("gx_supports_at_most_256_indexed_portals_per_map"))
        return server, section

    def update(self, layout, operation, index, bounds=(), values=()):
        server, section = self.records(layout)
        entries = list(server.portals)
        stride = section.record_size
        records = [layout.raw[offset:offset+stride]
                   for offset in range(section.offset, section.end, stride)]
        if operation == "add":
            if len(entries) == 256:
                raise ValueError(appmessage("gx_supports_at_most_256_indexed_portals_per_map"))
            index = len(entries)
            records.append(bytes(stride))
            entries.append(values)
        if not 0 <= index < len(entries):
            raise ValueError(appmessage("select_a_portal"))
        if operation == "remove":
            del records[index]
            del entries[index]
        elif operation in ("up", "down"):
            target = index + (-1 if operation == "up" else 1)
            if not 0 <= target < len(entries):
                return layout, index
            records[index], records[target] = records[target], records[index]
            entries[index], entries[target] = entries[target], entries[index]
            index = target
        else:
            if (not all(isfinite(v) for v in (*bounds, *values))
                    or any(low >= high for low, high in zip(bounds[:3], bounds[3:]))
                    or not 0 <= values[4] <= values[5] <= 65535 or not 0 <= values[6] <= 65535):
                raise ValueError(appmessage("check_xyz_bounds_level_range_and_destination_map_id"))
            records[index] = BOUNDS.pack(*bounds) + records[index][BOUNDS.size:]
            entries[index] = values
        raw = server.replace_portals(entries)
        updated = layout.patch(section.start, section.end, I32.pack(len(records)) + b"".join(records))
        if raw == server.raw and updated.raw == layout.raw:
            return layout, index
        return WorldLayout(updated.raw, layout.terrain_masks, (self.path, self.digest, raw)), index
