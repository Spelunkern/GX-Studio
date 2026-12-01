from functools import lru_cache
from pathlib import Path
from struct import Struct

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout
from PySide6.QtWidgets import QInputDialog, QMessageBox, QPushButton, QSpinBox, QVBoxLayout

from . import seed
from .catalog import Catalog, WORD, read_file
from .equipment_models import BODIES, ModelAssets, ModelChoice, Surface, WEAPON_TYPES, armor_choice, armor_pose, dds_name, table_rows
from .fields import FIELDS_BY_NAME
from .equipment_preview import AnimatedPreview
from .install import save_model_table
from .model_render import PreviewRenderer

RECORD = Struct("<7H")
PARTS = (("Upper", "upper", 1), ("Hands", "hand", 2), ("Lower", "lower", 3),
         ("Feet", "foot", 4), ("Helmet", "helmet", 6))


class CostumeCatalog:
    read = staticmethod(read_file)

    def __init__(self, raw):
        self.raw = raw
        plain, self.writable = seed.decode(raw)
        if len(plain) < WORD.size or len(plain) != WORD.size + WORD.unpack_from(plain)[0] * RECORD.size:
            raise ValueError("Invalid DualLayerClothes.SData record count.")
        records = tuple(RECORD.iter_unpack(plain[WORD.size:]))
        self.rows = {row[0]: row for row in records}
        if len(self.rows) != len(records):
            raise ValueError("Duplicate costume IDs in DualLayerClothes.SData.")

    @classmethod
    def open(cls, path):
        return cls(cls.read(path))

    def encode(self, rows):
        plain = WORD.pack(len(rows)) + b"".join(RECORD.pack(*row) for row in rows.values())
        return seed.encode_like(self.raw, plain)


class CostumePreview(AnimatedPreview):
    kind = "armor"

    def __init__(self, assets, parent):
        super().__init__(260, 350, parent)
        self.assets = assets
        self.renderer = PreviewRenderer(assets)

    @lru_cache(maxsize=112)
    def materials(self, filename):
        return table_rows(self.assets.read(filename), "armor")

    def set_costume(self, row, body, female, show_helmet):
        self.model_revision += 1
        self.choice = None
        if row is None:
            self.queue()
            return
        folder, prefix = f"Character/{body.race}", body.archetype(female)
        pose = f"{folder}/{armor_pose(prefix)}"
        surfaces = []

        def part_surface(part, index):
            filename = f"{folder}/{prefix}_{part}.MLT"
            choices = self.materials(filename)
            if index >= len(choices) or choices[index] is None:
                raise ValueError(f"{filename} · missing model {index}")
            mesh, texture, cut, _ = choices[index]
            surface = armor_choice(mesh, texture, cut, folder, pose, filename).surfaces[0]
            if not self.assets.resolve(surface.mesh) or not self.assets.resolve(surface.texture):
                raise ValueError(f"{filename} · missing mesh or texture for model {index}")
            return surface

        try:
            for _, part, index in PARTS:
                surface = part_surface(part, row[index])
                if part != "helmet" or show_helmet:
                    surfaces.append(surface)
            surfaces.append(part_surface("face", 0))
            if not show_helmet:
                surfaces.append(part_surface("hair", 0))
        except (OSError, ValueError) as error:
            self.queue()
            self.pane.display(f"Unavailable for this character\n{error}")
            return
        self.choice = ModelChoice(f"Costume {row[0]}", tuple(surfaces))
        self.queue()


