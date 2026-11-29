"""Authored minimaps and native dimensions for world layouts."""

from math import isfinite
from struct import Struct

from PIL.Image import DecompressionBombError

from .equipment_models import ModelAssets, basename
from .image_assets import read_image

DG_BOUNDS = Struct("<6f")


def world_minimap(source, workspace):
    if workspace is None or not (source.stem.isascii() and source.stem.isdecimal()):
        return None
    assets = ModelAssets(workspace)
    stem = str(int(source.stem))
    for name in (f"{stem}.png", f"minimap_{stem}.png", f"minimap_{stem}.tga", f"{stem}.tga"):
        if (image := assets.resolve(f"interface/MiniMap/{name}")) is None:
            continue
        try:
            return read_image(image)
        except (OSError, ValueError, DecompressionBombError):
            continue
    return None


def dungeon_bounds(workspace, layout):
    if workspace is None or not layout:
        return None
    path = ModelAssets(workspace).resolve(f"world/dungeon/{basename(layout)}")
    if path is None:
        return None
    try:
        with path.open("rb") as file:
            raw = file.read(DG_BOUNDS.size)
    except OSError:
        return None
    if len(raw) != DG_BOUNDS.size:
        return None
    bounds = DG_BOUNDS.unpack(raw)
    if not all(map(isfinite, bounds)) or any(a > b for a, b in zip(bounds[:3], bounds[3:])):
        return None
    return bounds


def field_summary(size, side):
    return f"FLD · World X/Z {size:,} × {size:,} · Height grid {side:,} × {side:,} samples"


def dungeon_summary(bounds):
    if bounds is None:
        return "DUN · Geometry bounds unavailable"
    x, y, z = (end - start for start, end in zip(bounds[:3], bounds[3:]))
    return f"DUN · DG extent X {x:,.2f} · Y {y:,.2f} · Z {z:,.2f}"
