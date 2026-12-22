from collections.abc import Callable, Iterable
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSize, Qt
from PySide6.QtGui import QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGridLayout
from PySide6.QtWidgets import QHBoxLayout, QInputDialog, QLabel, QLayout, QLineEdit, QMessageBox, QPlainTextEdit
from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

from .appmessage import Message, appmessage, display_message
from .catalog import Edits, Item, Scalar
from .consumable_fields import CONSUMABLES, resolved_skill_id
from .pet_view import PetStrip
from .wing_view import WingVisualEditor
from .aura_view import AuraVisualEditor
from .costume_view import CostumeItemPreview
from .equipment_fields import HIDDEN_EQUIPMENT_FIELDS, REQUIREMENTS, choices_for, profile, rows_for
from .equipment_models import ARMOR_TYPES, ModelAssets, has_equipment_durability, model_kind
from .equipment_preview import EquipmentPreview, model_value
from .fields import CLASSES, FIELDS_BY_NAME
from .image_assets import icon_atlas
from .item_controls import DebuffCombo, ForgeCostCombo, LapisiaSuccessCombo, NameColorCombo, SpellGroupCombo
from .item_filters import PAGE_FILTERS
from .lapis_fields import LAPIS_DEBUFF_FAMILIES, LAPIS_FAMILIES, LAPISIA, STAT_ROWS, TARGET_ROWS, choices_for_lapis, cost_label
from .npc_skills import NPCSkillAssets
from .pickers import IconPicker, ItemEntry, ItemPicker, is_blank_icon
from .quest_catalog import quest_references
from .quest_view import quest_panel
from .workspace import Workspace

DISPLAY = Qt.ItemDataRole.DisplayRole
FACTIONS = (Message("human"), Message("elf"), Message("light"), Message("deatheater"), Message("vail"), Message("dark"), Message("all_factions"))
LIGHT_CLASSES = (Message("fighter"), Message("defender"), Message("ranger"), Message("archer"), Message("mage"), Message("priest"))
DARK_CLASSES = (Message("warrior"), Message("guardian"), Message("assassin"), Message("hunter"), Message("pagan"), Message("oracle"))
ELEMENTS = (Message("none"), Message("fire_1"), Message("water_1"), Message("earth_1"), Message("wind_1"), Message("fire_2"), Message("water_2"), Message("earth_2"), Message("wind_2"))
LIGHT_GEAR = frozenset((16, 17, 18, 20, 21, 66, 67, 68, 70, 71, 72, 73, 74, 76, 77))
DARK_GEAR = frozenset((31, 32, 33, 35, 36, 81, 82, 83, 85, 86, 87, 88, 89, 91, 92))
LIGHT_WEAPONS = frozenset((1, 2, 5, 6, 7, 8, 9, 10, 12, 13, 14, 15, 19, 45, 46, 49, 51,
                           53, 55, 57, 58, 60, 62, 64, 65, 69, 75))
DARK_WEAPONS = frozenset((3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 15, 34, 47, 48, 50, 52, 54,
                          56, 57, 58, 59, 61, 63, 65, 84, 90))
ACCESSORIES = frozenset((22, 23, 37, 40, 96, 97))
BASE = ("Type", "TypeID", "Name")
GEAR = BASE + ("MinLevel", "Faction", "Slot", "Model", "Icon")
WEAPONS = BASE + ("Model", "Icon", "MinLevel", "Faction", "Slot")
LAPIS_COLUMNS = BASE + ("Icon", "LapisLevel", "Str", "Dex", "Rec", "Int", "Wis", "Luc",
                        "RecoveryHP", "RecoverySP", "RecoveryMP", "LapisCost", "Grade")
