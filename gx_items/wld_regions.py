"""Live editing controls for WLD audio and named-area volumes."""

from pathlib import Path

from PySide6.QtCore import Qt, QSignalBlocker, Signal
from PySide6.QtGui import QTextOption
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
    QSizePolicy, QWidget,
)

from .appmessage import appmessage
from .equipment_models import ModelAssets
from .svmap import read_area_text

SECTION = {1: "Sounds", 2: "Music zones", 3: "Sound zones", 4: "Named areas"}


def file_choices(assets, folder, extensions):
    directory = assets.root
    for part in folder.split("/"):
        directory = assets.directory_names(directory).get(part.casefold())
        if directory is None:
            return ()
    return tuple(entry.name for entry in assets.directory_names(directory).values()
                 if entry.is_file() and entry.suffix.casefold() in extensions)


class RegionTools(QWidget):
    selection_changed = Signal()
    navigate = Signal(float, float, float)

    def __init__(self, document, *, labels=False):
        super().__init__()
        self.document = document
        self.labels = labels
        self.listener = None
        self.source = None
        self.tracks = self.sounds = self.images = ()
        self.localized = {}
        self.links = []
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        self.category = QComboBox()
        self.category.addItems((appmessage("sound_spheres"), appmessage("music_boxes"), appmessage("sound_boxes")))
        self.category.currentIndexChanged.connect(self.refresh)
        if not labels:
            form.addRow(self.category)
        self.area = QComboBox()
        self.limit_combo(self.area)
        self.area.currentIndexChanged.connect(self.show_record)
        form.addRow(appmessage("region"), self.area)
        self.coordinates = []
        self.minimum_header = QLabel(appmessage("min_center"))
        self.maximum_header = QLabel(appmessage("max"))
        headings = QHBoxLayout()
        headings.addWidget(self.minimum_header)
        headings.addWidget(self.maximum_header)
        form.addRow(headings)
        for axis in "XYZ":
            row = QHBoxLayout()
            for _ in range(2):
                control = self.number()
                row.addWidget(control)
                self.coordinates.append(control)
            form.addRow(axis, row)
        self.radius = self.number()
        self.radius_label = QLabel(appmessage("radius"))
        form.addRow(self.radius_label, self.radius)
        self.mode = QComboBox()
        self.mode.addItem(appmessage("localized_text"), 0)
        self.mode.addItem(appmessage("banner_image"), 2)
        if labels:
            form.addRow(appmessage("label_type"), self.mode)
            self.mode.currentIndexChanged.connect(self.show_label_reference)
        self.asset = QComboBox(editable=True)
        self.asset.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        if labels:
            self.asset.currentTextChanged.connect(self.show_label_reference)
        self.limit_combo(self.asset)
        self.reference = QPlainTextEdit(readOnly=True)
        self.reference.setWordWrapMode(QTextOption.WrapMode.WrapAnywhere)
        self.reference.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.reference.setFixedHeight(62)
        self.reference.setMaximumWidth(226)
        self.reference.hide()
        self.asset_label = QLabel(appmessage("file_2"))
        form.addRow(self.asset_label, self.asset)
        form.addRow(self.reference)
        self.link_row = QWidget()
        links = QHBoxLayout(self.link_row)
        links.setContentsMargins(0, 0, 0, 0)
        self.link = QComboBox()
        self.limit_combo(self.link)
        links.addWidget(self.link, 1)
        links.addWidget(QPushButton("−", clicked=self.remove_link))
        links.addWidget(QPushButton("+", clicked=self.add_link))
        form.addRow(self.link_row)
        apply = QPushButton(appmessage("apply"), clicked=self.apply)
        form.addRow(apply)
        self.apply_button = apply
        self.goto = QPushButton(appmessage("go_to_region"), clicked=self.go_to_region)
        form.addRow(self.goto)
        self.add = QPushButton(appmessage("add_here"), clicked=self.add_at_listener)
        self.add.setToolTip(appmessage("create_a_region_at_the_map_audio_listener_below"))
        if not labels:
            form.addRow(self.add)
        self.add.setEnabled(False)

    @staticmethod
    def number():
        value = QDoubleSpinBox()
        value.setDecimals(3)
        value.setRange(-1000000, 1000000)
        value.setKeyboardTracking(False)
        value.setMinimumWidth(70)
        return value

    @staticmethod
    def limit_combo(combo):
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        combo.setMinimumContentsLength(12)

    @property
    def kind(self):
        return 4 if self.labels else self.category.currentIndex() + 1

    def load(self, workspace, source):
        self.listener = None
        self.source = source
        self.add.setEnabled(False)
        self.tracks = self.sounds = self.images = ()
        self.localized = {}
        if workspace is not None:
            assets = ModelAssets(workspace)
            self.tracks = file_choices(assets, "Sound/Music", {".ogg"})
            self.sounds = (*file_choices(assets, "Sound/back", {".ogg"}), *file_choices(assets, "Sound", {".ogg"}))
            self.images = file_choices(assets, "interface/worldname", {".png", ".tga", ".dds"})
            text_path = assets.resolve(f"world/{source.stem}.txt")
            if text_path is not None:
                try:
                    self.localized = read_area_text(text_path.read_bytes())
                except (OSError, ValueError):
                    pass
        self.refresh()

    def set_listener(self, x, y, z):
        self.listener = (x, y, z)
        self.add.setEnabled(all(abs(value) < 1000000 for value in self.listener))

    def refresh(self, *_):
        data = self.document.data
        if data is None:
            return
        kind = self.kind
        section = data.sections[SECTION[kind]]
        previous = self.area.currentIndex()
        with QSignalBlocker(self.area), QSignalBlocker(self.asset):
            self.area.clear()
            names = ()
            if kind in (1, 2, 3):
                assets = data.sections["Music assets" if kind == 2 else "Sound assets"]
                names = tuple(data.record(assets, i)[0] for i in range(assets.count))
            for index in range(section.count):
                row = data.record(section, index)
                if kind == 4:
                    label = (self.localized.get(index) or row[7]) if row[9] == 0 else row[7]
                elif kind == 3:
                    label = ", ".join(names[i] for i in data.sound_links(index) if 0 <= i < len(names))
                else:
                    asset = row[0 if kind == 1 else 7]
                    label = names[asset] if 0 <= asset < len(names) else ""
                self.area.addItem(f"#{index}  {label}" if label else f"#{index}")
            self.area.setCurrentIndex(min(max(previous, 0), section.count - 1))
            self.asset.clear()
            available = self.images if kind == 4 else (self.tracks if kind == 2 else self.sounds)
            self.asset.addItems(sorted({name for name in (*names, *available) if name}, key=str.casefold))
        sphere = kind == 1
        self.maximum_header.setVisible(not sphere)
        for spin in self.coordinates[1::2]:
            spin.setVisible(not sphere)
        self.radius.setVisible(kind in (1, 2, 4))
        self.radius_label.setVisible(kind in (1, 2, 4))
        # Music boxes turn about their first corner; the value is not a range.
        self.radius_label.setText(appmessage("yaw_radians") if kind == 2 else appmessage("radius"))
        self.link_row.setVisible(kind == 3)
        self.show_record()

    def select(self, index):
        if 0 <= index < self.area.count():
            self.area.setCurrentIndex(index)

    def show_record(self, *_):
        data = self.document.data
        if data is None:
            return
        index, kind = self.area.currentIndex(), self.kind
        self.apply_button.setEnabled(index >= 0)
        self.goto.setEnabled(index >= 0)
        self.links = []
        self.reference.clear()
        if index >= 0:
            row = data.record(data.sections[SECTION[kind]], index)
            if kind == 1:
                for spin, value in zip(self.coordinates[::2], row[1:4]):
                    spin.setValue(value)
                self.radius.setValue(row[4])
            else:
                values = tuple(value for i in range(3) for value in (row[i], row[i+3]))
                for spin, value in zip(self.coordinates, values):
                    spin.setValue(value)
                if kind != 3:
                    self.radius.setValue(row[6])
            if kind in (1, 2):
                asset = row[0 if kind == 1 else 7]
                catalog = data.sections["Music assets" if kind == 2 else "Sound assets"]
                self.asset.setCurrentText(data.record(catalog, asset)[0] if 0 <= asset < catalog.count else "")
            elif kind == 3:
                self.links = list(data.sound_links(index))
            else:
                with QSignalBlocker(self.mode):
                    target = self.mode.findData(row[9])
                    if target == -1:
                        self.mode.addItem(appmessage("mode_0", f'{row[9]}'), row[9])
                        target = self.mode.count() - 1
                    self.mode.setCurrentIndex(target)
                self.asset.setCurrentText(row[7])
        if self.labels:
            self.show_label_reference()
        else:
            self.reference.setVisible(index < 0 and kind == 2)
            if index < 0 and kind == 2:
                self.reference.setPlainText(appmessage("this_wld_has_no_music_zones"))
        self.show_links()
        self.selection_changed.emit()

    def go_to_region(self):
        index, kind = self.area.currentIndex(), self.kind
        if index < 0:
            return
        data = self.document.data
        row = data.record(data.sections[SECTION[kind]], index)
        center = row[1:4] if kind == 1 else tuple((row[i]+row[i+3])*.5 for i in range(3))
        self.navigate.emit(*center)

    def show_label_reference(self, *_):
        index = self.area.currentIndex()
        banner = self.mode.currentData() == 2
        self.asset.setVisible(banner)
        self.asset_label.setVisible(banner)
        reference = ""
        if index >= 0 and self.mode.currentData() == 0 and self.source is not None:
            reference = f"world/{self.source.stem}.txt · #{index}\n{self.localized.get(index, '')}"
        elif index >= 0 and banner and self.asset.currentText():
            reference = "interface/worldname/\n" + self.asset.currentText()
        self.reference.setPlainText(reference)
        self.reference.setVisible(bool(reference))

    def show_links(self):
        if self.kind != 3 or self.document.data is None:
            return
        data = self.document.data
        names = data.sections["Sound assets"]
        self.link.clear()
        for asset in self.links:
            if isinstance(asset, str):
                self.link.addItem(asset)
            else:
                self.link.addItem(data.record(names, asset)[0] if 0 <= asset < names.count else f"#{asset}")

    def add_link(self):
        name = self.asset.currentText().strip()
        if name and name not in self.links:
            self.links.append(name)
            self.show_links()
            self.link.setCurrentIndex(self.link.count() - 1)

    def remove_link(self):
        if self.link.currentIndex() >= 0:
            self.links.pop(self.link.currentIndex())
            self.show_links()

    @staticmethod
    def asset_index(data, catalog, name):
        for i in range(data.sections[catalog].count):
            if data.record(data.sections[catalog], i)[0].casefold() == name.casefold():
                return data, i
        data = data.add_record(data.sections[catalog])
        section = data.sections[catalog]
        index = section.count - 1
        return data.change(section, index, 0, name), index

    def apply(self):
        self.write(add=False)

    def add_at_listener(self):
        self.write(add=True)

    def write(self, *, add):
        data, kind = self.document.data, self.kind
        index = data.sections[SECTION[kind]].count if add else self.area.currentIndex()
        if index < 0 or (add and self.listener is None):
            return
        coords = tuple(control.value() for control in self.coordinates)
        center = self.listener if add else coords[::2]
        low = tuple(a - b for a, b in zip(center, (12, 6, 12))) if add else coords[::2]
        high = tuple(a + b for a, b in zip(center, (12, 6, 12))) if add else coords[1::2]
        if kind != 1 and any(a > b for a, b in zip(low, high)):
            self.document.error(ValueError(appmessage("each_minimum_coordinate_must_be_less_than_or_equal")))
            return
        radius = {1: 16, 2: 0}.get(kind, 48) if add else self.radius.value()
        if kind not in (2, 3) and radius < 0:
            self.document.error(ValueError(appmessage("radius_cannot_be_negative")))
            return
        name = self.asset.currentText().strip()
        try:
            if kind == 3:
                links = self.links or ([name] if add and name else [])
                indices = []
                for link in links:
                    if isinstance(link, str):
                        data, link = self.asset_index(data, "Sound assets", link)
                    indices.append(link)
                bounds = (*low, *high)
                if not add:
                    previous = data.record(data.sections[SECTION[kind]], index)
                    bounds = tuple(old if round(old, 3) == value else value for old, value in zip(previous, bounds))
                data = data.set_sound_zone(index, bounds, indices)
            else:
                if add:
                    data = data.add_record(data.sections[SECTION[kind]])
                if kind in (1, 2):
                    if not name:
                        raise ValueError(appmessage("choose_an_audio_file_first"))
                    catalog = "Music assets" if kind == 2 else "Sound assets"
                    data, asset = self.asset_index(data, catalog, name)
                    edits = enumerate((asset, *center, radius) if kind == 1 else (*low, *high, radius, asset))
                else:
                    mode = self.mode.currentData()
                    original = data.record(data.sections[SECTION[kind]], index)
                    edits = list(enumerate((*low, *high, radius))) + [(9, mode)]
                    if mode == 2 and (original[9] != 2 or name != original[7]):
                        available = {Path(image).stem.casefold() for image in self.images}
                        if not name or Path(name).stem.casefold() not in available:
                            raise ValueError(appmessage("choose_a_banner_image_from_the_workspace"))
                        edits.append((7, name))
                for column, value in edits:
                    section = data.sections[SECTION[kind]]
                    current = data.record(section, index)[column]
                    # Keep untouched native floats and fixed strings verbatim.
                    if not add and isinstance(current, float) and round(current, 3) == value:
                        continue
                    data = data.change(section, index, column, value)
        except (ValueError, OverflowError) as error:
            self.document.error(error)
            return
        if self.document.modify(data):
            self.refresh()
            self.select(index)
