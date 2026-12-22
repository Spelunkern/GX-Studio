"""Sidebar controls for editing one paired portal at a time."""

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox, QComboBox, QFormLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSizePolicy, QSpinBox, QTabWidget, QWidget,
)

from .appmessage import appmessage
from .wld_portals import PortalPair, matching_svmap
from .wld_regions import RegionTools


class PortalTools(QWidget):
    kind = 6
    selection_changed = Signal()
    navigate = Signal(float, float, float)

    def __init__(self, document):
        super().__init__()
        self.document = document
        self.pair = None
        self.reason = ""
        self.displayed = None
        self.server = None
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(3)
        self.adding = self.placing = self.previewing = False
        self.token = 0
        self.help = QLabel(wordWrap=True)
        self.help.setMaximumWidth(210)
        form.addRow(self.help)
        self.area = QComboBox()
        RegionTools.limit_combo(self.area)
        self.area.currentIndexChanged.connect(self.show_record)
        form.addRow(self.area)
        self.add = QPushButton(appmessage("new"), clicked=self.prepare_add)
        self.place = QPushButton(appmessage("reposition"), clicked=self.toggle_place)
        self.goto = QPushButton(appmessage("go_to"), clicked=self.go_to)
        form.addRow(self.row(self.add, self.place, self.goto))
        self.fields = QTabWidget()
        self.fields.setUsesScrollButtons(False)
        geometry = self.tab(appmessage("box"))
        self.size = self.vector(geometry, "Width X / Height Y / Depth Z")
        for field in self.size:
            field.setRange(.01, 2000000)
            field.setSingleStep(1)
            field.valueChanged.connect(self.resize_box)
        self.hint = QLabel(wordWrap=True)
        geometry.addRow(self.hint)
        exact = self.tab(appmessage("xyz"))
        low = self.vector(exact, appmessage("wld_portal_view_client_minimum_xyz"), arrows=False)
        high = self.vector(exact, appmessage("wld_portal_view_client_maximum_xyz"), arrows=False)
        self.bounds = [*low, *high]
        for field in self.bounds:
            field.valueChanged.connect(self.bounds_changed)

        settings = self.tab(appmessage("server"))
        self.position = self.vector(settings, "Trigger", inline=True, arrows=False)
        self.destination = self.vector(settings, "Arrival", inline=True, arrows=False)
        self.target = QSpinBox()
        self.target.setRange(-1, 65535)
        self.target.setSpecialValueText(appmessage("choose"))
        settings.addRow(appmessage("target_map"), self.target)
        self.access = QSpinBox()
        self.access.setRange(-2147483648, 2147483647)
        self.access.setToolTip(appmessage("0_unrestricted_1_2_faction_other_ids_may_be"))
        settings.addRow(appmessage("faction_id"), self.access)
        self.minimum, self.maximum = QSpinBox(), QSpinBox()
        for field in (self.minimum, self.maximum):
            field.setRange(0, 65535)
        settings.addRow(appmessage("level_range"), self.row(self.minimum, self.maximum))
        # Use each page's own preferred height. Hidden pages must not size the small sidebar.
        self.fields.currentChanged.connect(self.fit_tab)
        form.addRow(self.fields)
        self.apply = QPushButton(appmessage("apply"), clicked=lambda: self.update("apply"))
        self.cancel = QPushButton(appmessage("cancel_edit"), clicked=self.show_record)
        form.addRow(self.row(self.apply, self.cancel))
        self.up = QPushButton("↑", clicked=lambda: self.update("up"))
        self.down = QPushButton("↓", clicked=lambda: self.update("down"))
        self.remove = QPushButton(appmessage("delete"), clicked=self.delete)
        form.addRow(self.row(self.up, self.down, self.remove))
        self.fit_tab(0)

    def tab(self, title):
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(4, 3, 4, 3)
        form.setSpacing(3)
        self.fields.addTab(page, title)
        return form

    def fit_tab(self, index):
        page = self.fields.widget(index)
        if page is None:
            return
        page.layout().activate()
        height = self.fields.tabBar().sizeHint().height() + page.layout().sizeHint().height() + 8
        self.fields.setFixedHeight(height)

    @staticmethod
    def row(*widgets):
        row = QHBoxLayout()
        row.setSpacing(4)
        for widget in widgets:
            if isinstance(widget, QPushButton):
                widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            row.addWidget(widget, 1)
        return row

    def vector(self, form, caption, *, inline=False, arrows=True):
        if not inline:
            form.addRow(QLabel(caption))
        fields = []
        for axis in "XYZ":
            field = RegionTools.number()
            field.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            field.setMinimumWidth(50 if inline else 52)
            if not arrows:
                field.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            field.setAccessibleName(f"{caption} {axis}")
            field.setToolTip(axis)
            fields.append(field)
        row = self.row(*fields)
        if inline:
            row.insertWidget(0, QLabel(caption))
        form.addRow(row)
        return fields

    @property
    def server_fields(self):
        return (*self.position, self.access, self.minimum, self.maximum, self.target, *self.destination)

    def load(self, source, server_data):
        self.pair = self.displayed = None
        self.adding = False
        self.reason = appmessage("wld_portal_view_matching_server_svmap_missing")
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
        previous = self.area.currentIndex()
        message = self.reason
        self.server = None
        section = data.sections["Portals"]
        if self.pair is not None:
            try:
                self.server, _ = self.pair.records(data)
                message = "Client .wld + Server .svmap"
            except ValueError as error:
                message = appmessage("wld_portal_view_read_only_portal_pair_unavailable")
                self.reason = str(error)
        self.help.setText(message)
        details = (appmessage("wld_portal_view_changes_are_saved_together_the_wld_holds_the_activation"))
        if self.pair is not None:
            details = f"{details if self.server is not None else self.reason}\n{self.pair.path}"
        else:
            details = message + appmessage("wld_portal_view_select_a_gx_server_workspace_or_place_the_svmap")
        self.help.setToolTip(details)
        with QSignalBlocker(self.area):
            self.area.clear()
            for i in range(section.count):
                suffix = f" → Map {self.server.portals[i][6]}" if self.server is not None else ""
                self.area.addItem(appmessage("portal_0_1", f'{i}', f'{suffix}'))
            if section.count:
                self.area.setCurrentIndex(max(0, min(previous, section.count-1)))
        self.show_record()

    def preview_settings(self):
        if not (self.previewing or self.placing):
            return ()
        return (2 if self.placing else 1, self.token, *(field.value() for field in self.bounds))

    def select(self, index):
        if not self.placing and 0 <= index < self.area.count():
            self.area.setCurrentIndex(index)

    def show_record(self):
        index = self.area.currentIndex()
        self.adding = self.placing = self.previewing = False
        self.area.setEnabled(True)
        enabled = self.server is not None and index >= 0
        self.fields.setVisible(enabled)
        self.apply.setVisible(enabled)
        self.apply.setEnabled(enabled)
        self.cancel.hide()
        self.place.setEnabled(enabled)
        self.place.setText(appmessage("reposition"))
        self.up.setEnabled(enabled and index > 0)
        self.down.setEnabled(enabled and index + 1 < self.area.count())
        self.remove.setEnabled(enabled)
        self.goto.setEnabled(index >= 0)
        self.add.setEnabled(self.server is not None and self.area.count() < 256)
        self.hint.clear()
        self.hint.hide()
        self.fit_tab(self.fields.currentIndex())
        if enabled:
            data = self.document.data
            bounds = data.record(data.sections["Portals"], index)[:6]
            self.original_values = (*bounds, *self.server.portals[index])
            self.set_bounds(bounds)
            for field, value in zip(self.server_fields, self.server.portals[index]):
                field.setValue(value)
            self.displayed_values = tuple(field.value() for field in (*self.bounds, *self.server_fields))
        self.selection_changed.emit()

    def set_bounds(self, values):
        for field, value in zip(self.bounds, values):
            with QSignalBlocker(field):
                field.setValue(value)
        for field, low, high in zip(self.size, values[:3], values[3:]):
            with QSignalBlocker(field):
                field.setValue(high-low)

    def bounds_changed(self):
        self.set_bounds(tuple(field.value() for field in self.bounds))
        self.preview_changed()

    def resize_box(self):
        x0, y0, z0, x1, _, z1 = (field.value() for field in self.bounds)
        width, height, depth = (field.value() for field in self.size)
        x, z = (x0+x1)/2, (z0+z1)/2
        self.set_bounds((x-width/2, y0, z-depth/2, x+width/2, y0+height, z+depth/2))
        self.preview_changed()

    def preview_changed(self):
        self.previewing = True
        self.cancel.show()
        self.selection_changed.emit()

    def prepare_add(self):
        self.adding = True
        self.area.setEnabled(False)
        self.fields.show()
        self.apply.show()
        self.add.setEnabled(False)
        self.place.setEnabled(True)
        for button in (self.up, self.down, self.remove, self.goto):
            button.setEnabled(False)
        self.set_bounds((-2, 0, -2, 2, 4, 2))
        for field, value in zip(self.server_fields, (0, 0, 0, 0, 1, 65535, -1, 0, 0, 0)):
            field.setValue(value)
        self.start_placement()

    def toggle_place(self):
        if self.placing:
            self.show_record()
        else:
            self.start_placement()

    def start_placement(self):
        self.token += 1
        self.placing = True
        self.apply.setEnabled(False)
        self.fields.setCurrentIndex(0)
        self.place.setText(appmessage("picking"))
        self.hint.setText(appmessage("click_a_surface_to_place_the_box"))
        self.hint.show()
        self.fit_tab(0)
        self.cancel.show()
        self.selection_changed.emit()

    def place_point(self, token, x, y, z):
        if not self.placing or token != self.token:
            return
        x0, y0, z0, x1, y1, z1 = (field.value() for field in self.bounds)
        shift = (x-(x0+x1)/2, y-y0, z-(z0+z1)/2)
        self.set_bounds(tuple(value+delta for value, delta in
                              zip((x0, y0, z0, x1, y1, z1), shift*2)))
        for field, delta in zip(self.position, shift):
            field.setValue(field.value()+delta)
        self.placing = False
        self.apply.setEnabled(True)
        self.place.setText(appmessage("reposition"))
        self.hint.clear()
        self.hint.hide()
        self.fit_tab(0)
        self.preview_changed()

    def cancel_placement(self):
        if self.placing:
            self.show_record()

    def go_to(self):
        data = self.document.data
        box = data.record(data.sections["Portals"], self.area.currentIndex())
        self.navigate.emit(*((lo+hi)/2 for lo, hi in zip(box[:3], box[3:6])))

    def delete(self):
        if QMessageBox.question(self, appmessage("delete_portal"), appmessage("delete_this_portal_from_both_maps")) == QMessageBox.StandardButton.Yes:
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
            self.show_record()
