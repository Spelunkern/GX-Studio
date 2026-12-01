"""Edit SQLite loot for individual monsters and .svmap spawn groups."""

from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from .catalog import Catalog
from .equipment_models import ModelAssets
from .fields import FIELDS_BY_NAME
from .gx_connection import read_catalog
from .item_view import ItemIcons, find_child
from .mon_catalog import MonCatalog
from .mon_view import MonPreview, NO_EFFECTS
from .monster_data import DROPS, MonsterCatalog, read_monster_db, save_mobs
from .monster_view import DropPanel
from .svmap import ServerMap

USER = Qt.ItemDataRole.UserRole


def spawn_groups(server_map):
    return tuple((index, frozenset(mob for mob, count in area.spawns if mob and count))
                 for index, area in enumerate(server_map.monsters, 1)
                 if any(mob and count for mob, count in area.spawns))


def selection_slots(mobs, baseline, edits):
    stored, mixed = {}, set()
    for slot in range(1, 10):
        entries = [baseline.get(mob, {}).get(slot, []) for mob in mobs]
        duplicate = next((rows for rows in entries if len(rows) > 1), None)
        if duplicate:
            stored[slot] = duplicate
            continue
        values = {edits.get(mob, {}).get(slot, rows[0] if rows else (0, 0))
                  for mob, rows in zip(mobs, entries)}
        if len(values) > 1:
            mixed.add(slot)
        elif values:
            stored[slot] = [values.pop()]
    return stored, mixed


def load_sources(database, client):
    rows, drops = read_monster_db(database)
    if drops is None:
        raise ValueError(f"The SQLite database is missing {DROPS}.")
    grades = {}
    for identity, item in sorted(read_catalog(database).items()):
        grade = item.get("Grade") or 0
        if grade > 0:
            grades.setdefault(grade, []).append((identity, str(item.get("ItemName") or "").strip()))
    models, monsters, icons, problems = (), None, {}, []
    if client is not None:
        folder = find_child(client, "Monster")
        try:
            monsters = MonsterCatalog.open(find_child(folder, "Monster.SData"))
            models = MonCatalog.open(find_child(folder, "monster.MON")).records
        except (OSError, ValueError) as error:
            problems.append(f"Monster preview: {error}")
        try:
            items = Catalog.open(find_child(find_child(client, "Item"), "Item.SData"))
            icons = {item_id: (item.family, int(items.value(item, FIELDS_BY_NAME["Icon"])))
                     for item_id, item in items.items.items()}
        except (OSError, ValueError) as error:
            problems.append(f"Item icons: {error}")
    return rows, drops, grades, models, monsters, icons, problems


