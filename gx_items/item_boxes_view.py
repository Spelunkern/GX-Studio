"""GX Studio editor for item boxes (server only)."""

from collections import defaultdict
from dataclasses import replace

from PySide6.QtCore import QSignalBlocker, QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QSplitter, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from .appmessage import appmessage
from .chaos_view import icon_codes
from .gx_connection import read_catalog
from .item_boxes import (
    BOX_EFFECT, DIRECT, FILE_NAME, GRADE, INDEPENDENT, MAX_GRADE, MAX_INDEX, MAX_WEIGHT, QUEST_TYPES, SCALE,
    WEIGHTED, Box, encode, parse, percent, read, save, units,
)
from .item_view import ItemIcons, find_child
from .pickers import ItemEntry, ItemPicker


def item_index(database):
    """Item id to (name, effect, ReqVg, grade, type)."""
    if database is None:
        return {}
    return {identity: (str(item.get("ItemName") or "").strip(), int(item.get("Special") or 0),
                       int(item.get("ReqVg") or 0), int(item.get("Grade") or 0), int(item.get("Type") or 0))
            for identity, item in read_catalog(database).items()}


class ItemBoxesWindow(QMainWindow):
    def __init__(self, studio):
        super().__init__(studio, Qt.WindowType.Window)
        self.studio = studio
        self.path = self.before = None
        self.boxes, self.saved, self.items, self.grades, self.openers = (), (), {}, {}, {}
        self.icons, self.icon_codes = None, {}
        self.setWindowTitle(appmessage("item_boxes"))
        self.resize(1080, 620)
        page = QWidget()
        layout = QVBoxLayout(page)
        self.source = QLabel()
        self.source.setTextFormat(Qt.TextFormat.PlainText)
        self.source.setWordWrap(True)
        layout.addWidget(self.source)
        columns = QSplitter(Qt.Orientation.Horizontal)

        left = QWidget()
        column = QVBoxLayout(left)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(QLabel(appmessage("boxes")))
        self.box_list = QListWidget()
        self.box_list.setIconSize(QSize(32, 32))
        self.box_list.currentRowChanged.connect(lambda *_: self.show_box())
        column.addWidget(self.box_list, 1)

        def buttons(layout_, *actions):
            row, made = QHBoxLayout(), []
            for label, action in actions:
                button = QPushButton(label)
                button.clicked.connect(action)
                row.addWidget(button)
                made.append(button)
            layout_.addLayout(row)
            return made

        self.add_button, self.duplicate_button, self.remove_button = buttons(
            column, ("Add box…", self.add_box), ("Duplicate…", self.duplicate), ("Remove", self.remove_box))
        columns.addWidget(left)

        self.detail = QWidget()
        form = QVBoxLayout(self.detail)
        form.setContentsMargins(0, 0, 0, 0)
        fields = QFormLayout()
        self.number = QPushButton()
        self.number.clicked.connect(self.set_number)
        self.opened_by = QLabel()
        self.opened_by.setTextFormat(Qt.TextFormat.PlainText)
        self.opened_by.setWordWrap(True)
        self.description = QLineEdit()
        self.description.textEdited.connect(lambda text: self.change(description=text))
        self.box_type = QComboBox()
        self.box_type.addItem(appmessage("one_reward_by_weight"), WEIGHTED)
        self.box_type.addItem(appmessage("each_reward_rolls_its_own_chance"), INDEPENDENT)
        self.box_type.activated.connect(lambda: self.set_box_type(self.box_type.currentData()))
        self.item_type = QComboBox()
        self.item_type.addItem(appmessage("items"), DIRECT)
        self.item_type.addItem(appmessage("item_grades_one_random_item_of_the_grade"), GRADE)
        self.item_type.activated.connect(lambda: self.set_item_type(self.item_type.currentData()))
        fields.addRow(appmessage("box_number"), self.number)
        fields.addRow(appmessage("opened_by"), self.opened_by)
        fields.addRow(appmessage("description"), self.description)
        fields.addRow(appmessage("draw"), self.box_type)
        fields.addRow(appmessage("rewards_are"), self.item_type)
        form.addLayout(fields)
        self.rewards = QTableWidget(0, 3)
        self.rewards.setIconSize(QSize(32, 32))
        self.rewards.verticalHeader().setDefaultSectionSize(36)
        self.rewards.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.rewards.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.rewards.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.rewards.itemSelectionChanged.connect(self.update_actions)
        form.addWidget(self.rewards, 1)
        self.add_reward_button, self.change_button, self.chance_button, self.remove_reward_button = buttons(
            form, ("Add reward…", self.add_reward), ("Change reward…", self.change_reward),
            ("Set chance…", self.set_chance), ("Remove reward", self.remove_reward))
        columns.addWidget(self.detail)
        columns.setStretchFactor(1, 1)
        columns.setSizes([380, 700])
        layout.addWidget(columns, 1)
        row = QHBoxLayout()
        self.reload_button = QPushButton(appmessage("reload_2"))
        self.save_button = QPushButton(appmessage("save_server"))
        self.reload_button.clicked.connect(lambda: self.open(reload=True))
        self.save_button.clicked.connect(self.save)
        row.addWidget(self.reload_button)
        row.addStretch()
        row.addWidget(self.save_button)
        layout.addLayout(row)
        self.setCentralWidget(page)
        self.update_actions()

    def changed(self):
        return self.path is not None and self.boxes != self.saved

    def configured_path(self):
        server = self.studio.server_data
        return None if server is None else find_child(find_child(server, "game"), FILE_NAME)

    def use_items(self, items):
        self.items = items
        grades, openers = defaultdict(list), defaultdict(list)
        for identity, (_, effect, reqvg, grade, kind) in sorted(items.items()):
            if grade and kind not in QUEST_TYPES:
                grades[grade].append(identity)
            if effect == BOX_EFFECT:
                openers[reqvg].append(identity)
        self.grades, self.openers = dict(grades), dict(openers)

    def open(self, *, reload=False):
        if self.studio.task is not None:
            return
        path = self.configured_path()
        if path is None or not path.parent.is_dir():
            QMessageBox.warning(self.studio, appmessage("item_boxes"), appmessage("select_server_data_2"))
            return
        connection = self.studio.connection
        database = connection.path if connection.connected else None
        if not reload and self.path == path and self.changed():
            self.studio.show_editor(self)
            return
        if reload and self.changed() and QMessageBox.question(
            self, appmessage("unsaved_boxes"), appmessage("discard_staged_edits_and_load_the_file"),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Discard:
            return
        client = self.studio.client_data

        def load():
            before = read(path)
            return before, parse(before or b""), item_index(database), icon_codes(client)

        def loaded(result):
            self.before, boxes, items, self.icon_codes = result
            self.use_items(items)
            self.icons = ItemIcons(client) if self.icon_codes else None
            self.path, self.boxes, self.saved = path, boxes, boxes
            note = "" if self.items else appmessage("item_boxes_view_connect_the_database_to_name_and_add_items")
            self.source.setText(appmessage("server_0_a_box_item_effect_1_opens_the", f'{path}', f'{BOX_EFFECT}', f'{note}'))
            self.refresh()
            self.studio.show_editor(self)

        self.studio.run_task(appmessage("loading_item_boxes"), load, loaded)

    # --- display -------------------------------------------------------
    def box(self):
        row = self.box_list.currentRow()
        return self.boxes[row] if 0 <= row < len(self.boxes) else None

    def pixmap(self, identity):
        if self.icons is not None and identity in self.icon_codes:
            return self.icons.pixmap(*self.icon_codes[identity])
        return QPixmap()

    def name(self, identity):
        name = self.items.get(identity, ("Unknown item",))[0]
        return f"{identity // 1000}-{identity % 1000}  {name}"

    def reward_name(self, box, reward):
        if box.item_type == DIRECT:
            return self.name(reward)
        items = self.grades.get(reward, ())
        if not items:
            return appmessage("item_boxes_view_grade_0_no_items_the_server_disables_this_box", reward)
        names = ", ".join(self.items[identity][0] for identity in items[:3])
        return appmessage("item_boxes_view_grade_0_1_items_2_3", reward, len(items), names, '…' if len(items) > 3 else '')

    def reward_item(self, box, reward):
        """The item whose icon stands for a reward."""
        return reward if box.item_type == DIRECT else next(iter(self.grades.get(reward, ())), 0)

    def box_item(self, box):
        openers = self.openers.get(box.index, ())
        return openers[0] if openers else 0

    def title(self, box):
        text = f"{box.index}  {box.description or '(no description)'}"
        return text if self.openers.get(box.index) or not self.items else appmessage("item_boxes_view_0_no_item_opens_it", text)

    def refresh(self, index=None):
        row = max(0, self.box_list.currentRow())
        if index is not None:
            row = next((i for i, box in enumerate(self.boxes) if box.index == index), row)
        with QSignalBlocker(self.box_list):
            self.box_list.clear()
            for box in self.boxes:
                self.box_list.addItem(QListWidgetItem(QIcon(self.pixmap(self.box_item(box))), self.title(box)))
            if self.boxes:
                self.box_list.setCurrentRow(min(row, len(self.boxes) - 1))
        self.show_box()

    def show_box(self, cell=None):
        box = self.box()
        cell = self.rewards.currentRow() if cell is None else cell
        with QSignalBlocker(self.rewards), QSignalBlocker(self.box_type), QSignalBlocker(self.item_type):
            self.number.setText(str(box.index) if box else "")
            self.opened_by.setText(", ".join(map(self.name, self.openers.get(box.index, ()))) or appmessage("item_boxes_view_no_item")
                                   if box else "")
            text = box.description if box else ""
            if self.description.text() != text:
                self.description.setText(text)
            self.box_type.setCurrentIndex(self.box_type.findData(box.box_type) if box else 0)
            self.item_type.setCurrentIndex(self.item_type.findData(box.item_type) if box else 0)
            weighted = bool(box) and box.box_type == WEIGHTED
            self.rewards.setHorizontalHeaderLabels([appmessage("reward"), appmessage("weight") if weighted else appmessage("chance"), appmessage("odds")])
            rewards = box.rewards if box else ()
            total = sum(chance for _, chance in rewards)
            self.rewards.setRowCount(len(rewards))
            for row, (reward, chance) in enumerate(rewards):
                icon = QIcon(self.pixmap(self.reward_item(box, reward)))
                self.rewards.setItem(row, 0, QTableWidgetItem(icon, self.reward_name(box, reward)))
                self.rewards.setItem(row, 1, QTableWidgetItem(str(chance) if weighted else percent(chance) + " %"))
                odds = f"{100 * chance / total:.2f} %" if weighted else percent(chance) + " %"
                self.rewards.setItem(row, 2, QTableWidgetItem(odds))
            if rewards:
                self.rewards.selectRow(max(0, min(cell, len(rewards) - 1)))
        self.update_actions()

    def update_actions(self):
        ready = self.path is not None and self.studio.task is None and self.path == self.configured_path()
        box = self.box() if ready else None
        named = bool(self.items)
        selected = box is not None and 0 <= self.rewards.currentRow() < len(box.rewards)
        for button, enabled in (
            (self.add_button, ready and named), (self.duplicate_button, box), (self.remove_button, box),
            (self.add_reward_button, box and named), (self.change_button, selected and named),
            (self.chance_button, selected), (self.remove_reward_button, selected and len(box.rewards) > 1),
            (self.item_type, box and named), (self.reload_button, self.studio.task is None),
            (self.save_button, ready and self.changed()),
        ):
            button.setEnabled(bool(enabled))
        self.detail.setEnabled(box is not None)

    # --- editing -------------------------------------------------------
    def change(self, cell=None, **values):
        if (box := self.box()) is None:
            return
        row = self.box_list.currentRow()
        box = replace(box, **values)
        self.boxes = (*self.boxes[:row], box, *self.boxes[row + 1:])
        self.box_list.item(row).setText(self.title(box))
        self.show_box(cell)

    def pick_reward(self, item_type, current=0):
        if item_type == GRADE:
            grade, ok = QInputDialog.getInt(self, appmessage("grade"), appmessage("item_grade"), current or min(self.grades, default=1),
                                            1, MAX_GRADE)
            if ok and grade not in self.grades:
                QMessageBox.warning(self, appmessage("grade"), appmessage("no_item_has_grade_0", f'{grade}'))
                return None
            return grade if ok else None
        entries = [ItemEntry(identity, fields[0] or appmessage("item_boxes_view_unnamed_item")) for identity, fields in sorted(self.items.items())]
        dialog = ItemPicker(self, entries, current, self.pixmap)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_id:
            return dialog.selected_id

    def ask_number(self, title, current):
        number, ok = QInputDialog.getInt(self, title, appmessage("box_number_the_box_item_s_reqvg"), current, 1, MAX_INDEX)
        if ok and any(box.index == number for box in self.boxes):
            QMessageBox.warning(self, title, appmessage("box_0_already_exists", f'{number}'))
            return None
        return number if ok else None

    def free_number(self):
        """A number some box item already asks for, else the first unused."""
        used = {box.index for box in self.boxes}
        waiting = sorted(number for number in self.openers if 0 < number <= MAX_INDEX and number not in used)
        return waiting[0] if waiting else next(n for n in range(1, MAX_INDEX + 1) if n not in used)

    def insert(self, box):
        self.boxes = tuple(sorted((*self.boxes, box), key=lambda entry: entry.index))
        self.refresh(box.index)

    def add_box(self):
        if number := self.ask_number(appmessage("item_boxes_view_add_box"), self.free_number()):
            if reward := self.pick_reward(DIRECT):
                openers = self.openers.get(number)
                name = self.items[openers[0]][0] if openers else f"Box {number}"
                self.insert(Box(number, name, rewards=((reward, MAX_WEIGHT),)))

    def duplicate(self):
        box = self.box()
        if number := self.ask_number(appmessage("item_boxes_view_duplicate_box"), self.free_number()):
            self.insert(replace(box, index=number))

    def remove_box(self):
        box = self.box()
        if QMessageBox.question(self, appmessage("remove_box"), appmessage("remove_box_0_its_items_will_not_open", f'{box.index}')
                                ) == QMessageBox.StandardButton.Yes:
            row = self.box_list.currentRow()
            self.boxes = (*self.boxes[:row], *self.boxes[row + 1:])
            self.refresh()

    def set_number(self):
        box = self.box()
        if number := self.ask_number(appmessage("box_number"), box.index):
            row = self.box_list.currentRow()
            self.boxes = (*self.boxes[:row], *self.boxes[row + 1:])
            self.insert(replace(box, index=number))

    def set_box_type(self, box_type):
        box = self.box()
        if box is None or box.box_type == box_type:
            return
        # Keep the same odds as closely as each form can express them.
        total = sum(chance for _, chance in box.rewards)
        if box_type == INDEPENDENT:
            rewards = tuple((reward, round(100 * SCALE * chance / total)) for reward, chance in box.rewards)
        else:
            rewards = tuple((reward, max(1, round(MAX_WEIGHT * chance / (100 * SCALE))) if chance else 0)
                            for reward, chance in box.rewards)
            if not any(chance for _, chance in rewards):
                rewards = tuple((reward, MAX_WEIGHT) for reward, _ in rewards)
        self.change(box_type=box_type, rewards=rewards)

    def set_item_type(self, item_type):
        box = self.box()
        if box is None or box.item_type == item_type:
            return
        reward = None
        if QMessageBox.question(self, appmessage("rewards"), appmessage("changing_this_replaces_the_box_s_rewards_continue")
                                ) == QMessageBox.StandardButton.Yes:
            reward = self.pick_reward(item_type)
        if reward:
            chance = MAX_WEIGHT if box.box_type == WEIGHTED else 100 * SCALE
            self.change(0, item_type=item_type, rewards=((reward, chance),))
        else:
            self.show_box()

    def add_reward(self):
        box = self.box()
        if reward := self.pick_reward(box.item_type):
            chance = 100 if box.box_type == WEIGHTED else SCALE
            self.change(len(box.rewards), rewards=(*box.rewards, (reward, chance)))

    def edit_reward(self, reward=None, chance=None):
        rewards, row = list(self.box().rewards), self.rewards.currentRow()
        old = rewards[row]
        rewards[row] = (old[0] if reward is None else reward, old[1] if chance is None else chance)
        self.change(row, rewards=tuple(rewards))

    def change_reward(self):
        box = self.box()
        if reward := self.pick_reward(box.item_type, box.rewards[self.rewards.currentRow()][0]):
            self.edit_reward(reward=reward)

    def set_chance(self):
        box = self.box()
        current = box.rewards[self.rewards.currentRow()][1]
        if box.box_type == WEIGHTED:
            weight, ok = QInputDialog.getInt(self, appmessage("weight"), appmessage("weight_0_1000"), current, 0, MAX_WEIGHT)
            if ok:
                self.edit_reward(chance=weight)
            return
        text, ok = QInputDialog.getText(self, appmessage("chance"), appmessage("percentage"), text=percent(current))
        if ok:
            try:
                self.edit_reward(chance=units(text))
            except ValueError as error:
                QMessageBox.warning(self, appmessage("chance"), str(error))

    def remove_reward(self):
        rewards, row = list(self.box().rewards), self.rewards.currentRow()
        del rewards[row]
        self.change(row, rewards=tuple(rewards))

    def save(self):
        if not self.save_button.isEnabled():
            return
        path, before, boxes = self.path, self.before, self.boxes
        backups = self.studio.backup_folder()

        def write():
            raw = encode(boxes)
            return raw, save(path, before, raw, backups)

        def saved(result):
            raw, backup = result
            self.before = raw
            self.boxes = self.saved = parse(raw)
            self.refresh()
            self.statusBar().showMessage(appmessage("saved_restart_gx_world_to_apply_backup_0", f'{backup}'))

        self.studio.run_task(appmessage("saving_item_boxes"), write, saved)
