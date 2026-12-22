"""Client-world property editor."""

from sqlite3 import Error as SQLiteError


import numpy as np
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QImage, QMouseEvent, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton,
    QSpinBox, QSplitter, QTabWidget, QTableView, QVBoxLayout, QWidget,
)

from .appmessage import appmessage, display_message
from .wld import WorldLayout
from .wld_draft import WorldDraft


class RecordModel(QAbstractTableModel):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.section = view.section
        self.columns = tuple((label, kind) for label, kind in self.section.fields if kind != "opaque")

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else self.section.count

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def headerData(self, column, orientation, role):
        if role == Qt.ItemDataRole.DisplayRole:
            if orientation == Qt.Orientation.Horizontal:
                return display_message(self.columns[column][0])
            if self.section.owners:
                return f"{column} · {self.section.owners[column]}"
            return str(column)
        return super().headerData(column, orientation, role)

    def flags(self, index):
        return super().flags(index) | Qt.ItemFlag.ItemIsEditable if index.isValid() and self.section.name != "Portals" else super().flags(index)

    def data(self, index, role):
        if index.isValid() and role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            value = self.view.data.record(self.section, index.row())[index.column()]
            return format(value, ".9g") if isinstance(value, float) else str(value)
        return None

    def setData(self, index, value, role):
        if not index.isValid() or role != Qt.ItemDataRole.EditRole or self.section.name == "Portals":
            return False
        kind = self.columns[index.column()][1]
        try:
            value = value if kind == "text" else float(value) if kind == "f" else int(value)
            data = self.view.data.change(self.section, index.row(), index.column(), value)
        except (ValueError, OverflowError) as error:
            self.view.error(error)
            return False
        if not self.view.modify(data):
            return False
        self.dataChanged.emit(index, index)
        return True


