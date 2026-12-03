"""Editor presentation of collision boxes, which the game never shows."""

from dataclasses import replace
from pathlib import Path
import re

TEXTURE = Path(__file__).with_name("resources") / "collision_box.png"
NAME = re.compile(r"(^|_)c_?box", re.IGNORECASE)


def is_hidden_box(name):
    return bool(NAME.search(Path(name).name))


def visible_part(part):
    """Their authored UVs are not numbers, which would discard every face."""
    vertices = part.vertices.copy()
    vertices["uv"] = 0
    return replace(part, vertices=vertices)
