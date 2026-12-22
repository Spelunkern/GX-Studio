from dataclasses import replace
from math import isfinite
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QAbstractTableModel, QByteArray, QEvent, QMimeData, QModelIndex, QSize, QSortFilterProxyModel
from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout
from PySide6.QtWidgets import QHBoxLayout, QHeaderView, QLabel
from PySide6.QtWidgets import QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton, QSpinBox, QTableView, QTableWidget
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QTableWidgetItem, QVBoxLayout, QWidget

from .appmessage import Message, appmessage, display_message
from .catalog import decode_text
from .effect_preview import MonPreviewRenderer
from .equipment_models import ModelAssets, basename, is_vehicle_mon, mon_model_choice
from .equipment_preview import AnimatedPreview
from .install import replace_file
from .item_view import find_child
from .mon_catalog import ANIMATIONS, EFFECTS, WAVES, MonCatalog, MonRecord, save_mon, slot_text, text_bytes
from .skill_sheet import SkillSizedDialog
from .vehicle_preview import VehicleOverlay, vehicle_skeleton
from .vehicle_seats import Seats, VehicleBones, read_bones, save_vehicle_tables, vehicle_race

DISPLAY = Qt.ItemDataRole.DisplayRole
NO_EFFECTS = -2
BONE_EFFECTS = -1


def configure_table(table):
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(21)
    table.horizontalHeader().setHighlightSections(False)
    table.setShowGrid(False)


def dialog_buttons(dialog, layout):
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)


class MonPreview(AnimatedPreview):
    def __init__(self, width, height, parent):
        super().__init__(width, height, parent)
        self.kind = "npc"
        self.effects_root = None
        self.vehicle = None
        self.attachments = ()
        self.actions = ()
        self.effect_mode = QComboBox()
        self.effect_mode.setAccessibleName(appmessage("effect_preview"))
        self.effect_mode.currentIndexChanged.connect(self.restart_effects)
        self.effect_mode.hide()
        self.layout().insertWidget(1, self.effect_mode)
        self.missing = QLabel()
        self.missing.setWordWrap(True)
        self.missing.setTextFormat(Qt.TextFormat.PlainText)
        self.missing.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.layout().insertWidget(3, self.missing)
        self.zoom = QComboBox()
        self.zoom.setAccessibleName(appmessage("mount_zoom"))
        self.zoom.setToolTip(appmessage("zoom_with_the_mouse_wheel_over_the_mount"))
        for scale in (.5, .75, 1, 1.25, 1.5, 2, 3, 4):
            self.zoom.addItem(appmessage("fit") if scale == 1 else f"{scale:.0%}", scale)
        self.zoom.setCurrentIndex(self.zoom.findData(1))
        self.zoom.currentIndexChanged.connect(self.queue)
        self.zoom.hide()
        self.layout().insertWidget(1, self.zoom)
        self.pane.installEventFilter(self)

    def eventFilter(self, watched, event):
        if watched is self.pane and event.type() == QEvent.Type.Wheel and self.kind == "mount" and self.choice:
            direction = event.angleDelta().y() or event.pixelDelta().y()
            if direction:
                index = self.zoom.currentIndex() + (1 if direction > 0 else -1)
                self.zoom.setCurrentIndex(max(0, min(self.zoom.count() - 1, index)))
                event.accept()
                return True
        return super().eventFilter(watched, event)

    def effect_options(self):
        mode = self.effect_mode.currentData()
        attachments = () if mode == NO_EFFECTS else self.attachments
        action = self.actions[mode] if mode is not None and mode >= 0 else ""
        return attachments, action, self.vehicle, self.zoom.currentData() if self.kind == "mount" else 1

    def set_assets(self, assets, kind, effects_root=None):
        self.stop()
        self.effects_root = effects_root
        self.renderer = MonPreviewRenderer(assets, effects_root or assets.root) if assets else None
        self.kind = kind

    def set_record(self, record, filename, *, reset_angle=False, action=None, vehicle=None):
        self.vehicle = vehicle
        self.model_revision += 1
        if reset_angle:
            self.turn = 0
            with QSignalBlocker(self.zoom):
                self.zoom.setCurrentIndex(self.zoom.findData(1))
        self.choice = mon_model_choice(record, "", filename) if record is not None else None
        missing = []
        if self.choice and self.renderer:
            assets = self.renderer.assets
            surfaces = []
            for part in self.choice.surfaces:
                if assets.resolve(part.mesh) is None:
                    missing.append(part.mesh)
                else:
                    if part.texture and assets.resolve(part.texture) is None:
                        missing.append(part.texture)
                    surfaces.append(part)
            self.choice = replace(self.choice, surfaces=tuple(surfaces)) if surfaces else None
        self.missing.setText(appmessage("0_missing_mesh_or_texture_files", f'{len(set(missing))}') if missing else "")
        self.missing.setToolTip("\n".join(sorted(set(missing))))
        attachments = record.bone_effects if record is not None else ()
        actions = tuple(slot_text(effect) for effect in record.effects[:len(EFFECTS)]) if record is not None else ()
        old = self.effect_mode.currentData()
        if reset_angle and old != NO_EFFECTS:
            old = BONE_EFFECTS
        if action is not None:
            old = action
        changed = (attachments, actions) != (self.attachments, self.actions)
        self.attachments, self.actions = attachments, actions
        if changed or self.effect_mode.count() == 0:
            self.update_effect_modes(old)
        elif action is not None or reset_angle:
            self.effect_mode.setCurrentIndex(max(0, self.effect_mode.findData(old)))
        self.effect_mode.setVisible(bool(self.choice and (self.attachments or any(self.actions))))
        self.zoom.setVisible(self.kind == "mount" and self.choice is not None)
        if changed or reset_angle or action is not None:
            self.started = monotonic()
            self.show_effect_problems(())
        self.queue()

    def seat_bone_parents(self):
        if self.choice is None or self.renderer is None:
            return ()
        try:
            _, parents = vehicle_skeleton(self.renderer, self.choice.surfaces[0].pose)
            return parents
        except (OSError, ValueError):
            return ()

    def update_effect_modes(self, selected):
        with QSignalBlocker(self.effect_mode):
            self.effect_mode.clear()
            self.effect_mode.addItem(appmessage("bone_effects"), BONE_EFFECTS)
            for index, name in enumerate(self.actions):
                if name:
                    self.effect_mode.addItem(appmessage("effect_preview_0", f'{EFFECTS[index]}'), index)
            self.effect_mode.addItem(appmessage("effects_off"), NO_EFFECTS)
            self.effect_mode.setCurrentIndex(max(0, self.effect_mode.findData(selected)))

