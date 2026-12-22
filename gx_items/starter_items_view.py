"""Starter Items editor: what each race and class receives on creation."""

from dataclasses import replace

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from .apptext import apptext, labeltext
from .catalog import Catalog
from .fields import FIELDS_BY_NAME
from .gx_connection import read_catalog
from .item_view import ItemIcons, find_child
from .pickers import ItemEntry, ItemPicker
from . import starter_items as si
from . import themes

USER = Qt.ItemDataRole.UserRole
INFO = ("Each row is granted when a character of that race and class is created. Position \"Automatic\" keeps the "
        "original placement; otherwise the item is equipped in the chosen slot or carried at the chosen bag "
        "position. Lapis, recreation and enchant outside what the item can hold are disabled here, and the server "
        "treats any invalid part as inactive. Level, race and class are not checked, and whether the item can be "
        "traded is the item's own property.")
POSITIONS = ("Automatic", "Equipped", "Bag")


def load_sources(database, client, server):
    catalog = read_catalog(database)
    icons = {}
    problems = []
    if client is not None:
        try:
            items = Catalog.open(find_child(find_child(client, "Item"), "Item.SData"))
            icons = {item_id: (item.family, int(items.value(item, FIELDS_BY_NAME["Icon"])))
                     for item_id, item in items.items.items()}
        except (OSError, ValueError) as error:
            problems.append(f"Item icons: {error}")
    caps = si.enchant_caps(find_child(server, "game") if server is not None else None)
    return si.read_starter_rows(database), catalog, icons, caps, problems


