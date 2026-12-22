"""GX Studio editor for the global drop rules."""

from collections import defaultdict

from PySide6.QtCore import QSignalBlocker, QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton, QSpinBox, QSplitter, QStyle, QTableWidget,
    QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .appmessage import appmessage
from .catalog import Catalog
from .fields import FIELDS_BY_NAME, MAX_LOOT_GRADE
from .gx_connection import read_catalog
from .item_view import ItemIcons, find_child
from .pickers import ItemEntry, ItemPicker
from .world_drops import MAX_INDEX, WorldDrop, WorldDrops


def load_items(database, client):
    entries, codes = [], {}
    if database is not None:
        for identity, item in read_catalog(database).items():
            grade = item.get("Grade") or 0
            if 1 <= grade <= MAX_LOOT_GRADE and identity // 1000 not in (27, 28, 29):
                name = str(item.get("ItemName") or "").strip()
                entries.append(ItemEntry(identity, name or appmessage("item_boxes_view_unnamed_item"), grade=grade))
    if entries and client is not None:
        source = find_child(find_child(client, "Item"), "Item.SData")
        try:
            catalog = Catalog.open(source)
            for entry in entries:
                if item := catalog.items.get(entry.item_id):
                    codes[item.item_id] = (item.family, catalog.value(item, FIELDS_BY_NAME["Icon"]))
        except (OSError, ValueError):
            pass
    return entries, codes


class GradeBrowser(QWidget):
    def __init__(self, icon_for, parent=None):
        super().__init__(parent)
        self.icon_for = icon_for
        self.groups = {}
        self.nodes = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        search = QHBoxLayout()
        self.filter = QSpinBox()
        self.filter.setRange(0, MAX_LOOT_GRADE)
        self.filter.setSpecialValueText(appmessage("all_grades"))
        self.filter.setAccessibleName(appmessage("search_by_grade"))
        self.filter.valueChanged.connect(self.refresh)
        search.addWidget(QLabel(appmessage("grade")))
        search.addWidget(self.filter, 1)
        layout.addLayout(search)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels((appmessage("grade_item"), appmessage("item_id")))
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setIconSize(QSize(23, 23))
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.itemExpanded.connect(self.populate)
        layout.addWidget(self.tree, 1)
        self.status = QLabel()
        layout.addWidget(self.status)
        self.refresh()

    def set_entries(self, entries):
        groups = defaultdict(list)
        for entry in entries:
            groups[entry.grade].append(entry)
        self.groups = dict(groups)
        self.refresh()

    def refresh(self, *_):
        self.tree.clear()
        self.nodes.clear()
        grade = self.filter.value()
        grades = sorted(self.groups) if not grade else [grade] if grade in self.groups else []
        folder = self.style().standardIcon(QStyle.StandardPixmap.SP_DirIcon)
        for number in grades:
            entries = self.groups[number]
            node = QTreeWidgetItem(self.tree, (appmessage("grade_0_1", f'{number}', f'{len(entries):,}'),))
            node.setData(0, Qt.ItemDataRole.UserRole, number)
            node.setIcon(0, folder)
            node.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
            self.nodes[number] = node
        if grades:
            self.status.setText(appmessage("0_items", f'{len(self.groups[grade]):,}') if grade else appmessage("0_grades", f'{len(grades):,}'))
        else:
            self.status.setText(appmessage("no_items_in_this_grade") if grade else appmessage("no_item_grades_available_connect_gx_sqlite_and_reload"))
        if grade in self.nodes:
            self.reveal(grade)

    def populate(self, node):
        grade = node.data(0, Qt.ItemDataRole.UserRole)
        if grade is None or node.childCount():
            return
        for entry in sorted(self.groups[grade], key=lambda item: (item.name.casefold(), item.item_id)):
            item = QTreeWidgetItem(node, (entry.name, str(entry.item_id)))
            pixmap = self.icon_for(entry.item_id)
            if not pixmap.isNull():
                item.setIcon(0, QIcon(pixmap))

    def reveal(self, grade):
        current = self.filter.value()
        if current != grade and (current or self.groups and grade not in self.groups):
            self.filter.setValue(grade)
            return
        if node := self.nodes.get(grade):
            node.setExpanded(True)
            self.tree.setCurrentItem(node)
            self.tree.scrollToItem(node, QAbstractItemView.ScrollHint.PositionAtTop)


