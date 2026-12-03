"""Editor presentation of collision boxes, which the game never shows."""

from pathlib import Path
import re

import numpy as np

from .world_assets import WORLD_VERTEX, WorldPart, read_smod_colliders

TEXTURE = Path(__file__).with_name("resources") / "collision_box.png"
NAME = re.compile(r"(^|_)c_?box|^box_c\.", re.IGNORECASE)


def is_hidden_box(name):
    return bool(NAME.search(Path(name).name))


def collision_parts(raw):
    """The volumes that block the player, drawable with the editor texture."""
    parts = []
    for positions, triangles in read_smod_colliders(raw):
        data = np.zeros((1, len(positions)), dtype=WORLD_VERTEX)
        data["position"] = positions
        offset = positions - positions.mean(axis=0)
        data["normal"] = offset / np.maximum(np.linalg.norm(offset, axis=1, keepdims=True), 1e-6)
        parts.append(WorldPart(str(TEXTURE), data, triangles))
    return tuple(parts)