class VertexTextureDialog(QDialog):
    def __init__(self, parent, folder, pair):
        super().__init__(parent)
        self.setWindowTitle(appmessage("mon_vertex_texture_editor"))
        self.folder = folder
        self.before = pair
        self.controls = []
        layout = QVBoxLayout(self)
        groups = (
            ("Vertices file:", "3DC", "GX meshes (*.3dc *.3DC)"),
            ("Texture file:", "DDS", "Textures (*.dds *.DDS *.tga *.TGA)"),
        )
        for raw, (title, directory, filter) in zip(pair, groups):
            layout.addWidget(QLabel(title))
            row = QHBoxLayout()
            field = QLineEdit(decode_text(raw))
            self.controls.append(field)
            row.addWidget(field, 1)
            browse = QPushButton("…")
            browse.setFixedWidth(28)
            browse.clicked.connect(lambda _, f=field, d=directory, suffix=filter: self.browse(f, d, suffix))
            row.addWidget(browse)
            layout.addLayout(row)
        dialog_buttons(self, layout)
        self.resize(270, 146)

    def browse(self, field, directory, filter):
        folder = find_child(self.folder, directory)
        filename, _ = QFileDialog.getOpenFileName(self, appmessage("select_model_file"), str(folder), filter)
        if filename:
            path = Path(filename)
            if path.parent.resolve() == folder.resolve():
                field.setText(path.name)
            else:
                QMessageBox.warning(self, appmessage("select_model_file"), appmessage("select_a_file_from_0", f'{folder}'))

    def accept(self):
        try:
            if not all(field.text().strip() for field in self.controls):
                raise ValueError(appmessage("enter_both_a_vertices_file_and_a_texture_file"))
            self.pair = tuple(text_bytes(field.text(), raw) for field, raw in zip(self.controls, self.before))
        except ValueError as error:
            QMessageBox.warning(self, appmessage("mon_vertex_texture_editor"), str(error))
            return
        super().accept()


class SignedIndexEditor(QStyledItemDelegate):
    value_changed = Signal(QModelIndex, int)

    def createEditor(self, parent, option, index):
        editor = QSpinBox(parent, minimum=-(1 << 31), maximum=(1 << 31) - 1)
        editor.valueChanged.connect(lambda value: self.value_changed.emit(index, value))
        return editor

    def setEditorData(self, editor, index):
        with QSignalBlocker(editor):
            super().setEditorData(editor, index)


