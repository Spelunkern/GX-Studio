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
from PIL import Image, ImageChops
import trimesh

from .asset_models import Layer, ModelDocument, ViewerAssets
from .conversion_preview import ConversionRenderer, ConversionScene
from .world_assets import WORLD_VERTEX, WorldPart, read_smod_with_collision

SOURCE_FILTER = "3D Models (*.glb *.gltf *.obj)"
SUFFIXES = {".glb", ".gltf", ".obj"}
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


def preview(source, parts, textures, colliders=()):
    layers = tuple(Layer(part, str(textures.get(part.texture, ""))) for part in parts)
    return ModelDocument(ConversionRenderer(ViewerAssets(source, source.parent)),
                         ((source.name, ConversionScene(layers=layers, colliders=colliders)),))


def color_byte(value):
    value = max(0, min(value, 1))
    return round(255 * (12.92 * value if value < 0.0031308 else 1.055 * value ** (1 / 2.4) - .055))


def load_import(source, directory):
    obj = source.suffix.casefold() == ".obj"
    scene = trimesh.load_scene(source, process=False, **({"group_material": False, "split_objects": True} if obj else {}))
    parts, colliders, materials, textures = [], [], {}, {}
    issues = set()
    triangles = 0
    for node in scene.graph.nodes_geometry:
        matrix, geometry = scene.graph[node]
        mesh = scene.geometry[geometry]
        if not isinstance(mesh, trimesh.Trimesh) or not len(mesh.faces):
            continue
        faces = np.asarray(mesh.faces)
        triangles += len(faces)
        if triangles > MAX_TRIANGLES:
            raise ValueError(f"Models are limited to {MAX_TRIANGLES:,} triangles.")
        # Exchange formats are treated as Y-up. Reflect Z for the GX coordinate system.
        linear = matrix[:3, :3].copy()
        translation = matrix[:3, 3].copy()
        linear[2] *= -1
        translation[2] *= -1
        points = np.asarray(mesh.vertices) @ linear.T + translation
        if not np.isfinite(points.astype("<f4")).all():
            raise ValueError("Invalid mesh coordinates.")
        if np.linalg.det(linear) < 0:
            faces = faces[:, (0, 2, 1)]
        if any(str(name).upper().startswith("COLLISION_") for name in (node, geometry)):
            colliders.extend(split_mesh(points[faces.ravel()]))
            continue
        material = getattr(mesh.visual, "material", None)
        material_key = id(material)
        if material_key not in materials:
            name = f"material-{len(materials)+1:02}.dds"
            path = directory / Path(name).with_suffix(".png")
            material_image(material, obj).save(path)
            materials[material_key] = name
            textures[name] = path
        normals = vertex_normals(mesh) @ np.linalg.pinv(linear)
        lengths = np.linalg.norm(normals, axis=1, keepdims=True)
        np.divide(normals, lengths, out=normals, where=lengths > 0)
        uv = getattr(mesh.visual, "uv", None)
        texcoords = np.zeros((len(points), 2), np.float32) if uv is None else np.asarray(uv, dtype=np.float32).copy()
        texcoords[:, 1] = 1 - texcoords[:, 1]
        data = np.column_stack((points, normals, texcoords))
        if not np.isfinite(data).all():
            raise ValueError("Invalid mesh normals or texture coordinates.")
        if getattr(mesh.visual, "kind", None) in ("vertex", "face") or getattr(mesh.visual, "vertex_attributes", {}).get("color") is not None:
            issues.add("Vertex and face colors are outside the SMOD material format.")
        for points, indices in split_mesh(data[faces.ravel()]):
            vertices = np.zeros(len(points), dtype=WORLD_VERTEX)
            vertices["position"], vertices["normal"], vertices["uv"] = points[:, :3], points[:, 3:6], points[:, 6:]
            parts.append(WorldPart(materials[material_key], vertices.reshape(1, -1), indices))
    if not parts:
        raise ValueError("The source contains no visible triangles.")
    return Model(source, tuple(parts), tuple(colliders), textures, tuple(sorted(issues)))


def vertex_normals(mesh):
    # Trimesh keeps imported normals in its cache. Calculate missing normals
    # with NumPy so large OBJ files do not require SciPy's sparse matrices.
    cached = mesh._cache["vertex_normals"]
    if cached is not None:
        return cached
    faces = np.asarray(mesh.faces)
    triangles = np.asarray(mesh.vertices)[faces]
    normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    result = np.zeros_like(mesh.vertices, dtype=np.float64)
    np.add.at(result, faces.ravel(), np.repeat(normals, 3, axis=0))
    return result


