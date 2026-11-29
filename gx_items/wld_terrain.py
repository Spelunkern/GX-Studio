"""Terrain sculpting and section alpha masks for native GX field maps."""

from hashlib import sha256
from io import BytesIO
from math import ceil, floor
from pathlib import Path
from struct import pack, unpack_from

import numpy as np
from PIL import Image

from .equipment_models import ModelAssets
from .wld import WorldLayout


def mask_directory(source):
    assets = ModelAssets(source.parent)
    root = assets.directory_names(source.parent).get("field", source.parent / "Field")
    return assets.directory_names(root).get(source.stem.casefold(), root / source.stem)


def workspace_masks(source, workspace):
    world = ModelAssets(workspace).directory_names(workspace).get("world", workspace / "world")
    return mask_directory(world / source.name)


def local_mask_overrides(source, workspace):
    if workspace is None:
        return {}
    destination = mask_directory(source)
    archive = workspace_masks(source, workspace)
    if destination.resolve() == archive.resolve() or not destination.is_dir():
        return {}
    names = {f"{source.stem}_{z}{x}_a{slot}.dds".casefold()
             for z in range(2) for x in range(2) for slot in range(8)}
    return {path.name.casefold(): (None, path.read_bytes()) for path in destination.iterdir()
            if path.is_file() and path.name.casefold() in names}


def region(side, step, x, z, radius):
    x0, x1 = max(0, floor((x-radius)/step)), min(side, ceil((x+radius)/step)+1)
    z0, z1 = max(0, floor((z-radius)/step)), min(side, ceil((z+radius)/step)+1)
    ix, iz = np.arange(x0, x1), np.arange(z0, z1)
    distance = np.hypot(iz[:, None]*step-z, ix[None, :]*step-x)
    return (slice(z0, z1), slice(x0, x1)), ix, iz, distance


def falloff(distance, radius, hardness):
    hard = radius * min(.995, hardness)
    weight = np.clip((radius-distance)/(radius-hard), 0, 1)
    return weight * weight * (3 - 2*weight)


def sculpt(data, x, z, radius, strength, hardness, mode, target=0):
    step = data.size / (data.side - 1)
    raw = bytearray(data.raw)
    samples = np.frombuffer(raw, "<u2", data.side ** 2, data.heights).reshape(data.side, data.side)
    bounds, ix, iz, distances = region(data.side, step, x, z, radius)
    if not ix.size or not iz.size:
        return data
    weight = falloff(distances, radius, hardness)
    fan = (data.side - 1) % 4 == 0
    anchors = ((iz[:, None] % 4) == (ix[None, :] % 4)) & ((iz[:, None] % 2) == 0)
    if fan:
        weight *= anchors
    patch = samples[bounds]
    current = patch.astype(np.float32)
    if mode == "Smooth":
        total, count = current.copy(), np.ones_like(current)
        spacing = 2 if fan else 1
        for dx, dz in ((-1, 0),(1, 0),(0, -1),(0, 1),(-1,-1),(1,1),(-1,1),(1,-1)):
            nx, nz = ix + dx*spacing, iz + dz*spacing
            valid = ((nz[:, None] >= 0) & (nz[:, None] < data.side)
                     & (nx[None, :] >= 0) & (nx[None, :] < data.side))
            if fan:
                valid &= ((nz[:, None] % 4) == (nx[None, :] % 4))
            total += samples[np.ix_(nz.clip(0, data.side-1), nx.clip(0, data.side-1))] * valid
            count += valid
        result = current + (total/count-current)*np.clip(weight*strength, 0, 1)
    elif mode == "Flatten":
        result = current + (10000+50*target-current)*np.clip(weight*strength, 0, 1)
    else:
        result = current + weight*strength*50*(1 if mode == "Raise" else -1)
    result = np.rint(np.clip(result, 0, 65535)).astype("<u2")
    if np.array_equal(patch, result):
        return data
    patch[:] = result
    return WorldLayout(bytes(raw), data.terrain_masks)


def encode_mask(pixels, mip_count):
    image = Image.fromarray(pixels)
    width, height = image.size
    mip_count = min(max(1, mip_count), max(width, height).bit_length())
    header = (124, 0x100f | (0x20000 if mip_count > 1 else 0), height, width, width*4, 0, mip_count,
              *(0,)*11, 32, 0x41, 0, 32, 0xff, 0xff00, 0xff0000, 0xff000000,
              0x401008 if mip_count > 1 else 0x1000, 0, 0, 0, 0)
    levels = [image.tobytes()]
    for i in range(1, mip_count):
        level = image.resize((max(1, width >> i), max(1, height >> i)), Image.Resampling.BOX)
        levels.append(level.tobytes())
    return b"DDS " + pack("<31I", *header) + b"".join(levels)