class WorldDropDialog(QDialog):
    def __init__(self, parent, rule):
        super().__init__(parent)
        self.editor = parent
        self.rule = rule
        self.setWindowTitle(appmessage("world_drop_0", f'{rule.index}'))
        self.resize(450, 230)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.description = QLineEdit(rule.description)
        self.grade = self.number(MAX_LOOT_GRADE, rule.grade)
        self.min_level = self.number(65535, rule.min_level)
        self.max_level = self.number(65535, rule.max_level)
        self.chance = QLineEdit(rule.chance)
        grade_row = QHBoxLayout()
        grade_row.addWidget(self.grade)
        picker = QPushButton(appmessage("find_item_grade"))
        picker.setEnabled(bool(parent.entries))
        if not parent.entries:
            picker.setToolTip(appmessage("connect_gx_sqlite_and_reopen_world_drops_to_browse"))
        picker.clicked.connect(self.pick_grade)
        grade_row.addWidget(picker)
        grade_row.addStretch()
        self.members = QLabel()
        form.addRow(appmessage("description"), self.description)
        form.addRow(appmessage("grade"), grade_row)
        form.addRow("", self.members)
        form.addRow(appmessage("minimum_monster_level"), self.min_level)
        form.addRow(appmessage("maximum_monster_level"), self.max_level)
        form.addRow(appmessage("drop_chance_2"), self.chance)
        self.grade.valueChanged.connect(self.show_members)
        self.show_members()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def number(self, maximum, value):
        control = QSpinBox()
        control.setRange(1, maximum)
        control.setValue(value)
        return control

    def show_members(self):
        if self.editor.entries:
            count = sum(entry.grade == self.grade.value() for entry in self.editor.entries)
            self.members.setText(appmessage("drop_pool_size_0", f'{count:,}'))

    def pick_grade(self):
        picker = ItemPicker(self, self.editor.entries, 0, self.editor.item_icon, max_grade=MAX_LOOT_GRADE)
        picker.setWindowTitle(appmessage("find_item_grade_2"))
        if picker.exec() == QDialog.DialogCode.Accepted and (entry := picker.selected()):
            self.grade.setValue(entry.grade)

    def accept(self):
        rule = WorldDrop(self.rule.index, self.description.text(), self.grade.value(),
                         self.min_level.value(), self.max_level.value(), self.chance.text().strip())
        try:
            rule.values()
        except ValueError as error:
            QMessageBox.warning(self, appmessage("invalid_world_drop"), str(error))
            return
        self.rule = rule
        super().accept()