ALL_ITEMS = Message("all_items")
HIDE_PLACEHOLDERS = frozenset(("Accessories", "Lapis", "Capes", "Consumables"))
HEADINGS = {
    "Type": Message("type"), "TypeID": Message("typeid"), "Name": Message("name_2"),
    "Icon": Message("icon"), "Model": Message("model"), "Faction": Message("faction_2"),
    "Grade": Message("grade"), "Special": Message("special_2"), "Grow": Message("grow"),
    "Str": Message("str_2"), "Dex": Message("dex_2"), "Rec": Message("rec_2"),
    "Int": Message("int_2"), "Wis": Message("wis_2"), "Luc": Message("luc_2"),
    "MinLevel": Message("level"), "Slot": Message("slots"), "BuyPrice": Message("buy"), "SellPrice": Message("sell"),
    "AttackAdd": Message("atk_add"), "Attribute": Message("attrib"), "RecoveryHP": Message("hp"), "RecoverySP": Message("sp"),
    "RecoveryMP": Message("mp"), "ReqVG": Message("reqvg_2"), "ReqOG": Message("reqog_2"),
    "MountModel": Message("model"), "MountSeats": Message("seats"), "MountCooldown": Message("cooldown"),
    "LapisLevel": Message("level"), "LapisCost": Message("forge_cost"), "SkillID": Message("skill_id"),
    **{name: f"Class{i}" for i, (_, name) in enumerate(CLASSES, 1)},
}
SPECIAL_ICON_SHEETS = {
    120: ("pets.png", 16),
    121: ("wings.png", 16),
    125: ("auras.png", 16),
    150: ("costumes.png", 16),
    **dict.fromkeys((25, 38, 41, 42, 43, 44, 94), ("icon_somo_dds.png", 16)),
    **dict.fromkeys((78, 79, 80), ("icon_somo1_dds.png", 16)),
    **dict.fromkeys((100, 101), ("icon_somo2_dds.png", 16)),
    **dict.fromkeys((102, 103), ("icon_somo3_dds.png", 16)),
    **dict.fromkeys((27, 28, 29), ("icon_quest_dds.png", 8)),
    99: ("icon_quest2_dds.png", 8),
    **dict.fromkeys(LAPIS_FAMILIES, ("icon_rapis_dds.png", 8)),
}
PAGES = (
    (Message("light_gears"), LIGHT_GEAR, GEAR, (0, 1, 2, 6)),
    (Message("dark_gears"), DARK_GEAR, GEAR, (3, 4, 5, 6)),
    (Message("light_weapons"), LIGHT_WEAPONS, WEAPONS, (2, 6)),
    (Message("dark_weapons"), DARK_WEAPONS, WEAPONS, (5, 6)),
    (Message("accessories"), ACCESSORIES, WEAPONS[:-1] + ("Grade", "Slot"), ()),
    (Message("lapis"), LAPIS_FAMILIES, LAPIS_COLUMNS, ()),
    (Message("capes"), frozenset((24, 39)), WEAPONS[:-1] + ("Grow",), ()),
    (Message("mounts"), frozenset((42,)),
     (Message("typeid"), "Name", "Faction", "Icon", "MountModel", "MinLevel", "MountSeats", "MountCooldown"), ()),
    (Message("consumables"), CONSUMABLES, BASE + ("Icon", "Slot", "Faction", "MinLevel", "SkillID", "Special"), ()),
    (Message("pets"), frozenset((120,)), BASE + ("Icon", "Model", "MinLevel", "Faction"), ()),
    (Message("wings"), frozenset((121,)), BASE + ("Icon", "Model", "MinLevel", "Faction"), ()),
    (Message("auras"), frozenset((125,)), BASE + ("Icon", "Model", "MinLevel", "Faction"), ()),
    (Message("costumes"), frozenset((150,)), BASE + ("Icon", "Model", "MinLevel", "Faction", "Grade"), ()),
    (Message("grades"), frozenset(), (), ()),
    (ALL_ITEMS, frozenset(), BASE + ("Icon", "Model", "MinLevel", "Faction", "Slot"), ()),
)


def find_child(directory: Path, name: str) -> Path:
    candidate = directory / name
    if candidate.exists() or not directory.is_dir():
        return candidate
    return next((child for child in directory.iterdir() if child.name.casefold() == name.casefold()), candidate)


RESTRICTION_HELP = (
    "ReqOg\n"
    "0 · No Restriction: can be dropped, traded and stored anywhere.\n"
    "1 · Account Bound: no drop, trade, duel wager, player market, auction or "
    "guild warehouse. The personal warehouse moves it between your characters.\n"
    "2 · Character Bound: as 1, and it cannot enter the personal warehouse.\n"
    "NPC merchants buy all three."
)


