from dataclasses import replace

import numpy as np

from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QFormLayout, QLabel, QMessageBox, QVBoxLayout, QWidget

from .costume_view import CostumePreview
from .equipment_models import BODIES, HUMAN, ModelChoice, armor_pose, mon_model_choice
from .mon_catalog import MonCatalog, save_mon
from .wing_data import FAMILIES, wing_matrix

WING_MON = "Character/Wing/wing.MON"


class WingVisualEditor(QWidget):
    """Shows wing.MON record `offset` on a character and edits its Height.

    The item Model byte is the record index. Meshes, textures and clips come
    from Character/Wing; the record's Height is a uniform scale where 1 leaves
    the authored size unchanged. The attachment bone, rotations and offsets are
    the original WingPosition table, kept in code.
    """

    def __init__(self, parent, assets, offset, backups):
        super().__init__(parent)
        self.offset = offset
        self.assets = assets
        self.source = assets.resolve(WING_MON)
        if self.source is None:
            raise ValueError(f"Missing {WING_MON}.")
        self.catalog = MonCatalog.open(self.source)
        if not 0 < offset < len(self.catalog.records):
            raise ValueError(f"No wing.MON record for wing Model {offset}.")
        self.backups = backups
        self.record = self.catalog.records[offset]
        self.choice = mon_model_choice(self.record, "Character/Wing", WING_MON)
        if self.choice is None:
            raise ValueError(f"wing.MON record {offset} has no model.")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        layout.addLayout(form)
        form.addRow(QLabel(f"Item Model {offset} → wing.MON record {offset} · {self.record.display_name}"))
        self.scale = QDoubleSpinBox()
        self.scale.setDecimals(3)
        self.scale.setRange(.05, 8)
        self.scale.setSingleStep(.05)
        self.scale.setValue(self.record.height if 0 < self.record.height < 64 else 1)
        self.scale.setToolTip("wing.MON Height: the scale in the game. 1 leaves the authored size unchanged.")
        self.reference = QComboBox()
        for body in BODIES:
            self.reference.addItem(body.label, body)
        self.reference.setCurrentIndex(self.reference.findData(HUMAN))
        self.sex = QComboBox()
        self.sex.addItems(("Male", "Female"))
        form.addRow("Scale (Height)", self.scale)
        form.addRow("Reference character", self.reference)
        form.addRow("Reference sex", self.sex)
        self.note = QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.preview = CostumePreview(assets, self)
        layout.addWidget(self.preview)
        for control in (self.reference, self.sex):
            control.currentIndexChanged.connect(self.refresh)
        self.scale.valueChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        body, female = self.reference.currentData(), self.sex.currentIndex() == 1
        self.preview.set_costume((0, 0, 0, 0, 0, 0, 0), body, female, False)
        reference = self.preview.choice
        self.note.hide()
        if reference is None:
            return
        pose = self.preview.renderer.pose(f"Character/{body.race}/{armor_pose(body.archetype(female))}")
        matrix = None if pose is None else wing_matrix(pose, FAMILIES[body.race], body.jobs[0], int(female), self.pivot())
        if matrix is None:
            self.note.setText("The original wing table has no row for this character.")
            self.note.show()
            self.preview.choice = reference
            self.preview.queue()
            return
        wings = tuple(replace(part, two_sided=True, alpha_threshold=8, visual_scale=self.scale.value(),
                              matrix=tuple(float(v) for v in matrix.reshape(-1))) for part in self.choice.surfaces)
        self.preview.choice = ModelChoice(self.choice.name, reference.surfaces + wings)
        self.preview.queue()

    def pivot(self):
        points = np.concatenate([self.preview.renderer.prepare(part).positions for part in self.choice.surfaces])
        return tuple(float(v) for v in (points.min(0) + points.max(0)) / 2)

    def changed(self):
        return abs(self.scale.value() - self.record.height) > 1e-6

    def save(self):
        if not self.changed():
            return True
        records = list(self.catalog.records)
        try:
            records[self.offset] = replace(self.record, height_bytes=self.record.edit_height(str(round(self.scale.value(), 4))))
            self.catalog, _ = save_mon(self.source, self.catalog, records, self.catalog.signature, self.backups)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Save wing scale", str(error))
            return False
        self.record = self.catalog.records[self.offset]
        return True