class DropsWindow(QMainWindow):
    def __init__(self, studio):
        super().__init__(studio, Qt.WindowType.Window)
        self.studio = studio
        self.database = self.client = self.server = None
        self.rows, self.baseline, self.edits = {}, {}, {}
        self.models, self.monsters, self.icon_codes, self.icons = (), None, {}, None
        self.groups = ()
        self.map_path = None
        self.previewed_mob = None
        self.setWindowTitle("Drops Editor")
        self.resize(1110, 650)

        page = QWidget()
        layout = QVBoxLayout(page)
        path_row = QHBoxLayout()
        self.source = QLabel("Select a GX SQLite database to edit drops.")
        self.source.setTextFormat(Qt.TextFormat.PlainText)
        path_row.addWidget(self.source, 1)
        self.reload_button = QPushButton("Reload")
        self.reload_button.clicked.connect(lambda: self.open(reload=True))
        path_row.addWidget(self.reload_button)
        self.save_button = QPushButton("Save SQLite Drops")
        self.save_button.clicked.connect(self.save)
        path_row.addWidget(self.save_button)
        layout.addLayout(path_row)

        columns = QHBoxLayout()
        left = QVBoxLayout()
        columns.addLayout(left, 3)
        map_row = QHBoxLayout()
        self.maps = QComboBox()
        self.maps.setAccessibleName("Server map")
        self.maps.currentIndexChanged.connect(self.change_map)
        map_row.addWidget(self.maps, 1)
        self.open_map = QPushButton("Open .svmap…")
        self.open_map.clicked.connect(self.choose_map)
        map_row.addWidget(self.open_map)
        left.addLayout(map_row)
        self.areas = QComboBox()
        self.areas.setAccessibleName("Spawn area")
        self.areas.currentIndexChanged.connect(self.refresh_list)
        left.addWidget(self.areas)
        self.search = QLineEdit(placeholderText="Find MobID or name", clearButtonEnabled=True)
        self.search.textChanged.connect(self.refresh_list)
        left.addWidget(self.search)
        self.mobs = QListWidget()
        self.mobs.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.mobs.itemSelectionChanged.connect(self.selection_changed)
        self.mobs.currentItemChanged.connect(self.refresh_preview)
        left.addWidget(self.mobs, 1)
        select_all = QPushButton("Select Visible")
        select_all.clicked.connect(self.mobs.selectAll)
        left.addWidget(select_all)
        self.selection = QLabel()
        left.addWidget(self.selection)

        preview_col = QVBoxLayout()
        columns.addLayout(preview_col, 3)
        self.preview_name = QLabel()
        self.preview_name.setTextFormat(Qt.TextFormat.PlainText)
        preview_col.addWidget(self.preview_name)
        self.preview = MonPreview(280, 315, page)
        preview_col.addWidget(self.preview)
        preview_col.addStretch(1)
        self.info = QLabel("Drops belong to a MobID and apply everywhere that monster spawns.")
        self.info.setWordWrap(True)
        preview_col.addWidget(self.info)

        self.panel = DropPanel(page, None, False, {}, icon_for=self.item_icon)
        self.panel.grade_items.verticalHeader().setDefaultSectionSize(27)
        self.panel.set_button.setText("Set on Selection")
        self.panel.clear_button.setText("Clear on Selection")
        self.panel.slotEdited.connect(self.stage_slot)
        columns.addWidget(self.panel, 4)
        layout.addLayout(columns, 1)
        self.setCentralWidget(page)
        self.update_actions()

    def changed(self):
        return bool(self.edits)

    def can_write(self):
        connection = self.studio.connection
        return self.database is not None and connection.connected and connection.editable and connection.path == self.database

    def update_actions(self):
        ready = self.studio.task is None
        self.reload_button.setEnabled(ready)
        self.save_button.setEnabled(ready and self.can_write() and self.changed())
        self.maps.setEnabled(ready and bool(self.rows))
        self.open_map.setEnabled(ready and bool(self.rows))
        self.panel.setEnabled(ready and bool(self.rows))
        editable = ready and self.can_write() and bool(self.selected_mobs())
        if self.panel.editable != editable:
            self.panel.editable = editable
            self.panel.select_slot()

    def open(self, *, reload=False):
        connection = self.studio.connection
        if self.studio.task is not None:
            return
        if not connection.connected:
            QMessageBox.warning(self.studio, "Drops Editor", "Select a connected GX SQLite database first.")
            return
        database, client, server = connection.path, self.studio.client_data, self.studio.server_data
        if not reload and (database, client, server) == (self.database, self.client, self.server):
            self.studio.show_editor(self)
            return
        if self.changed() and QMessageBox.question(
            self, "Unsaved Drops", "Discard the staged drop edits and reload?",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Discard:
            return

        def loaded(result):
            if (self.studio.connection.path, self.studio.client_data) != (database, client):
                return
            self.database, self.client, self.server = database, client, server
            self.rows, self.baseline, self.panel.items, self.models, self.monsters, self.icon_codes, problems = result
            self.icons = ItemIcons(client) if client is not None else None
            self.previewed_mob = None
            self.edits.clear()
            self.preview.set_assets(ModelAssets(find_child(client, "Monster")) if client is not None else None,
                                    "npc", client)
            self.source.setText(str(database))
            self.source.setToolTip("\n".join(problems) or str(database))
            self.fill_maps()
            self.studio.show_editor(self)

        self.studio.run_task("Loading SQLite drops…", lambda: load_sources(database, client), loaded)

    def clear(self):
        self.close()
        self.database = self.client = self.server = None
        self.rows.clear()
        self.baseline.clear()
        self.edits.clear()
        self.models, self.monsters, self.icon_codes, self.icons = (), None, {}, None
        self.panel.items = {}
        self.previewed_mob = None
        self.preview.set_assets(None, "npc")
        self.source.setText("Select a GX SQLite database to edit drops.")
        self.fill_maps()

    def fill_maps(self):
        folder = find_child(self.server, "maps") if self.server else None
        paths = [p for p in folder.iterdir() if p.is_file() and p.suffix.casefold() == ".svmap"] if folder and folder.is_dir() else []
        paths.sort(key=lambda p: (not p.stem.isdecimal(), int(p.stem) if p.stem.isdecimal() else p.stem.casefold()))
        with QSignalBlocker(self.maps):
            self.maps.clear()
            self.maps.addItem("All SQLite monsters", None)
            for path in paths:
                self.maps.addItem(f"Map {path.stem}", path)
        self.show_groups(None, ())

    def choose_map(self):
        name, _ = QFileDialog.getOpenFileName(self, "Open Server Map", str(self.server or Path.home()),
                                               "Server Maps (*.svmap *.SVMAP)")
        if name:
            path = Path(name).resolve()
            index = self.maps.findData(path)
            if index < 0:
                self.maps.addItem(path.name, path)
                index = self.maps.count() - 1
            self.maps.setCurrentIndex(index)

    def change_map(self, *_):
        path = self.maps.currentData()
        if path is None:
            self.show_groups(None, ())
            return
        # Clear the prior list immediately so it cannot be edited under a new map label.
        self.show_groups(path, ())
        self.studio.run_task(f"Reading {path.name}…", lambda: spawn_groups(ServerMap.open(path)),
                             lambda groups: self.show_groups(path, groups))

    def show_groups(self, path, groups):
        self.map_path, self.groups = path, groups
        with QSignalBlocker(self.areas):
            self.areas.clear()
            self.areas.addItem("All spawn areas", None)
            for index, ids in groups:
                self.areas.addItem(f"Area {index} · {len(ids)} monster types", ids)
            self.areas.setEnabled(path is not None and bool(groups))
        self.refresh_list()

    def refresh_list(self, *_):
        selected = set(self.selected_mobs())
        ids = self.areas.currentData()
        if ids is None:
            ids = self.rows if self.map_path is None else set().union(*(ids for _, ids in self.groups))
        term = self.search.text().strip().casefold()
        with QSignalBlocker(self.mobs):
            self.mobs.clear()
            for mob in sorted(ids):
                if mob not in self.rows:
                    continue
                name = str(self.rows[mob].get("MobName") or "").strip()
                if term and term not in str(mob) and term not in name.casefold():
                    continue
                label = f"{mob} · {name or 'Unnamed'}"
                item = QListWidgetItem(label, self.mobs)
                item.setData(USER, mob)
                if mob in selected:
                    item.setSelected(True)
        if not self.mobs.selectedItems() and self.mobs.count():
            with QSignalBlocker(self.mobs):
                self.mobs.setCurrentRow(0)
        self.selection_changed()

    def selected_mobs(self):
        return sorted(item.data(USER) for item in self.mobs.selectedItems())

    def selection_changed(self):
        mobs = self.selected_mobs()
        stored, mixed = selection_slots(mobs, self.baseline, self.edits)
        self.panel.load_slots(stored if mobs else None, self.can_write() and self.studio.task is None, mixed)
        self.selection.setText(f"{len(mobs)} selected · {self.mobs.count()} visible")
        self.refresh_preview()
        self.update_actions()

    def refresh_preview(self, *_):
        selected = self.mobs.selectedItems()
        item = self.mobs.currentItem()
        if item not in selected:
            item = selected[0] if selected else None
        self.preview_name.setText(item.text() if item is not None else "Monster preview")
        mob = item.data(USER) if item is not None else -1
        if self.previewed_mob == mob:
            return
        self.previewed_mob = mob
        look = self.monsters.row(mob) if self.monsters is not None and 0 <= mob < len(self.monsters.records) else {}
        model = look.get("Model", -1)
        record = self.models[model] if 0 <= model < len(self.models) else None
        self.preview.set_record(record, "monster.MON", reset_angle=True, action=NO_EFFECTS)
        if record is None and mob >= 0:
            self.preview.missing.setText("Client model unavailable for this MobID.")

    def item_icon(self, item_id):
        if self.icons is not None and item_id in self.icon_codes:
            return self.icons.pixmap(*self.icon_codes[item_id])
        return QPixmap()

    def stage_slot(self, slot, entry):
        if not self.can_write() or self.studio.task is not None:
            return
        for mob in self.selected_mobs():
            before = self.baseline.get(mob, {}).get(slot, [])
            patch = self.edits.setdefault(mob, {})
            if entry == (before[0] if before else (0, 0)):
                patch.pop(slot, None)
            else:
                patch[slot] = entry
            if not patch:
                self.edits.pop(mob, None)
        self.update_actions()
        self.statusBar().showMessage(f"{sum(map(len, self.edits.values()))} staged slots across {len(self.edits)} monsters")

    def save(self):
        if not self.can_write() or not self.changed() or self.studio.task is not None:
            return
        count = sum(map(len, self.edits.values()))
        if QMessageBox.question(self, "Save SQLite Drops",
                                f"Save {count} drop slots across {len(self.edits)} monsters to SQLite?",
                                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
                                QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Save:
            return
        path, rows, baseline = self.database, self.rows, self.baseline
        edits = {mob: slots.copy() for mob, slots in self.edits.items()}
        backups = self.studio.backup_folder()

        def saved(result):
            (self.rows, self.baseline), backup = result
            self.edits.clear()
            self.selection_changed()
            self.statusBar().showMessage(f"SQLite drops saved · Backup {backup}")

        self.studio.run_task("Saving SQLite drops…",
                             lambda: save_mobs(path, rows, {}, backups, drop_baseline=baseline, drop_edits=edits),
                             saved)