class ItemIcons:
    def __init__(self, data: Path):
        self.data = data
        self.assets = ModelAssets(data)
        self.sheet = lru_cache(maxsize=64)(self.sheet)
        self.pixmap = lru_cache(maxsize=2048)(self.pixmap)

    def sheet(self, filename: str) -> QPixmap:
        return icon_atlas(self.assets, filename)

    def debuff_icon(self, items: Iterable[Item], value: Callable[[Item, str], Scalar], code: int) -> QPixmap:
        for item in items:
            if value(item, "Special") == code and not str(value(item, "Name")).startswith("?"):
                pixmap = self.pixmap(item.family, int(value(item, "Icon")))
                if not pixmap.isNull():
                    return pixmap
        return QPixmap()

    def pixmap(self, family: int, icon: int) -> QPixmap:
        if not 1 <= icon <= 255:
            return QPixmap()
        index = icon - 1
        if family in SPECIAL_ICON_SHEETS:
            filename, columns = SPECIAL_ICON_SHEETS[family]
            if family in (27, 28, 29, 99) and index >= 100:
                return QPixmap()
        else:
            for first, last, base, divisor, cycle in (
                (45, 48, 1, 1, 4), (49, 56, 5, 2, 8), (57, 59, 9, 1, 3),
                (60, 63, 12, 2, 4), (64, 65, 14, 1, 2),
                (66, 77, 16, 1, 6), (81, 92, 31, 1, 6),
            ):
                if first <= family <= last:
                    family = base + ((family - first) % cycle) // divisor
                    break
            if not 1 <= family <= 41:
                return QPixmap()
            columns = 4
            filename = f"{family:02d}_dds.png"
            if index >= 100:
                index -= 100
                filename = "1" + filename
        if index >= columns * 16:
            return QPixmap()
        sheet = self.sheet(filename)
        if sheet.isNull():
            return sheet
        width, height = sheet.width() // columns, sheet.height() // 16
        return sheet.copy(index % columns * width, index // columns * height, width, height)


class ItemModel(QAbstractTableModel):
    def __init__(self, workspace: Workspace, edits: Edits, icons: ItemIcons, parent: QWidget):
        super().__init__(parent)
        self.workspace = workspace
        self.edits = edits
        self.icons = icons
        self.assets = ModelAssets(icons.data)
        self.npc_skills = NPCSkillAssets(self.assets)
        self.items = list(workspace.catalog.items.values())
        self.lapis_items = [item for item in self.items if item.family in LAPIS_DEBUFF_FAMILIES]
        self.page = 0
        self.filters: dict[tuple[int, int], int] = {}  # (page, group) -> choice
        self.search = ""
        self.show_empty = False
        self.columns = PAGES[self.page][2]
        self.sort_column = 0
        self.sort_order = Qt.SortOrder.AscendingOrder
        self.visible_items: list[Item] = []
        self.visible_rows: dict[int, int] = {}
        self.rebuild_rows()

    def set_page(self, page: int, search: str, show_empty: bool):
        self.beginResetModel()
        self.page = page
        self.columns = PAGES[page][2]
        self.search = search
        self.show_empty = show_empty
        self.sort_column = 0
        self.sort_order = Qt.SortOrder.AscendingOrder
        self.set_rows(self.filtered_rows())
        self.endResetModel()

    def set_filter(self, search: str, show_empty: bool):
        if (search, show_empty) != (self.search, self.show_empty):
            self.search, self.show_empty = search, show_empty
            self.rebuild_rows()

    def filter_groups(self):
        return PAGE_FILTERS.get(PAGES[self.page][0], ())

    def choice(self, group: int) -> int:
        return self.filters.get((self.page, group), 0)

    def set_choice(self, group: int, choice: int):
        if choice != self.choice(group):
            self.filters[self.page, group] = choice
            self.rebuild_rows()

    def passes_filters(self, item: Item) -> bool:
        for group, (_, choices) in enumerate(self.filter_groups()):
            test = choices[self.choice(group)][1]
            if test and not test(item.family, lambda name: int(self.value(item, name))):
                return False
        return True

    def filtered_rows(self) -> list[Item]:
        rows = [item for item in self.items if self.accepts(item)] if self.columns else []
        self.sort_items(rows)
        return rows

    def rebuild_rows(self):
        rows = self.filtered_rows()
        self.beginResetModel()
        self.set_rows(rows)
        self.endResetModel()

    def set_rows(self, rows: list[Item]):
        self.visible_items = rows
        self.visible_rows = {item.item_id: row for row, item in enumerate(rows)}

    def item(self, index: QModelIndex) -> Item | None:
        return self.visible_items[index.row()] if index.isValid() else None

    def index_for_item(self, item: Item, column: int = 0) -> QModelIndex:
        row = self.visible_rows.get(item.item_id)
        return self.index(row, column) if row is not None else QModelIndex()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.visible_items)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def headerData(self, section, orientation, role=DISPLAY):
        if role == DISPLAY and orientation == Qt.Orientation.Horizontal:
            column = self.columns[section]
            return display_message(HEADINGS.get(column, column))
        return None

    def value(self, item: Item, name: str) -> Scalar:
        patch = self.edits.get(item.item_id)
        if patch is not None and name in patch:
            return patch[name]
        return self.workspace.catalog.value(item, FIELDS_BY_NAME[name])

    def skill_id(self, item: Item) -> int:
        return resolved_skill_id(item.item_id, int(self.value(item, "Range")),
                                 int(self.value(item, "AttackTime")), int(self.value(item, "Special")))

    def debuff_item_icon(self, code: int) -> QPixmap:
        return self.icons.debuff_icon(self.lapis_items, self.value, code)

    def data(self, index, role=DISPLAY):
        if not index.isValid():
            return None
        item = self.visible_items[index.row()]
        column = self.columns[index.column()]
        if role == Qt.ItemDataRole.DecorationRole and index.column() == 0:
            icon = int(self.value(item, "Icon"))
            pixmap = self.icons.pixmap(item.family, icon)
            return QIcon(pixmap) if not pixmap.isNull() else None
        if role == Qt.ItemDataRole.ToolTipRole and column == "Name":
            return str(self.value(item, "Description"))
        return self.display_value(item, column) if role == DISPLAY else None

    def display_value(self, item: Item, column: str) -> Scalar | None:
        if column == "Type":
            return item.family
        if column == "TypeID":
            return item.type_id
        if column == "SkillID":
            return self.skill_id(item) if self.value(item, "AttackTime") else None
        if column == "LapisLevel":
            return self.value(item, "ReqInt") if item.family != LAPISIA else None
        if column == "LapisCost":
            return cost_label(item.family, int(self.value(item, "ReqIg")))
        if column in HIDDEN_EQUIPMENT_FIELDS and has_equipment_durability(item.family):
            return None
        if column == "Faction":
            country = int(self.value(item, "Country"))
            return display_message(FACTIONS[country]) if country < len(FACTIONS) else str(country)
        column = {"MountModel": "Range", "MountSeats": "AttackTime", "MountCooldown": "ReqIg"}.get(column, column)
        return self.value(item, column)

    def sort_items(self, rows: list[Item]):
        if not 0 <= self.sort_column < len(self.columns):
            return
        column = self.columns[self.sort_column]
        reverse = self.sort_order == Qt.SortOrder.DescendingOrder
        if column == "Type" and PAGES[self.page][0] == ALL_ITEMS:
            rows.sort(key=lambda item: item.item_id, reverse=reverse)
            return

        def sort_key(item: Item):
            value = self.display_value(item, column)
            # Match Qt's case-sensitive string order and put empty cells last in ascending order.
            return value is None, value.encode("utf-16-be") if isinstance(value, str) else value

        rows.sort(key=sort_key, reverse=reverse)

    def sort(self, column, order=Qt.SortOrder.AscendingOrder):
        if (column, order) == (self.sort_column, self.sort_order):
            return
        self.sort_column, self.sort_order = column, order
        self.resort_rows()

    def resort_rows(self):
        rows = self.visible_items.copy()
        self.sort_items(rows)
        if rows == self.visible_items:
            return
        self.layoutAboutToBeChanged.emit()
        indexes = self.persistentIndexList()
        items = [self.visible_items[index.row()] for index in indexes]
        self.set_rows(rows)
        self.changePersistentIndexList(indexes, [
            self.index_for_item(item, index.column()) for item, index in zip(items, indexes)
        ])
        self.layoutChanged.emit()

    def refresh(self, item: Item):
        visible = item.item_id in self.visible_rows
        if visible != (bool(self.columns) and self.accepts(item)):
            self.rebuild_rows()
        elif visible:
            self.resort_rows()
            index = self.index_for_item(item)
            self.dataChanged.emit(index, self.index(index.row(), self.columnCount() - 1))

    def matches_search(self, item: Item) -> bool:
        return (
            not self.search or self.search in str(item.item_id)
            or self.search in (f"{item.family}/{item.type_id}", f"{item.family}-{item.type_id}")
            or self.search in str(self.value(item, "Name")).casefold()
        )

    def accepts(self, item: Item) -> bool:
        title, types, _, factions = PAGES[self.page]
        if title == ALL_ITEMS:
            return self.matches_search(item)
        if types and item.family not in types or not self.passes_filters(item):
            return False
        if not self.show_empty:
            if factions and (int(self.value(item, "Country")) not in factions
                             or int(self.value(item, "MinLevel")) == 0):
                return False
            if title in HIDE_PLACEHOLDERS and str(self.value(item, "Name")).startswith("?"):
                return False
        return self.matches_search(item)