def material_image(material, obj):
    if obj:
        image = getattr(material, "image", None)
        color = getattr(material, "diffuse", None)
    else:
        image = getattr(material, "baseColorTexture", None)
        color = getattr(material, "baseColorFactor", None)
    if color is None:
        color = (220, 220, 220, 255) if image is None and material is None else (255, 255, 255, 255)
    if not obj:
        color = (*[color_byte(value / 255) for value in color[:3]], color[3])
    if image is None:
        return Image.new("RGBA", (4, 4), tuple(color))
    image = image.convert("RGBA")
    if max(image.size) > 8192:
        image.thumbnail((8192, 8192))
    if not obj and getattr(material, "alphaMode", None) == "OPAQUE":
        image.putalpha(255)
    if not obj and tuple(color) != (255, 255, 255, 255):
        image = ImageChops.multiply(image, Image.new("RGBA", image.size, tuple(color)))
    return image


def split_mesh(data):
    data = data.astype("<f4", copy=False)
    for start in range(0, len(data), MAX_PART_VERTICES):
        points, indices = np.unique(data[start:start + MAX_PART_VERTICES], axis=0, return_inverse=True)
        yield points.astype("<f4", copy=False), indices.reshape(-1, 3).astype("<u2")


def bounds(points):
    low = np.min([p.min(axis=0) for p in points], axis=0)
    high = np.max([p.max(axis=0) for p in points], axis=0)
    return low, high


def default_collision_box(parts):
    low, high = bounds([part.vertices["position"][0] for part in parts])
    return (low + high) / 2, np.maximum(high - low, .001)


def collision_meshes(model, mode, box=None):
    if mode == "authored":
        return model.colliders
    if mode == "visual":
        return tuple((part.vertices["position"][0], part.faces) for part in model.parts)
    if mode == "box":
        center, size = box if box is not None else default_collision_box(model.parts)
        if not np.isfinite(center).all() or not np.isfinite(size).all() or min(size) <= 0:
            raise ValueError("The collision box needs finite coordinates and positive dimensions.")
        mesh = trimesh.creation.box(extents=size)
        return ((np.asarray(mesh.vertices + center, dtype="<f4"), np.asarray(mesh.faces, dtype="<u2")),)
    return ()


def reopen_smod(path, workspace=None):
    parts, colliders = read_smod_with_collision(path.read_bytes())
    parts = tuple(part for part in parts if part.vertices.shape[1] and len(part.faces))
    if not parts:
        raise ValueError("The SMOD contains no visible triangles.")
    assets = ViewerAssets(path, workspace)
    textures = {}
    for name in dict.fromkeys(part.texture for part in parts if part.texture):
        nearby = assets.local.resolve(f"Entity/Texture/{Path(name).name}")
        textures[name] = str(nearby) if nearby else assets.texture_path(name, "Entity/Texture")
    return parts, textures, colliders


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


def convert(model, workspace, scale, collision, box=None):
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
        colliders = tuple((points * np.float32(scale), faces)
                          for points, faces in collision_meshes(model, collision, box))
        if any(not np.isfinite(part.vertices["position"]).all() for part in parts) or any(
                not np.isfinite(points).all() for points, _ in colliders):
            raise ValueError("Scaled coordinates exceed the SMOD numeric range.")
        path = folder / f"{stem}.smod"
        path.write_bytes(write_smod(parts, colliders))
        parsed, parsed_colliders = read_smod_with_collision(path.read_bytes())
        total = path.stat().st_size + sum(texture.stat().st_size for texture in textures.values())
        low, high = bounds([part.vertices["position"][0] for part in parsed])
        report = dict(source=model.source.name, source_bytes=model.source.stat().st_size,
                      scale=scale, collision=collision, meshes=len(parsed), textures=len(textures),
                      vertices=sum(part.vertices.shape[1] for part in parsed),
                      dimensions_xyz=(high - low).tolist(),
                      collision_triangles=sum(len(faces) for _, faces in parsed_colliders),
                      triangles=sum(len(part.faces) for part in parsed),
                      smod_bytes=path.stat().st_size, total_bytes=total, issues=model.issues)
        (folder / "conversion.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return path, parsed, textures, report, parsed_colliders
    except BaseException:
        shutil.rmtree(folder)
        raise
