from dataclasses import replace

from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QMessageBox

from .costume_view import CostumePreview
from .equipment_models import BODIES, HUMAN, ModelChoice, mon_rows
from .install import save_model_table
from .monster_data import MonsterCatalog, SCALES


PET_BASE = 4000
SCALE_FACTORS = (.6, 1, 1.3, 1.6, 2, 5, .4)


class PetVisualDialog(QDialog):
    def __init__(self, parent, assets, model_id, backups):
        super().__init__(parent)
        self.mob_id = PET_BASE + model_id
        self.source = assets.resolve("Monster/Monster.SData")
        if self.source is None:
            raise ValueError("Missing Monster/Monster.SData.")
        self.catalog = MonsterCatalog.open(self.source)
        if not 0 < model_id <= 255 or self.mob_id >= len(self.catalog.records):
            raise ValueError(f"No client Monster.SData row for pet Model {model_id}.")
        self.backups = backups
        self.row = self.catalog.row(self.mob_id)
        self.choices = mon_rows(assets.read("Monster/monster.MON"), "Monster", "monster.MON", max_index=None)
        self.setWindowTitle("Pet appearance")
        layout = QHBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        form.addRow(QLabel(f"Item Model {model_id} → Monster.SData {self.mob_id} · {self.row['Name']}"))
        form.addRow(QLabel("These appearance settings are shared by items using this row."))
        self.model = QComboBox()
        self.model.addItem("None", 0)
        for index, choice in self.choices.items():
            if index:
                self.model.addItem(f"{index} · {choice.name}", index)
        if self.model.findData(self.row["Model"]) < 0:
            self.model.addItem(f"{self.row['Model']} · Unavailable", self.row["Model"])
        self.model.setCurrentIndex(self.model.findData(self.row["Model"]))
        self.scale = QComboBox()
        self.scale.addItems(SCALES)
        self.scale.setCurrentIndex(self.row["Day"] if self.row["Day"] in range(len(SCALES)) else 1)
        self.reference = QComboBox()
        for body in BODIES:
            self.reference.addItem(body.label, body)
        self.reference.setCurrentIndex(self.reference.findData(HUMAN))
        self.sex = QComboBox()
        self.sex.addItems(("Male", "Female"))
        form.addRow("MON model", self.model)
        form.addRow("Visual scale", self.scale)
        form.addRow("Reference character", self.reference)
        form.addRow("Reference sex", self.sex)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Close)
        self.buttons.accepted.connect(self.save)
        self.buttons.rejected.connect(self.reject)
        form.addRow(self.buttons)
        self.preview = CostumePreview(assets, self)
        layout.addWidget(self.preview)
        self.finished.connect(self.preview.stop)
        for control in (self.model, self.scale, self.reference, self.sex):
            control.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        index, code = self.model.currentData(), self.scale.currentIndex()
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(
            self.catalog.writable and (index, code) != (self.row["Model"], self.row["Day"])
        )
        self.preview.set_costume((0, 0, 0, 0, 0, 0, 0), self.reference.currentData(), self.sex.currentIndex() == 1, False)
        reference = self.preview.choice
        pet = self.choices.get(index) if index else None
        if pet is None:
            return
        # Thin pet surfaces use the same two-sided material as the GX client.
        pets = tuple(replace(part, two_sided=True, alpha_threshold=8, visual_scale=SCALE_FACTORS[code], translation=(.95, 0, 0))
                     for part in pet.surfaces)
        actors = tuple(replace(part, translation=(-.45, 0, 0)) for part in reference.surfaces) if reference else ()
        self.preview.choice = ModelChoice(pet.name, actors + pets)
        self.preview.queue()

    def save(self):
        edits = {self.mob_id: {"Model": self.model.currentData(), "Day": self.scale.currentIndex()}}
        try:
            raw = self.catalog.encode(edits)
            self.catalog, backup = save_model_table(self.source, self.catalog, raw, self.backups,
                                                    format_name="Monster-pet", read=MonsterCatalog.read)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Save pet appearance", str(error))
            return
        self.row = self.catalog.row(self.mob_id)
        self.refresh()
        QMessageBox.information(self, "Pet appearance saved", f"Backup: {backup}")
