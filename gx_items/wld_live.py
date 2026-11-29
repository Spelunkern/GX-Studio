"""Environment controls and the native GX live viewport."""

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QSignalBlocker, Signal
from PySide6.QtGui import QColor, QIcon, QWindow
from PySide6.QtWidgets import (
    QColorDialog, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QPushButton,
    QSlider, QVBoxLayout, QWidget,
)

from .equipment_models import ModelAssets
from .image_assets import read_image

IMAGE_TYPES = {".png", ".dds", ".tga", ".bmp"}


class FogDistance(QWidget):
    preview = Signal()
    commit = Signal()

    def __init__(self):
        super().__init__()
        self.value = QDoubleSpinBox()
        self.value.setDecimals(2)
        self.value.setRange(0, 100000)
        self.value.setKeyboardTracking(False)
        self.value.setFixedWidth(76)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 2000)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.slider)
        row.addWidget(self.value)
        self.slider.valueChanged.connect(self.dragged)
        self.slider.sliderReleased.connect(self.commit)
        self.value.valueChanged.connect(self.typed)

    def set_value(self, value):
        with QSignalBlocker(self.value), QSignalBlocker(self.slider):
            self.value.setValue(value)
            if value > self.slider.maximum():
                self.slider.setMaximum(int(value) + 500)
            self.slider.setValue(round(value))

    def dragged(self, value):
        with QSignalBlocker(self.value):
            self.value.setValue(value)
        self.preview.emit()
        if not self.slider.isSliderDown():
            self.commit.emit()

    def typed(self, value):
        self.set_value(value)
        self.preview.emit()
        self.commit.emit()


class LiveWorldView(QWidget):
    edited = Signal()
    distance_changed = Signal(int)
    finish = Signal()
    undo = Signal()
    redo = Signal()

    def __init__(self, document):
        super().__init__()
        self.document = document
        self.foreign = self.container = None
        self.edit_base = None
        self.assets = {}
        self.selected = QColor()
        panel = QWidget()
        panel.setFixedWidth(252)
        form = QFormLayout(panel)
        self.choices = [QComboBox() for _ in range(3)]
        for column, (label, combo) in enumerate(zip(("Sky", "Cloud A", "Cloud B"), self.choices)):
            combo.setIconSize(QSize(60, 32))
            combo.setMaximumWidth(162)
            combo.activated.connect(lambda _, index=column: self.choose_sky(index))
            form.addRow(label, combo)
        self.color = QPushButton(clicked=self.choose_color)
        self.near, self.far = FogDistance(), FogDistance()
        for control in (self.near, self.far):
            control.preview.connect(self.preview_fog)
            control.commit.connect(self.commit_edit)
        form.addRow("Fog RGB", self.color)
        form.addRow("Fog min", self.near)
        form.addRow("Fog max", self.far)
        self.distance = QComboBox()
        self.distance.addItems(("Near", "Medium", "Far"))
        self.distance.setCurrentIndex(2)
        self.distance.currentIndexChanged.connect(self.distance_changed)
        form.addRow("View range", self.distance)
        actions = QHBoxLayout()
        actions.addWidget(QPushButton("Undo", clicked=self.undo))
        actions.addWidget(QPushButton("Redo", clicked=self.redo))
        form.addRow(actions)
        form.addRow(QPushButton("Finish editing…", clicked=self.finish))
        self.message = QLabel("Opening GX viewport…")
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.viewport = QVBoxLayout()
        self.viewport.addWidget(self.message, 1)
        row = QHBoxLayout(self)
        row.addWidget(panel)
        row.addLayout(self.viewport, 1)

    def load(self, workspace):
        self.assets = {}
        if workspace is not None:
            directory = ModelAssets(workspace).directory_names(workspace).get("sky")
            if directory is not None and directory.is_dir():
                for file in sorted(directory.iterdir(), key=lambda path: (path.suffix.casefold() != ".png", path.name.casefold())):
                    if file.is_file() and file.suffix.casefold() in IMAGE_TYPES:
                        self.assets.setdefault(file.stem.casefold(), file)
        icons = {}
        for key, file in self.assets.items():
            try:
                icon = read_image(file).pixmap().scaled(
                    60, 32, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
                )
                icons[key] = QIcon(icon)
            except (OSError, ValueError):
                continue
        for combo in self.choices:
            combo.clear()
            combo.addItem("None", "")
            for key, file in sorted(self.assets.items()):
                combo.addItem(icons.get(key, QIcon()), file.name, file.name)
        self.refresh()

    def refresh(self):
        data = self.document.data
        if data is None or self.edit_base is not None:
            return
        section = data.sections.get("Sky")
        names = data.record(section, 0) if section else ("", "", "")
        sky_editable = section is not None or data.kind == b"DUN" and data.footer == len(data.raw)
        for combo, name in zip(self.choices, names):
            combo.setEnabled(sky_editable)
            match = combo.findData(name)
            if match < 0:
                file = self.assets.get(Path(name).stem.casefold())
                if file is not None:
                    match = combo.findData(file.name)
                else:
                    combo.addItem(name, name)
                    match = combo.count() - 1
            combo.setCurrentIndex(match)
        red, green, blue, near, far = data.record(data.sections["Fog"], 0)
        self.selected = QColor(*(round(min(255, max(0, channel))) for channel in (red, green, blue)))
        self.swatch()
        self.near.set_value(near)
        self.far.set_value(far)

    def swatch(self):
        self.color.setText(f"{self.selected.red()}, {self.selected.green()}, {self.selected.blue()}")
        self.color.setStyleSheet(f"background-color: {self.selected.name()}; color: "
                                 f"{'black' if self.selected.lightness() > 142 else 'white'}")

    def choose_sky(self, column):
        current = self.document.data
        value = self.choices[column].currentData()
        try:
            if "Sky" not in current.sections:
                if not value:
                    return
                data = current.add_sky()
            else:
                data = current
            self.document.modify(data.change(data.sections["Sky"], 0, column, value))
        except ValueError as error:
            self.document.error(error)
            self.refresh()

    def choose_color(self):
        picker = QColorDialog(self.selected, self)
        picker.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog)
        def changed(color):
            self.selected = color
            self.swatch()
            self.preview_fog(color_only=True)
        picker.currentColorChanged.connect(changed)
        if picker.exec():
            self.commit_edit()
        else:
            self.cancel_edit()

    def preview_fog(self, *, color_only=False):
        data = self.document.data
        start, end = self.near.value.value(), self.far.value.value()
        if not color_only and end <= start:
            return
        if self.edit_base is None:
            self.edit_base = data
        edits = enumerate((self.selected.red(), self.selected.green(), self.selected.blue())) if color_only else ((3, start), (4, end))
        for column, value in edits:
            data = data.change(data.sections["Fog"], 0, column, value)
        self.document.data = data
        self.edited.emit()

    def commit_edit(self):
        if self.edit_base is not None:
            changed = self.document.data
            self.document.data, self.edit_base = self.edit_base, None
            self.document.modify(changed)
        self.refresh()

    def cancel_edit(self):
        if self.edit_base is not None:
            self.document.data, self.edit_base = self.edit_base, None
            self.edited.emit()
        self.refresh()

    def embed(self, window_id):
        self.foreign = QWindow.fromWinId(window_id)
        if self.foreign is None:
            return
        self.container = QWidget.createWindowContainer(self.foreign)
        self.container.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.message.hide()
        self.viewport.addWidget(self.container, 1)

    def detach(self):
        if self.container is not None:
            self.container.hide()
            self.container.deleteLater()
            self.container = self.foreign = None
        self.message.show()
