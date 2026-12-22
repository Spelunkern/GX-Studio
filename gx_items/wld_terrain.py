"""Terrain sculpting and section alpha masks for native GX field maps."""

from hashlib import sha256
from io import BytesIO
from math import ceil, floor
from pathlib import Path
from struct import pack, unpack_from

import numpy as np
from PIL import Image

from .appmessage import appmessage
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
    names.update(f"{source.stem}_{z}{x}_l.dds".casefold() for z in range(2) for x in range(2))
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


def sculpt(data, x, z, radius, strength, hardness, mode, target=0, exposure=1, fractions=None):
    return sculpt_dabs(data, ((x, z),), radius, strength, hardness, mode, target, exposure, fractions)


def sculpt_dabs(data, points, radius, strength, hardness, mode, target, exposure, fractions):
    step = data.size / (data.side - 1)
    raw = bytearray(data.raw)
    samples = np.frombuffer(raw, "<u2", data.side ** 2, data.heights).reshape(data.side, data.side)
    changed = False
    for x, z in points:
        changed |= sculpt_patch(samples, step, x, z, radius, strength, hardness, mode, target, exposure, fractions)
    return WorldLayout(bytes(raw), data.terrain_masks, data.server_edit) if changed else data


def sculpt_patch(samples, step, x, z, radius, strength, hardness, mode, target, exposure, fractions):
    side = samples.shape[0]
    bounds, ix, iz, distances = region(side, step, x, z, radius)
    if not ix.size or not iz.size:
        return False
    weight = falloff(distances, radius, hardness)
    fan = (side - 1) % 4 == 0
    anchors = ((iz[:, None] % 4) == (ix[None, :] % 4)) & ((iz[:, None] % 2) == 0)
    if fan:
        weight *= anchors
    patch = samples[bounds]
    current = patch.astype(np.float32)
    pending = fractions[bounds] if fractions is not None else None
    if pending is not None:
        current += pending
    if mode == "Smooth":
        total, count = current.copy(), np.ones_like(current)
        spacing = 2 if fan else 1
        for dx, dz in ((-1, 0),(1, 0),(0, -1),(0, 1),(-1,-1),(1,1),(-1,1),(1,-1)):
            nx, nz = ix + dx*spacing, iz + dz*spacing
            valid = ((nz[:, None] >= 0) & (nz[:, None] < side)
                     & (nx[None, :] >= 0) & (nx[None, :] < side))
            if fan:
                valid &= ((nz[:, None] % 4) == (nx[None, :] % 4))
            total += samples[np.ix_(nz.clip(0, side-1), nx.clip(0, side-1))] * valid
            count += valid
        result = current + (total/count-current)*(1 - (1 - np.clip(weight*strength, 0, 1))**exposure)
    elif mode == "Flatten":
        result = current + (10000+50*target-current)*(1 - (1 - np.clip(weight*strength, 0, 1))**exposure)
    else:
        result = current + weight*strength*exposure*50*(1 if mode == "Raise" else -1)
    result = np.clip(result, 0, 65535)
    rounded = np.rint(result).astype("<u2")
    if pending is not None:
        pending[:] = result - rounded
    if np.array_equal(patch, rounded):
        return False
    patch[:] = rounded
    return True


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
        return self.read_field_file(data, name)

    def read_field_file(self, data, name):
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
        if len(raw) >= 128 and raw.startswith(b"DDS "):
            header_size, flags, height, width, pitch = unpack_from("<5I", raw, 4)
            pixel_format = unpack_from("<8I", raw, 76)
            rgba = (0xff, 0xff00, 0xff0000)
            bgra = (0xff0000, 0xff00, 0xff)
            channels = pixel_format[4:7]
            if (header_size == 124 and flags & 8 and pitch == width*4
                    and pixel_format[:4] == (32, 0x41, 0, 32)
                    and channels in (rgba, bgra) and pixel_format[7] == 0xff000000
                    and width and height and len(raw) >= 128+pitch*height):
                pixels = np.frombuffer(raw, np.uint8, pitch*height, 128).reshape(height, width, 4).copy()
                if channels == bgra:
                    pixels[:, :, [0, 2]] = pixels[:, :, [2, 0]]
                return pixels, max(1, unpack_from("<I", raw, 28)[0])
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
        return WorldLayout(data.raw, masks, data.server_edit)

    def paint(self, data, x, z, radius, strength, hardness, slot):
        return self.paint_dabs(data, ((x, z),), radius, strength, hardness, slot)

    def paint_dabs(self, data, points, radius, strength, hardness, slot, exposure=1, fractions=None):
        layers = data.sections["Terrain layers"]
        if not 0 <= slot < min(layers.count, 8) or not data.record(layers, slot)[0]:
            raise ValueError(appmessage("choose_a_terrain_layer_with_a_texture"))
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
                        min_x, min_z = np.min(dabs, axis=0)
                        max_x, max_z = np.max(dabs, axis=0)
                        x0 = max(0, floor((min_x-radius-ox)*width/extent))
                        x1 = min(width, ceil((max_x+radius-ox)*width/extent))
                        z0 = max(0, floor((min_z-radius-oz)*height/extent))
                        z1 = min(height, ceil((max_z+radius-oz)*height/extent))
                        xx = ox+(np.arange(x0, x1)+.5)*extent/width
                        zz = oz+(np.arange(z0, z1)+.5)*extent/height
                        remaining = np.ones((len(zz), len(xx)), dtype=np.float32)
                        for x, z in dabs:
                            weights = falloff(np.hypot(zz[:, None]-z, xx[None, :]-x), radius, hardness)*strength
                            remaining *= (1 - weights)**exposure
                        cached_weights[width, height] = (slice(z0, z1), slice(x0, x1)), 1 - remaining
                    bounds, weights = cached_weights[width, height]
                    alpha = pixels[:, :, 3][bounds]
                    current = alpha.astype(np.float32)
                    pending = None
                    if fractions is not None:
                        if name not in fractions:
                            fractions[name] = np.zeros((height, width), dtype=np.float32)
                        pending = fractions[name][bounds]
                        current += pending
                    result = current + ((255 if index == slot else 0)-current)*weights
                    rounded = np.rint(result).astype(np.uint8)
                    if pending is not None:
                        pending[:] = result - rounded
                    if not np.array_equal(alpha, rounded):
                        alpha[:] = rounded
                        masks[name] = (digest, encode_mask(pixels, mips))
        if masks == data.terrain_masks:
            return data
        raw = bytearray(data.raw)
        controls = np.frombuffer(raw, "u1", data.side ** 2, data.texture_map).reshape(data.side, data.side)
        step = data.size/(data.side-1)
        for x, z in points:
            bounds, _, _, distances = region(data.side, step, x, z, radius)
            controls[bounds][falloff(distances, radius, hardness) >= .18] = slot
        return WorldLayout(bytes(raw), masks, data.server_edit)
