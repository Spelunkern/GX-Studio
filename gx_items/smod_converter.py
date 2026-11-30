"""Build a GX SMOD from normalized static triangle data."""

from dataclasses import dataclass
from io import BytesIO
import json
from math import isfinite
from pathlib import Path
import re
import shutil
from struct import pack
from tempfile import mkdtemp

import numpy as np
from PIL import Image

from .asset_models import AssetRenderer, Layer, ModelDocument, Scene, ViewerAssets
from .world_assets import WORLD_VERTEX, WorldPart, read_smod

SOURCE_FILTER = "3D Models (*.glb *.gltf *.obj *.fbx)"
SUFFIXES = {".glb", ".gltf", ".obj", ".fbx"}
BLENDER_SCRIPT = Path(__file__).with_name("resources") / "converter_blender.py"
MAX_TRIANGLES = 1_000_000
MAX_PART_VERTICES = 65535


@dataclass(frozen=True)
class Model:
    source: Path
    parts: tuple
    colliders: tuple
    textures: dict
    issues: tuple

    def document(self):
        return preview(self.source, self.parts, self.textures)


def preview(source, parts, textures):
    layers = tuple(Layer(part, str(textures.get(part.texture, ""))) for part in parts)
    return ModelDocument(AssetRenderer(ViewerAssets(source, source.parent)), ((source.name, Scene(layers=layers)),))


def color_byte(value):
    value = max(0, min(value, 1))
    return round(255 * (12.92 * value if value < 0.0031308 else 1.055 * value ** (1 / 2.4) - .055))


def load_import(source, directory):
    metadata = json.loads((directory / "model.json").read_text(encoding="utf-8"))
    parts, colliders, materials, textures = [], [], {}, {}
    issues = list(metadata["issues"])
    triangles = 0
    for item in metadata["parts"]:
        data = np.load(directory / item["file"], allow_pickle=False, mmap_mode="r")
        if data.ndim != 2 or data.shape[1] != 8 or len(data) % 3 or not np.isfinite(data).all():
            raise ValueError("Invalid mesh coordinates.")
        triangles += len(data) // 3
        if triangles > MAX_TRIANGLES:
            raise ValueError(f"Models are limited to {MAX_TRIANGLES:,} triangles.")
        if item["collision"]:
            colliders.extend(split_mesh(data[:, :3]))
            continue
        material = item["material"]
        key = json.dumps(material, sort_keys=True)
        if key not in materials:
            name = f"material-{len(materials)+1:02}.dds"
            path = directory / Path(name).with_suffix(".png")
            color = material["color"]
            try:
                if "image" in material:
                    with Image.open(directory / material["image"]) as original:
                        image = original.convert("RGBA")
                else:
                    image = Image.new("RGBA", (4, 4), (*map(color_byte, color[:3]), round(255 * max(0, min(1, color[3])))))
            except (OSError, ValueError, Image.DecompressionBombError) as error:
                issues.append(f"{name}: {error}")
                image = Image.new("RGBA", (4, 4), (220, 220, 220, 255))
            image.save(path)
            materials[key] = name
            textures[name] = path
        name = materials[key]
        for points, faces in split_mesh(data):
            vertices = np.zeros(len(points), dtype=WORLD_VERTEX)
            vertices["position"], vertices["normal"], vertices["uv"] = points[:, :3], points[:, 3:6], points[:, 6:]
            parts.append(WorldPart(name, vertices.reshape(1, -1), faces))
    if not parts:
        raise ValueError("The source contains no visible triangles.")
    return Model(source, tuple(parts), tuple(colliders), textures, tuple(issues))


def split_mesh(data):
    for start in range(0, len(data), MAX_PART_VERTICES):
        points, indices = np.unique(data[start:start + MAX_PART_VERTICES], axis=0, return_inverse=True)
        yield points.astype("<f4", copy=False), indices.reshape(-1, 3).astype("<u2")


def bounds(points):
    low = np.min([p.min(axis=0) for p in points], axis=0)
    high = np.max([p.max(axis=0) for p in points], axis=0)
    return low, high


def write_smod(parts, colliders):
    points = [part.vertices["position"][0] for part in parts]
    low, high = bounds(points)
    center = (low + high) / 2
    radius = max(float(np.linalg.norm(p - center, axis=1).max()) for p in points)
    output = BytesIO()
    output.write(pack("<10fi", *center, radius, *low, *high, len(parts)))
    for part in parts:
        name = part.texture.encode("ascii") + b"\0"
        output.write(pack("<i", len(name)))
        output.write(name)
        output.write(pack("<i", part.vertices.shape[1]))
        output.write(part.vertices.tobytes())
        output.write(pack("<i", len(part.faces)))
        output.write(part.faces.tobytes())
    collision_bounds = bounds([p for p, _ in colliders]) if colliders else ((0, 0, 0), (0, 0, 0))
    output.write(pack("<6fi", *collision_bounds[0], *collision_bounds[1], len(colliders)))
    for points, faces in colliders:
        output.write(pack("<i", len(points)))
        output.write(points.tobytes())
        output.write(pack("<i", len(faces)))
        output.write(faces.tobytes())
    return output.getvalue()


def convert(model, workspace, scale, collision):
    if not isfinite(scale) or not .0001 <= scale <= 10000:
        raise ValueError("Scale must be between 0.0001 and 10000.")
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", model.source.stem).strip("_")[:64] or "model"
    workspace.mkdir(parents=True, exist_ok=True)
    folder = Path(mkdtemp(prefix=f"{stem}-", dir=workspace))
    try:
        parts, textures = [], {}
        texture_folder = folder / "Entity" / "Texture"
        texture_folder.mkdir(parents=True)
        for reference, path in model.textures.items():
            name = f"{folder.name}-{reference}"
            target = texture_folder / name
            with Image.open(path) as image:
                image.save(target, format="DDS")
            textures[name] = target
        names = dict(zip(model.textures, textures, strict=True))
        for part in model.parts:
            vertices = part.vertices.copy()
            vertices["position"] *= scale
            parts.append(WorldPart(names[part.texture], vertices, part.faces))
        if collision == "visual":
            colliders = tuple((part.vertices["position"][0].copy(), part.faces) for part in parts)
        elif collision == "authored":
            colliders = tuple((points * np.float32(scale), faces) for points, faces in model.colliders)
        else:
            colliders = ()
        if any(not np.isfinite(part.vertices["position"]).all() for part in parts) or any(
                not np.isfinite(points).all() for points, _ in colliders):
            raise ValueError("Scaled coordinates exceed the SMOD numeric range.")
        path = folder / f"{stem}.smod"
        path.write_bytes(write_smod(parts, colliders))
        parsed = read_smod(path.read_bytes())
        total = path.stat().st_size + sum(texture.stat().st_size for texture in textures.values())
        low, high = bounds([part.vertices["position"][0] for part in parsed])
        report = dict(source=model.source.name, source_bytes=model.source.stat().st_size,
                      scale=scale, collision=collision, meshes=len(parsed), textures=len(textures),
                      vertices=sum(part.vertices.shape[1] for part in parsed),
                      dimensions_xyz=(high - low).tolist(),
                      collision_triangles=sum(len(faces) for _, faces in colliders),
                      triangles=sum(len(part.faces) for part in parsed),
                      smod_bytes=path.stat().st_size, total_bytes=total, issues=model.issues)
        (folder / "conversion.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return path, parsed, textures, report
    except BaseException:
        shutil.rmtree(folder)
        raise