class WeaponSkinPreview(AnimatedPreview):
    kind = "weapon"

    def __init__(self, assets, parent):
        super().__init__(260, 350, parent)
        self.assets = assets
        self.renderer = PreviewRenderer(assets)

    @lru_cache(maxsize=48)
    def choices(self, family):
        path = f"Item/{family:02d}.ITM"
        if self.assets.resolve(path) is None:
            path = f"Item/{WEAPON_TYPES[family]:02d}.ITM"
        return table_rows(self.assets.read(path), "weapon")

    @lru_cache(maxsize=48)
    def available_models(self, family):
        models = {}
        for index, record in enumerate(self.choices(family)):
            if record is None:
                continue
            mesh, texture, cut, glow = record
            surface = Surface(f"Item/3DO/{mesh}", f"Item/DDS/{dds_name(texture)}", "rigid", cut)
            if texture and self.assets.resolve(surface.mesh) and self.assets.resolve(surface.texture):
                models[index] = ModelChoice(mesh, (surface,), glow)
        return models

    def set_skin(self, row, family):
        self.model_revision += 1
        self.choice = None
        if row is None or family is None:
            self.queue()
            return
        index = row[1]
        try:
            self.choice = self.available_models(family).get(index)
            if self.choice is None:
                raise ValueError(f"ITM model {index} is unavailable for this weapon.")
        except (OSError, ValueError) as error:
            self.queue()
            self.pane.display(str(error))
            return
        self.queue()