class BoneEffectsDialog(QDialog):
    effects_changed = Signal(object)

    def __init__(self, parent, attachments):
        super().__init__(parent)
        self.setWindowTitle(appmessage("bone_effects"))
        self.resize(405, 310)
        layout = QVBoxLayout(self)
        self.body = QHBoxLayout()
        layout.addLayout(self.body, 1)
        editor = QVBoxLayout()
        self.body.addLayout(editor, 1)
        editor.addWidget(QLabel(appmessage("emitter_indices_refer_to_monster_eft")))
        self.table = QTableWidget(0, 2)
        configure_table(self.table)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                                   | QAbstractItemView.EditTrigger.EditKeyPressed
                                   | QAbstractItemView.EditTrigger.AnyKeyPressed)
        self.table.setHorizontalHeaderLabels((appmessage("bone_index"), appmessage("emitter_index")))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        delegate = SignedIndexEditor(self.table)
        self.table.setItemDelegate(delegate)
        for bone, emitter in attachments:
            self.append_row(bone, emitter)
        editor.addWidget(self.table, 1)
        delegate.value_changed.connect(self.preview_index)
        delegate.closeEditor.connect(lambda *_: self.effects_changed.emit(self.pairs()))
        self.table.cellChanged.connect(lambda *_: self.effects_changed.emit(self.pairs()))
        actions = QHBoxLayout()
        add = QPushButton(appmessage("add"))
        add.clicked.connect(self.add_attachment)
        actions.addWidget(add)
        self.remove = QPushButton(appmessage("remove"))
        self.remove.setEnabled(False)
        self.remove.clicked.connect(self.remove_attachment)
        self.table.currentCellChanged.connect(lambda row, *_: self.remove.setEnabled(row >= 0))
        actions.addWidget(self.remove)
        actions.addStretch()
        editor.addLayout(actions)
        dialog_buttons(self, layout)

    def append_row(self, bone, emitter):
        index = self.table.rowCount()
        self.table.insertRow(index)
        for column, value in enumerate((bone, emitter)):
            item = QTableWidgetItem()
            item.setData(Qt.ItemDataRole.EditRole, value)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item.setToolTip(appmessage("negative_values_leave_this_attachment_inactive_in_gx"))
            self.table.setItem(index, column, item)
        return index

    def add_attachment(self):
        with QSignalBlocker(self.table):
            row = self.append_row(0, 0)
        self.effects_changed.emit(self.pairs())
        self.table.setCurrentCell(row, 0)
        self.table.editItem(self.table.item(row, 0))

    def remove_attachment(self):
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)
            self.effects_changed.emit(self.pairs())

    def pairs(self):
        return tuple(
            tuple(self.table.item(row, col).data(Qt.ItemDataRole.EditRole) for col in range(2))
            for row in range(self.table.rowCount())
        )

    def preview_index(self, index, value):
        pairs = [list(pair) for pair in self.pairs()]
        pairs[index.row()][index.column()] = value
        self.effects_changed.emit(tuple(tuple(pair) for pair in pairs))

    def accept(self):
        editor = next((spin for spin in self.table.findChildren(QSpinBox) if spin.isVisible()), None)
        if self.table.state() == QAbstractItemView.State.EditingState and editor is not None:
            if not editor.hasAcceptableInput():
                QMessageBox.warning(self, appmessage("bone_effects"), appmessage("enter_an_index_between_2_147_483_648_and"))
                return
            editor.interpretText()
            self.table.commitData(editor)
        self.attachments = self.pairs()
        super().accept()