class MaskSource:
    def __init__(self, source, workspace):
        self.source = source
        self.destination = mask_directory(source)
        self.workspace = workspace_masks(source, workspace) if workspace is not None else self.destination
        self.originals = {}

    def read(self, data, section_x, section_z, slot):
        name = f"{self.source.stem}_{section_z}{section_x}_A{slot}.dds"
        for filename, (digest, raw) in data.terrain_masks.items():
            if filename.casefold() == name.casefold():
                return filename, digest, raw
        if name not in self.originals:
            destination = ModelAssets(self.destination).resolve(name)
            baseline = destination or ModelAssets(self.workspace).resolve(name)
            raw = baseline.read_bytes() if baseline is not None else None
            digest = sha256(raw).hexdigest() if destination is not None else None
            self.originals[name] = (destination.name if destination else name, digest, raw)
        return self.originals[name]

    @staticmethod
    def decode(raw, size, base=False):
        if raw is None:
            pixels = np.full((size, size, 4), 255, dtype=np.uint8)
            if not base:
                pixels[:, :, 3] = 0
            return pixels, size.bit_length()
        with Image.open(BytesIO(raw)) as image:
            pixels = np.array(image.convert("RGBA"))
        return pixels, max(1, unpack_from("<I", raw, 28)[0])

    def add_base(self, data):
        masks = dict(data.terrain_masks)
        sections = 2 if data.size >= 1536 else 1
        for z in range(sections):
            for x in range(sections):
                name, digest, raw = self.read(data, x, z, 0)
                if raw is None:
                    pixels, mips = self.decode(None, 256, base=True)
                    masks[name] = (digest, encode_mask(pixels, mips))
        return WorldLayout(data.raw, masks)

    def paint(self, data, x, z, radius, strength, hardness, slot):
        return self.paint_dabs(data, ((x, z),), radius, strength, hardness, slot)

    def paint_dabs(self, data, points, radius, strength, hardness, slot):
        layers = data.sections["Terrain layers"]
        if not 0 <= slot < min(layers.count, 8) or not data.record(layers, slot)[0]:
            raise ValueError("Choose a terrain layer with a texture.")
        masks = dict(data.terrain_masks)
        sections = 2 if data.size >= 1536 else 1
        extent = data.size / sections
        for sz in range(sections):
            for sx in range(sections):
                ox, oz = sx*extent, sz*extent
                dabs = [(x,z) for x,z in points if x+radius > ox and z+radius > oz
                        and x-radius < ox+extent and z-radius < oz+extent]
                if not dabs:
                    continue
                default_size = 256
                _, _, first = self.read(data, sx, sz, 0)
                if first:
                    default_size = unpack_from("<I", first, 16)[0]
                cached_weights = {}
                for index in range(max(1, slot), min(layers.count, 8)):
                    name, digest, mask = self.read(data, sx, sz, index)
                    if mask is None and index != slot:
                        continue
                    pixels, mips = self.decode(mask, default_size)
                    height, width = pixels.shape[:2]
                    if (width, height) not in cached_weights:
                        xx = ox+(np.arange(width)+.5)*extent/width
                        zz = oz+(np.arange(height)+.5)*extent/height
                        remaining = np.ones((height, width), dtype=np.float32)
                        for x, z in dabs:
                            weights = falloff(np.hypot(zz[:, None]-z, xx[None, :]-x), radius, hardness)*strength
                            remaining *= 1 - weights
                        cached_weights[width, height] = 1 - remaining
                    weights = cached_weights[width, height]
                    alpha = pixels[:, :, 3]
                    result = np.rint(alpha + ((255 if index == slot else 0)-alpha.astype(np.float32))*weights).astype(np.uint8)
                    if not np.array_equal(alpha, result):
                        alpha[:] = result
                        masks[name] = (digest, encode_mask(pixels, mips))
        if masks == data.terrain_masks:
            return data
        raw = bytearray(data.raw)
        controls = np.frombuffer(raw, "u1", data.side ** 2, data.texture_map).reshape(data.side, data.side)
        step = data.size/(data.side-1)
        for x, z in points:
            bounds, _, _, distances = region(data.side, step, x, z, radius)
            controls[bounds][falloff(distances, radius, hardness) >= .18] = slot
        return WorldLayout(bytes(raw), masks)