class TerrainImage(QLabel):
    picked = Signal(int, int)

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.source = None
        self.side = 0
        self.flip_z = False

    def show_minimap(self, image, side):
        self.side = side
        self.flip_z = True
        self.source = image.pixmap()
        self.fit()

    def show_terrain(self, data):
        self.side = data.side
        heights = np.frombuffer(data.raw, "<u2", data.side ** 2, data.heights).reshape(data.side, data.side)
        stride = max(1, (data.side + 511) // 512)
        heights = heights[::stride, ::stride].astype(np.float32)
        span = float(heights.max() - heights.min())
        pixels = np.ascontiguousarray(55 + (heights - heights.min()) * (180 / max(span, 1)), dtype=np.uint8)
        height, width = pixels.shape
        self.source = QPixmap.fromImage(QImage(pixels.data, width, height, width, QImage.Format.Format_Grayscale8).copy())
        self.fit()

    def fit(self):
        if self.source is not None:
            self.setPixmap(self.source.scaled(self.contentsRect().size(), Qt.AspectRatioMode.KeepAspectRatio))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def mousePressEvent(self, event: QMouseEvent):
        img = self.pixmap()
        if self.side and not img.isNull() and event.button() == Qt.MouseButton.LeftButton:
            rect = self.contentsRect()
            left, top = rect.center().x() - img.width() // 2, rect.center().y() - img.height() // 2
            x, z = event.position().x() - left, event.position().y() - top
            if 0 <= x < img.width() and 0 <= z < img.height():
                if self.flip_z:
                    # GX displays increasing world Z toward the top of the image.
                    self.picked.emit(round(x * (self.side - 1) / img.width()),
                                     round((1 - z / img.height()) * (self.side - 1)))
                else:
                    self.picked.emit(int(x * self.side / img.width()), int(z * self.side / img.height()))
        super().mousePressEvent(event)


class WorldLayoutView(QWidget):
    edited = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.data = self.original = None
        self.new_file = False
        self.draft = None
        self.sections = QComboBox()
        self.sections.setAccessibleName(appmessage("wld_section"))
        self.sections.currentIndexChanged.connect(lambda: self.show_section(self.sections.currentData()))
        self.table = QTableView()
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.add = QPushButton(appmessage("add"), clicked=lambda: self.edit_rows("add"))
        self.duplicate = QPushButton(appmessage("duplicate"), clicked=lambda: self.edit_rows("duplicate"))
        self.remove = QPushButton(appmessage("remove"), clicked=lambda: self.edit_rows("remove"))
        self.add_sky = QPushButton(appmessage("add_dungeon_sky"), clicked=self.enable_sky)
        records = QWidget()
        body = QVBoxLayout(records)
        body.addWidget(self.sections)
        body.addWidget(self.table)
        buttons = QHBoxLayout()
        for control in (self.add, self.duplicate, self.remove, self.add_sky):
            buttons.addWidget(control)
        body.addLayout(buttons)

        self.terrain = QWidget()
        pane = QVBoxLayout(self.terrain)
        self.image = TerrainImage()
        self.image.setMinimumSize(250, 250)
        self.image.picked.connect(self.pick)
        self.maps = QTabWidget()
        self.minimap = TerrainImage()
        self.minimap.setMinimumSize(250, 250)
        self.minimap.picked.connect(self.pick)
        self.minimap_tab = self.maps.addTab(self.minimap, appmessage("minimap"))
        self.height_tab = self.maps.addTab(self.image, appmessage("height_grid"))
        pane.addWidget(self.maps, 1)
        form = QFormLayout()
        self.x, self.z, self.layer = (QSpinBox() for _ in range(3))
        self.height = QDoubleSpinBox()
        self.height.setDecimals(2)
        self.height.setRange(-200, (65535 - 10000) / 50)
        self.height.setSingleStep(0.02)
        self.native_height = QLabel()
        self.layer.setMaximum(255)
        for label, widget in (("Sample X", self.x), ("Sample Z", self.z),
                              ("Height Y", self.height), ("Stored height", self.native_height),
                              ("Texture byte", self.layer)):
            form.addRow(label, widget)
        self.x.valueChanged.connect(self.read_sample)
        self.z.valueChanged.connect(self.read_sample)
        self.sample_form = QWidget()
        sample_layout = QVBoxLayout(self.sample_form)
        sample_layout.setContentsMargins(0, 0, 0, 0)
        sample_layout.addLayout(form)
        sample_layout.addWidget(QPushButton(appmessage("apply_terrain_sample"), clicked=self.apply_sample))
        pane.addWidget(self.sample_form)

        splitter = QSplitter()
        splitter.addWidget(self.terrain)
        splitter.addWidget(records)
        splitter.setStretchFactor(1, 2)
        QVBoxLayout(self).addWidget(splitter)

    @property
    def section(self):
        return self.data.sections[self.sections.currentData()]

    def load(self, data, new_file=False, minimap=None, *, drafts=None, source=None):
        self.data = self.original = data
        self.new_file = new_file
        self.draft = WorldDraft(drafts, source, data, new_file) if drafts is not None else None
        if self.draft is not None:
            data = self.data = self.draft.current()
        self.populate_sections()
        self.add_sky.setVisible(data.kind == b"DUN" and "Sky" not in data.sections and data.footer == len(data.raw))
        field = data.kind == b"FLD"
        self.terrain.setVisible(field or minimap is not None)
        self.sample_form.setVisible(field)
        self.maps.setTabVisible(self.height_tab, field)
        self.maps.setTabVisible(self.minimap_tab, minimap is not None)
        self.maps.setCurrentIndex(self.minimap_tab if minimap is not None else self.height_tab)
        if minimap is not None:
            self.minimap.show_minimap(minimap, data.side if field else 0)
        else:
            self.minimap.clear()
            self.minimap.source = None
        if data.kind == b"FLD":
            self.x.setMaximum(data.side - 1)
            self.z.setMaximum(data.side - 1)
            self.pick(0, 0)
            self.image.show_terrain(data)

    def clear(self):
        self.draft = None
        self.data = self.original = None
        self.table.setModel(None)
        self.sections.clear()

    def changed(self):
        return self.data is not None and (self.new_file or self.data.raw != self.original.raw or bool(self.data.terrain_masks) or self.data.server_edit is not None)

    def populate_sections(self, selection=""):
        self.sections.clear()
        for name in self.data.sections:
            self.sections.addItem(display_message(name), name)
        if selection:
            self.sections.setCurrentIndex(self.sections.findData(selection))

    def show_section(self, name):
        if not name or self.data is None:
            return
        previous = self.table.model()
        self.table.setModel(RecordModel(self))
        self.table.setToolTip(appmessage("use_portals_in_live_3d_view_to_edit_the")
                              if name == "Portals" else "")
        if previous is not None:
            previous.deleteLater()
        self.add.setEnabled(self.section.counted and name != "Portals")
        self.duplicate.setEnabled(self.section.counted and self.section.count > 0 and name != "Portals")
        # Deleting assets can silently shift all following native asset indices.
        self.remove.setEnabled(self.section.counted and self.section.count > 0 and
                               not (name.endswith(" assets") or name in ("Terrain layers", "Portals")))

    def modify(self, data):
        if data.raw != self.data.raw or data.terrain_masks != self.data.terrain_masks or data.server_edit != self.data.server_edit:
            if self.draft is not None:
                try:
                    self.draft.append(data)
                except (OSError, SQLiteError) as error:
                    self.error(error)
                    return False
            previous = self.data
            self.data = data
            if data.sections.keys() != previous.sections.keys():
                self.populate_sections(self.sections.currentData())
                self.add_sky.setVisible(data.kind == b"DUN" and "Sky" not in data.sections and data.footer == len(data.raw))
            self.edited.emit()
        return True

    def history(self, direction):
        if self.draft is None:
            return
        try:
            data = self.draft.move(direction)
        except (ValueError, SQLiteError) as error:
            self.error(error)
            return
        if data is not None:
            selection = self.sections.currentData()
            self.data = data
            self.populate_sections(selection)
            self.add_sky.setVisible(data.kind == b"DUN" and "Sky" not in data.sections and data.footer == len(data.raw))
            if data.kind == b"FLD":
                self.read_sample()
                self.image.show_terrain(data)
            self.edited.emit()

    def error(self, error):
        QMessageBox.warning(self, appmessage("world_layout"), str(error))

    def edit_rows(self, action):
        if self.section.name == "Portals":
            return
        index = self.table.currentIndex().row()
        if action != "add" and index < 0:
            return
        try:
            section = self.section
            if action == "remove":
                data = self.data.remove_record(section, index)
            else:
                data = self.data.add_record(section, copy_index=index if action == "duplicate" else None)
        except ValueError as error:
            self.error(error)
            return
        if not self.modify(data):
            return
        self.show_section(section.name)
        if action != "remove":
            self.table.selectRow(self.section.count - 1)

    def enable_sky(self):
        try:
            if not self.modify(self.data.add_sky()):
                return
        except ValueError as error:
            self.error(error)
            return
        self.populate_sections("Sky")
        self.add_sky.hide()

    def pick(self, x, z):
        self.x.setValue(x)
        self.z.setValue(z)
        self.read_sample()

    def read_sample(self):
        if self.data is not None and self.data.kind == b"FLD":
            height, layer = self.data.sample(self.x.value(), self.z.value())
            self.height.setValue((height - 10000) / 50)
            self.native_height.setText(str(height))
            self.layer.setValue(layer)

    def apply_sample(self):
        sample = self.x.value(), self.z.value()
        height = round(self.height.value() * 50 + 10000)
        values = height, self.layer.value()
        self.height.setValue((height - 10000) / 50)
        self.native_height.setText(str(height))
        if values != self.data.sample(*sample):
            if self.modify(self.data.set_sample(*sample, *values)):
                self.image.show_terrain(self.data)
            else:
                self.read_sample()

    def mark_saved(self, data: WorldLayout):
        self.data = self.original = data
        self.new_file = False
        self.draft = None
        self.edited.emit()
