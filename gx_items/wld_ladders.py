"""Ladder bases shared by the WLD Objects group and the server .svmap.

The client builds one climb guide from every WLD Object whose model is a tall,
narrow ladder; the server .svmap lists one point at the base of each, in the
same order. GX Studio therefore rewrites both together: every Object edit
regenerates the .svmap ladder list from the WLD.
"""

from dataclasses import replace
from math import hypot, isfinite
from struct import Struct

import numpy as np

from .svmap import ServerMap
from .wld import WorldLayout
from .wld_portals import ServerLayoutPair
from .world_assets import read_smod

OBJECT_FOLDER = "Entity/Object"
ASSET_RECORD = Struct("<i9f")

NOTE = ("Ladders are edited in the WLD and in the server .svmap together: every "
        "ladder placed, moved, rotated or deleted here also rewrites that map's "
        "ladder list.")


def model_bounds(read, name):
    """Lowest and highest vertex of an Object model, or None when unreadable."""
    try:
        parts = read_smod(read(f"{OBJECT_FOLDER}/{name}"))
    except (OSError, ValueError):
        return None
    points = [part.vertices["position"].reshape(-1, 3) for part in parts if part.vertices.size]
    if not points:
        return None
    stacked = np.concatenate(points)
    return stacked.min(axis=0), stacked.max(axis=0)


def _unit(vector):
    length = float(np.linalg.norm(vector))
    return vector / length if length else vector


def ladder_base(position, forward, up, low, high):
    """Base point of the climb guide, or None for a non-climbable object.

    Same rule as the client and server (mapgeometry.LadderFromBounds): the
    model must be at least 2 units tall and taller than wide, and its
    horizontal facing must exist.
    """
    height = float(high[1] - low[1])
    if height < 2 or height < float(high[0] - low[0]):
        return None
    forward, up = _unit(np.asarray(forward, float)), _unit(np.asarray(up, float))
    right = _unit(np.cross(up, forward))
    local = np.array(((low[0] + high[0]) / 2, low[1], (low[2] + high[2]) / 2), float)
    bottom = local[0] * right + local[1] * up + local[2] * forward + np.asarray(position, float)
    top = bottom + (high[1] - low[1]) * up
    if top[1] - bottom[1] < 2 or hypot(forward[0], forward[2]) == 0:
        return None
    return tuple(float(np.float32(v)) for v in bottom)


def ladder_points(layout, read):
    """Ladder base points of a world, in Object instance order."""
    assets, instances = layout.sections["Objects assets"], layout.sections["Objects instances"]
    names = [layout.record(assets, i)[0] for i in range(assets.count)]
    bounds = {}
    points = []
    for asset, *values in ASSET_RECORD.iter_unpack(memoryview(layout.raw)[instances.offset:instances.end]):
        if not 0 <= asset < len(names) or not all(isfinite(v) for v in values):
            continue
        if asset not in bounds:
            bounds[asset] = model_bounds(read, names[asset])
        if bounds[asset] is None:
            continue
        point = ladder_base(values[:3], values[3:6], values[6:], *bounds[asset])
        if point is not None:
            points.append(point)
    return points


def with_ladders(layout, pair: ServerLayoutPair, read):
    """The layout carrying the .svmap whose ladder list matches its Objects."""
    server = pair.server(layout)
    points = tuple(ladder_points(layout, read))
    if tuple(tuple(map(float, p)) for p in server.ladders) == points:
        return layout
    raw = replace(server, ladders=points).encode()
    return WorldLayout(layout.raw, layout.terrain_masks, (pair.path, pair.digest, raw))
