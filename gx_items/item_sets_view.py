"""GX Studio editor for item set bonuses (server and client together)."""

from dataclasses import replace

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
    QMessageBox, QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .appmessage import appmessage
from .gx_connection import read_catalog
from .item_sets import FILE_NAME, KEYS, LABELS, MAX_SETS, MAX_TIERS, NO_BONUS, ItemSet, encode, parse, read, save
from .item_view import find_child
from .pickers import ItemEntry, ItemPicker


def item_names(database):
    if database is None:
        return {}
    return {identity: str(item.get("ItemName") or "").strip() for identity, item in read_catalog(database).items()}


class ItemSetsWindow(QMainWindow):
    def __init__(self, studio):
        super().__init__(studio, Qt.WindowType.Window)
        self.studio = studio
        self.paths = self.before = None
        self.sets, self.saved, self.names = {}, {}, {}
        self.out_of_sync = False
        self.setWindowTitle(appmessage("item_sets"))
        self.resize(1180, 620)
        page = QWidget()
        layout = QVBoxLayout(page)
        self.source = QLabel()
        self.source.setTextFormat(Qt.TextFormat.PlainText)
        self.source.setWordWrap(True)
        layout.addWidget(self.source)
        columns = QSplitter(Qt.Orientation.Horizontal)
        self.list = QListWidget()
        self.list.currentItemChanged.connect(lambda *_: self.show_set())
        columns.addWidget(self.list)
        detail = QWidget()
        form = QVBoxLayout(detail)
        form.setContentsMargins(0, 0, 0, 0)
        self.name = QLineEdit()
        self.name.setPlaceholderText(appmessage("set_name_shown_in_the_tooltip"))
        self.name.textEdited.connect(self.rename)
        form.addWidget(self.name)
        form.addWidget(QLabel(appmessage("bonus_by_equipped_pieces_each_row_states_the_total")))
        self.table = QTableWidget(MAX_TIERS, len(KEYS))
        self.table.setHorizontalHeaderLabels(LABELS)
        self.table.setVerticalHeaderLabels([f"{n} pieces" for n in range(1, MAX_TIERS + 1)])
        self.table.resizeColumnsToContents()
        self.table.itemChanged.connect(self.edit_bonus)
        form.addWidget(self.table, 3)
        form.addWidget(QLabel(appmessage("pieces")))
        self.pieces = QListWidget()
        self.pieces.itemSelectionChanged.connect(self.update_actions)
        form.addWidget(self.pieces, 1)
        buttons = QHBoxLayout()
        self.add_piece_button = QPushButton(appmessage("add_piece"))
        self.remove_piece_button = QPushButton(appmessage("remove_piece"))
        self.add_piece_button.clicked.connect(self.add_piece)
        self.remove_piece_button.clicked.connect(self.remove_piece)
        buttons.addWidget(self.add_piece_button)
        buttons.addWidget(self.remove_piece_button)
        buttons.addStretch()
        form.addLayout(buttons)
        columns.addWidget(detail)
        columns.setStretchFactor(1, 1)
        columns.setSizes([260, 900])
        layout.addWidget(columns, 1)
        row = QHBoxLayout()
        self.add_button = QPushButton(appmessage("add_set"))
        self.remove_button = QPushButton(appmessage("remove_set"))
        self.reload_button = QPushButton(appmessage("reload_2"))
        self.save_button = QPushButton(appmessage("save_server_and_client"))
        self.add_button.clicked.connect(self.add)
        self.remove_button.clicked.connect(self.remove)
        self.reload_button.clicked.connect(lambda: self.open(reload=True))
        self.save_button.clicked.connect(self.save)
        for button in (self.add_button, self.remove_button, self.reload_button):
            row.addWidget(button)
        row.addStretch()
        row.addWidget(self.save_button)
        layout.addLayout(row)
        self.setCentralWidget(page)
        self.update_actions()

    def changed(self):
        return self.paths is not None and self.sets != self.saved

    def configured_paths(self):
        server, client = self.studio.server_data, self.studio.client_data
        if server is None or client is None:
            return None
        return (find_child(find_child(server, "game"), FILE_NAME),
                find_child(find_child(client, "Item"), FILE_NAME))

    def update_actions(self):
        ready = self.paths is not None and self.studio.task is None and self.paths == self.configured_paths()
        selected = ready and self.number() is not None
        self.add_button.setEnabled(ready)
        self.remove_button.setEnabled(selected)
        self.name.setEnabled(selected)
        self.table.setEnabled(selected)
        self.add_piece_button.setEnabled(selected and bool(self.names))
        self.remove_piece_button.setEnabled(selected and bool(self.pieces.selectedItems()))
        self.reload_button.setEnabled(self.studio.task is None)
        self.save_button.setEnabled(ready and (self.changed() or self.out_of_sync))

    def open(self, *, reload=False):
        if self.studio.task is not None:
            return
        paths = self.configured_paths()
        if paths is None or not paths[0].parent.is_dir() or not paths[1].parent.is_dir():
            QMessageBox.warning(self.studio, appmessage("item_sets"), appmessage("select_both_client_data_and_server_data"))
            return
        connection = self.studio.connection
        database = connection.path if connection.connected else None
        if not reload and self.paths == paths and self.changed():
            self.studio.show_editor(self)
            return
        if reload and self.changed() and QMessageBox.question(
            self, appmessage("unsaved_item_sets"), appmessage("discard_staged_edits_and_load_the_files"),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Discard:
            return

        def load():
            before = [read(path) for path in paths]
            # The server copy is authoritative; a lone client copy seeds it.
            return before, parse(before[0] or before[1] or b""), item_names(database)

        def loaded(result):
            self.before, sets, self.names = result
            self.paths, self.sets, self.saved = paths, sets, dict(sets)
            self.out_of_sync = self.before[0] != self.before[1]
            note = appmessage("item_sets_view_the_two_copies_differ_saving_writes_the_server_s") if self.out_of_sync else ""
            self.source.setText(appmessage("server_0_client_1_2", f'{paths[0]}', f'{paths[1]}', f'{note}'))
            self.refresh()
            self.studio.show_editor(self)

        self.studio.run_task(appmessage("loading_item_sets"), load, loaded)

    def title(self, number):
        count = len(self.sets[number].items)
        return f"{number:3}  {self.sets[number].name or '(unnamed)'}  · {count} pieces"

    def refresh(self, selection=None):
        selection = selection or self.number()
        with QSignalBlocker(self.list):
            self.list.clear()
            for number in sorted(self.sets):
                item = QListWidgetItem(self.title(number))
                item.setData(Qt.ItemDataRole.UserRole, number)
                self.list.addItem(item)
                if number == selection:
                    self.list.setCurrentItem(item)
            if self.list.currentItem() is None:
                self.list.setCurrentRow(0)
        self.show_set()

    def number(self):
        if item := self.list.currentItem():
            return item.data(Qt.ItemDataRole.UserRole)

    def show_set(self):
        number = self.number()
        item_set = self.sets.get(number, ItemSet())
        self.name.setText(item_set.name)
        with QSignalBlocker(self.table):
            for row, bonus in enumerate(item_set.tiers):
                for col, value in enumerate(bonus):
                    self.table.setItem(row, col, QTableWidgetItem(str(value) if value else ""))
        self.pieces.clear()
        for identity in item_set.items:
            piece = QListWidgetItem(f"{identity // 1000}-{identity % 1000}  {self.names.get(identity, 'Unknown item')}")
            piece.setData(Qt.ItemDataRole.UserRole, identity)
            self.pieces.addItem(piece)
        self.update_actions()

    def rename(self, text):
        if (number := self.number()) is not None:
            self.sets[number] = replace(self.sets[number], name=text)
            self.list.currentItem().setText(self.title(number))
            self.update_actions()

    def edit_bonus(self, cell):
        number = self.number()
        if number is None:
            return
        text = cell.text().strip() or "0"
        if not text.isascii() or not text.isdigit() or int(text) > 0xffff:
            QMessageBox.warning(self, appmessage("item_sets"), appmessage("enter_a_whole_number_from_0_to_65535"))
            self.show_set()
            return
        item_set = self.sets[number]
        tiers = [list(bonus) for bonus in item_set.tiers]
        tiers[cell.row()][cell.column()] = int(text)
        self.sets[number] = replace(item_set, tiers=tuple(map(tuple, tiers)))
        self.update_actions()

    def add_piece(self):
        number = self.number()
        if number is None:
            return
        taken = {item for item_set in self.sets.values() for item in item_set.items}
        entries = [ItemEntry(identity, name or appmessage("item_boxes_view_unnamed_item")) for identity, name in sorted(self.names.items())
                   if identity not in taken]
        dialog = ItemPicker(self, entries, 0)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_id:
            item_set = self.sets[number]
            self.sets[number] = replace(item_set, items=(*item_set.items, dialog.selected_id))
            self.refresh(number)

    def remove_piece(self):
        number = self.number()
        selected = {piece.data(Qt.ItemDataRole.UserRole) for piece in self.pieces.selectedItems()}
        if number is not None and selected:
            item_set = self.sets[number]
            self.sets[number] = replace(item_set, items=tuple(i for i in item_set.items if i not in selected))
            self.refresh(number)

    def add(self):
        free = next((n for n in range(1, MAX_SETS + 1) if n not in self.sets), None)
        if free is None:
            return
        number, ok = QInputDialog.getInt(self, appmessage("add_set"), appmessage("set_number"), free, 1, MAX_SETS)
        if ok:
            self.sets.setdefault(number, ItemSet(f"Set {number}", (NO_BONUS,) * MAX_TIERS))
            self.refresh(number)

    def remove(self):
        number = self.number()
        if number is not None and QMessageBox.question(
                self, appmessage("remove_set"), appmessage("remove_set_0_its_pieces_become_ordinary_items", f'{number}')
        ) == QMessageBox.StandardButton.Yes:
            del self.sets[number]
            self.refresh()

    def save(self):
        if not self.save_button.isEnabled():
            return
        paths, before, sets = self.paths, self.before, dict(self.sets)
        backups = self.studio.backup_folder()

        def write():
            raw = encode(sets)
            return raw, save(paths, before, raw, backups)

        def saved(result):
            raw, backup = result
            self.before, self.out_of_sync = [raw, raw], False
            self.sets = parse(raw)
            self.saved = dict(self.sets)
            self.refresh()
            self.statusBar().showMessage(appmessage("saved_restart_gx_world_and_the_client_to_apply", f'{backup}'))

        self.studio.run_task(appmessage("saving_item_sets"), write, saved)
