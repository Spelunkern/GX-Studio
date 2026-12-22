"""ChaoticSquare.ini, the synthesis recipes GX World reads for each square."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tempfile import mkdtemp

from .appmessage import appmessage
from .install import replace_file, sync_folder

FILE_NAME = "ChaoticSquare.ini"
SQUARE_EFFECT = 99  # Items.Special of a Chaotic Square
CELLS = 24
MAX_RECIPES = 10


@dataclass(frozen=True, slots=True)
class Recipe:
    square: int = 0  # ItemID, the Chaotic Square that lists it
    rate: int = 80
    product: int = 0
    count: int = 1
    materials: tuple = ()  # (item id, count) per cell


def valid_item(identity):
    return 1 <= identity // 1000 <= 255 and 1 <= identity % 1000 <= 255


def parse(raw: bytes):
    """Every recipe, in file order. Mirrors the game's reader."""
    sections, section = [], None
    for line in raw.decode("utf-8-sig", "replace").split("\n"):
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = (line[1:-1], {})
            sections.append(section)
        elif section is not None and "=" in line and not line.startswith(";"):
            key, value = line.split("=", 1)
            section[1][key.strip().lower()] = value.strip()
    recipes, listed = [], Counter()
    for name, keys in sections:
        def number(text, low, high):
            text = text.strip()
            if not (text.isascii() and text.isdigit()) or not low <= int(text) <= high:
                raise ValueError(appmessage("0_1_must_be_a_number_from_2_to", f'{name}', f'{text!r}', f'{low}', f'{high}'))
            return int(text)

        def column(key):
            parts = keys.get(key, "").split(",")
            if len(parts) > CELLS:
                raise ValueError(appmessage("0_1_has_more_than_2_entries", f'{name}', f'{key}', f'{CELLS}'))
            values = [number(part, 0, 255) for part in parts]
            return values + [0] * (CELLS - len(values))

        square = number(keys.get("itemid", ""), 1001, 255255)
        product = (number(keys.get("createtype", ""), 1, 255) * 1000
                   + number(keys.get("createtypeid", ""), 1, 255))
        cells = zip(column("materialtype"), column("materialtypeid"), column("materialcount"))
        materials = tuple((kind * 1000 + identity, count) for kind, identity, count in cells
                          if kind and identity and count)
        if not materials:
            raise ValueError(appmessage("0_has_no_materials", f'{name}'))
        if listed[square] == MAX_RECIPES:
            raise ValueError(appmessage("0_square_1_already_has_2_recipes", f'{name}', f'{square}', f'{MAX_RECIPES}'))
        listed[square] += 1
        recipes.append(Recipe(square, number(keys.get("successrate", ""), 1, 100), product,
                              number(keys.get("createcount", ""), 1, 255), materials))
    return tuple(recipes)


def encode(recipes) -> bytes:
    lines = ["; Chaotic Square recipes read by GX World. Edit with GX Studio."]
    listed = Counter()
    for number, recipe in enumerate(recipes):
        where = f"Recipe {number + 1}"
        listed[recipe.square] += 1
        if listed[recipe.square] > MAX_RECIPES:
            raise ValueError(appmessage("0_square_1_lists_more_than_2_recipes", f'{where}', f'{recipe.square}', f'{MAX_RECIPES}'))
        if not valid_item(recipe.square) or not valid_item(recipe.product):
            raise ValueError(appmessage("0_choose_the_square_and_the_product", f'{where}'))
        if not 1 <= len(recipe.materials) <= CELLS:
            raise ValueError(appmessage("0_use_from_1_to_1_material_cells", f'{where}', f'{CELLS}'))
        if not 1 <= recipe.rate <= 100 or not 1 <= recipe.count <= 255 or any(
                not valid_item(item) or not 1 <= count <= 255 for item, count in recipe.materials):
            raise ValueError(appmessage("0_check_the_success_rate_items_and_counts", f'{where}'))
        lines += ["", f"[ItemSynthesis_{number}]", f"ItemID={recipe.square}", f"SuccessRate={recipe.rate}",
                  "MaterialType=" + ",".join(str(item // 1000) for item, _ in recipe.materials),
                  "MaterialTypeID=" + ",".join(str(item % 1000) for item, _ in recipe.materials),
                  "MaterialCount=" + ",".join(str(count) for _, count in recipe.materials),
                  f"CreateType={recipe.product // 1000}", f"CreateTypeID={recipe.product % 1000}",
                  f"CreateCount={recipe.count}"]
    raw = ("\r\n".join(lines) + "\r\n").encode("utf-8")
    if parse(raw) != tuple(recipes):
        raise ValueError(appmessage("could_not_verify_the_staged_recipes"))
    return raw


def read(path: Path):
    """The file's bytes, or None while it does not exist."""
    return path.read_bytes() if path.is_file() else None


def save(path: Path, before, raw: bytes, backups: Path) -> Path:
    if read(path) != before:
        raise ValueError(appmessage("0_changed_on_disk_reload_before_saving", f'{FILE_NAME}'))
    backups.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = Path(mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-ChaoticSquare-"), dir=backups))
    if before is not None:
        replace_file(folder / FILE_NAME, before, allow_create=True)
    sync_folder(backups)
    replace_file(path, raw, allow_create=before is None)
    if read(path) != raw:
        raise ValueError(appmessage("could_not_verify_the_saved_file_backup_folder_0", f'{folder}'))
    return folder
