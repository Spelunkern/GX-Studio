"""Catalog-backed placement of native WLD map effects."""

from math import cos, hypot, radians, sin
from struct import Struct

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSizePolicy, QTabWidget, QWidget

from .appmessage import appmessage
from .asset_models import AssetRenderer, Scene
from .effect_preview import read_eft
from .equipment_preview import AnimatedPreview
from .equipment_models import ModelAssets, basename
from .wld_regions import RegionTools

UNIVERSAL_LIBRARY = "world.eft"
PLACEMENT = Struct("<9fi")
UPRIGHT = (0, 0, 1, 0, 1, 0)
PLACEMENT_SHORTCUTS = "Click to confirm · Esc cancels\n1 / 2: height ±0.1 · 3 / 4: yaw −/+5°\nHold a key to keep adjusting."


def rotate_effect_basis(basis, axis, degrees):
    forward, up = basis[:3], basis[3:]
    def cross(a, b):
        return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
    pivot = ((0, 1, 0), cross(up, forward), forward)[axis]
    length = hypot(*pivot)
    if not length:
        raise ValueError(appmessage("the_effect_has_an_invalid_orientation"))
    pivot = tuple(value/length for value in pivot)
    angle = radians(degrees)
    c, s = cos(angle), sin(angle)
    def rotate(vector):
        projection = sum(a*b for a, b in zip(vector, pivot))
        return tuple(v*c+t*s+p*projection*(1-c) for v, t, p in zip(vector, cross(pivot, vector), pivot))
    return (*rotate(forward), *rotate(up))


class CatalogPreview(AnimatedPreview):
    kind = "map-effect"
    frame_interval = 100

    def __init__(self, parent):
        super().__init__(204, 110, parent)
        self.key = None
        self.effect_status.setMaximumWidth(204)
        self.pane.setToolTip(appmessage("drag_to_rotate_the_effect_preview"))

    def show_effect(self, library, sequence):
        key = (id(library), sequence) if library is not None and sequence is not None else None
        if key == self.key:
            return
        self.key = key
        self.choice = Scene(eft=(library, library.sequences[sequence])) if key else None
        self.model_revision += 1
        self.turn = 0
        self.pane.display(appmessage("wld_effects_loading_preview") if key else appmessage("wld_effects_no_matching_effect"))
        self.restart_effects()

    def queue(self):
        if self.choice is None:
            self.timer.stop()
            self.generation += 1
            self.pane.display(appmessage("wld_effects_no_matching_effect"))
        else:
            super().queue()

    def render_size(self):
        return 160, 86

    def effect_options(self):
        return True, 0, 1


