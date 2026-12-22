"""Find model and scenery DDS textures that lack part of their mip chain and complete them.

Mirrors the GX client's offline tool (tools/complete-model-mips.sh): the last
declared level is repeatedly box-filtered, re-encoded in the texture's own
format and appended. Compressed levels are filtered from the stored level.
"""
import struct
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from .appmessage import appmessage
from .install import replace_file

HEADER = 128
DDSD_MIPMAPCOUNT, CAPS_MIP, CAPS_COMPLEX = 0x20000, 0x400000, 0x8


def is_mipmapped_dds(parts: tuple[str, ...]) -> bool:
    """Textures the GX client draws with mipmaps: models and scenery.

    Effect, sky and interface textures are drawn with the levels they have, so
    adding some would change how they look.
    """
    parts = tuple(part.casefold() for part in parts)
    if not parts or not parts[-1].endswith(".dds"):
        return False
    if parts[0] in ("entity", "terrain", "world"):
        return True
    if parts[0] == "character":
        return len(parts) == 4 and parts[2] == "dds"
    if parts[0] in ("monster", "npc", "vehicle", "item"):
        return len(parts) == 3 and parts[1] == "dds"
    return parts[0] == "cloak" and len(parts) == 4 and parts[1] == "clothtexture"


@dataclass(frozen=True, slots=True)
class Layout:
    width: int
    height: int
    kind: str  # dxt1, dxt3, dxt5 or raw
    declared: int
    expected: int
    bits: int
    masks: tuple[int, int, int, int]

    def level_size(self, level):
        w, h = max(1, self.width >> level), max(1, self.height >> level)
        if self.kind == "raw":
            return w * h * self.bits // 8
        return max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * (8 if self.kind == "dxt1" else 16)


def read_layout(raw: bytes) -> Layout:
    if len(raw) < HEADER or raw[:4] != b"DDS ":
        raise ValueError(appmessage("not_a_dds_file"))
    u = lambda offset: struct.unpack_from("<I", raw, offset)[0]
    if u(4) != 124 or u(76) != 32 or u(112) != 0 or u(24) > 1:
        raise ValueError(appmessage("not_a_legacy_2d_dds_header"))
    height, width, flags, count, pf, cc, bits = u(12), u(16), u(8), u(28), u(80), raw[84:88], u(88)
    if not (0 < width <= 16384 and 0 < height <= 16384):
        raise ValueError(appmessage("invalid_size"))
    if pf & 4:
        kind = {b"DXT1": "dxt1", b"DXT3": "dxt3", b"DXT5": "dxt5", b"DXT2": "dxt3", b"DXT4": "dxt5"}.get(cc)
        if kind is None:
            raise ValueError(appmessage("unsupported_compression"))
    elif bits in (24, 32):
        kind = "raw"
    else:
        raise ValueError(appmessage("unsupported_pixel_format"))
    declared = max(1, count) if flags & DDSD_MIPMAPCOUNT else 1
    layout = Layout(width, height, kind, declared, max(width, height).bit_length(), bits,
                    (u(92), u(96), u(100), u(104)))
    if sum(layout.level_size(i) for i in range(declared)) + HEADER > len(raw):
        raise ValueError(appmessage("truncated_levels"))
    return layout