class CostumeDialog(QDialog):
    def __init__(self, parent, source: Path, catalog: CostumeCatalog, data: Path, backups: Path, *, weapon_skin=False, initial_id=None):
        super().__init__(parent)
        self.weapon_skin = weapon_skin
        self.label = "Weapon skin" if weapon_skin else "Costume"
        self.setWindowTitle(f"{self.label} · DualLayerClothes.SData")
        self.source, self.catalog, self.backups = source, catalog, backups
        self.rows = dict(catalog.rows)
        self.initial_id = initial_id
        assets = ModelAssets(data)
        item_path = assets.resolve("Item/Item.SData")
        reserved = set()
        if item_path is not None:
            items = Catalog.open(item_path)
            other = 150 if weapon_skin else 149
            reserved = {items.value(item, FIELDS_BY_NAME["Model"])
                        for item in items.items.values() if item.family == other}
        self.selection = QComboBox()
        for key in self.rows:
            if key not in reserved:
                self.selection.addItem(str(key), key)
        if initial_id is not None:
            self.selection.setCurrentIndex(self.selection.findData(initial_id))
        self.body = QComboBox()
        for body in BODIES:
            self.body.addItem(body.label, body)
        self.sex = QComboBox()
        self.sex.addItems(("Male", "Female"))
        self.helmet = QCheckBox("Show helmet")
        self.helmet.setChecked(True)
        self.weapon = QComboBox()
        weapon_names = ("Sword", "Two-Hand Sword", "Axe", "Two-Hand Axe", "Dual Swords", "Spear",
                        "Blunt", "Two-Hand Blunt", "Reverse Sword", "Dagger", "Javelin", "Staff",
                        "Bow", "Crossbow", "Knuckles")
        for family, base in sorted(WEAPON_TYPES.items()):
            if 1 <= base <= len(weapon_names):
                self.weapon.addItem(f"{weapon_names[base - 1]} · Type {family}", family)
        self.preview = WeaponSkinPreview(assets, self) if weapon_skin else CostumePreview(assets, self)
        self.finished.connect(self.preview.stop)

        layout = QHBoxLayout(self)
        fields = QVBoxLayout()
        form = QFormLayout()
        form.addRow(f"{self.label} ID (Item Model)", self.selection)
        self.parts = {}
        for label, _, index in ((("Weapon", "weapon", 1),) if weapon_skin else PARTS):
            control = QSpinBox()
            control.setRange(0, 65535)
            control.setEnabled(catalog.writable)
            control.valueChanged.connect(self.update_row)
            self.parts[index] = control
            form.addRow(f"{label} {'ITM' if weapon_skin else 'MLT'} index", control)
        if weapon_skin:
            form.addRow("Preview weapon type", self.weapon)
            self.weapon_model = QComboBox()
            self.weapon_model.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            self.weapon_model.setMinimumContentsLength(22)
            self.weapon_model.activated.connect(self.choose_weapon_model)
            form.addRow("Choose ITM model", self.weapon_model)
        else:
            form.addRow("Character body", self.body)
            form.addRow("Sex", self.sex)
            form.addRow(self.helmet)
        fields.addLayout(form)
        fields.addStretch()
        add = QPushButton(f"Add {self.label.lower()}…")
        add.setEnabled(catalog.writable)
        add.clicked.connect(self.add_row)
        self.save_button = QPushButton("Save and Use" if initial_id is not None else "Save")
        self.selected_skin_id = None
        self.save_button.clicked.connect(self.save)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        for button in (add, self.save_button, close):
            fields.addWidget(button)
        layout.addLayout(fields)
        layout.addWidget(self.preview)
        self.selection.currentIndexChanged.connect(self.select_row)
        self.body.currentIndexChanged.connect(self.refresh_preview)
        self.sex.currentIndexChanged.connect(self.refresh_preview)
        self.helmet.toggled.connect(self.refresh_preview)
        if weapon_skin:
            self.weapon.currentIndexChanged.connect(self.refresh_weapon_models)
            self.refresh_weapon_models()
        self.select_row()

    def select_row(self):
        row = self.rows.get(self.selection.currentData())
        for index, control in self.parts.items():
            control.blockSignals(True)
            control.setEnabled(row is not None and self.catalog.writable)
            control.setValue(row[index] if row else 0)
            control.blockSignals(False)
        self.refresh_preview()

    def update_row(self):
        key = self.selection.currentData()
        row = list(self.rows[key])
        for index, control in self.parts.items():
            row[index] = control.value()
        self.rows[key] = tuple(row)
        self.refresh_preview()

    def refresh_weapon_models(self):
        family = self.weapon.currentData()
        self.weapon_model.clear()
        if family is not None:
            try:
                for index, choice in self.preview.available_models(family).items():
                    suffix = f" · Glow {choice.glow}" if choice.glow >= 0 else ""
                    self.weapon_model.addItem(f"{index} · {choice.name}{suffix}", index)
            except (OSError, ValueError):
                pass  # The preview displays the source error.
        self.refresh_preview()

    def choose_weapon_model(self):
        index = self.weapon_model.currentData()
        if index is not None and self.parts[1].isEnabled():
            self.parts[1].setValue(index)

    def refresh_preview(self):
        selected = self.selection.currentData()
        changed = self.rows != self.catalog.rows
        self.save_button.setEnabled(
            self.catalog.writable and changed or
            self.initial_id is not None and selected is not None and selected != self.initial_id
        )
        row = self.rows.get(selected)
        if self.weapon_skin:
            current = self.weapon_model.findData(row[1]) if row else -1
            self.weapon_model.setCurrentIndex(current)
            self.weapon_model.setPlaceholderText(f"ITM {row[1]} unavailable" if row else "Select a skin")
            self.weapon_model.setEnabled(row is not None and self.catalog.writable and self.weapon_model.count() > 0)
            self.preview.set_skin(row, self.weapon.currentData())
        else:
            self.preview.set_costume(row, self.body.currentData(), self.sex.currentIndex() == 1, self.helmet.isChecked())

    def add_row(self):
        free = self.initial_id
        if free is None or free in self.rows:
            free = next((key for key in range(1, 256) if key not in self.rows), 0)
        key, accepted = QInputDialog.getInt(self, f"New {self.label.lower()}", f"{self.label} ID (Item Model)", free, 0, 255)
        if not accepted:
            return
        if key in self.rows:
            QMessageBox.warning(self, f"New {self.label.lower()}", f"DualLayer ID {key} is already in use.")
            return
        self.rows[key] = (key, 0, 0, 0, 0, 0, 0)
        self.selection.addItem(str(key), key)
        self.selection.setCurrentIndex(self.selection.count() - 1)

    def save(self):
        if self.rows != self.catalog.rows and not self.save_catalog():
            return
        if self.initial_id is not None:
            self.selected_skin_id = self.selection.currentData()
            if self.selected_skin_id is not None:
                self.accept()
        else:
            self.refresh_preview()

    def save_catalog(self):
        try:
            raw = self.catalog.encode(self.rows)
            self.catalog, backup = save_model_table(self.source, self.catalog, raw, self.backups,
                                                     format_name="DualLayerClothes", read=CostumeCatalog.read)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Save DualLayerClothes", str(error))
            return False
        if self.initial_id is None:
            QMessageBox.information(self, "DualLayerClothes saved", f"Backup: {backup}")
        return True

    def reject(self):
        if self.rows != self.catalog.rows and QMessageBox.question(
            self, "Unsaved DualLayer changes", "Discard the unsaved changes?",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Discard:
            return
        super().reject()