class EffectTools(QWidget):
    kind = 10
    selection_changed = Signal()
    navigate = Signal(float, float, float)

    def __init__(self, document):
        super().__init__()
        self.document = document
        self.assets = self.library = self.displayed = None
        self.library_name = ""
        self.effect_names = ()
        self.token = 0
        self.action = None
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(False)
        form.addRow(self.tabs)
        catalog = QWidget()
        map_tools = QWidget()
        self.tabs.addTab(catalog, appmessage("catalog"))
        self.tabs.addTab(map_tools, appmessage("on_map"))
        edit_form = QFormLayout(map_tools)
        edit_form.setContentsMargins(3, 4, 3, 4)
        catalog_form = QFormLayout(catalog)
        catalog_form.setContentsMargins(3, 4, 3, 4)
        self.area = QComboBox()
        RegionTools.limit_combo(self.area)
        self.area.currentIndexChanged.connect(self.selection)
        edit_form.addRow(appmessage("on_map"), self.area)
        self.move = QPushButton(appmessage("move"), clicked=lambda: self.start("move"))
        self.go = QPushButton(appmessage("go_to"), clicked=self.go_to)
        self.remove = QPushButton(appmessage("delete"), clicked=self.delete)
        edit_form.addRow(self.row(self.move, self.go, self.remove))
        self.height = RegionTools.number()
        self.height.editingFinished.connect(self.apply_height)
        edit_form.addRow(appmessage("position_y"), self.height)
        self.axis = QComboBox()
        self.axis.addItems((appmessage("yaw"), appmessage("pitch"), appmessage("roll")))
        self.angle = RegionTools.number()
        self.angle.setRange(1, 180)
        self.angle.setDecimals(1)
        self.angle.setValue(15)
        edit_form.addRow(appmessage("rotate"), self.row(self.axis, self.angle))
        self.left = QPushButton(appmessage("rotate_2"), clicked=lambda: self.rotate(-1))
        self.right = QPushButton(appmessage("rotate_3"), clicked=lambda: self.rotate(1))
        edit_form.addRow(self.row(self.left, self.right))
        self.search = QLineEdit()
        self.search.setPlaceholderText(appmessage("search_effect_name_or_id"))
        self.search.textChanged.connect(self.filter_catalog)
        catalog_form.addRow(self.search)
        self.catalog = QComboBox()
        RegionTools.limit_combo(self.catalog)
        self.catalog.currentIndexChanged.connect(self.selection)
        catalog_form.addRow(self.catalog)
        self.preview = CatalogPreview(self)
        catalog_form.addRow(self.preview)
        self.add = QPushButton(appmessage("preview_place"), clicked=self.toggle_add)
        form.addRow(self.add)
        self.hint = QLabel(wordWrap=True)
        self.hint.setMaximumWidth(215)
        form.addRow(self.hint)
        self.tabs.currentChanged.connect(self.selection)

    @staticmethod
    def row(*controls):
        row = QHBoxLayout()
        row.setSpacing(3)
        for widget in controls:
            widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            row.addWidget(widget, 1)
        return row

    def load(self, workspace):
        self.assets = ModelAssets(workspace) if workspace is not None else None
        self.preview.show_effect(None, None)
        self.preview.set_paused(False)
        self.preview.renderer = AssetRenderer(self.assets) if self.assets is not None else None
        self.library, self.displayed = None, None
        self.library_name = ""
        self.action = None
        with QSignalBlocker(self.search), QSignalBlocker(self.area), QSignalBlocker(self.catalog):
            self.search.clear()
            self.area.clear()
            self.catalog.clear()

    def refresh(self):
        data = self.document.data
        if data is None or data is self.displayed:
            return
        self.displayed = data
        if self.action is not None:
            self.action = None
            self.preview.set_paused(False)
        section = data.sections["Effects"]
        declared = basename(data.record(data.sections["Effect library"], 0)[0])
        library = declared if section.count and declared else UNIVERSAL_LIBRARY
        changed_catalog = library != self.library_name
        if changed_catalog:
            self.library_name = library
            self.library = None
            self.effect_names = ()
            self.problem = "" if library.casefold() == UNIVERSAL_LIBRARY else appmessage("wld_effects_map_catalog_0", library)
            try:
                path = self.assets.resolve(f"Effect/{library}") if self.assets is not None else None
                if path is None:
                    raise ValueError(appmessage("missing_effect_library_0", f'{library}'))
                self.library = read_eft(path.read_bytes())
                self.effect_names = tuple(name or f"Effect {i}" for i, name in enumerate(self.library.sequence_names))
            except (OSError, ValueError) as error:
                self.problem = str(error)
        previous = self.area.currentIndex()
        with QSignalBlocker(self.area):
            self.area.clear()
            for index in range(section.count):
                sequence = data.record(section, index)[9]
                name = self.effect_names[sequence] if 0 <= sequence < len(self.effect_names) else f"Effect #{sequence}"
                self.area.addItem(f"{index} · {name}")
            if section.count:
                self.area.setCurrentIndex(max(0, min(previous, section.count-1)))
        self.hint.setText(self.problem)
        if changed_catalog:
            self.filter_catalog()
        else:
            self.selection()

    def filter_catalog(self):
        previous = self.catalog.currentData()
        query = self.search.text().strip().casefold()
        with QSignalBlocker(self.catalog):
            self.catalog.clear()
            for index, name in enumerate(self.effect_names):
                if self.library.sequences[index] and (query in name.casefold() or query in str(index)):
                    self.catalog.addItem(f"{index} · {name}", index)
            if (match := self.catalog.findData(previous)) >= 0:
                self.catalog.setCurrentIndex(match)
        self.selection()

    def selection(self):
        self.preview.show_effect(self.library, self.catalog.currentData())
        active = self.action is not None
        selected = self.area.currentIndex() >= 0
        for button in (self.move, self.go, self.remove, self.left, self.right):
            button.setEnabled(selected and not active)
        for control in (self.area, self.catalog, self.search, self.axis, self.angle):
            control.setEnabled(not active)
        self.height.setEnabled(selected and not active)
        self.height.setValue(self.record()[1] if selected else 0)
        self.shown_height = self.height.value()
        self.add.setText(appmessage("cancel") if active else appmessage("preview_place"))
        self.add.setVisible(active or self.tabs.currentIndex() == 0)
        self.add.setEnabled(active or self.catalog.currentData() is not None)
        self.selection_changed.emit()

    def select(self, index):
        if self.action is None and 0 <= index < self.area.count():
            self.area.setCurrentIndex(index)

    def pick(self, index):
        self.select(index)
        if self.action is None and 0 <= index < self.area.count():
            self.tabs.setCurrentIndex(1)

    def record(self):
        data = self.document.data
        return data.record(data.sections["Effects"], self.area.currentIndex())

    def go_to(self):
        self.navigate.emit(*self.record()[:3])

    def toggle_add(self):
        if self.action is None:
            self.start("add")
        else:
            self.cancel_placement()

    def start(self, action):
        self.action = action
        self.preview.set_paused(True)
        self.token = abs(self.token)+1
        if action == "move":
            self.token = -self.token
        self.hint.setText(appmessage("aim_at_the_map_to_preview_click_to_place") if action == "add"
                          else appmessage("click_the_new_position"))
        self.selection()

    def cancel_placement(self):
        if self.action is not None:
            self.action = None
            self.preview.set_paused(False)
            self.hint.setText(self.problem)
            self.selection()

    def preview_settings(self):
        if self.action is None:
            return ()
        if self.action == "add":
            sequence, basis = self.catalog.currentData(), UPRIGHT
        else:
            values = self.record()
            sequence, basis = values[9], values[3:9]
        return (2, self.token, -.6, 0, -.6, .6, 1.2, .6, self.library_name, sequence, *basis)

    def preview_error(self, token, message):
        if self.action == "add" and self.token == token:
            self.hint.setText(appmessage("cannot_place_this_effect_0", f'{message}'))

    def place_point(self, token, x, y, z, yaw=0):
        if self.action is None or token != self.token:
            return
        adding = self.action == "add"
        data = self.document.data
        index = self.area.count() if adding else self.area.currentIndex()
        if adding:
            if not data.sections["Effects"].count:
                data = data.change(data.sections["Effect library"], 0, 0, self.library_name)
            data = data.add_record(data.sections["Effects"])
            values = (x, y, z, *UPRIGHT, self.catalog.currentData())
        else:
            values = (x, y, z, *self.record()[3:])
        if yaw:
            values = (*values[:3], *rotate_effect_basis(values[3:9], 0, yaw), values[9])
        self.cancel_placement()
        self.write(data, index, values)

    def write(self, data, index, values):
        try:
            offset = data.record_offset(data.sections["Effects"], index)
            updated = data.patch(offset, offset+PLACEMENT.size, PLACEMENT.pack(*values))
            if self.document.modify(updated):
                self.refresh()
                self.select(index)
        except (ValueError, OverflowError) as error:
            self.document.error(error)

    def apply_height(self):
        height = self.height.value()
        if self.height.isEnabled() and height != self.shown_height:
            values = self.record()
            self.write(self.document.data, self.area.currentIndex(), (values[0], height, *values[2:]))

    def rotate(self, direction):
        values = self.record()
        try:
            basis = rotate_effect_basis(values[3:9], self.axis.currentIndex(), self.angle.value()*direction)
        except ValueError as error:
            self.document.error(error)
            return
        self.write(self.document.data, self.area.currentIndex(), (*values[:3], *basis, values[9]))

    def delete(self):
        if QMessageBox.question(self, appmessage("delete_effect"), appmessage("delete_this_effect_from_the_map")) == QMessageBox.StandardButton.Yes:
            data = self.document.data
            self.document.modify(data.remove_record(data.sections["Effects"], self.area.currentIndex()))
