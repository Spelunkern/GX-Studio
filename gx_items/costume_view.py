from functools import lru_cache
from pathlib import Path
import re

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout
from PySide6.QtWidgets import QInputDialog, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget

from .appmessage import appmessage
from .catalog import read_file
from .equipment_models import BODIES, ModelAssets, ModelChoice, armor_choice, armor_pose, table_rows
from .equipment_preview import AnimatedPreview
from .install import save_model_table
from .model_render import PreviewRenderer

# (label, MLT part, column of a row)
PARTS = (("Upper", "upper", 1), ("Hands", "hand", 2), ("Lower", "lower", 3),
         ("Feet", "foot", 4), ("Helmet", "helmet", 5))
KEYS = {"upper": "Upper", "hand": "Hands", "lower": "Lower", "foot": "Feet", "helmet": "Helmet"}


class CostumeCatalog:
    """Costumes.ini. Rows are (ID, upper, hands, lower, feet, helmet)."""
    read = staticmethod(read_file)
    writable = True

    def __init__(self, raw):
        self.raw = raw
        self.rows = {}
        row = None
        for line in raw.decode("utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith((";", "//", "#")):
                continue
            if section := re.fullmatch(r"\[Costume_([0-9]+)\]", line, re.I):
                key = int(section[1])
                if key > 255 or key in self.rows:
                    raise ValueError(appmessage("invalid_or_duplicate_costume_id_0_in_costumes_ini", f'{key}'))
                row = self.rows[key] = [key, None, None, None, None, None]
                continue
            name, _, value = (part.strip() for part in line.partition("="))
            index = next((i for i, (_, part, _) in enumerate(PARTS, 1) if KEYS[part] == name.title()), None)
            if row is None or index is None or not re.fullmatch(r"[0-9]+", value) or int(value) > 0xffff:
                raise ValueError(appmessage("invalid_costumes_ini_line_0", f'{line}'))
            row[PARTS[index - 1][2]] = int(value)
        if any(None in row for row in self.rows.values()):
            raise ValueError(appmessage("every_costume_needs_upper_hands_lower_feet_and_helmet"))
        self.rows = {key: tuple(row) for key, row in self.rows.items()}

    @classmethod
    def open(cls, path):
        return cls(cls.read(path))

    def encode(self, rows):
        lines = ["; Costume appearance by item Model: MLT record of each part."]
        for key, row in sorted(rows.items()):
            lines += ["", f"[Costume_{key}]"]
            lines += [f"{KEYS[part]} = {row[index]}" for _, part, index in PARTS]
        return ("\r\n".join(lines) + "\r\n").encode()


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
                raise ValueError(appmessage("0_missing_model_1", f'{filename}', f'{index}'))
            mesh, texture, cut, _ = choices[index]
            surface = armor_choice(mesh, texture, cut, folder, pose, filename).surfaces[0]
            if not self.assets.resolve(surface.mesh) or not self.assets.resolve(surface.texture):
                raise ValueError(appmessage("0_missing_mesh_or_texture_for_model_1", f'{filename}', f'{index}'))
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
            self.pane.display(appmessage("costume_view_unavailable_for_this_character_0", error))
            return
        self.choice = ModelChoice(f"Costume {row[0]}", tuple(surfaces))
        self.queue()


class CostumeItemPreview(QWidget):
    def __init__(self, assets, model_control, parent):
        super().__init__(parent)
        self.model_control = model_control
        path = assets.resolve("Item/Costumes.ini")
        self.catalog = None
        self.problem = ""
        try:
            if path is None:
                raise ValueError(appmessage("missing_item_costumes_ini"))
            self.catalog = CostumeCatalog.open(path)
        except (OSError, ValueError) as error:
            self.problem = str(error)

        self.body = QComboBox()
        for body in BODIES:
            self.body.addItem(body.label, body)
        self.sex = QComboBox()
        self.sex.addItems((appmessage("male"), appmessage("female")))
        self.helmet = QCheckBox(appmessage("show_helmet"))
        self.helmet.setChecked(True)
        self.preview = CostumePreview(assets, self)

        controls = QFormLayout()
        controls.addRow(appmessage("character_body"), self.body)
        controls.addRow(appmessage("sex"), self.sex)
        controls.addRow(self.helmet)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(controls)
        layout.addWidget(self.preview)
        layout.addStretch()
        model_control.textChanged.connect(self.refresh)
        self.body.currentIndexChanged.connect(self.refresh)
        self.sex.currentIndexChanged.connect(self.refresh)
        self.helmet.toggled.connect(self.refresh)
        self.refresh()

    def refresh(self):
        text = self.model_control.text()
        key = int(text) if text.isascii() and text.isdecimal() else None
        row = self.catalog.rows.get(key) if self.catalog else None
        self.preview.set_costume(row, self.body.currentData(), self.sex.currentIndex() == 1, self.helmet.isChecked())
        if self.problem:
            self.preview.pane.display(self.problem)
        elif row is None:
            self.preview.pane.display(appmessage("costume_view_no_costume_with_this_id"))

class CostumeDialog(QDialog):
    def __init__(self, parent, source: Path, catalog: CostumeCatalog, data: Path, backups: Path):
        super().__init__(parent)
        self.setWindowTitle(appmessage("costumes_ini"))
        self.source, self.catalog, self.backups = source, catalog, backups
        self.rows = dict(catalog.rows)
        self.selection = QComboBox()
        for key in self.rows:
            self.selection.addItem(str(key), key)
        self.body = QComboBox()
        for body in BODIES:
            self.body.addItem(body.label, body)
        self.sex = QComboBox()
        self.sex.addItems((appmessage("male"), appmessage("female")))
        self.helmet = QCheckBox(appmessage("show_helmet"))
        self.helmet.setChecked(True)
        self.preview = CostumePreview(ModelAssets(data), self)
        self.finished.connect(self.preview.stop)

        layout = QHBoxLayout(self)
        fields = QVBoxLayout()
        form = QFormLayout()
        form.addRow(appmessage("costume_id_item_model"), self.selection)
        self.parts = {}
        for label, _, index in PARTS:
            control = QSpinBox()
            control.setRange(0, 65535)
            control.setEnabled(catalog.writable)
            control.valueChanged.connect(self.update_row)
            self.parts[index] = control
            form.addRow(appmessage("0_mlt_index", f'{label}'), control)
        form.addRow(appmessage("character_body"), self.body)
        form.addRow(appmessage("sex"), self.sex)
        form.addRow(self.helmet)
        fields.addLayout(form)
        fields.addStretch()
        add = QPushButton(appmessage("add_costume"))
        add.setEnabled(catalog.writable)
        add.clicked.connect(self.add_row)
        self.save_button = QPushButton(appmessage("save_2"))
        self.save_button.clicked.connect(self.save)
        close = QPushButton(appmessage("close_2"))
        close.clicked.connect(self.reject)
        for button in (add, self.save_button, close):
            fields.addWidget(button)
        layout.addLayout(fields)
        layout.addWidget(self.preview)
        self.selection.currentIndexChanged.connect(self.select_row)
        self.body.currentIndexChanged.connect(self.refresh_preview)
        self.sex.currentIndexChanged.connect(self.refresh_preview)
        self.helmet.toggled.connect(self.refresh_preview)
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

    def refresh_preview(self):
        self.save_button.setEnabled(self.catalog.writable and self.rows != self.catalog.rows)
        self.preview.set_costume(self.rows.get(self.selection.currentData()), self.body.currentData(),
                                  self.sex.currentIndex() == 1, self.helmet.isChecked())

    def add_row(self):
        free = next((key for key in range(1, 256) if key not in self.rows), 0)
        key, accepted = QInputDialog.getInt(self, appmessage("new_costume"), appmessage("costume_id_item_model"), free, 0, 255)
        if not accepted:
            return
        if key in self.rows:
            QMessageBox.warning(self, appmessage("new_costume"), appmessage("costume_id_0_is_already_in_use", f'{key}'))
            return
        self.rows[key] = (key, 0, 0, 0, 0, 0)
        self.selection.addItem(str(key), key)
        self.selection.setCurrentIndex(self.selection.count() - 1)

    def save(self):
        try:
            raw = self.catalog.encode(self.rows)
            self.catalog, backup = save_model_table(self.source, self.catalog, raw, self.backups,
                                                     format_name="Costumes", read=CostumeCatalog.read)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, appmessage("save_costumes"), str(error))
            return
        self.save_button.setEnabled(False)
        QMessageBox.information(self, appmessage("costumes_saved"), appmessage("backup_0", f'{backup}'))

    def reject(self):
        if self.rows != self.catalog.rows and QMessageBox.question(
            self, appmessage("unsaved_costume_changes"), appmessage("discard_the_unsaved_changes"),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Discard:
            return
        super().reject()
