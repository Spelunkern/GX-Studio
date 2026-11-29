"""Sidebar controls for editing one paired portal at a time."""

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSpinBox, QWidget,
)

from .wld_portals import PortalPair, matching_svmap
from .wld_regions import RegionTools


class PortalTools(QWidget):
    kind = 6
    selection_changed = Signal()
    navigate = Signal(float, float, float)

    def __init__(self, document):
        super().__init__()
        self.document = document
        self.pair = self.listener = None
        self.reason = ""
        self.displayed = None
        self.server = None
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        self.help = QLabel(wordWrap=True)
        self.help.setMaximumWidth(226)
        form.addRow(self.help)
        self.area = QComboBox()
        RegionTools.limit_combo(self.area)
        self.area.currentIndexChanged.connect(self.show_record)
        form.addRow("Portal", self.area)
        self.fields = QWidget()
        fields = QFormLayout(self.fields)
        fields.setContentsMargins(0, 0, 0, 0)
        fields.addRow(QLabel("Client .wld · Activation box"))
        bounds = []
        for axis in "XYZ":
            row = QHBoxLayout()
            pair = [RegionTools.number(), RegionTools.number()]
            for field, suffix in zip(pair, ("minimum", "maximum")):
                field.setAccessibleName(f"Client {axis} {suffix}")
                row.addWidget(field)
            bounds.append(pair)
            fields.addRow(f"{axis} min/max", row)
        self.bounds = [pair[i] for i in range(2) for pair in bounds]
        fields.addRow(QLabel("Server .svmap"))
        self.position = self.vector(fields, "Trigger XYZ")
        self.access = QSpinBox()
        self.access.setRange(-2147483648, 2147483647)
        self.access.setToolTip("0 = unrestricted, 1/2 = faction, other IDs may be event-controlled.")
        fields.addRow("Faction / ID", self.access)
        self.minimum, self.maximum, self.target = (QSpinBox() for _ in range(3))
        for label, field in (("Min level", self.minimum), ("Max level", self.maximum), ("Target map", self.target)):
            field.setRange(0, 65535)
            fields.addRow(label, field)
        self.target.setMinimum(-1)
        self.target.setSpecialValueText("Choose…")
        self.destination = self.vector(fields, "Arrival XYZ")
        self.apply = QPushButton("Apply to map pair", clicked=lambda: self.update("apply"))
        fields.addRow(self.apply)
        self.cancel_add = QPushButton("Cancel new portal", clicked=self.show_record)
        fields.addRow(self.cancel_add)
        form.addRow(self.fields)
        actions = QHBoxLayout()
        self.up = QPushButton("↑", clicked=lambda: self.update("up"))
        self.down = QPushButton("↓", clicked=lambda: self.update("down"))
        self.remove = QPushButton("Delete", clicked=self.delete)
        for button in (self.up, self.down, self.remove):
            actions.addWidget(button)
        form.addRow(actions)
        self.goto = QPushButton("Go to portal", clicked=self.go_to)
        self.add = QPushButton("Add here…", clicked=self.prepare_add)
        form.addRow(self.goto)
        form.addRow(self.add)
        self.adding = False

    @staticmethod
    def vector(form, caption):
        form.addRow(QLabel(caption))
        row = QHBoxLayout()
        fields = []
        for axis in "XYZ":
            field = RegionTools.number()
            field.setMinimumWidth(64)
            field.setAccessibleName(f"{caption} {axis}")
            field.setToolTip(axis)
            row.addWidget(field)
            fields.append(field)
        form.addRow(row)
        return fields

    @property
    def server_fields(self):
        return (*self.position, self.access, self.minimum, self.maximum, self.target, *self.destination)

    def load(self, source, server_data):
        self.pair = self.listener = self.displayed = None
        self.adding = False
        self.reason = "Matching .svmap unavailable. Select the GX Server workspace or place it beside the .wld."
        try:
            edit = self.document.data.server_edit
            path = edit[0] if edit is not None else matching_svmap(source, server_data)
            if path is not None:
                self.pair = PortalPair(path)
        except (OSError, ValueError) as error:
            self.reason = str(error)
        with QSignalBlocker(self.area):
            self.area.clear()

    def refresh(self):
        data = self.document.data
        if data is None or data is self.displayed:
            return
        self.displayed = data
        self.adding = False
        previous = self.area.currentIndex()
        message = self.reason
        self.server = None
        section = data.sections["Portals"]
        if self.pair is not None:
            try:
                self.server, _ = self.pair.records(data)
                message = ("Edits both files together. The client .wld defines the activation box. "
                           "The server .svmap defines the trigger point, access and arrival. "
                           "GX Server can override trigger bounds and arrival Y through its portal bounds configuration.")
            except ValueError as error:
                message = str(error)
        self.help.setText(message)
        self.help.setToolTip(str(self.pair.path) if self.pair else message)
        with QSignalBlocker(self.area):
            self.area.clear()
            for i in range(section.count):
                suffix = f" → Map {self.server.portals[i][6]}" if self.server is not None else ""
                self.area.addItem(f"Portal {i}{suffix}")
            if section.count:
                self.area.setCurrentIndex(max(0, min(previous, section.count-1)))
        self.show_record()

    def set_listener(self, x, y, z):
        self.listener = (x, y, z)
        self.add.setEnabled(self.server is not None and not self.adding and self.area.count() < 256)

    def select(self, index):
        if 0 <= index < self.area.count():
            self.area.setCurrentIndex(index)

    def show_record(self):
        index = self.area.currentIndex()
        self.adding = False
        enabled = self.server is not None and index >= 0
        self.fields.setVisible(enabled)
        self.cancel_add.hide()
        self.up.setEnabled(enabled and index > 0)
        self.down.setEnabled(enabled and index + 1 < self.area.count())
        self.remove.setEnabled(enabled)
        self.goto.setEnabled(index >= 0)
        self.add.setEnabled(self.server is not None and self.listener is not None and self.area.count() < 256)
        if enabled:
            data = self.document.data
            self.original_values = (*data.record(data.sections["Portals"], index)[:6], *self.server.portals[index])
            fields = (*self.bounds, *self.server_fields)
            for field, value in zip(fields, self.original_values):
                field.setValue(value)
            self.displayed_values = tuple(field.value() for field in fields)
        self.selection_changed.emit()

    def prepare_add(self):
        if self.listener is None:
            return
        self.adding = True
        self.fields.show()
        self.cancel_add.show()
        self.add.setEnabled(False)
        self.up.setEnabled(False)
        self.down.setEnabled(False)
        self.remove.setEnabled(False)
        self.goto.setEnabled(False)
        for field, value in zip(self.bounds, (*(v-2 for v in self.listener), *(v+2 for v in self.listener))):
            field.setValue(value)
        for field, value in zip(self.server_fields, (*self.listener, 0, 1, 65535, -1, *self.listener)):
            field.setValue(value)

    def go_to(self):
        data = self.document.data
        box = data.record(data.sections["Portals"], self.area.currentIndex())
        self.navigate.emit(*((lo+hi)/2 for lo, hi in zip(box[:3], box[3:6])))

    def delete(self):
        if QMessageBox.question(self, "Delete Portal", "Delete this portal from both maps?") == QMessageBox.StandardButton.Yes:
            self.update("remove")

    def update(self, operation):
        if self.adding and operation == "apply":
            operation = "add"
        values = tuple(field.value() for field in (*self.bounds, *self.server_fields))
        if operation == "apply":
            values = tuple(original if value == shown else value for original, value, shown
                           in zip(self.original_values, values, self.displayed_values))
        try:
            data, index = self.pair.update(self.document.data, operation, self.area.currentIndex(),
                                           values[:6], values[6:])
        except (ValueError, OSError, OverflowError) as error:
            self.document.error(error)
            return
        if self.document.modify(data):
            self.refresh()
            self.select(min(index, self.area.count()-1))
