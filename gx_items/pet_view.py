from dataclasses import replace

from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QFormLayout, QLabel, QMessageBox, QVBoxLayout, QWidget

from .appmessage import appmessage
from .costume_view import CostumePreview
from .equipment_models import BODIES, HUMAN, ModelChoice, mon_model_choice
from .mon_catalog import MonCatalog, read_mon, save_mon

PET_MON = "Monster/pet.MON"


class PetVisualEditor(QWidget):
    """Shows pet.MON record `offset` beside a character and edits its Height.

    The item Model byte is the record index. Meshes, textures and clips come
    from the Monster folder; the record's Height is the pet's model scale.
    """

    def __init__(self, parent, assets, offset, backups):
        super().__init__(parent)
        self.offset = offset
        self.source = assets.resolve(PET_MON)
        if self.source is None:
            raise ValueError(appmessage("missing_0", f'{PET_MON}'))
        self.catalog = MonCatalog.open(self.source)
        if not 0 < offset < len(self.catalog.records):
            raise ValueError(appmessage("no_pet_mon_record_for_pet_model_0", f'{offset}'))
        self.backups = backups
        self.record = self.catalog.records[offset]
        self.choice = mon_model_choice(self.record, "Monster", PET_MON)
        if self.choice is None:
            raise ValueError(appmessage("pet_mon_record_0_has_no_model", f'{offset}'))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        layout.addLayout(form)
        form.addRow(QLabel(appmessage("item_model_0_pet_mon_record_1_2", f'{offset}', f'{offset}', f'{self.record.display_name}')))
        self.height = QDoubleSpinBox()
        self.height.setDecimals(3)
        self.height.setRange(.05, 8)
        self.height.setSingleStep(.05)
        self.height.setValue(self.record.height if 0 < self.record.height < 64 else 1)
        self.height.setToolTip(appmessage("pet_mon_height_the_model_scale_in_the_game"))
        self.height.setEnabled(self.catalog.writable if hasattr(self.catalog, "writable") else True)
        self.reference = QComboBox()
        for body in BODIES:
            self.reference.addItem(body.label, body)
        self.reference.setCurrentIndex(self.reference.findData(HUMAN))
        self.sex = QComboBox()
        self.sex.addItems((appmessage("male"), appmessage("female")))
        form.addRow(appmessage("size_height"), self.height)
        form.addRow(appmessage("reference_character"), self.reference)
        form.addRow(appmessage("reference_sex"), self.sex)
        self.preview = CostumePreview(assets, self)
        layout.addWidget(self.preview)
        self.height.valueChanged.connect(self.refresh)
        self.reference.currentIndexChanged.connect(self.refresh)
        self.sex.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.preview.set_costume((0, 0, 0, 0, 0, 0, 0), self.reference.currentData(), self.sex.currentIndex() == 1, False)
        reference = self.preview.choice
        # Thin pet surfaces use the same two-sided material as the GX client.
        pets = tuple(replace(part, two_sided=True, alpha_threshold=8, visual_scale=self.height.value(), translation=(.95, 0, 0))
                     for part in self.choice.surfaces)
        actors = tuple(replace(part, translation=(-.45, 0, 0)) for part in reference.surfaces) if reference else ()
        self.preview.choice = ModelChoice(self.choice.name, actors + pets)
        self.preview.queue()

    def changed(self):
        return abs(self.height.value() - self.record.height) > 1e-6

    def save(self):
        if not self.changed():
            return True
        records = list(self.catalog.records)
        try:
            records[self.offset] = replace(self.record, height_bytes=self.record.edit_height(str(round(self.height.value(), 4))))
            self.catalog, _ = save_mon(self.source, self.catalog, records, self.catalog.signature, self.backups)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, appmessage("save_pet_size"), str(error))
            return False
        self.record = self.catalog.records[self.offset]
        return True


class PetStrip(QWidget):
    """Follows the item's Model field and shows the matching pet.MON record."""

    def __init__(self, assets, model_control, backups, parent, editor=None):
        super().__init__(parent)
        self.editor_class = editor or PetVisualEditor
        self.assets, self.model_control, self.backups = assets, model_control, backups
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.box.addWidget(self.status)
        self.editor = None
        model_control.editingFinished.connect(self.refresh)
        self.refresh()

    @property
    def offset(self):
        text = self.model_control.text().strip()
        return int(text) if text.isdigit() else 0

    def refresh(self):
        if self.editor is not None and self.editor.offset == self.offset:
            return
        if self.editor is not None:
            if self.editor.changed() and QMessageBox.question(
                    self, appmessage("change_record"), appmessage("discard_the_unsaved_edit_for_this_record")) != QMessageBox.StandardButton.Yes:
                self.model_control.setText(str(self.editor.offset))
                return
            self.editor.preview.stop()
            self.editor.deleteLater()
            self.editor = None
        try:
            self.editor = self.editor_class(self, self.assets, self.offset, self.backups)
            self.box.insertWidget(0, self.editor)
            self.status.hide()
        except ValueError as error:
            self.status.setText(str(error))
            self.status.show()

    def save(self):
        if self.editor is None:
            return True
        if self.editor.offset != self.offset:
            QMessageBox.warning(self, appmessage("pet_record"), appmessage("finish_editing_the_model_field_before_saving"))
            return False
        return self.editor.save()

    def stop(self):
        if self.editor is not None:
            self.editor.preview.stop()