PRIMARY_ROWS = (
    ((Message("level"), "MinLevel"), (Message("slots"), "Slot"), (Message("faction_2"), "Country")),
    ((Message("attack_2"), "Attack"), (Message("equipment_fields_up_to"), "AttackAdd"), (Message("elem"), "Attribute")),
    ((Message("range"), "Range"), (Message("special_2"), "Special"), (Message("speed"), "AttackTime")),
    ((Message("str"), "Str"), (Message("dex"), "Dex"), (Message("rec"), "Rec")),
    ((Message("luc"), "Luc"), (Message("int"), "Int"), (Message("wis"), "Wis")),
)
PRICE_ROWS = (
    ((Message("drop_group"), "Grade"), (Message("stack"), "Count")),
    ((Message("buy"), "BuyPrice"), (Message("sell"), "SellPrice"), (Message("restr"), "ReqOG")),
)
HP_ROW = ((Message("hp"), "RecoveryHP"), (Message("sp"), "RecoverySP"), (Message("mp"), "RecoveryMP"))


class ItemDialog(QDialog):
    def __init__(self, parent: QWidget, model: ItemModel, item: Item, database: Path | None = None, *, backups: Path | None = None):
        super().__init__(parent)
        self.model, self.item = model, item
        self.field_height = self.fontMetrics().height() + 4
        self.controls: dict[str, QLineEdit | QPlainTextEdit | QComboBox | QCheckBox] = {}
        self.initial: dict[str, str] = {}
        self.result_edits: dict[str, Scalar] = {}
        family = item.family
        self.is_lapis = family in LAPIS_FAMILIES
        hidden = HIDDEN_EQUIPMENT_FIELDS if has_equipment_durability(family) else frozenset()
        self.model_kind = "" if family == 120 else model_kind(family)
        compact_armor = self.model_kind == "armor" and ARMOR_TYPES[family] != "helmet"
        self.model_field = "Range" if family == 42 else "Model"
        self.equipment_profile = profile(family)
        self.has_skill_id = family in CONSUMABLES and not self.equipment_profile
        gear = family in LIGHT_GEAR | DARK_GEAR
        weapon = family in LIGHT_WEAPONS | DARK_WEAPONS
        self.attack_as_max = self.equipment_profile == "weapon"
        title = Message("item_view_shield_editor") if self.equipment_profile == "shield" else Message("item_view_weapon_editor") if weapon else Message("item_view_gear_editor") if gear else next(
            (label for types, label in (
                (ACCESSORIES, Message("accessory_editor")), (CONSUMABLES, Message("goods_editor")),
                ({24, 39}, Message("cape_editor")), ({30, 98}, Message("lapis_editor")), ({95}, Message("lapisia_editor")),
                ({42}, Message("mount_editor")),
                ({120}, Message("pet_editor")), ({121}, Message("wing_editor")), ({125}, Message("aura_editor")), ({150}, Message("costume_editor")),
            ) if family in types), Message("item_view_item_definition"),
        )
        self.setWindowTitle(appmessage("accessory_editor") if self.equipment_profile == "accessory" else display_message(title))
        self.setObjectName("itemEditor")  # styled by the current theme
        layout = QVBoxLayout(self)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        layout.setContentsMargins(18, 14, 18, 12)
        layout.setSpacing(7 if compact_armor else 10)
        content = QHBoxLayout()
        content.setSpacing(14)
        layout.addLayout(content)
        form = QWidget()
        form.setMinimumWidth(398 if self.is_lapis else 318 if compact_armor else 330)
        content.addWidget(form, 1, Qt.AlignmentFlag.AlignTop)
        outer = QVBoxLayout(form)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(3 if compact_armor else 4)

        if isinstance(title, Message) and title.message_id == "item_view_item_definition":
            keys = QHBoxLayout()
            for label, value in ((Message("type"), family), (Message("typeid"), item.type_id)):
                keys.addWidget(QLabel(display_message(label) + ":"))
                field = QLineEdit(str(value))
                field.setReadOnly(True)
                field.setFixedWidth(45)
                field.setAlignment(Qt.AlignmentFlag.AlignRight)
                keys.addWidget(field)
                keys.addSpacing(12)
            keys.addStretch()
            outer.addLayout(keys)
            outer.addLayout(self.labeled_rows((REQUIREMENTS,), compact=True))

        first = QGridLayout()
        first.setHorizontalSpacing(6)
        first.setVerticalSpacing(2)
        first.setColumnMinimumWidth(0, 57)
        first.setColumnStretch(2, 1)
        self.icon = QPushButton()
        self.icon.setFixedSize(54, 36)
        self.icon.setIconSize(QSize(32, 32))
        self.icon.setAccessibleName(appmessage("select_inventory_icon_2"))
        self.icon.setShortcut(QKeySequence(Qt.Key.Key_F4))
        self.icon.clicked.connect(self.pick_icon)
        self.control("Icon").hide()
        first.addWidget(self.icon, 0, 0, 2, 1, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        identity = (("Name", Message("name")),)
        if self.model_kind or family in (120, 121, 125, 150):
            identity += ((self.model_field, Message("item_view_costume_id") if family == 150 else Message("item_view_pet_mon_record") if family == 120 else Message("item_view_wing_mon_record") if family == 121 else Message("item_view_auras_ini_id") if family == 125 else Message("item_view_model")),)
        identity += (("ReqDex", Message("color")),)
        for row, (name, label) in enumerate(identity):
            first.addWidget(QLabel(display_message(label)), row, 1)
            first.addWidget(self.control(name), row, 2)
        outer.addLayout(first)
        outer.addWidget(QLabel(appmessage("description_2")))
        description = self.control("Description")
        lines = 2 if compact_armor else 3
        description.setFixedHeight(lines * self.fontMetrics().lineSpacing() + 8)
        outer.addWidget(description)

        if self.equipment_profile:
            outer.addSpacing(3)
            outer.addWidget(self.section_label(appmessage("can_be_equipped_by")))
            classes = QGridLayout()
            classes.setHorizontalSpacing(8)
            classes.setVerticalSpacing(1)
            classes.setContentsMargins(20, 0, 0, 0)
            for index, (_, name) in enumerate(CLASSES):
                control = self.control(name, checkbox=LIGHT_CLASSES[index])
                if isinstance(control, QCheckBox):
                    metrics = control.fontMetrics()
                    extra = metrics.horizontalAdvance(DARK_CLASSES[index]) - metrics.horizontalAdvance(LIGHT_CLASSES[index])
                    control.setMinimumWidth(control.sizeHint().width() + max(extra, 0))
                classes.addWidget(control, index % 2, index // 2)
                classes.setColumnMinimumWidth(index // 2, 84)
            classes.setColumnStretch(3, 1)
            outer.addLayout(classes)
            outer.addLayout(self.labeled_rows((REQUIREMENTS,), compact=True))
            self.set_class_labels(int(self.model.value(self.item, "Country")))
            self.controls["Country"].currentIndexChanged.connect(
                lambda: self.set_class_labels(int(self.controls["Country"].currentData()))
            )
            for heading, rows in rows_for(family):
                if heading == "Bonuses":
                    outer.addLayout(self.labeled_rows(rows, compact=True, stat_width=54 if compact_armor else 61))
                    continue
                if heading:
                    outer.addSpacing(2)
                    outer.addWidget(self.section_label(display_message(heading) + ":"))
                if not heading or self.equipment_profile == "mount" or (compact_armor and heading == "Characteristics"):
                    for row in rows:
                        outer.addLayout(self.labeled_rows((row,), compact=compact_armor))
                else:
                    outer.addLayout(self.labeled_rows(rows, compact=compact_armor))
        elif self.is_lapis:
            self.add_lapis_sections(outer)
        elif family in CONSUMABLES:
            outer.addLayout(self.labeled_rows((((Message("used_by"), "Country"), (Message("level"), "MinLevel")),), compact=True))
            outer.addWidget(self.section_label(appmessage("stats_boost")))
            outer.addLayout(self.labeled_rows((HP_ROW, *PRIMARY_ROWS[3:]), compact=True, stat_width=61))
            quest_fields = ((Message("quest_item"), "Slot"),)
            if "Quality" not in hidden:
                quest_fields += ((Message("drop_rate"), "Quality"),)
            for heading, fields in (
                (Message("quest_info"), quest_fields),
                (Message("skill_info"), ((Message("skill_id"), "Range"), (Message("level"), "AttackTime"))),
                (Message("special_info"), ((Message("effect"), "Special"), (Message("variant"), "ReqVG"))),
            ):
                group = QHBoxLayout()
                label = self.section_label(display_message(heading))
                label.setMinimumWidth(self.fontMetrics().horizontalAdvance(Message("special_info")) + 10)
                group.addWidget(label)
                group.addLayout(self.labeled_rows((fields,), compact=True), 1)
                outer.addLayout(group)
            outer.addWidget(self.section_label(appmessage("other_info")))
            outer.addLayout(self.labeled_rows((
                ((Message("spell_group"), "ReqIg"), (Message("drop_group"), "Grade"), (Message("stack"), "Count")),
                PRICE_ROWS[1],
            )))
        else:
            if title != "Item Definition":
                outer.addWidget(self.section_label(appmessage("characteristics")))
                outer.addLayout(self.labeled_rows((REQUIREMENTS,), compact=True))
            outer.addLayout(self.labeled_rows(tuple(
                tuple((label, name) for label, name in row if name not in hidden) for row in PRICE_ROWS
            )))

        self.pet_visual = None
        if family == 120 and backups is not None:
            self.pet_visual = PetStrip(model.assets, self.controls["Model"], backups, self)
            content.addWidget(self.pet_visual, 0, Qt.AlignmentFlag.AlignTop)
            self.finished.connect(self.pet_visual.stop)

        if family == 121 and backups is not None:
            self.pet_visual = PetStrip(model.assets, self.controls["Model"], backups, self, WingVisualEditor)
            content.addWidget(self.pet_visual, 0, Qt.AlignmentFlag.AlignTop)
            self.finished.connect(self.pet_visual.stop)

        if family == 125 and backups is not None:
            self.pet_visual = PetStrip(model.assets, self.controls["Model"], backups, self, AuraVisualEditor)
            content.addWidget(self.pet_visual, 0, Qt.AlignmentFlag.AlignTop)
            self.finished.connect(self.pet_visual.stop)

        if family == 150:
            self.costume_visual = CostumeItemPreview(model.assets, self.controls["Model"], self)
            content.addWidget(self.costume_visual, 0, Qt.AlignmentFlag.AlignTop)
            self.finished.connect(self.costume_visual.preview.stop)

        references = quest_panel(quest_references(item.item_id, model.assets, model.workspace.database_path or database))
        if references is not None:
            outer.addWidget(references)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        buttons.layout().setSpacing(16)
        layout.addWidget(buttons)
        self.controls["Icon"].textChanged.connect(self.refresh_icon)
        self.icon.setEnabled(self.controls["Icon"].isEnabled())
        self.refresh_icon()
        if self.model_kind:
            self.preview = EquipmentPreview(self, model.assets, family, self.model_kind, self.controls[self.model_field])
            self.finished.connect(self.preview.stop)
            content.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignTop)
            self.refresh_body()
            for name in ("Country", *(name for _, name in CLASSES)):
                control = self.controls.get(name)
                if isinstance(control, QComboBox):
                    control.currentIndexChanged.connect(self.refresh_body)
                elif isinstance(control, QCheckBox):
                    control.toggled.connect(self.refresh_body)
                elif isinstance(control, QLineEdit):
                    control.editingFinished.connect(self.refresh_body)
        layout.activate()
        self.setFixedSize(layout.sizeHint().expandedTo(layout.minimumSize()))

    @staticmethod
    def section_label(text: str) -> QLabel:
        label = QLabel(text)
        font = label.font()
        font.setBold(True)
        label.setFont(font)
        return label

    def set_class_labels(self, country: int):
        labels = DARK_CLASSES if country in (3, 4, 5) else LIGHT_CLASSES
        for label, (_, name) in zip(labels, CLASSES):
            control = self.controls[name]
            if isinstance(control, QCheckBox):
                control.setText(display_message(label))

    def add_lapis_sections(self, outer: QVBoxLayout):
        lapisia = self.item.family == LAPISIA
        outer.addWidget(self.section_label(appmessage("can_be_used_on") if lapisia else appmessage("can_be_linked_to")))
        targets = QGridLayout()
        targets.setVerticalSpacing(1)
        for row, fields in enumerate(TARGET_ROWS):
            for column, (label, name) in enumerate(fields):
                targets.addWidget(self.control(name, checkbox=label), row, column)
        outer.addLayout(targets)
        if lapisia:
            outer.addWidget(self.section_label(appmessage("characteristics")))
            outer.addLayout(self.labeled_rows((((Message("cost_3"), "ReqIg"),), ((Message("upgrade_success_special"), "Special"),)), compact=True))
            misc = PRICE_ROWS[:1]
        else:
            outer.addLayout(self.labeled_rows((
                ((Message("legacy_level"), "ReqInt"), (Message("uses"), "Slot"), (Message("cost_base"), "ReqIg")),
            ), compact=True))
            outer.addWidget(self.section_label(appmessage("stats")))
            outer.addLayout(self.labeled_rows(STAT_ROWS, compact=True, stat_width=58))
            outer.addWidget(self.section_label(appmessage("attack")))
            outer.addLayout(self.labeled_rows((
                ((Message("base_atk"), "Attack"), (Message("max_atk"), "AttackAdd"), (Message("range_2"), "Range"), (Message("atk_speed_2"), "AttackTime")),
            ), compact=True))
            outer.addWidget(self.section_label(appmessage("special")))
            outer.addLayout(self.labeled_rows((((Message("move_speed"), "Speed"), (Message("debuff"), "Special")),), compact=True))
            misc = ((*PRICE_ROWS[0], (Message("elem"), "Attribute")),)
        outer.addLayout(self.labeled_rows(misc, compact=True))
        outer.addLayout(self.labeled_rows((PRICE_ROWS[1],), compact=True))

    def control(self, name: str, checkbox: str = ""):
        field = FIELDS_BY_NAME[name]
        value = self.model.value(self.item, name)
        if name == "Range" and self.has_skill_id:
            value = self.model.skill_id(self.item)
        options = choices_for_lapis(self.item.family, name) if self.is_lapis else choices_for(self.item.family, name)
        if name in ("Country", "Attribute"):
            options = tuple(enumerate(FACTIONS if name == "Country" else ELEMENTS))
        if name == "ReqOG":
            options = ((0, "No Restriction"), (1, "Account Bound"), (2, "Character Bound"))
        if name == "AttackAdd" and self.attack_as_max:
            value = int(value) + int(self.model.value(self.item, "Attack"))
        if name == "ReqDex":
            control = NameColorCombo(int(value))
        elif name == "ReqIg" and self.is_lapis:
            control = ForgeCostCombo(self.item.family, int(value))
        elif name == "ReqIg" and self.item.family in CONSUMABLES and not self.equipment_profile:
            control = SpellGroupCombo(int(value))
        elif name == "Special" and self.item.family == LAPISIA:
            control = LapisiaSuccessCombo(int(value))
        elif name == "Special" and self.is_lapis:
            control = DebuffCombo(int(value), self.model.npc_skills, self.model.debuff_item_icon)
        elif name == self.model_field and self.model_kind:
            control = QComboBox()
            control.addItem(str(value), value)
            control.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            control.setMinimumContentsLength(10)
        elif checkbox and (self.is_lapis or value in (0, 1)):
            control = QCheckBox(checkbox)
            control.setChecked(bool(value))
        elif name == "Description":
            control = QPlainTextEdit(str(value))
        elif options and isinstance(value, int):
            control = QComboBox()
            for code, label in options:
                control.addItem(display_message(label), code)
            index = control.findData(value)
            if index < 0:
                control.addItem(appmessage("0_original", f'{value}'), value)
                index = control.count() - 1
            control.setCurrentIndex(index)
            if name == "ReqOG":
                control.setToolTip(RESTRICTION_HELP)
        else:
            control = QLineEdit(str(value))
            if name == "Range" and self.has_skill_id:
                control.setToolTip(appmessage("gx_skill_id_item_sdata_stores_the_low_byte"))
            if field.size:
                control.setAlignment(Qt.AlignmentFlag.AlignRight)
                control.setMaxLength(10)
        if (self.equipment_profile or self.is_lapis) and not isinstance(control, QPlainTextEdit):
            control.setMaximumHeight(self.field_height)
        can_edit = self.model.workspace.catalog.writable and (
            self.model.workspace.database_path is None or not field.column
            or self.item.item_id in self.model.workspace.sql_rows
        )
        control.setEnabled(can_edit)
        control.setObjectName(name)
        self.controls[name] = control
        self.initial[name] = self.control_text(name, control)
        return control

    def labeled_rows(self, rows, *, compact=False, stat_width=0):
        layout = QGridLayout()
        layout.setHorizontalSpacing(4)
        layout.setVerticalSpacing(2)
        if compact:
            layout.setColumnStretch(2 * max(map(len, rows)), 1)
        if stat_width:
            for pair in range(max(map(len, rows))):
                layout.setColumnMinimumWidth(pair * 2, self.fontMetrics().horizontalAdvance("REC:") + 6)
                layout.setColumnMinimumWidth(pair * 2 + 1, stat_width)
        for row, entries in enumerate(rows):
            for pair, (label, name) in enumerate(entries):
                layout.addWidget(QLabel(display_message(label) + ":"), row, pair * 2)
                control = self.control(name)
                if isinstance(control, QLineEdit):
                    control.setFixedWidth(68 if name in ("BuyPrice", "SellPrice") else 55 if name == "ReqLuc" else 40)
                if name == "ReqLuc":
                    browse = QPushButton(appmessage("browse"))
                    browse.setMaximumHeight(self.field_height)
                    browse.setEnabled(control.isEnabled())
                    browse.clicked.connect(self.pick_material)
                    selection = QHBoxLayout()
                    selection.setSpacing(4)
                    selection.addWidget(control)
                    selection.addWidget(browse)
                    if not compact:
                        selection.addStretch()
                    layout.addLayout(selection, row, pair * 2 + 1)
                elif isinstance(control, DebuffCombo):
                    selection = QHBoxLayout()
                    selection.setSpacing(4)
                    selection.addWidget(control)
                    selection.addWidget(control.preview)
                    layout.addLayout(selection, row, pair * 2 + 1)
                else:
                    align = Qt.AlignmentFlag.AlignLeft if stat_width else Qt.AlignmentFlag(0)
                    layout.addWidget(control, row, pair * 2 + 1, align)
        return layout

    @staticmethod
    def control_text(name, control) -> str:
        if isinstance(control, QPlainTextEdit):
            return control.toPlainText()
        if isinstance(control, QCheckBox):
            return "1" if control.isChecked() else "0"
        if isinstance(control, DebuffCombo):
            return control.value()
        if isinstance(control, QComboBox):
            return model_value(control)
        return control.text()

    def refresh_body(self, *_):
        names = ("Country", *(name for _, name in CLASSES))
        defaults = [int(self.model.value(self.item, name)) for name in names]
        values = [self.control_text(name, self.controls[name]) if name in self.controls else str(default)
                  for name, default in zip(names, defaults)]
        parsed = [int(value) if value.isascii() and value.isdecimal() and len(value) <= 3 else default
                  for value, default in zip(values, defaults)]
        self.preview.set_character(parsed[0], tuple(parsed[1:]))

    def refresh_icon(self):
        try:
            number = int(self.controls["Icon"].text())
        except ValueError:
            number = 0
        pixmap = self.model.icons.pixmap(self.item.family, number)
        self.icon.setIcon(QIcon(pixmap) if not pixmap.isNull() else QIcon())
        self.icon.setText(f"{number} ▾" if pixmap.isNull() else "▾")

    def pick_icon(self):
        control = self.controls["Icon"]
        current = int(control.text())
        icons = [
            (number, pixmap) for number in range(1, 256)
            if not (pixmap := self.model.icons.pixmap(self.item.family, number)).isNull()
            and (number == current or not is_blank_icon(pixmap))
        ]
        if not icons:
            number, accepted = QInputDialog.getInt(self, appmessage("select_inventory_icon"), appmessage("icon_id"), current, 0, 255)
            if accepted:
                control.setText(str(number))
            return
        count = len(icons)
        if self.is_lapis:
            columns = 10 if count > 56 else 8
        elif self.model_kind == "armor":
            columns = 8 if count > 27 else 6
        elif self.model_kind in ("weapon", "cape"):
            columns = 6
        else:
            columns = 16 if count > 81 else 9 if count > 36 else 6
        picker = IconPicker(self.icon, current, icons, columns)
        picker.iconSelected.connect(lambda number: control.setText(str(number)))
        picker.show()

    def pick_material(self):
        model = self.model
        catalog = model.workspace.catalog
        max_id = (1 << (8 * FIELDS_BY_NAME["ReqLuc"].size)) - 1
        entries = [
            ItemEntry(item.item_id, name, str(model.value(item, "Description")))
            for item in model.items if item.item_id <= max_id and (name := str(model.value(item, "Name")).strip())
        ]

        def icon_for(item_id: int) -> QPixmap:
            item = catalog.items.get(item_id)
            return model.icons.pixmap(item.family, int(model.value(item, "Icon"))) if item else QPixmap()

        control = self.controls["ReqLuc"]
        try:
            current = int(control.text())
        except ValueError:
            current = 0
        dialog = ItemPicker(self, entries, current, icon_for, materials_only=True)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            control.setText(str(dialog.selected_id))

    def accept(self):
        result: dict[str, Scalar] = {}
        for name, control in self.controls.items():
            if not control.isEnabled():
                continue
            text = self.control_text(name, control)
            if name == "AttackAdd" and self.attack_as_max:
                continue
            if text == self.initial[name]:
                continue
            try:
                if name == "Range" and self.has_skill_id:
                    value = text.strip()
                    if value.isascii() and value.isdecimal() and len(value) <= 5 and int(value) > 255:
                        skill = int(value)
                        rank = FIELDS_BY_NAME["AttackTime"].parse(self.controls["AttackTime"].text())
                        special = FIELDS_BY_NAME["Special"].parse(self.controls["Special"].text())
                        if resolved_skill_id(self.item.item_id, skill & 0xff, rank, special) != skill:
                            raise ValueError(appmessage("this_skill_id_cannot_be_represented_for_this_item"))
                        text = str(skill & 0xff)
                result[name] = FIELDS_BY_NAME[name].parse(text)
            except ValueError as error:
                QMessageBox.warning(self, appmessage("invalid_value"), f"{name}: {error}")
                control.setFocus()
                return
        if self.attack_as_max:
            control = self.controls["AttackAdd"]
            maximum = self.control_text("AttackAdd", control)
            if control.isEnabled() and (maximum != self.initial["AttackAdd"] or "Attack" in result):
                try:
                    if not maximum.isascii() or not maximum.isdecimal():
                        raise ValueError(appmessage("enter_an_integer_attack_maximum"))
                    minimum = int(result.get("Attack", self.model.value(self.item, "Attack")))
                    variance = FIELDS_BY_NAME["AttackAdd"].parse(str(int(maximum) - minimum))
                except ValueError as error:
                    QMessageBox.warning(self, appmessage("invalid_attack_range"), str(error))
                    control.setFocus()
                    return
                result["AttackAdd"] = variance
        if self.pet_visual is not None and not self.pet_visual.save():
            return
        self.result_edits = result
        super().accept()