class MonEditor(SkillSizedDialog):
    def __init__(self, parent, record, index, initial_seats=None):
        self.seat_key = parent.seat_key(index)
        show_preview = parent.preview_action.isChecked() or self.seat_key is not None
        super().__init__(parent, parent.settings, "mon-editor-preview" if show_preview else "mon-editor")
        self.setWindowTitle(appmessage("mon_editor"))
        self.window = parent
        self.record = record
        self.parts = list(record.parts)
        self.bone_effects = record.bone_effects
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 18, 12)
        self.body = QHBoxLayout()
        layout.addLayout(self.body, 1)
        form = QVBoxLayout()
        self.body.addLayout(form, 1)
        header = QFormLayout()
        self.name = QLineEdit(record.display_name)
        header.addRow(appmessage("name"), self.name)
        self.meshes = QTableWidget(0, 4)
        self.meshes.setHorizontalHeaderLabels((appmessage("index"), appmessage("vertices"), appmessage("textures"), appmessage("format")))
        configure_table(self.meshes)
        self.meshes.setMinimumHeight(144)
        for column, width in enumerate((46, 138, 138, 52)):
            self.meshes.setColumnWidth(column, width)
        self.meshes.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.meshes.customContextMenuRequested.connect(self.mesh_menu)
        self.meshes.cellDoubleClicked.connect(lambda row, _: self.edit_part(row))
        QShortcut(QKeySequence.StandardKey.Delete, self.meshes, activated=self.remove_selected_part)
        header.addRow(appmessage("mon_view_3d_files"), self.meshes)
        form.addLayout(header)

        row = QHBoxLayout()
        row.addWidget(QLabel(appmessage("height")))
        height = record.height
        places = 4 if height < 1 else 3 if height < 100 else 2 if height < 1000 else 1
        self.height_display = f"{height:.{places}f}" if isfinite(height) else str(height)
        self.height_edit = QLineEdit(self.height_display)
        self.height_edit.setFixedWidth(80)
        self.height_edit.setCursorPosition(0)
        self.height_edit.setToolTip(str(height))
        row.addWidget(self.height_edit)
        row.addSpacing(10)
        row.addWidget(QLabel(appmessage("unkn")))
        self.flags = QSpinBox(maximum=255, value=record.flags)
        row.addWidget(self.flags)
        row.addStretch()
        add = QPushButton(appmessage("add_files"))
        add.clicked.connect(self.add_part)
        row.addWidget(add)
        form.addLayout(row)

        mappings = QHBoxLayout()
        animations, wave_effects = QVBoxLayout(), QVBoxLayout()
        animations.setSpacing(4)
        wave_effects.setSpacing(4)
        self.animation_fields = self.add_slots(animations, "Animations:", ANIMATIONS, record.animations)
        self.wave_fields = self.add_slots(wave_effects, "Waves:", WAVES, record.waves)
        self.effect_fields = self.add_slots(wave_effects, "Effects:", EFFECTS, record.effects)
        self.effect_fields[-1].setEnabled(parent.signature == b"MO4")
        self.add_effect_pickers()
        self.bone_button = QPushButton()
        self.update_bone_button()
        self.bone_button.clicked.connect(self.edit_bone_effects)
        wave_effects.addWidget(self.bone_button, 0, Qt.AlignmentFlag.AlignLeft)
        mappings.addLayout(animations)
        mappings.addLayout(wave_effects)
        animations.addStretch()
        form.addLayout(mappings)
        self.preview = MonPreview(270, 396, self)
        self.preview.set_assets(parent.assets, parent.preview.kind, parent.preview.effects_root)
        self.body.addWidget(self.preview)
        self.preview.setVisible(show_preview)
        if self.seat_key is not None:
            self.add_seat_controls(form, parent.seats.get(self.seat_key, initial_seats))
        self.animation_fields[6].editingFinished.connect(self.refresh_preview)
        self.update_parts()
        dialog_buttons(self, layout)
        self.restore_size(QSize(790 if show_preview else 520, 552))

    def add_seat_controls(self, form, seats):
        layout = QHBoxLayout()
        layout.addWidget(QLabel(appmessage("mon_view_bones_ini")))
        self.seat_fields = []
        for name, color, bone in zip(("Rider", "Passenger"), ("cyan", "gold"),
                                     (seats.rider, seats.passenger) if seats else (-1, -1)):
            label = QLabel(appmessage("0_bone", f'{name}'))
            label.setToolTip(appmessage("highlighted_in_0_on_the_mount", f'{color}'))
            layout.addWidget(label)
            field = QSpinBox(minimum=-1, maximum=1023, value=bone)
            field.setSpecialValueText(appmessage("none"))
            label.setBuddy(field)
            field.setAccessibleName(label.text())
            field.valueChanged.connect(self.update_seat_preview)
            layout.addWidget(field)
            self.seat_fields.append(field)
        layout.addStretch()
        form.addLayout(layout)
        self.bone_map = QCheckBox(appmessage("show_bone_map"), checked=True)
        self.bone_map.toggled.connect(self.update_seat_preview)
        self.preview.layout().insertWidget(1, self.bone_map)
        self.bone_picker = QComboBox()
        self.bone_picker.setAccessibleName(appmessage("mount_bone"))
        self.bone_picker.currentIndexChanged.connect(self.update_seat_preview)
        self.preview.layout().insertWidget(2, self.bone_picker)
        self.seat_assign = []
        buttons = QHBoxLayout()
        for caption, field in zip(("Set rider", "Set passenger"), self.seat_fields):
            button = QPushButton(caption)
            button.clicked.connect(lambda _, target=field: target.setValue(self.bone_picker.currentData()))
            buttons.addWidget(button)
            self.seat_assign.append(button)
        self.preview.layout().insertLayout(3, buttons)
        self.mapped_parents = None

    def populate_bone_picker(self):
        parents = self.preview.seat_bone_parents()
        if parents == self.mapped_parents:
            return
        self.mapped_parents = parents
        bone = self.bone_picker.currentData()
        with QSignalBlocker(self.bone_picker):
            self.bone_picker.clear()
            self.bone_picker.addItem(appmessage("bone_map_0_bones", f'{len(parents)}') if parents else appmessage("idle_skeleton_unavailable"), -1)
            for index, parent in enumerate(parents):
                self.bone_picker.addItem(appmessage("bone_0_parent_1", f'{index}', f'{parent}') if 0 <= parent < len(parents)
                                         else appmessage("bone_0_root", f'{index}'), index)
            self.bone_picker.setCurrentIndex(max(0, self.bone_picker.findData(bone)))
        self.bone_picker.setEnabled(bool(parents))

    def update_seat_preview(self, *_):
        self.refresh_preview()

    def vehicle_overlay(self):
        if self.seat_key is None:
            return None
        rider, passenger = (field.value() for field in self.seat_fields)
        return VehicleOverlay(*self.seat_key, rider, passenger, self.bone_map.isChecked(),
                              self.bone_picker.currentData() if self.bone_picker.count() else -1)

    def add_effect_pickers(self):
        icon = self.style().standardIcon(QStyle.StandardPixmap.SP_DirOpenIcon)
        for index, control in enumerate(self.effect_fields):
            control.editingFinished.connect(lambda slot=index: self.refresh_preview(action=slot))
            action = control.addAction(icon, QLineEdit.ActionPosition.TrailingPosition)
            action.setToolTip(appmessage("browse_for_an_eft_file"))
            action.triggered.connect(lambda checked=False, slot=index: self.choose_effect(slot))
        self.effect_fields[-1].setToolTip(appmessage("attach_is_available_in_mo4"))

    def choose_effect(self, index):
        folder = find_child(self.window.preview.effects_root, "Effect")
        filename, _ = QFileDialog.getOpenFileName(self, appmessage("select_an_eft_file"), str(folder), "Effects (*.eft *.EFT)")
        if filename:
            path = Path(filename)
            if not folder.is_dir() or path.parent.resolve() == folder.resolve():
                self.effect_fields[index].setText(path.name)
                self.refresh_preview(action=index)
            else:
                QMessageBox.warning(self, appmessage("select_an_eft_file"), appmessage("select_a_file_from_0", f'{folder}'))

    def update_bone_button(self):
        self.bone_button.setText(appmessage("bone_effects_0", f'{len(self.bone_effects)}'))

    def edit_bone_effects(self):
        dialog = BoneEffectsDialog(self, self.bone_effects)
        show_preview = self.preview.isVisible()
        previous_mode = self.preview.effect_mode.currentData()
        if show_preview:
            dialog.body.addWidget(self.preview)
            dialog.effects_changed.connect(
                lambda pairs: self.refresh_preview(attachments=pairs, action=BONE_EFFECTS),
            )
            self.preview.show()
            dialog.resize(690, 480)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        if accepted:
            self.bone_effects = dialog.attachments
            self.update_bone_button()
        if show_preview:
            self.body.addWidget(self.preview)
            self.preview.show()
            self.refresh_preview(action=None if accepted else previous_mode)
        dialog.deleteLater()

    @staticmethod
    def add_slots(layout, title, names, values):
        heading = QLabel(title)
        font = heading.font()
        font.setBold(True)
        heading.setFont(font)
        layout.addWidget(heading)
        rows = QFormLayout()
        rows.setVerticalSpacing(3)
        controls = []
        for name, value in zip(names, values):
            field = QLineEdit(slot_text(value))
            field.setMinimumWidth(155)
            controls.append(field)
            rows.addRow(name + ":", field)
        layout.addLayout(rows)
        return controls

    def mesh_version(self, mesh):
        return self.window.assets.skin_version(decode_text(mesh))

    def update_parts(self, selected=None):
        self.meshes.setRowCount(len(self.parts))
        for row, (mesh, texture) in enumerate(self.parts):
            for column, text in enumerate((str(row), decode_text(mesh), decode_text(texture), self.mesh_version(mesh))):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                self.meshes.setItem(row, column, item)
        if selected is not None and self.parts:
            self.meshes.selectRow(min(selected, len(self.parts) - 1))
        self.refresh_preview()

    def mesh_menu(self, point):
        index = self.meshes.indexAt(point)
        menu = QMenu(self.meshes)
        if index.isValid():
            menu.addAction(appmessage("edit_files"), lambda: self.edit_part(index.row()))
            menu.addAction(appmessage("remove"), lambda: self.remove_part(index.row()))
        menu.addAction(appmessage("add_files_2"), self.add_part)
        menu.exec(self.meshes.viewport().mapToGlobal(point))

    def add_part(self):
        self.edit_part(len(self.parts))

    def edit_part(self, row):
        pairing = VertexTextureDialog(self, self.window.assets.root, self.parts[row] if row < len(self.parts) else (b"", b""))
        if pairing.exec() == QDialog.DialogCode.Accepted:
            self.parts[row:row + 1] = [pairing.pair]
            self.update_parts(row)
        pairing.deleteLater()

    def remove_part(self, row):
        if QMessageBox.question(self, appmessage("remove_3d_files"), appmessage("remove_this_mesh_and_texture_pair_from_the_model")) == QMessageBox.StandardButton.Yes:
            self.parts.pop(row)
            self.update_parts(row)

    def remove_selected_part(self):
        row = self.meshes.currentRow()
        if row >= 0:
            self.remove_part(row)

    @staticmethod
    def read_slots(fields, values):
        return tuple(text_bytes(field.text(), raw, slot=True) for field, raw in zip(fields, values))

    def refresh_preview(self, *, attachments=None, action=None):
        try:
            animations = self.read_slots(self.animation_fields, self.record.animations)
            effects = self.read_slots(self.effect_fields, self.record.effects)
        except ValueError:
            return
        record = replace(self.record, parts=tuple(self.parts), animations=animations, effects=effects,
                         bone_effects=self.bone_effects if attachments is None else attachments)
        self.preview.set_record(record, self.window.source.name, action=action, vehicle=self.vehicle_overlay())
        if self.seat_key is not None:
            self.populate_bone_picker()
            if self.preview.vehicle != self.vehicle_overlay():
                self.preview.vehicle = self.vehicle_overlay()
                self.preview.queue()
            for button in self.seat_assign:
                button.setEnabled(self.bone_picker.currentData() >= 0)

    def accept(self):
        try:
            self.result_seats = None
            if overlay := self.vehicle_overlay():
                if overlay.rider >= 0:
                    self.result_seats = Seats(overlay.rider, overlay.passenger)
                    self.result_seats.validate(len(self.preview.seat_bone_parents()) or 1024)
                elif overlay.passenger >= 0:
                    raise ValueError(appmessage("choose_a_rider_bone_before_adding_a_passenger"))
            height = self.height_edit.text().strip()
            height_bytes = self.record.height_bytes if height == self.height_display else self.record.edit_height(height)
            self.result_record = replace(
                self.record, name=text_bytes(self.name.text(), self.record.name), flags=self.flags.value(),
                height_bytes=height_bytes, parts=tuple(self.parts),
                animations=self.read_slots(self.animation_fields, self.record.animations),
                waves=self.read_slots(self.wave_fields, self.record.waves),
                effects=self.read_slots(self.effect_fields, self.record.effects),
                bone_effects=self.bone_effects,
            )
        except ValueError as error:
            QMessageBox.warning(self, appmessage("mon_editor"), str(error))
            return
        super().accept()