class StarterItemsWindow(QMainWindow):
    def __init__(self, studio):
        super().__init__(studio, Qt.WindowType.Window)
        self.studio = studio
        self.database = self.client = self.server = None
        self.baseline, self.rows = [], []
        self.catalog, self.icon_codes, self.icons, self.caps = {}, {}, None, (si.DEFAULT_ENCHANT_CAP,) * 2
        self.loading = False
        self.setWindowTitle(apptext("starter_items_2"))
        self.resize(1240, 720)

        page = QWidget()
        layout = QVBoxLayout(page)
        top = QHBoxLayout()
        self.source = QLabel(apptext("select_a_gx_sqlite_database_to_edit_starter_items"))
        self.source.setTextFormat(Qt.TextFormat.PlainText)
        top.addWidget(self.source, 1)
        self.reload_button = QPushButton(apptext("reload_2"), clicked=lambda: self.open(reload=True))
        self.save_button = QPushButton(apptext("save_starter_items"), clicked=self.save)
        top.addWidget(self.reload_button)
        top.addWidget(self.save_button)
        layout.addLayout(top)
        note = QLabel(labeltext(INFO))
        note.setWordWrap(True)
        layout.addWidget(note)

        columns = QHBoxLayout()
        layout.addLayout(columns, 1)
        self.combos = QListWidget()
        self.combos.setMaximumWidth(190)
        for race, names in enumerate(si.CLASSES):
            for job in range(6):
                if si.playable(race, job):
                    entry = QListWidgetItem(f"{labeltext(si.RACES[race])} · {names[job]}", self.combos)
                    entry.setData(USER, (race, job))
        self.combos.currentItemChanged.connect(self.show_combo)
        columns.addWidget(self.combos)

        middle = QVBoxLayout()
        columns.addLayout(middle, 3)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels((apptext("item"), apptext("count"), apptext("position"), apptext("lapis"), apptext("recreation_enchant")))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 210)
        self.table.setColumnWidth(1, 55)
        self.table.setColumnWidth(2, 140)
        self.table.setColumnWidth(3, 70)
        self.table.currentCellChanged.connect(lambda *_: self.show_row())
        middle.addWidget(self.table, 1)
        buttons = QHBoxLayout()
        self.add_button = QPushButton(apptext("add_item"), clicked=self.add)
        self.remove_button = QPushButton(apptext("remove"), clicked=self.remove)
        self.up_button = QPushButton(apptext("up"), clicked=lambda: self.shift_row(-1))
        self.down_button = QPushButton(apptext("down"), clicked=lambda: self.shift_row(1))
        for button in (self.add_button, self.remove_button, self.up_button, self.down_button):
            buttons.addWidget(button)
        buttons.addStretch(1)
        middle.addLayout(buttons)
        self.preview = QLabel()
        self.preview.setWordWrap(True)
        middle.addWidget(self.preview)

        self.editor = QWidget()
        self.editor.setMinimumWidth(330)
        columns.addWidget(self.editor, 2)
        side = QVBoxLayout(self.editor)
        item_box = QGroupBox(apptext("item"))
        form = QFormLayout(item_box)
        self.item_button = QPushButton(apptext("choose"), clicked=self.choose_item)
        form.addRow(self.item_button)
        self.count = QSpinBox()
        self.count.setRange(1, 65535)
        self.count.valueChanged.connect(self.edit_count)
        form.addRow(apptext("count"), self.count)
        self.mode = QComboBox()
        self.mode.addItems([labeltext(name) for name in POSITIONS])
        self.mode.currentIndexChanged.connect(self.edit_position)
        form.addRow(apptext("position"), self.mode)
        self.equip_slot = QComboBox()
        self.equip_slot.addItems([labeltext(name) for name in si.EQUIPMENT_SLOTS])
        self.equip_slot.currentIndexChanged.connect(self.edit_position)
        form.addRow(apptext("slot"), self.equip_slot)
        self.bag = QSpinBox()
        self.bag.setRange(1, si.BAGS)
        self.bag.valueChanged.connect(self.edit_position)
        self.bag_slot = QSpinBox()
        self.bag_slot.setRange(1, si.BAG_SLOTS)
        self.bag_slot.valueChanged.connect(self.edit_position)
        place = QHBoxLayout()
        place.addWidget(self.bag)
        place.addWidget(self.bag_slot)
        self.bag_row = QWidget()
        self.bag_row.setLayout(place)
        place.setContentsMargins(0, 0, 0, 0)
        form.addRow(apptext("bag_slot"), self.bag_row)
        self.item_form = form
        self.position_note = QLabel()
        self.position_note.setWordWrap(True)
        form.addRow(self.position_note)
        side.addWidget(item_box)

        gem_box = QGroupBox(apptext("lapis"))
        grid = QGridLayout(gem_box)
        self.gem_buttons = []
        for index in range(6):
            button = QPushButton(clicked=lambda _=False, i=index: self.choose_gem(i))
            clear = QPushButton("×", clicked=lambda _=False, i=index: self.set_gem(i, 0))
            clear.setMaximumWidth(26)
            grid.addWidget(button, index // 2, (index % 2) * 2)
            grid.addWidget(clear, index // 2, (index % 2) * 2 + 1)
            self.gem_buttons.append((button, clear))
        self.socket_note = QLabel()
        grid.addWidget(self.socket_note, 3, 0, 1, 4)
        side.addWidget(gem_box)

        craft_box = QGroupBox(apptext("recreation_and_enchant"))
        craft = QGridLayout(craft_box)
        self.stat_spins = []
        for index, name in enumerate(si.STATS):
            spin = QSpinBox()
            spin.valueChanged.connect(lambda _v, i=index: self.edit_craft())
            craft.addWidget(QLabel(name), index // 3 * 2, index % 3)
            craft.addWidget(spin, index // 3 * 2 + 1, index % 3)
            self.stat_spins.append(spin)
        self.enchant = QSpinBox()
        self.enchant.valueChanged.connect(lambda _v: self.edit_craft())
        craft.addWidget(QLabel(apptext("enchant_level")), 6, 0)
        craft.addWidget(self.enchant, 6, 1)
        self.craft_note = QLabel()
        self.craft_note.setWordWrap(True)
        self.craft_note.setMinimumHeight(48)
        craft.addWidget(self.craft_note, 7, 0, 1, 3)
        side.addWidget(craft_box)
        side.addStretch(1)
        self.setCentralWidget(page)
        self.update_actions()

    # --- state ---

    def changed(self):
        return self.rows != self.baseline

    def can_write(self):
        connection = self.studio.connection
        return self.database is not None and connection.connected and connection.editable and connection.path == self.database

    def current_key(self):
        entry = self.combos.currentItem()
        return entry.data(USER) if entry is not None else None

    def combo_indexes(self):
        key = self.current_key()
        return [i for i, r in enumerate(self.rows) if key is not None and (r.family, r.job) == key]

    def current_index(self):
        indexes, row = self.combo_indexes(), self.table.currentRow()
        return indexes[row] if 0 <= row < len(indexes) else None

    def item_name(self, row):
        item = self.catalog.get(row.item_id)
        name = str((item or {}).get("ItemName") or "").strip()
        return f"{row.item_id} · {name or 'Unknown item'}"

    def pixmap(self, item_id):
        if self.icons is not None and item_id in self.icon_codes:
            return self.icons.pixmap(*self.icon_codes[item_id])
        return QPixmap()

    def update_actions(self):
        ready = self.studio.task is None
        writable = ready and self.can_write()
        self.reload_button.setEnabled(ready)
        self.save_button.setEnabled(writable and self.changed())
        self.combos.setEnabled(ready and bool(self.baseline or self.database))
        self.add_button.setEnabled(writable and self.current_key() is not None)
        has = self.current_index() is not None
        self.remove_button.setEnabled(writable and has)
        self.up_button.setEnabled(writable and has and self.table.currentRow() > 0)
        self.down_button.setEnabled(writable and has and self.table.currentRow() < self.table.rowCount() - 1)
        self.editor.setEnabled(writable and has)

    # --- loading ---

    def open(self, *, reload=False):
        connection = self.studio.connection
        if self.studio.task is not None:
            return
        if not connection.connected:
            QMessageBox.warning(self.studio, apptext("starter_items_2"), apptext("select_a_connected_gx_sqlite_database_first"))
            return
        database, client, server = connection.path, self.studio.client_data, self.studio.server_data
        if not reload and (database, client, server) == (self.database, self.client, self.server):
            self.studio.show_editor(self)
            return
        if self.changed() and QMessageBox.question(
            self, apptext("unsaved_starter_items"), apptext("discard_the_staged_starter_item_edits_and_reload"),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Discard:
            return

        def loaded(result):
            if (self.studio.connection.path, self.studio.client_data) != (database, client):
                return
            self.database, self.client, self.server = database, client, server
            self.baseline, self.catalog, self.icon_codes, self.caps, problems = result
            self.rows = list(self.baseline)
            self.icons = ItemIcons(client) if client is not None else None
            self.source.setText(str(database))
            self.source.setToolTip("\n".join(problems) or str(database))
            if self.combos.currentRow() < 0:
                self.combos.setCurrentRow(0)
            self.refresh_combos()
            self.show_combo()
            self.studio.show_editor(self)

        self.studio.run_task(apptext("loading_starter_items"), lambda: load_sources(database, client, server), loaded)

    def clear(self):
        self.close()
        self.database = self.client = self.server = None
        self.baseline, self.rows, self.catalog, self.icon_codes, self.icons = [], [], {}, {}, None
        self.source.setText(apptext("select_a_gx_sqlite_database_to_edit_starter_items"))
        self.refresh_combos()
        self.show_combo()

    # --- views ---

    def refresh_combos(self):
        counts = {}
        for row in self.rows:
            counts[(row.family, row.job)] = counts.get((row.family, row.job), 0) + 1
        for index in range(self.combos.count()):
            entry = self.combos.item(index)
            race, job = entry.data(USER)
            entry.setText(f"{labeltext(si.RACES[race])} · {labeltext(si.CLASSES[race][job])} ({counts.get((race, job), 0)})")

    def normalized(self, row):
        return si.normalize(row, self.catalog, *self.caps)

    def show_combo(self, *_):
        keep = self.table.currentRow()
        indexes = self.combo_indexes()
        problems = si.placement_problems([self.rows[i] for i in indexes])
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(indexes))
            for line, index in enumerate(indexes):
                row = self.rows[index]
                shown = self.normalized(row)
                cells = (self.item_name(row), str(row.count), self.position_text(row),
                         f"{sum(1 for g in shown.gems if g)} linked" if any(shown.gems) else "",
                         self.craft_text(shown))
                for column, text in enumerate(cells):
                    cell = QTableWidgetItem(text)
                    if column == 0:
                        cell.setIcon(QIcon(self.pixmap(row.item_id)))
                    if line in problems and column == 2:
                        cell.setForeground(QColor(themes.current().bad))
                        cell.setToolTip(apptext("0_the_server_carries_it_in_the_first_free", f'{problems[line]}'))
                    self.table.setItem(line, column, cell)
            if indexes:
                self.table.setCurrentCell(max(0, min(keep, len(indexes) - 1)), 0)
        self.show_row()

    def position_text(self, row):
        if not row.placed:
            return "Automatic"
        if row.bag == 0:
            return f"Equipped · {labeltext(si.EQUIPMENT_SLOTS[row.slot]) if row.slot < len(si.EQUIPMENT_SLOTS) else row.slot}"
        return f"Bag {row.bag} · slot {row.slot + 1}"

    def craft_text(self, row):
        pairs = si.parse_craft(row.craft)
        if pairs is None:
            return ""
        parts = [f"{name[:3]} {value}" for name, value in zip(si.STATS, pairs) if value]
        if pairs[9]:
            parts.append(f"+{pairs[9]}")
        return " ".join(parts)

    def show_row(self):
        index = self.current_index()
        self.loading = True
        try:
            blocked = [QSignalBlocker(w) for w in (self.count, self.mode, self.equip_slot, self.bag, self.bag_slot,
                                                   self.enchant, *self.stat_spins)]
            if index is None:
                self.item_button.setText(apptext("choose"))
                self.preview.setText("")
                for button, clear in self.gem_buttons:
                    button.setText("")
                    button.setEnabled(False)
                    clear.setEnabled(False)
                for spin in (*self.stat_spins, self.enchant):
                    spin.setEnabled(False)
                    spin.setValue(0)
                self.socket_note.setText("")
                self.craft_note.setText("")
                self.position_note.setText("")
                self.count.setValue(1)
                self.mode.setCurrentIndex(0)
            else:
                row = self.rows[index]
                self.item_button.setText(self.item_name(row))
                self.item_button.setIcon(QIcon(self.pixmap(row.item_id)))
                self.count.setValue(row.count)
                self.mode.setCurrentIndex(0 if not row.placed else 1 if row.bag == 0 else 2)
                if row.placed and row.bag == 0:
                    self.equip_slot.setCurrentIndex(min(row.slot, len(si.EQUIPMENT_SLOTS) - 1))
                elif row.placed:
                    self.bag.setValue(max(1, row.bag))
                    self.bag_slot.setValue(row.slot + 1)
                self.fill_identity(row)
            del blocked
            self.item_form.setRowVisible(self.equip_slot, self.mode.currentIndex() == 1)
            self.item_form.setRowVisible(self.bag_row, self.mode.currentIndex() == 2)
        finally:
            self.loading = False
        self.update_preview()
        self.update_actions()

    def fill_identity(self, row):
        item = self.catalog.get(row.item_id)
        single = row.count == 1
        gems = si.valid_gems(item, row.type, row.gems, self.catalog) if single else (0,) * 6
        capacity = si.item_value(item, "Slot") if single else 0
        for index, (button, clear) in enumerate(self.gem_buttons):
            gem_id = gems[index]
            name = str((self.catalog.get(si.GEM_TYPE * 1000 + gem_id) or {}).get("ItemName") or "").strip()
            button.setText(name or (f"Lapis {gem_id}" if gem_id else "Empty"))
            button.setIcon(QIcon(self.pixmap(si.GEM_TYPE * 1000 + gem_id)) if gem_id else QIcon())
            usable = single and capacity > 0 and (gem_id or si.sockets_left(item, gems, self.catalog) > 0)
            button.setEnabled(bool(usable))
            clear.setEnabled(bool(gem_id))
        used = capacity - si.sockets_left(item, gems, self.catalog) if single else 0
        self.socket_note.setText(apptext("sockets_0_1", f'{used}', f'{capacity}') if capacity and single else
                                 apptext("stacks_carry_no_lapis") if not single else apptext("this_item_has_no_sockets"))
        limits = si.craft_limits(row.type, item, *self.caps)
        pairs = si.parse_craft(si.valid_craft(row.type, item, row.craft, *self.caps)) or [0] * 10
        usable = limits.recreatable and single
        distinct = sum(1 for v in pairs[:9] if v)
        for index, spin in enumerate(self.stat_spins):
            spin.setRange(0, limits.maximum if usable else 0)
            spin.setValue(pairs[index] if usable else 0)
            spin.setEnabled(bool(usable and index < limits.stats and (pairs[index] or distinct < limits.distinct)))
        enchant_ok = usable and limits.enchantable
        self.enchant.setRange(0, limits.enchant_high if enchant_ok else 0)
        self.enchant.setValue(pairs[9] if enchant_ok else 0)
        self.enchant.setEnabled(bool(enchant_ok))
        if not single:
            self.craft_note.setText(apptext("stacks_carry_no_recreation_or_enchant"))
        elif not limits.recreatable:
            self.craft_note.setText(apptext("this_item_takes_no_recreation_or_enchant"))
        else:
            self.craft_note.setText(apptext("up_to_0_per_stat_1_stats_at_most", f'{limits.maximum}', f'{limits.distinct}', f"{('weapons and jewelry roll the first six' if limits.stats == 6 else 'nine stats')}", f'{limits.enchant_high}'))
        problems = si.placement_problems([self.rows[i] for i in self.combo_indexes()])
        message = problems.get(self.table.currentRow(), "")
        self.position_note.setText(apptext("0_the_server_carries_it_in_the_first_free", f'{message}') if message else "")

    def update_preview(self):
        parts = []
        for index in self.combo_indexes():
            row = self.rows[index]
            parts.append(f"{self.position_text(row)}: {self.item_name(row)}" + (f" ×{row.count}" if row.count > 1 else ""))
        self.preview.setText("Granted in this order — " + " | ".join(parts) if parts else apptext("no_starter_items"))

    # --- edits ---

    def stage(self, index, row):
        row = self.normalized(row)
        if row == self.rows[index]:
            return
        self.rows[index] = row
        self.show_combo()
        self.refresh_combos()
        self.update_actions()
        self.statusBar().showMessage(apptext("starter_items_edited_save_writes_them_to_sqlite"))

    def edit_count(self, value):
        index = self.current_index()
        if self.loading or index is None:
            return
        self.stage(index, replace(self.rows[index], count=value))

    def edit_position(self, *_):
        index = self.current_index()
        if self.loading or index is None:
            return
        mode = self.mode.currentIndex()
        row = self.rows[index]
        if mode == 0:
            row = replace(row, bag=None, slot=None)
        elif mode == 1:
            row = replace(row, bag=0, slot=self.equip_slot.currentIndex())
        else:
            row = replace(row, bag=self.bag.value(), slot=self.bag_slot.value() - 1)
        self.stage(index, row)
        self.show_row()

    def choose_item(self):
        index = self.current_index()
        if index is not None:
            self.pick_item(lambda picked: self.stage(index, self.replace_item(self.rows[index], picked)), self.rows[index].item_id)

    def replace_item(self, row, item_id):
        return replace(row, type=item_id // 1000, type_id=item_id % 1000)

    def entries(self, accept=lambda item_id: True):
        return [ItemEntry(item_id, str(item.get("ItemName") or "").strip(), "", 0, int(item.get("Grade") or 0))
                for item_id, item in self.catalog.items()
                if str(item.get("ItemName") or "").strip() and accept(item_id)]

    def pick_item(self, done, current=0, accept=lambda item_id: True):
        picker = ItemPicker(self, self.entries(accept), current, self.pixmap)
        if picker.exec() and picker.selected_id:
            done(picker.selected_id)

    def add(self):
        key = self.current_key()
        if key is None:
            return

        def added(item_id):
            self.rows.append(si.StarterRow(key[0], key[1], item_id // 1000, item_id % 1000))
            self.show_combo()
            self.table.setCurrentCell(self.table.rowCount() - 1, 0)
            self.refresh_combos()
            self.update_actions()

        self.pick_item(added, accept=lambda item_id: item_id // 1000 != 0)

    def remove(self):
        index = self.current_index()
        if index is None:
            return
        del self.rows[index]
        self.show_combo()
        self.refresh_combos()
        self.update_actions()

    def shift_row(self, step):
        indexes = self.combo_indexes()
        line = self.table.currentRow()
        target = line + step
        if not 0 <= line < len(indexes) or not 0 <= target < len(indexes):
            return
        a, b = indexes[line], indexes[target]
        self.rows[a], self.rows[b] = self.rows[b], self.rows[a]
        self.show_combo()
        self.table.setCurrentCell(target, 0)

    def choose_gem(self, position):
        index = self.current_index()
        if index is None:
            return
        row = self.rows[index]
        item = self.catalog.get(row.item_id)
        others = tuple(0 if i == position else g for i, g in enumerate(row.gems))
        self.pick_item(lambda gem_id: self.set_gem(position, gem_id), row.gems[position],
                       lambda item_id: item_id // 1000 == si.GEM_TYPE
                       and si.can_link(item, row.type, others, item_id % 1000, self.catalog))

    def set_gem(self, position, gem_id):
        index = self.current_index()
        if index is None:
            return
        row = self.rows[index]
        gems = tuple(gem_id % 1000 if i == position and gem_id else 0 if i == position else g
                     for i, g in enumerate(row.gems))
        self.stage(index, replace(row, gems=gems))
        self.show_row()

    def edit_craft(self):
        index = self.current_index()
        if self.loading or index is None:
            return
        row = self.rows[index]
        limits = si.craft_limits(row.type, self.catalog.get(row.item_id), *self.caps)
        values = [spin.value() for spin in self.stat_spins]
        level = self.enchant.value()
        values.append(level)
        self.stage(index, replace(row, craft=si.format_craft(values)))
        self.show_row()

    def save(self):
        if not self.can_write() or not self.changed() or self.studio.task is not None:
            return
        problems = [si.placement_problems([r for r in self.rows if (r.family, r.job) == key])
                    for key in {(r.family, r.job) for r in self.rows}]
        warning = "\n\nSome rows do not fit their position; the server will carry them in the bag." if any(problems) else ""
        if QMessageBox.question(self, apptext("save_starter_items"), "Save the starter items to SQLite?" + warning,
                                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
                                QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Save:
            return
        path, baseline, edited, backups = self.database, list(self.baseline), list(self.rows), self.studio.backup_folder()

        def saved(result):
            folder, rows = result
            self.baseline, self.rows = rows, list(rows)
            self.refresh_combos()
            self.show_combo()
            self.statusBar().showMessage(apptext("starter_items_saved_backup_0", f'{folder}'))

        self.studio.run_task(apptext("saving_starter_items"),
                             lambda: si.save_starter_rows(path, baseline, edited, backups), saved)
