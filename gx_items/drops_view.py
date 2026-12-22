"""Edit SQLite loot for individual monsters and .svmap spawn groups."""

from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from .appmessage import appmessage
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
        raise ValueError(appmessage("the_sqlite_database_is_missing_0", f'{DROPS}'))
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
            problems.append(appmessage("drops_view_monster_preview_0", error))
        try:
            items = Catalog.open(find_child(find_child(client, "Item"), "Item.SData"))
            icons = {item_id: (item.family, int(items.value(item, FIELDS_BY_NAME["Icon"])))
                     for item_id, item in items.items.items()}
        except (OSError, ValueError) as error:
            problems.append(appmessage("starter_items_view_item_icons_0", error))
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
        self.setWindowTitle(appmessage("drops_editor_2"))
        self.resize(1110, 650)

        page = QWidget()
        layout = QVBoxLayout(page)
        path_row = QHBoxLayout()
        self.source = QLabel(appmessage("select_a_gx_sqlite_database_to_edit_drops"))
        self.source.setTextFormat(Qt.TextFormat.PlainText)
        path_row.addWidget(self.source, 1)
        self.reload_button = QPushButton(appmessage("reload_2"))
        self.reload_button.clicked.connect(lambda: self.open(reload=True))
        path_row.addWidget(self.reload_button)
        self.save_button = QPushButton(appmessage("save_sqlite_drops"))
        self.save_button.clicked.connect(self.save)
        path_row.addWidget(self.save_button)
        layout.addLayout(path_row)

        columns = QHBoxLayout()
        left = QVBoxLayout()
        columns.addLayout(left, 3)
        self.maps = QComboBox()
        self.maps.setAccessibleName(appmessage("server_map"))
        self.maps.currentIndexChanged.connect(self.change_map)
        left.addWidget(self.maps)
        self.areas = QComboBox()
        self.areas.setAccessibleName(appmessage("spawn_area"))
        self.areas.currentIndexChanged.connect(self.refresh_list)
        left.addWidget(self.areas)
        self.search = QLineEdit(placeholderText=appmessage("find_mobid_or_name"), clearButtonEnabled=True)
        self.search.textChanged.connect(self.refresh_list)
        left.addWidget(self.search)
        self.mobs = QListWidget()
        self.mobs.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.mobs.itemSelectionChanged.connect(self.selection_changed)
        self.mobs.currentItemChanged.connect(self.refresh_preview)
        left.addWidget(self.mobs, 1)
        select_all = QPushButton(appmessage("select_visible"))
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
        self.info = QLabel(appmessage("drops_belong_to_a_mobid_and_apply_everywhere_that"))
        self.info.setWordWrap(True)
        preview_col.addWidget(self.info)

        self.panel = DropPanel(page, None, False, {}, icon_for=self.item_icon)
        self.panel.grade_items.verticalHeader().setDefaultSectionSize(27)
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
            QMessageBox.warning(self.studio, appmessage("drops_editor_2"), appmessage("select_a_connected_gx_sqlite_database_first"))
            return
        database, client, server = connection.path, self.studio.client_data, self.studio.server_data
        if not reload and (database, client, server) == (self.database, self.client, self.server):
            self.studio.show_editor(self)
            return
        if self.changed() and QMessageBox.question(
            self, appmessage("unsaved_drops"), appmessage("discard_the_staged_drop_edits_and_reload"),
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

        self.studio.run_task(appmessage("loading_sqlite_drops"), lambda: load_sources(database, client), loaded)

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
        self.source.setText(appmessage("select_a_gx_sqlite_database_to_edit_drops"))
        self.fill_maps()

    def fill_maps(self):
        folder = find_child(self.server, "maps") if self.server else None
        paths = [p for p in folder.iterdir() if p.is_file() and p.suffix.casefold() == ".svmap"] if folder and folder.is_dir() else []
        paths.sort(key=lambda p: (not p.stem.isdecimal(), int(p.stem) if p.stem.isdecimal() else p.stem.casefold()))
        with QSignalBlocker(self.maps):
            self.maps.clear()
            self.maps.addItem(appmessage("all_sqlite_monsters"), None)
            for path in paths:
                self.maps.addItem(appmessage("map_0", f'{path.stem}'), path)
        self.show_groups(None, ())

    def change_map(self, *_):
        path = self.maps.currentData()
        if path is None:
            self.show_groups(None, ())
            return
        # Clear the prior list immediately so it cannot be edited under a new map label.
        self.show_groups(path, ())
        self.studio.run_task(appmessage("reading_0", f'{path.name}'), lambda: spawn_groups(ServerMap.open(path)),
                             lambda groups: self.show_groups(path, groups))

    def show_groups(self, path, groups):
        self.map_path, self.groups = path, groups
        with QSignalBlocker(self.areas):
            self.areas.clear()
            self.areas.addItem(appmessage("all_spawn_areas"), None)
            for index, ids in groups:
                self.areas.addItem(appmessage("area_0_1_monster_types", f'{index}', f'{len(ids)}'), ids)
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
        self.selection.setText(appmessage("0_selected_1_visible", f'{len(mobs)}', f'{self.mobs.count()}'))
        self.refresh_preview()
        self.update_actions()

    def refresh_preview(self, *_):
        selected = self.mobs.selectedItems()
        item = self.mobs.currentItem()
        if item not in selected:
            item = selected[0] if selected else None
        self.preview_name.setText(item.text() if item is not None else appmessage("monster_preview"))
        mob = item.data(USER) if item is not None else -1
        if self.previewed_mob == mob:
            return
        self.previewed_mob = mob
        look = self.monsters.row(mob) if self.monsters is not None and 0 <= mob < len(self.monsters.records) else {}
        model = look.get("Model", -1)
        record = self.models[model] if 0 <= model < len(self.models) else None
        self.preview.set_record(record, "monster.MON", reset_angle=True, action=NO_EFFECTS)
        if record is None and mob >= 0:
            self.preview.missing.setText(appmessage("client_model_unavailable_for_this_mobid"))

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
        self.statusBar().showMessage(appmessage("0_staged_slots_across_1_monsters", f'{sum(map(len, self.edits.values()))}', f'{len(self.edits)}'))

    def save(self):
        if not self.can_write() or not self.changed() or self.studio.task is not None:
            return
        count = sum(map(len, self.edits.values()))
        if QMessageBox.question(self, appmessage("save_sqlite_drops"),
                                appmessage("save_0_drop_slots_across_1_monsters_to_sqlite", f'{count}', f'{len(self.edits)}'),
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
            self.statusBar().showMessage(appmessage("sqlite_drops_saved_backup_0", f'{backup}'))

        self.studio.run_task(appmessage("saving_sqlite_drops"),
                             lambda: save_mobs(path, rows, {}, backups, drop_baseline=baseline, drop_edits=edits),
                             saved)