class MonList(QAbstractTableModel):
    HEADERS = (Message("index"), Message("name_2"), "# Vert.", "# Text.", Message("height_2"), Message("unk1"), Message("eff"), Message("effects"))
    WIDTHS = (40, 150, 70, 70, 70, 50, 70, 100)

    def __init__(self, parent):
        super().__init__(parent)
        self.rows = ()
        self.effect_details = ()

    def reset(self, records):
        rows, details = [], []
        for index, row in enumerate(records):
            bindings = [f"Bone {bone} → emitter {emitter}" for bone, emitter in row.bone_effects]
            files = [(action, effect) for action, raw in zip(EFFECTS, row.effects) if (effect := slot_text(raw))]
            preview = [f"{bone}→{emitter}" for bone, emitter in row.bone_effects] + [name for _, name in files]
            details.append("\n".join([*bindings, *(f"{action} · {name}" for action, name in files)]))
            rows.append((index, row.display_name, len(row.parts), len(row.parts), row.height, row.flags,
                         len(preview), ", ".join(preview)))
        self.beginResetModel()
        self.rows = tuple(rows)
        self.effect_details = tuple(details)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role=DISPLAY):
        if orientation == Qt.Orientation.Horizontal:
            if role == DISPLAY:
                return display_message(self.HEADERS[section])
            if role == Qt.ItemDataRole.TextAlignmentRole and section in (0, 1, 7):
                return (Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter).value

    def data(self, index, role=DISPLAY):
        if not index.isValid():
            return
        value = self.rows[index.row()][index.column()]
        if role == Qt.ItemDataRole.ToolTipRole and index.column() in (6, 7):
            return self.effect_details[index.row()]
        if role == DISPLAY or role == Qt.ItemDataRole.ToolTipRole:
            return f"{value:.4g}" if isinstance(value, float) else value
        if role == Qt.ItemDataRole.UserRole:
            return value
        if role == Qt.ItemDataRole.TextAlignmentRole and 2 <= index.column() <= 6:
            return Qt.AlignmentFlag.AlignCenter.value