class WorldDropsWindow(QMainWindow):
    def __init__(self, studio):
        super().__init__(studio, Qt.WindowType.Window)
        self.studio = studio
        self.path = self.catalog = self.sources = self.icons = None
        self.rules = {}
        self.entries, self.codes = [], {}
        self.setWindowTitle(appmessage("world_drops"))
        self.resize(1080, 520)
        page = QWidget()
        layout = QVBoxLayout(page)
        self.source = QLabel()
        self.source.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.source)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels((appmessage("rule"), appmessage("description"), appmessage("grade"), appmessage("min_level"), appmessage("max_level"), appmessage("chance_2")))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.itemSelectionChanged.connect(self.select_rule)
        self.table.cellDoubleClicked.connect(self.edit)
        columns = QSplitter(Qt.Orientation.Horizontal)
        columns.addWidget(self.table)
        self.browser = GradeBrowser(self.item_icon)
        columns.addWidget(self.browser)
        columns.setStretchFactor(0, 3)
        columns.setStretchFactor(1, 2)
        columns.setSizes([640, 420])
        layout.addWidget(columns, 1)
        row = QHBoxLayout()
        self.add_button = QPushButton(appmessage("add"))
        self.edit_button = QPushButton(appmessage("edit_3"))
        self.remove_button = QPushButton(appmessage("remove"))
        self.reload_button = QPushButton(appmessage("reload_2"))
        self.save_button = QPushButton(appmessage("save_worlddrops_ini"))
        self.add_button.clicked.connect(self.add)
        self.edit_button.clicked.connect(self.edit)
        self.remove_button.clicked.connect(self.remove)
        self.reload_button.clicked.connect(lambda: self.open(reload=True))
        self.save_button.clicked.connect(self.save)
        for button in (self.add_button, self.edit_button, self.remove_button, self.reload_button):
            row.addWidget(button)
        row.addStretch()
        row.addWidget(self.save_button)
        layout.addLayout(row)
        self.setCentralWidget(page)
        self.update_actions()

    def changed(self):
        return self.catalog is not None and self.rules != self.catalog.rules

    def configured_path(self):
        if self.studio.server_data is not None:
            return find_child(find_child(self.studio.server_data, "game"), "WorldDrops.ini")

    def update_actions(self):
        ready = self.catalog is not None and self.studio.task is None and self.path == self.configured_path()
        selected = ready and self.table.currentRow() >= 0
        self.add_button.setEnabled(ready)
        self.edit_button.setEnabled(selected)
        self.remove_button.setEnabled(selected)
        self.reload_button.setEnabled(self.studio.task is None)
        self.save_button.setEnabled(ready and self.changed())

    def open(self, *, reload=False):
        if self.studio.task is not None:
            return
        path = self.configured_path()
        if path is None or not path.is_file():
            QMessageBox.warning(self.studio, appmessage("world_drops"), appmessage("select_server_data_with_game_worlddrops_ini"))
            return
        connection = self.studio.connection
        database = connection.path if connection.connected else None
        sources = (database, self.studio.client_data)
        if not reload and self.path == path:
            if sources == self.sources:
                self.studio.show_editor(self)
                return
            # Refresh the item picker on workspace connection changes, retaining the staged file edits.
            load_catalog = False
        else:
            if self.changed() and QMessageBox.question(
                self, appmessage("unsaved_world_drops"), appmessage("discard_staged_edits_and_load_the_file"),
                QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            ) != QMessageBox.StandardButton.Discard:
                return
            load_catalog = True

        def read():
            catalog = WorldDrops.open(path) if load_catalog else None
            return catalog, load_items(*sources)

        def loaded(result):
            catalog, (self.entries, self.codes) = result
            self.sources = sources
            self.icons = ItemIcons(sources[1]) if sources[1] is not None and self.codes else None
            self.browser.set_entries(self.entries)
            if catalog is not None:
                self.path, self.catalog = path, catalog
                self.rules = dict(catalog.rules)
                self.source.setText(str(path))
                self.refresh()
            else:
                self.select_rule()
            self.studio.show_editor(self)

        self.studio.run_task(appmessage("loading_world_drops"), read, loaded)

    def refresh(self, selection=None):
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(self.rules))
            for row, rule in enumerate(sorted(self.rules.values(), key=lambda rule: rule.index)):
                for col, value in enumerate((rule.index, rule.description, rule.grade, rule.min_level,
                                             rule.max_level, rule.chance)):
                    cell = QTableWidgetItem(str(value))
                    self.table.setItem(row, col, cell)
                if rule.index == selection:
                    self.table.selectRow(row)
            if self.table.rowCount() and self.table.currentRow() < 0:
                self.table.selectRow(0)
        self.select_rule()

    def select_rule(self):
        if rule := self.current():
            self.browser.reveal(rule.grade)
        self.update_actions()

    def item_icon(self, identity):
        code = self.codes.get(identity)
        return self.icons.pixmap(*code) if code and self.icons else QPixmap()

    def current(self):
        if cell := self.table.item(self.table.currentRow(), 0):
            return self.rules.get(int(cell.text()))

    def stage(self, rule):
        dialog = WorldDropDialog(self, rule)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.rules[rule.index] = dialog.rule
            self.refresh(rule.index)

    def add(self):
        if not self.add_button.isEnabled():
            return
        index = max(self.rules, default=0) + 1
        if index > MAX_INDEX:
            index = next(i for i in range(1, len(self.rules) + 2) if i not in self.rules)
        self.stage(WorldDrop(index, "", 1, 1, 69, "0"))

    def edit(self, *_):
        if self.edit_button.isEnabled() and (rule := self.current()):
            self.stage(rule)

    def remove(self):
        if self.remove_button.isEnabled() and (rule := self.current()):
            if QMessageBox.question(self, appmessage("remove_world_drop"), appmessage("remove_rule_0_from_the_staged_file", f'{rule.index}')) == QMessageBox.StandardButton.Yes:
                del self.rules[rule.index]
                self.refresh()

    def save(self):
        if not self.save_button.isEnabled():
            return
        path, catalog, rules = self.path, self.catalog, dict(self.rules)
        backups = self.studio.backup_folder()

        def saved(result):
            self.catalog, backup = result
            self.update_actions()
            self.statusBar().showMessage(appmessage("saved_restart_gx_world_to_apply_backup_0", f'{backup}'))

        self.studio.run_task(appmessage("saving_world_drops"), lambda: catalog.save(path, rules, backups), saved)