def decode(layout: Layout, data: bytes, w: int, h: int) -> np.ndarray:
    if layout.kind == "raw":
        stride = layout.bits // 8
        buf = np.frombuffer(data, np.uint8).reshape(-1, stride)
        word = np.zeros(len(buf), np.uint64)
        for b in range(stride):
            word |= buf[:, b].astype(np.uint64) << (8 * b)
        out = np.zeros((len(buf), 4), np.uint8)
        for c, mask in enumerate(layout.masks):
            if not mask:
                out[:, c] = 255 if c == 3 else 0
                continue
            shift = (mask & -mask).bit_length() - 1
            width = (mask >> shift).bit_length()
            out[:, c] = (((word >> shift) & ((1 << width) - 1)) * 255 + ((1 << width) - 1) // 2) // ((1 << width) - 1)
        return out.reshape(h, w, 4)
    bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    block = 8 if layout.kind == "dxt1" else 16
    blocks = np.frombuffer(data, np.uint8, bw * bh * block).reshape(bh * bw, block)
    color = blocks[:, -8:]
    c0 = color[:, 0].astype(np.uint16) | color[:, 1].astype(np.uint16) << 8
    c1 = color[:, 2].astype(np.uint16) | color[:, 3].astype(np.uint16) << 8

    def rgb(c):
        r, g, b = (c >> 11) & 31, (c >> 5) & 63, c & 31
        return np.stack([(r * 255 + 15) // 31, (g * 255 + 31) // 63, (b * 255 + 15) // 31], 1).astype(np.int32)

    p0, p1 = rgb(c0), rgb(c1)
    four = (c0 > c1) | (layout.kind != "dxt1")
    pal = np.zeros((len(blocks), 4, 4), np.int32)
    pal[:, :, 3] = 255
    pal[:, 0, :3], pal[:, 1, :3] = p0, p1
    pal[:, 2, :3] = np.where(four[:, None], (2 * p0 + p1) // 3, (p0 + p1) // 2)
    pal[:, 3, :3] = np.where(four[:, None], (p0 + 2 * p1) // 3, 0)
    pal[:, 3, 3] = np.where(four, 255, 0)
    bits_ = color[:, 4:8].astype(np.uint32)
    idx = (bits_[:, 0] | bits_[:, 1] << 8 | bits_[:, 2] << 16 | bits_[:, 3] << 24)
    sel = (idx[:, None] >> (2 * np.arange(16))) & 3
    px = pal[np.arange(len(blocks))[:, None], sel]  # blocks,16,4
    if layout.kind == "dxt3":
        a = blocks[:, :8].astype(np.uint64)
        word = sum(a[:, i] << (8 * i) for i in range(8))
        nib = ((word[:, None] >> (4 * np.arange(16, dtype=np.uint64))) & 15).astype(np.int32)
        px[:, :, 3] = nib * 17
    elif layout.kind == "dxt5":
        a0, a1 = blocks[:, 0].astype(np.int32), blocks[:, 1].astype(np.int32)
        ap = np.zeros((len(blocks), 8), np.int32)
        ap[:, 0], ap[:, 1] = a0, a1
        for i in range(1, 7):
            ap[:, i + 1] = np.where(a0 > a1, ((7 - i) * a0 + i * a1) // 7,
                                   np.where(i < 6, ((6 - i) * a0 + i * a1) // 5, 0))
        ap[:, 6] = np.where(a0 > a1, ap[:, 6], 0)
        ap[:, 7] = np.where(a0 > a1, ap[:, 7], 255)
        word = sum(blocks[:, 2 + i].astype(np.uint64) << (8 * i) for i in range(6))
        sel_a = ((word[:, None] >> (3 * np.arange(16, dtype=np.uint64))) & 7).astype(np.int64)
        px[:, :, 3] = ap[np.arange(len(blocks))[:, None], sel_a]
    image = px.reshape(bh, bw, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 4)
    return image[:h, :w].astype(np.uint8)


def halve(pixels: np.ndarray) -> np.ndarray:
    h, w = pixels.shape[:2]
    nh, nw = max(1, h // 2), max(1, w // 2)
    y1, x1 = np.minimum(np.arange(nh) * 2 + 1, h - 1), np.minimum(np.arange(nw) * 2 + 1, w - 1)
    y0, x0 = np.arange(nh) * 2, np.arange(nw) * 2
    p = pixels.astype(np.int32)
    total = p[y0][:, x0] + p[y0][:, x1] + p[y1][:, x0] + p[y1][:, x1]
    return ((total + 2) // 4).astype(np.uint8)


def _c565(rgb):
    return ((rgb[..., 0].astype(np.int32) * 31 + 127) // 255 << 11 |
            (rgb[..., 1].astype(np.int32) * 63 + 127) // 255 << 5 |
            (rgb[..., 2].astype(np.int32) * 31 + 127) // 255)


def encode_color(blocks: np.ndarray, force_four: bool) -> np.ndarray:
    """blocks: (n,16,4) RGBA -> (n,8) bytes using bounding-box endpoints."""
    rgb = blocks[:, :, :3].astype(np.int32)
    opaque = np.ones(blocks.shape[:2], bool) if force_four else blocks[:, :, 3] >= 128
    has_alpha = (not force_four) & ~opaque.all(1)
    big = np.where(opaque[:, :, None], rgb, 0)
    lo = np.where(opaque[:, :, None], rgb, 255).min(1)
    hi = big.max(1)
    lo = np.where(opaque.any(1)[:, None], lo, 0)
    c_hi, c_lo = _c565(hi), _c565(lo)
    # Opaque blocks use c0 > c1 (four colors); punch-through blocks use c0 <= c1.
    c0 = np.where(has_alpha, np.minimum(c_hi, c_lo), np.maximum(c_hi, c_lo))
    c1 = np.where(has_alpha, np.maximum(c_hi, c_lo), np.minimum(c_hi, c_lo))
    same = c0 == c1
    if True:
        fix = same & ~has_alpha & (c0 > 0)
        c1 = np.where(fix, c0 - 1, c1)
        c0 = np.where(same & ~has_alpha & (c0 == 0), 1, c0)
    def unpack(c):
        r, g, b = (c >> 11) & 31, (c >> 5) & 63, c & 31
        return np.stack([(r * 255 + 15) // 31, (g * 255 + 31) // 63, (b * 255 + 15) // 31], 1).astype(np.int32)
    e0, e1 = unpack(c0), unpack(c1)
    four = (c0 > c1)[:, None, None]
    pal = np.stack([e0, e1, np.where(four[:, :, 0], (2 * e0 + e1) // 3, (e0 + e1) // 2),
                    np.where(four[:, :, 0], (e0 + 2 * e1) // 3, 0)], 1)  # n,4,3
    dist = ((rgb[:, :, None, :] - pal[:, None, :, :]) ** 2).sum(3)  # n,16,4
    dist = np.where(~four[:, :, 0][:, None, :] & (np.arange(4) == 3)[None, None, :], 1 << 30, dist)
    idx = dist.argmin(2)
    idx = np.where(has_alpha[:, None] & ~opaque, 3, idx)
    packed = (idx.astype(np.uint32) << (2 * np.arange(16, dtype=np.uint32))).sum(1).astype(np.uint32)
    out = np.zeros((len(blocks), 8), np.uint8)
    out[:, 0], out[:, 1], out[:, 2], out[:, 3] = c0 & 255, c0 >> 8, c1 & 255, c1 >> 8
    for i in range(4):
        out[:, 4 + i] = (packed >> (8 * i)) & 255
    return out


def encode(kind: str, pixels: np.ndarray) -> bytes:
    h, w = pixels.shape[:2]
    bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    padded = np.zeros((bh * 4, bw * 4, 4), np.uint8)
    padded[:h, :w] = pixels
    padded[h:, :w] = pixels[-1:, :]
    padded[:, w:] = padded[:, w - 1:w]
    blocks = padded.reshape(bh, 4, bw, 4, 4).transpose(0, 2, 1, 3, 4).reshape(bh * bw, 16, 4)
    color = encode_color(blocks, kind != "dxt1")
    if kind == "dxt1":
        return color.tobytes()
    if kind == "dxt3":
        a = (blocks[:, :, 3].astype(np.uint64) + 8) // 17
        word = (a << (4 * np.arange(16, dtype=np.uint64))).sum(1, dtype=np.uint64)
        alpha = np.stack([(word >> (8 * i)) & 255 for i in range(8)], 1).astype(np.uint8)
    else:
        a = blocks[:, :, 3].astype(np.int32)
        hi, lo = a.max(1), a.min(1)
        pal = np.stack([hi + (lo - hi) * k // 7 for k in range(8)], 1)  # hi > lo mode: 8 steps
        pal = np.concatenate([hi[:, None], lo[:, None], np.stack([((7 - i) * hi + i * lo) // 7 for i in range(1, 7)], 1)], 1)
        sel = np.abs(a[:, :, None] - pal[:, None, :]).argmin(2).astype(np.uint64)
        word = (sel << (3 * np.arange(16, dtype=np.uint64))).sum(1, dtype=np.uint64)
        alpha = np.zeros((len(blocks), 8), np.uint8)
        alpha[:, 0], alpha[:, 1] = hi, lo
        for i in range(6):
            alpha[:, 2 + i] = (word >> (8 * i)) & 255
    return np.concatenate([alpha, color], 1).tobytes()


def pack_raw(pixels: np.ndarray, layout: Layout) -> bytes:
    flat = pixels.reshape(-1, 4).astype(np.uint64)
    word = np.zeros(len(flat), np.uint64)
    for c, mask in enumerate(layout.masks):
        if not mask:
            continue
        shift = (mask & -mask).bit_length() - 1
        maximum = (mask >> shift)
        word |= (((flat[:, c] * maximum + 127) // 255) << shift) & mask
    stride = layout.bits // 8
    return np.stack([(word >> (8 * b)) & 255 for b in range(stride)], 1).astype(np.uint8).tobytes()


def complete(raw: bytes) -> bytes:
    layout = read_layout(raw)
    authored = HEADER + sum(layout.level_size(i) for i in range(layout.declared))
    full = HEADER + sum(layout.level_size(i) for i in range(layout.expected))
    if len(raw) not in (authored, full):
        raise ValueError(appmessage("unexpected_data_after_the_declared_levels"))
    last = layout.declared - 1
    w, h = max(1, layout.width >> last), max(1, layout.height >> last)
    start = HEADER + sum(layout.level_size(i) for i in range(last))
    pixels = decode(layout, raw[start:start + layout.level_size(last)], w, h)
    out = bytearray(raw[:authored])
    struct.pack_into("<I", out, 8, struct.unpack_from("<I", raw, 8)[0] | DDSD_MIPMAPCOUNT)
    struct.pack_into("<I", out, 28, layout.expected)
    struct.pack_into("<I", out, 108, struct.unpack_from("<I", raw, 108)[0] | CAPS_MIP | CAPS_COMPLEX)
    for level in range(layout.declared, layout.expected):
        pixels = halve(pixels)
        h, w = pixels.shape[:2]
        if layout.kind == "raw":
            out += pack_raw(pixels, layout)
        else:
            data = encode(layout.kind, pixels)
            out += data
            pixels = decode(layout, data, w, h)
    if len(out) != full:
        raise ValueError(appmessage("the_completed_texture_has_an_unexpected_size"))
    return bytes(out)


def scan(data: Path):
    """Returns ([(relative path, missing levels, bytes added)], skipped [(path, reason)], checked)."""
    missing, skipped, checked = [], [], 0
    for path in sorted(data.rglob("*")):
        if not path.is_file():
            continue
        parts = path.relative_to(data).parts
        if not is_mipmapped_dds(parts):
            continue
        checked += 1
        try:
            layout = read_layout(path.read_bytes())
        except ValueError as error:
            skipped.append(("/".join(parts), str(error)))
            continue
        if layout.declared < layout.expected:
            added = sum(layout.level_size(i) for i in range(layout.declared, layout.expected))
            missing.append(("/".join(parts), layout.expected - layout.declared, added))
    return missing, skipped, checked


def apply(data: Path, files, backups: Path, folder: Path | None = None):
    """Completes each file after saving a dated backup copy; returns the backup folder."""
    folder = folder or backups / datetime.now().strftime("%Y%m%d-%H%M%S")
    results = {}
    for name in files:
        path = data.joinpath(*name.split("/"))
        raw = path.read_bytes()
        results[name] = (raw, complete(raw))
    for name, (raw, _) in results.items():
        target = folder.joinpath(*name.split("/"))
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        replace_file(target, raw, allow_create=True)
    for name, (_, fixed) in results.items():
        replace_file(data.joinpath(*name.split("/")), fixed)
    return folder