class MonWindow(QMainWindow):
    MODEL_MIME = "application/x-gx-editor-mon-record"

    def __init__(self, studio):
        super().__init__(studio, Qt.WindowType.Window)
        self.studio = studio
        self.settings = studio.settings
        self.source = self.catalog = self.assets = None
        self.signature = b"MO2"
        self.records = []
        self.race = self.bones_path = self.bones = None
        self.bones_error = ""
        self.seats = {}
        self.resize(990, 510)
        file = self.menuBar().addMenu(appmessage("file"))
        self.save_action = file.addAction(appmessage("save"), "Ctrl+S", self.save)
        self.export_action = file.addAction(appmessage("export_copy"), self.export)
        self.reload_action = file.addAction(appmessage("reload"), self.reload)
        self.format_menu = file.addMenu(appmessage("mon_format"))
        self.formats = {fmt: self.format_menu.addAction(label, lambda checked=False, fmt=fmt: self.set_format(fmt))
                        for fmt, label in ((b"MO2", "MO2"), (b"MO4", "MO4"))}
        for action in self.formats.values():
            action.setCheckable(True)
        file.addSeparator()
        file.addAction(appmessage("close"), "Ctrl+W", self.close)
        edit = self.menuBar().addMenu(appmessage("edit"))
        self.edit_action = edit.addAction(appmessage("edit_model"), "Return", self.edit_record)
        self.add_action = edit.addAction(appmessage("new_model"), "Ctrl+N", self.add_record)
        self.copy_action = edit.addAction(appmessage("copy_model"), "Ctrl+C", self.copy_record)
        self.paste_action = edit.addAction(appmessage("paste_model"), "Ctrl+V", self.paste_record)
        self.duplicate_action = edit.addAction(appmessage("duplicate_model_2"), self.duplicate)
        self.clear_action = edit.addAction(appmessage("clear_model"), self.clear_record)
        self.remove_action = edit.addAction(appmessage("delete_last_model"), "Delete", self.remove_record)
        self.up_action = edit.addAction(appmessage("move_up"), lambda: self.move_record(-1))
        self.down_action = edit.addAction(appmessage("move_down"), lambda: self.move_record(1))
        view = self.menuBar().addMenu(appmessage("views"))
        self.preview_action = view.addAction(appmessage("3d_preview"))
        self.preview_action.setCheckable(True)
        self.preview_action.setChecked(self.settings.value("mon/preview", True, type=bool))

        content = QWidget()
        layout = QHBoxLayout(content)
        layout.setContentsMargins(5, 4, 5, 5)
        table_column = QVBoxLayout()
        layout.addLayout(table_column, 1)
        self.table = QTableView()
        configure_table(self.table)
        self.model = MonList(self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(Qt.ItemDataRole.UserRole)
        self.proxy.setFilterKeyColumn(-1)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.table.horizontalHeader().setSortIndicatorShown(False)
        self.table.doubleClicked.connect(lambda _: self.edit_record())
        self.table.selectionModel().currentChanged.connect(self.selection_changed)
        for column, width in enumerate(MonList.WIDTHS):
            self.table.setColumnWidth(column, width)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.context_menu)
        table_column.addWidget(self.table, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText(appmessage("find_by_name_or_index"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.proxy.setFilterFixedString)
        self.search.textChanged.connect(self.update_actions)
        table_column.addWidget(self.search)
        self.preview = MonPreview(315, 396, self)
        layout.addWidget(self.preview)
        self.preview.setVisible(self.preview_action.isChecked())
        self.preview_action.toggled.connect(self.set_preview_visible)
        self.setCentralWidget(content)
        QApplication.clipboard().dataChanged.connect(self.update_actions)
        self.update_actions()

    def load(self, source, catalog):
        same = source == self.source
        selected = self.selected() if same else None
        if not same:
            self.search.clear()
            self.assets = ModelAssets(source.parent)
            vehicle = is_vehicle_mon(source)
            root = source.parent
            if root.name.casefold() in ("monster", "npc", "vehicle"):
                root = root.parent
            elif self.studio.client_data is not None:
                root = self.studio.client_data
            self.preview.set_assets(self.assets, "mount" if vehicle else "npc", root)
        self.source, self.catalog, self.signature = source, catalog, catalog.signature
        self.records = list(catalog.records)
        self.race, self.bones_path, self.bones = vehicle_race(source), None, None
        self.bones_error, self.seats = "", {}
        if self.race:
            self.bones_path = self.assets.resolve("bones.ini") or source.with_name("bones.ini")
            try:
                self.bones = VehicleBones(read_bones(self.bones_path))
                self.seats = dict(self.bones.values)
            except (OSError, ValueError) as error:
                self.bones_error = str(error)
        if selected is None and self.records:
            selected = next((i for i, row in enumerate(self.records) if row.parts), 0)
        self.refresh(selected)

    def clear(self):
        self.close()
        self.source = self.catalog = self.assets = None
        self.race = self.bones_path = self.bones = None
        self.bones_error, self.seats = "", {}
        self.records.clear()
        self.preview.set_assets(None, "npc")
        self.refresh()

    def changed(self):
        return self.catalog is not None and (
            self.signature != self.catalog.signature or tuple(self.records) != self.catalog.records
            or self.bones is not None and self.seats != self.bones.values
        )

    def seat_key(self, index):
        if self.bones is not None and index is not None and 0 <= index <= 255:
            return self.race, index
        return None

    def set_seats(self, index, seats):
        if (key := self.seat_key(index)) is not None:
            if seats is None:
                self.seats.pop(key, None)
            else:
                self.seats[key] = seats

    def selected(self):
        index = self.proxy.mapToSource(self.table.currentIndex())
        return index.row() if index.isValid() else None

    def refresh(self, selected=None):
        self.model.reset(self.records)
        if selected is not None and 0 <= selected < len(self.records):
            index = self.proxy.mapFromSource(self.model.index(selected, 0))
            if index.isValid():
                self.table.selectRow(index.row())
        self.selection_changed()

    def selection_changed(self, *_):
        selected = self.selected()
        record = self.records[selected] if selected is not None and selected < len(self.records) else None
        overlay = None
        if key := self.seat_key(selected):
            if seats := self.seats.get(key):
                overlay = VehicleOverlay(*key, seats.rider, seats.passenger)
        self.preview.set_record(record, self.source.name if self.source else "", reset_angle=True, vehicle=overlay)
        self.update_actions()

    def update_actions(self, *_):
        loaded = self.catalog is not None and self.studio.task is None
        selected = self.selected()
        active = loaded and selected is not None
        self.save_action.setEnabled(loaded and self.changed())
        for action in (self.export_action, self.reload_action, self.add_action, self.format_menu.menuAction()):
            action.setEnabled(loaded)
        for action in (self.edit_action, self.copy_action, self.duplicate_action, self.clear_action):
            action.setEnabled(active)
        clipboard = QApplication.clipboard().mimeData()
        self.paste_action.setEnabled(loaded and clipboard is not None and clipboard.hasFormat(self.MODEL_MIME))
        self.remove_action.setEnabled(active and selected == len(self.records) - 1)
        self.up_action.setEnabled(active and selected > 0)
        self.down_action.setEnabled(active and selected < len(self.records) - 1)
        for fmt, action in self.formats.items():
            action.setChecked(self.signature == fmt)
        if self.source:
            self.setWindowTitle(self.source.name + (" *" if self.changed() else ""))
            status = self.bones_error or appmessage("0_1_models_2", self.signature.decode(), f'{len(self.records):,}', self.source)
            self.statusBar().showMessage(status)
        else:
            self.setWindowTitle(appmessage("mon_models"))
            self.statusBar().clearMessage()

    def context_menu(self, point):
        index = self.table.indexAt(point)
        if index.isValid():
            self.table.selectRow(index.row())
        menu = QMenu(self)
        menu.addActions((self.edit_action, self.add_action, self.copy_action, self.paste_action,
                         self.duplicate_action, self.clear_action, self.remove_action))
        menu.addSeparator()
        menu.addActions((self.up_action, self.down_action, self.preview_action))
        menu.exec(self.table.viewport().mapToGlobal(point))

    def set_preview_visible(self, visible):
        self.preview.setVisible(visible)
        self.settings.setValue("mon/preview", visible)

    def set_format(self, signature):
        self.signature = signature
        self.update_actions()

    def edit_record(self):
        if (selected := self.selected()) is not None:
            self.open_editor(selected, self.records[selected])

    def add_record(self):
        self.open_editor(len(self.records), MonRecord())

    def copy_record(self):
        selected = self.selected()
        if selected is not None:
            mime = QMimeData()
            mime.setData(self.MODEL_MIME, self.catalog.encode((self.records[selected],), b"MO4"))
            QApplication.clipboard().setMimeData(mime)

    def paste_record(self):
        if not self.paste_action.isEnabled():
            return
        payload = QApplication.clipboard().mimeData().data(self.MODEL_MIME)
        try:
            record, = MonCatalog(bytes(payload)).records
        except ValueError as error:
            QMessageBox.warning(self, appmessage("paste_model_2"), str(error))
            return
        self.open_editor(len(self.records), record)

    def duplicate(self):
        if (selected := self.selected()) is not None:
            self.open_editor(len(self.records), self.records[selected], self.seats.get(self.seat_key(selected)))

    def open_editor(self, index, record, initial_seats=None):
        form = MonEditor(self, record, index, initial_seats)
        self.preview.set_paused(True)
        try:
            if form.exec() == QDialog.DialogCode.Accepted:
                self.records[index:index + 1] = [form.result_record]
                self.set_seats(index, form.result_seats)
                self.refresh(index)
        finally:
            form.deleteLater()
            self.preview.set_paused(False)

    def confirm(self, title, message):
        return QMessageBox.question(self, title, message, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                                    QMessageBox.StandardButton.Cancel) == QMessageBox.StandardButton.Yes

    def clear_record(self):
        selected = self.selected()
        if selected is not None and self.confirm(appmessage("clear_model_2"), appmessage("clear_model_0_and_keep_its_index", f'{selected}')):
            self.records[selected] = MonRecord(flags=0)
            self.set_seats(selected, None)
            self.refresh(selected)

    def remove_record(self):
        selected = self.selected()
        if selected is not None and selected == len(self.records) - 1 and self.confirm(appmessage("delete_model"), appmessage("delete_the_last_model_index_0", f'{selected}')):
            self.records.pop()
            self.set_seats(selected, None)
            self.refresh(len(self.records) - 1)

    def move_record(self, delta):
        selected = self.selected()
        if selected is None:
            return
        other = selected + delta
        if self.bones is not None and {selected, other} == {255, 256} and (self.race, 255) in self.seats:
            QMessageBox.warning(self, appmessage("move_model"), appmessage("a_vehicle_with_seat_bindings_must_stay_within_models"))
            return
        if 0 <= other < len(self.records) and self.confirm(
                appmessage("move_model"), appmessage("swap_indices_0_and_1_other_gx_files_may", f'{selected}', f'{other}')):
            self.records[selected], self.records[other] = self.records[other], self.records[selected]
            first, second = self.seats.get(self.seat_key(selected)), self.seats.get(self.seat_key(other))
            self.set_seats(selected, second)
            self.set_seats(other, first)
            self.refresh(other)

    def confirm_format(self):
        if self.signature == b"MO2" and any(slot_text(record.effects[-1]) for record in self.records):
            return self.confirm(appmessage("save_mo2"), appmessage("mo2_has_no_attach_effect_slot_continue_with_the"))
        return True

    def save(self):
        if not self.save_action.isEnabled() or not self.confirm_format():
            return
        save_seats = self.bones is not None and self.seats != self.bones.values
        files = f"{self.source}\n{self.bones_path}" if save_seats else str(self.source)
        title = appmessage("mon_view_save_vehicle_tables") if save_seats else appmessage("mon_view_save_mon")
        box = QMessageBox(QMessageBox.Icon.Question, title, appmessage("save_the_staged_model_edits"), parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        backups = self.studio.backup_folder()
        box.setInformativeText(appmessage("0_dated_backups_1", f'{files}', f'{backups}'))
        box.setStandardButtons(QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if box.exec() != QMessageBox.StandardButton.Save:
            return
        source, catalog, records, signature = self.source, self.catalog, tuple(self.records), self.signature

        def saved(result):
            catalog, backup = result
            self.load(source, catalog)
            ModelAssets.npc_choices.cache_clear()
            ModelAssets.choices.cache_clear()
            self.studio.update_catalog_nodes()
            detail = appmessage("mon_view_0_and_bones_ini", source.name) if save_seats else source.name
            QMessageBox.information(self, title, appmessage("saved_0_backup_1", f'{detail}', f'{backup}'))

        if save_seats:
            path, bones, seats = self.bones_path, self.bones, dict(self.seats)
            self.studio.run_task(appmessage("saving_vehicle_tables"),
                                 lambda: save_vehicle_tables(source, catalog, records, signature, path, bones, seats, backups),
                                 saved)
        else:
            self.studio.run_task(appmessage("saving_mon"), lambda: save_mon(source, catalog, records, signature, backups), saved)

    def export(self):
        if not self.export_action.isEnabled() or not self.confirm_format():
            return
        filename, _ = QFileDialog.getSaveFileName(
            self, appmessage("export_mon_copy"), str(self.source.with_name(self.source.stem + "-copy.MON")), "MON files (*.mon *.MON)",
        )
        if not filename:
            return
        destination = Path(filename).resolve()
        if destination == self.source or (destination.exists() and self.source.exists() and self.source.samefile(destination)):
            QMessageBox.warning(self, appmessage("export_mon_copy"), appmessage("select_a_separate_file_for_the_copy"))
            return
        catalog, records, signature = self.catalog, tuple(self.records), self.signature
        self.studio.run_task(appmessage("exporting_mon"),
                             lambda: replace_file(destination, catalog.encode(records, signature), allow_create=True),
                             lambda _: QMessageBox.information(self, appmessage("export_mon_copy"), appmessage("exported_to_0", f'{destination}')))

    def reload(self):
        if self.source is not None:
            self.studio.open_mon(self.source, reload=True)

    def closeEvent(self, event):
        if self.isVisible():
            self.settings.setValue("mon/geometry", self.saveGeometry())
            self.settings.sync()
        super().closeEvent(event)

    def restore_window(self):
        geometry = self.settings.value("mon/geometry", QByteArray(), type=QByteArray)
        return not geometry.isEmpty() and self.restoreGeometry(geometry)
