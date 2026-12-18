"""ChaoticSquare.ini, the synthesis recipes GX World reads for each square."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tempfile import mkdtemp

from .install import replace_file, sync_folder

FILE_NAME = "ChaoticSquare.ini"
SQUARE_EFFECT = 99  # Items.Special of a Chaotic Square
CELLS = 24
MAX_RECIPES = 40


@dataclass(frozen=True, slots=True)
class Recipe:
    rate: int = 80
    product: int = 0
    count: int = 1
    materials: tuple = ()  # (item id, count) per cell


def valid_item(identity):
    return 1 <= identity // 1000 <= 255 and 1 <= identity % 1000 <= 255


def parse(raw: bytes):
    """Recipes by square item id, in file order. Mirrors the game's reader."""
    sections, section = [], None
    for line in raw.decode("utf-8-sig", "replace").split("\n"):
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = (line[1:-1], {})
            sections.append(section)
        elif section is not None and "=" in line and not line.startswith(";"):
            key, value = line.split("=", 1)
            section[1][key.strip().lower()] = value.strip()
    squares = {}
    for name, keys in sections:
        def number(text, low, high):
            text = text.strip()
            if not (text.isascii() and text.isdigit()) or not low <= int(text) <= high:
                raise ValueError(f"[{name}] {text!r} must be a number from {low} to {high}.")
            return int(text)

        def column(key):
            parts = keys.get(key, "").split(",")
            if len(parts) > CELLS:
                raise ValueError(f"[{name}] {key} has more than {CELLS} entries.")
            values = [number(part, 0, 255) for part in parts]
            return values + [0] * (CELLS - len(values))

        square = number(keys.get("itemid", ""), 1001, 255255)
        product = (number(keys.get("createtype", ""), 1, 255) * 1000
                   + number(keys.get("createtypeid", ""), 1, 255))
        cells = zip(column("materialtype"), column("materialtypeid"), column("materialcount"))
        materials = tuple((kind * 1000 + identity, count) for kind, identity, count in cells
                          if kind and identity and count)
        if not materials:
            raise ValueError(f"[{name}] has no materials.")
        recipes = squares.setdefault(square, [])
        if len(recipes) == MAX_RECIPES:
            raise ValueError(f"[{name}] Square {square} already has {MAX_RECIPES} recipes.")
        recipes.append(Recipe(number(keys.get("successrate", ""), 1, 100), product,
                              number(keys.get("createcount", ""), 1, 255), materials))
    return {square: tuple(recipes) for square, recipes in squares.items()}


def encode(squares) -> bytes:
    """A square without recipes is left out."""
    lines = ["; Chaotic Square recipes read by GX World. Edit with GX Studio."]
    number = 0
    for square, recipes in sorted(squares.items()):
        if len(recipes) > MAX_RECIPES:
            raise ValueError(f"Square {square} lists more than {MAX_RECIPES} recipes.")
        for position, recipe in enumerate(recipes, 1):
            where = f"Square {square}, recipe {position}"
            if not valid_item(square) or not valid_item(recipe.product):
                raise ValueError(f"{where}: choose the product.")
            if not 1 <= len(recipe.materials) <= CELLS:
                raise ValueError(f"{where}: use from 1 to {CELLS} material cells.")
            if not 1 <= recipe.rate <= 100 or not 1 <= recipe.count <= 255 or any(
                    not valid_item(item) or not 1 <= count <= 255 for item, count in recipe.materials):
                raise ValueError(f"{where}: check the success rate, items and counts.")
            lines += ["", f"[ItemSynthesis_{number}]", f"ItemID={square}", f"SuccessRate={recipe.rate}",
                      "MaterialType=" + ",".join(str(item // 1000) for item, _ in recipe.materials),
                      "MaterialTypeID=" + ",".join(str(item % 1000) for item, _ in recipe.materials),
                      "MaterialCount=" + ",".join(str(count) for _, count in recipe.materials),
                      f"CreateType={recipe.product // 1000}", f"CreateTypeID={recipe.product % 1000}",
                      f"CreateCount={recipe.count}"]
            number += 1
    raw = ("\r\n".join(lines) + "\r\n").encode("utf-8")
    if parse(raw) != {square: tuple(recipes) for square, recipes in squares.items() if recipes}:
        raise ValueError("Could not verify the staged recipes.")
    return raw


def read(path: Path):
    """The file's bytes, or None while it does not exist."""
    return path.read_bytes() if path.is_file() else None


def save(path: Path, before, raw: bytes, backups: Path) -> Path:
    if read(path) != before:
        raise ValueError(f"{FILE_NAME} changed on disk. Reload before saving.")
    backups.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = Path(mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-ChaoticSquare-"), dir=backups))
    if before is not None:
        replace_file(folder / FILE_NAME, before, allow_create=True)
    sync_folder(backups)
    replace_file(path, raw, allow_create=before is None)
    if read(path) != raw:
        raise ValueError(f"Could not verify the saved file. Backup folder\n{folder}")
    return folder
