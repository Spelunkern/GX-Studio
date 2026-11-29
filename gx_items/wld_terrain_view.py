"""Terrain brush and texture controls for the live viewport."""

from math import ceil, hypot

import numpy as np

from PySide6.QtCore import QSize, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QFormLayout, QLabel, QPushButton, QWidget

from .equipment_models import ModelAssets, basename
from .image_assets import read_image
from .wld_regions import file_choices
from .wld_terrain import MaskSource, sculpt_dabs


class TerrainTools(QWidget):
    preview = Signal()
    brush_changed = Signal()

    def __init__(self, document):
        super().__init__()
        self.document = document
        self.masks = None
        self.base = self.previous = None
        self.height_fractions = None
        self.mask_fractions = {}
        self.icons = {}
        self.layer_names = None
        self.fields = QWidget()
        form = QFormLayout(self.fields)
        form.setContentsMargins(0, 0, 0, 0)
        self.layers = self.combo()
        self.layers.currentIndexChanged.connect(self.show_texture)
        form.addRow("Layer", self.layers)
        self.texture = self.combo()
        self.texture.activated.connect(self.replace_texture)
        form.addRow("Texture", self.texture)
        self.add = QPushButton("Add texture layer", checkable=True)
        self.add.toggled.connect(self.select_new_layer)
        form.addRow(self.add)
        self.mode = self.combo()
        self.mode.addItems(("Paint", "Raise", "Lower", "Smooth", "Flatten"))
        self.mode.currentTextChanged.connect(self.update_mode)
        form.addRow("Brush", self.mode)
        self.radius = self.number(2, 256, 32, 0)
        self.radius.valueChanged.connect(lambda _: self.brush_changed.emit())
        self.hardness = self.number(0, 1, .35, 2)
        self.strength = self.number(.01, 1, .65, 2)
        self.level = self.number(-200, 1110.7, 0, 2)
        form.addRow("Radius", self.radius)
        form.addRow("Hardness", self.hardness)
        form.addRow("Strength", self.strength)
        form.addRow("Target Y", self.level)
        self.level.setEnabled(False)
        self.hint = QLabel("Fields only.")
        self.hint.setWordWrap(True)
        outer = QFormLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addRow(self.fields)
        outer.addRow(self.hint)

    @staticmethod
    def combo():
        combo = QComboBox()
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(12)
        combo.setIconSize(QSize(40, 24))
        return combo

    @staticmethod
    def number(low, high, default, decimals):
        widget = QDoubleSpinBox()
        widget.setDecimals(decimals)
        widget.setRange(low, high)
        widget.setValue(default)
        return widget

    def load(self, workspace, source):
        self.base = self.previous = None
        self.height_fractions = None
        self.mask_fractions.clear()
        self.masks = MaskSource(source, workspace)
        self.icons = {}
        self.layer_names = None
        with QSignalBlocker(self.add):
            self.add.setChecked(False)
            self.add.setText("Add texture layer")
        self.texture.clear()
        self.texture.addItem("Choose texture…", None)
        if workspace is not None:
            assets = ModelAssets(workspace)
            for name in sorted(file_choices(assets, "Terrain/Detail", {".dds"}), key=str.casefold):
                path = assets.resolve(f"Terrain/Detail/{name}")
                if path is None:
                    continue
                icon = QIcon()
                try:
                    pixmap = read_image(path).pixmap().scaled(
                        40, 24, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
                    )
                    icon = QIcon(pixmap)
                except (OSError, ValueError):
                    pass
                self.icons[name.casefold()] = icon
                self.texture.addItem(icon, name, name)
        self.refresh()

    def refresh(self):
        data = self.document.data
        field = data is not None and data.kind == b"FLD"
        self.fields.setVisible(field)
        self.hint.setText("Fields only.")
        self.hint.setVisible(not field)
        if not field:
            return
        previous = self.layers.currentIndex()
        section = data.sections["Terrain layers"]
        names = tuple(data.record(section, i)[0] for i in range(min(section.count, 8)))
        if names != self.layer_names:
            self.layer_names = names
            with QSignalBlocker(self.layers):
                self.layers.clear()
                for slot, name in enumerate(names):
                    key = self.texture_key(name)
                    self.layers.addItem(self.icons.get(key, QIcon()), f"{slot} · {basename(name) or '(empty)'}", slot)
                self.layers.setCurrentIndex(min(max(0, previous), len(names)-1))
        self.add.setEnabled(len(names) < 8 or any(not name for name in names))
        self.show_texture()

    @staticmethod
    def texture_key(name):
        return basename(name).casefold().rsplit(".", 1)[0]+".dds" if name else ""

    def show_texture(self, *_):
        if self.add.isChecked():
            return
        data = self.document.data
        slot = self.layers.currentIndex()
        if data is None or data.kind != b"FLD":
            self.texture.setCurrentIndex(0)
            return
        if slot < 0:
            self.texture.setCurrentIndex(0)
            self.hint.setText("Add a texture layer before painting.")
            self.hint.setVisible(self.mode.currentText() == "Paint")
            return
        name = data.record(data.sections["Terrain layers"], slot)[0]
        self.hint.setText("Choose a textured layer before painting.")
        self.hint.setVisible(not name and self.mode.currentText() == "Paint")
        key = self.texture_key(name)
        index = next((i for i in range(1, self.texture.count()) if self.texture.itemData(i).casefold() == key), 0)
        self.texture.setCurrentIndex(index)

    def update_mode(self):
        mode = self.mode.currentText()
        self.level.setEnabled(mode == "Flatten")
        self.strength.setMaximum(20 if mode in ("Raise", "Lower") else 1)
        self.show_texture()

    def replace_texture(self, index):
        name = self.texture.itemData(index)
        adding = self.add.isChecked()
        data = self.document.data
        slot = self.layers.currentIndex()
        if adding:
            section = data.sections["Terrain layers"]
            slot = next((i for i in range(min(8, section.count)) if not data.record(section, i)[0]), section.count)
            self.add.setChecked(False)
        if name is not None and 0 <= slot < 8:
            self.apply_texture(slot, name)
        else:
            self.show_texture()

    def select_new_layer(self, adding):
        self.add.setText("Cancel new layer" if adding else "Add texture layer")
        if adding:
            self.texture.setCurrentIndex(0)
            self.texture.showPopup()
        else:
            self.show_texture()

    def apply_texture(self, slot, name):
        self.end()
        data = self.document.data
        section = data.sections["Terrain layers"]
        try:
            if slot == section.count:
                data = data.add_record(section)
                section = data.sections[section.name]
            if data.record(section, slot)[1] <= 0:
                data = data.change(section, slot, 1, 8.0)
                section = data.sections[section.name]
            data = data.change(section, slot, 0, name)
            if slot == 0:
                data = self.masks.add_base(data)
            if self.document.modify(data):
                self.refresh()
                self.layers.setCurrentIndex(slot)
        except (OSError, ValueError) as error:
            self.document.error(error)

    def start(self):
        if self.document.data is not None and self.document.data.kind == b"FLD":
            self.previous = None
            self.base = self.document.data
            self.height_fractions = None
            self.mask_fractions.clear()

    def dab(self, x, z, elapsed=.1):
        if self.base is None:
            return
        data = self.document.data
        mode = self.mode.currentText()
        radius, strength, hardness = self.radius.value(), self.strength.value(), self.hardness.value()
        slot = self.layers.currentIndex()
        if mode == "Paint" and (slot < 0 or not data.record(data.sections["Terrain layers"], slot)[0]):
            self.end()
            return
        previous = self.previous or (x, z)
        dx, dz = x-previous[0], z-previous[1]
        length = hypot(dx, dz)
        steps = max(1, ceil(length / max(.5, radius*.25)))
        # A cursor jump across the viewport should not draw a bridge.
        if length > radius*8:
            previous, dx, dz, steps = (x,z), 0, 0, 1
        self.previous = x, z
        try:
            points = tuple((previous[0]+dx*i/steps, previous[1]+dz*i/steps) for i in range(1, steps+1))
            exposure = max(0, elapsed) / (.1 * steps)
            if mode == "Paint":
                data = self.masks.paint_dabs(data, points, radius, strength, hardness, slot, exposure, self.mask_fractions)
            else:
                if self.height_fractions is None:
                    self.height_fractions = np.zeros((data.side, data.side), dtype=np.float32)
                data = sculpt_dabs(data, points, radius, strength, hardness, mode,
                                   self.level.value(), exposure, self.height_fractions)
        except (OSError, ValueError) as error:
            self.cancel()
            self.document.error(error)
            return
        if data is not self.document.data:
            self.document.data = data
            self.preview.emit()

    def end(self):
        if self.base is not None:
            self.height_fractions = None
            self.mask_fractions.clear()
            data = self.document.data
            self.document.data, self.base = self.base, None
            if not self.document.modify(data):
                self.preview.emit()

    def cancel(self):
        if self.base is not None:
            self.height_fractions = None
            self.mask_fractions.clear()
            self.document.data, self.base = self.base, None
            self.preview.emit()
