"""Terrain brush and texture controls for the live viewport."""

from math import ceil, hypot
import re

import numpy as np

from PySide6.QtCore import QSize, QSignalBlocker, Qt, QUrl, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QWidget

from .appmessage import appmessage
from .equipment_models import ModelAssets, basename
from .image_assets import read_image
from .wld_regions import file_choices
from .wld_terrain import MaskSource, sculpt_dabs


def footstep_preview_file(assets, sound):
    name = basename(sound)
    if not name:
        return None
    variant = re.fullmatch(r"(.*?)\d+\.\w+", name)
    prefix = variant[1] if variant else name
    names = [f"{prefix}{i:03}.ogg" for i in range(1, 4)]
    if variant:
        exact = name.rsplit(".", 1)[0] + ".ogg"
        if exact.casefold() in (candidate.casefold() for candidate in names):
            names.insert(0, exact)
    return next((path for candidate in names for folder in ("Sound", "Sound/back", "Sound/Music")
                 if (path := assets.resolve(f"{folder}/{candidate}")) is not None), None)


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
        self.assets = self.footstep_player = None
        self.fields = QWidget()
        form = QFormLayout(self.fields)
        form.setContentsMargins(0, 0, 0, 0)
        self.layers = self.combo()
        self.layers.currentIndexChanged.connect(self.show_texture)
        form.addRow(appmessage("layer"), self.layers)
        self.texture = self.combo()
        self.texture.activated.connect(self.replace_texture)
        form.addRow(appmessage("texture"), self.texture)
        self.tile_size = QLineEdit()
        self.tile_size.editingFinished.connect(lambda: self.apply_layer_value(1, self.tile_size.text()))
        form.addRow(appmessage("tile_size"), self.tile_size)
        self.footstep = self.combo()
        self.footstep.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.footstep.setEditable(True)
        self.footstep.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.footstep.activated.connect(lambda _: self.apply_layer_value(2, self.footstep.currentText()))
        self.footstep.lineEdit().editingFinished.connect(
            lambda: self.apply_layer_value(2, self.footstep.currentText()))
        self.footstep.editTextChanged.connect(self.update_footstep_preview)
        self.play_footstep = QPushButton(appmessage("play"), clicked=self.preview_footstep)
        self.play_footstep.setFixedWidth(48)
        self.play_footstep.setEnabled(False)
        sound = QHBoxLayout()
        sound.addWidget(self.footstep, 1)
        sound.addWidget(self.play_footstep)
        form.addRow(appmessage("footstep"), sound)
        self.add = QPushButton(appmessage("add_texture_layer"), checkable=True)
        self.add.toggled.connect(self.select_new_layer)
        form.addRow(self.add)
        self.mode = self.combo()
        for mode in ("paint", "raise", "lower", "smooth", "flatten"):
            self.mode.addItem(appmessage(mode), appmessage(mode, locale="en"))
        self.mode.currentTextChanged.connect(self.update_mode)
        form.addRow(appmessage("brush"), self.mode)
        self.radius = self.number(2, 256, 32, 0)
        self.radius.valueChanged.connect(lambda _: self.brush_changed.emit())
        self.hardness = self.number(0, 1, .35, 2)
        self.strength = self.number(.01, 1, .65, 2)
        self.level = self.number(-200, 1110.7, 0, 2)
        form.addRow(appmessage("radius"), self.radius)
        form.addRow(appmessage("hardness"), self.hardness)
        form.addRow(appmessage("strength"), self.strength)
        form.addRow(appmessage("target_y"), self.level)
        self.level.setEnabled(False)
        self.hint = QLabel(appmessage("fields_only"))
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
        self.stop_footstep()
        self.assets = ModelAssets(workspace) if workspace is not None else None
        with QSignalBlocker(self.footstep):
            self.footstep.clear()
            self.footstep.addItem("")
            if self.assets is not None:
                prefixes = {match[1].casefold() for folder in ("Sound", "Sound/back", "Sound/Music")
                            for name in file_choices(self.assets, folder, {".ogg"})
                            if (match := re.fullmatch(r"(ch_walk.*?)\d+\.ogg", name, re.IGNORECASE))}
                self.footstep.addItems(sorted(prefixes))
        self.base = self.previous = None
        self.height_fractions = None
        self.mask_fractions.clear()
        self.masks = MaskSource(source, workspace)
        self.icons = {}
        self.layer_names = None
        with QSignalBlocker(self.add):
            self.add.setChecked(False)
            self.add.setText(appmessage("add_texture_layer"))
        self.texture.clear()
        self.texture.addItem(appmessage("choose_texture"), None)
        if workspace is not None:
            assets = self.assets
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
        self.hint.setText(appmessage("fields_only"))
        self.hint.setVisible(not field)
        if not field:
            self.show_layer_values()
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
        self.show_layer_values()
        if self.add.isChecked():
            return
        data = self.document.data
        slot = self.layers.currentIndex()
        if data is None or data.kind != b"FLD":
            self.texture.setCurrentIndex(0)
            return
        if slot < 0:
            self.texture.setCurrentIndex(0)
            self.hint.setText(appmessage("add_a_texture_layer_before_painting"))
            self.hint.setVisible(self.mode.currentData() == "Paint")
            return
        name = data.record(data.sections["Terrain layers"], slot)[0]
        self.hint.setText(appmessage("choose_a_textured_layer_before_painting"))
        self.hint.setVisible(not name and self.mode.currentData() == "Paint")
        key = self.texture_key(name)
        index = next((i for i in range(1, self.texture.count()) if self.texture.itemData(i).casefold() == key), 0)
        self.texture.setCurrentIndex(index)

    def show_layer_values(self):
        data, slot = self.document.data, self.layers.currentIndex()
        enabled = data is not None and data.kind == b"FLD" and slot >= 0 and not self.add.isChecked()
        self.tile_size.setEnabled(enabled)
        self.footstep.setEnabled(enabled)
        tile, step = data.record(data.sections["Terrain layers"], slot)[1:] if enabled else (None, "")
        self.tile_size.setText(format(tile, ".9g") if enabled else "")
        with QSignalBlocker(self.footstep):
            self.footstep.setEditText(step)
        self.update_footstep_preview(step)

    def apply_layer_value(self, column, value):
        if not self.footstep.isEnabled():
            return
        self.end()
        data, slot = self.document.data, self.layers.currentIndex()
        section = data.sections["Terrain layers"]
        current = data.record(section, slot)[column]
        if value == (format(current, ".9g") if column == 1 else current):
            return
        try:
            if column == 1:
                value = float(value)
            self.document.modify(data.change(section, slot, column, value))
        except ValueError as error:
            self.document.error(error)
        self.show_layer_values()

    def update_footstep_preview(self, sound):
        self.footstep_file = footstep_preview_file(self.assets, sound) if self.assets is not None else None
        self.play_footstep.setEnabled(self.footstep.isEnabled() and self.footstep_file is not None)
        self.play_footstep.setToolTip(self.footstep_file.name if self.footstep_file else appmessage("no_matching_footstep_file"))

    def preview_footstep(self):
        if self.footstep_file is None:
            return
        if self.footstep_player is None:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

            self.footstep_output = QAudioOutput(self)
            self.footstep_output.setVolume(.25)
            self.footstep_player = QMediaPlayer(self)
            self.footstep_player.setAudioOutput(self.footstep_output)
            self.footstep_player.errorOccurred.connect(lambda _, message: self.document.error(message))
        self.footstep_player.stop()
        self.footstep_player.setSource(QUrl.fromLocalFile(str(self.footstep_file.resolve())))
        self.footstep_player.play()

    def stop_footstep(self):
        if self.footstep_player is not None:
            self.footstep_player.stop()

    def update_mode(self):
        mode = self.mode.currentData()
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
        self.add.setText(appmessage("cancel_new_layer") if adding else appmessage("add_texture_layer"))
        if adding:
            self.show_layer_values()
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
        mode = self.mode.currentData()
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
