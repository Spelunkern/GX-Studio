"""GX Studio editor for Chaotic Square recipes (server only)."""

from dataclasses import replace

from PySide6.QtCore import QSignalBlocker, QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QSpinBox, QSplitter, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from .appmessage import appmessage
from .chaos import CELLS, FILE_NAME, SQUARE_EFFECT, Recipe, encode, parse, read, save
from .gx_connection import read_catalog
from .catalog import Catalog
from .fields import FIELDS_BY_NAME
from .item_view import ItemIcons, find_child
from .pickers import ItemEntry, ItemPicker


def item_index(database):
    """Item id to (name, effect)."""
    if database is None:
        return {}
    return {identity: (str(item.get("ItemName") or "").strip(), int(item.get("Special") or 0))
            for identity, item in read_catalog(database).items()}


def icon_codes(client):
    """Item id to (family, icon) from the client's Item.SData."""
    if client is None:
        return {}
    try:
        items = Catalog.open(find_child(find_child(client, "Item"), "Item.SData"))
    except (OSError, ValueError):
        return {}
    return {identity: (item.family, int(items.value(item, FIELDS_BY_NAME["Icon"])))
            for identity, item in items.items.items()}


def grouped(recipes):
    """Recipes of one square together, each group keeping its window order."""
    return tuple(sorted(recipes, key=lambda recipe: recipe.square))


class ChaoticSquareWindow(QMainWindow):
    def __init__(self, studio):
        super().__init__(studio, Qt.WindowType.Window)
        self.studio = studio
        self.path = self.before = None
        self.recipes, self.saved, self.items = (), (), {}
        self.icons, self.icon_codes = None, {}
        self.setWindowTitle(appmessage("chaotic_squares"))
        self.resize(1080, 600)
        page = QWidget()
        layout = QVBoxLayout(page)
        self.source = QLabel()
        self.source.setTextFormat(Qt.TextFormat.PlainText)
        self.source.setWordWrap(True)
        layout.addWidget(self.source)
        columns = QSplitter(Qt.Orientation.Horizontal)

        def column(title, widget, *actions):
            box = QWidget()
            form = QVBoxLayout(box)
            form.setContentsMargins(0, 0, 0, 0)
            form.addWidget(QLabel(title))
            form.addWidget(widget, 1)
            buttons = []
            for index, (label, action) in enumerate(actions):
                if index % 2 == 0:
                    row = QHBoxLayout()
                    form.addLayout(row)
                button = QPushButton(label)
                button.clicked.connect(action)
                row.addWidget(button)
                buttons.append(button)
            columns.addWidget(box)
            return buttons

        self.recipe_list = QListWidget()
        self.recipe_list.setIconSize(QSize(32, 32))
        self.recipe_list.currentRowChanged.connect(lambda *_: self.show_recipe())
        self.add_button, self.duplicate_button, self.remove_button, self.up_button, self.down_button = column(
            "Recipes", self.recipe_list, ("Add recipe…", self.add_recipe), ("Duplicate", self.duplicate),
            ("Remove", self.remove_recipe), ("Move up", lambda: self.move_recipe(-1)),
            ("Move down", lambda: self.move_recipe(1)))

        self.detail = QWidget()
        form = QVBoxLayout(self.detail)
        form.setContentsMargins(0, 0, 0, 0)
        fields = QFormLayout()
        self.square = QPushButton()
        self.square.clicked.connect(self.pick_square)
        self.product = QPushButton()
        self.square.setIconSize(QSize(32, 32))
        self.product.setIconSize(QSize(32, 32))
        self.product.clicked.connect(self.pick_product)
        self.count = QSpinBox()
        self.count.setRange(1, 255)
        self.rate = QSpinBox()
        self.rate.setRange(1, 100)
        self.rate.setSuffix(" %")
        self.count.valueChanged.connect(lambda value: self.change(count=value))
        self.rate.valueChanged.connect(lambda value: self.change(rate=value))
        fields.addRow(appmessage("chaotic_square"), self.square)
        fields.addRow(appmessage("product"), self.product)
        fields.addRow(appmessage("quantity"), self.count)
        fields.addRow(appmessage("success_rate"), self.rate)
        form.addLayout(fields)
        form.addWidget(QLabel(appmessage("material_cells_up_to_0_filled_left_to_right", f'{CELLS}')))
        self.materials = QTableWidget(0, 2)
        self.materials.setIconSize(QSize(32, 32))
        self.materials.verticalHeader().setDefaultSectionSize(36)
        self.materials.setHorizontalHeaderLabels([appmessage("material"), appmessage("quantity")])
        self.materials.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.materials.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.materials.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.materials.itemSelectionChanged.connect(self.update_actions)
        form.addWidget(self.materials, 1)
        row = QHBoxLayout()
        self.add_cell_button = QPushButton(appmessage("add_cell"))
        self.fill_button = QPushButton(appmessage("repeat_cell"))
        self.change_cell_button = QPushButton(appmessage("change_item"))
        self.cell_count_button = QPushButton(appmessage("set_quantity"))
        self.remove_cell_button = QPushButton(appmessage("remove_cell"))
        for button, action in ((self.add_cell_button, self.add_cell), (self.fill_button, self.repeat_cell),
                               (self.change_cell_button, self.change_cell),
                               (self.cell_count_button, self.cell_count), (self.remove_cell_button, self.remove_cell)):
            button.clicked.connect(action)
            row.addWidget(button)
        form.addLayout(row)
        columns.addWidget(self.detail)
        columns.setStretchFactor(1, 1)
        columns.setSizes([420, 660])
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
        return self.path is not None and self.recipes != self.saved

    def configured_path(self):
        server = self.studio.server_data
        return None if server is None else find_child(find_child(server, "game"), FILE_NAME)

    def open(self, *, reload=False):
        if self.studio.task is not None:
            return
        path = self.configured_path()
        if path is None or not path.parent.is_dir():
            QMessageBox.warning(self.studio, appmessage("chaotic_squares"), appmessage("select_server_data_2"))
            return
        connection = self.studio.connection
        database = connection.path if connection.connected else None
        if not reload and self.path == path and self.changed():
            self.studio.show_editor(self)
            return
        if reload and self.changed() and QMessageBox.question(
            self, appmessage("unsaved_recipes"), appmessage("discard_staged_edits_and_load_the_file"),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Discard:
            return

        client = self.studio.client_data

        def load():
            before = read(path)
            return before, parse(before or b""), item_index(database), icon_codes(client)

        def loaded(result):
            self.before, recipes, self.items, self.icon_codes = result
            self.icons = ItemIcons(client) if self.icon_codes else None
            self.path = path
            self.recipes = self.saved = grouped(recipes)
            note = "" if self.items else appmessage("item_boxes_view_connect_the_database_to_name_and_add_items")
            self.source.setText(appmessage("server_0_the_client_receives_the_recipes_from_gx", f'{path}', f'{note}'))
            self.refresh()
            self.studio.show_editor(self)

        self.studio.run_task(appmessage("loading_chaotic_squares"), load, loaded)

    # --- selection -----------------------------------------------------
    def index(self):
        """The selected recipe's position; headers have none."""
        item = self.recipe_list.currentItem()
        return -1 if item is None or item.data(Qt.ItemDataRole.UserRole) is None else item.data(Qt.ItemDataRole.UserRole)

    def recipe(self):
        index = self.index()
        return self.recipes[index] if 0 <= index < len(self.recipes) else None

    def pixmap(self, identity):
        if self.icons is not None and identity in self.icon_codes:
            return self.icons.pixmap(*self.icon_codes[identity])
        return QPixmap()

    def name(self, identity):
        name = self.items.get(identity, ("Unknown item", 0))[0]
        return f"{identity // 1000}-{identity % 1000}  {name}"

    def title(self, recipe):
        product = self.items.get(recipe.product, ("Unknown item", 0))[0]
        return f"{product}  · {recipe.rate}%"

    def refresh(self, index=None):
        index = max(0, self.index() if index is None else index)
        with QSignalBlocker(self.recipe_list):
            self.recipe_list.clear()
            square = None
            for position, recipe in enumerate(self.recipes):
                if recipe.square != square:
                    square = recipe.square
                    header = QListWidgetItem(QIcon(self.pixmap(square)), self.name(square))
                    header.setFlags(Qt.ItemFlag.ItemIsEnabled)
                    font = header.font()
                    font.setBold(True)
                    header.setFont(font)
                    self.recipe_list.addItem(header)
                item = QListWidgetItem(QIcon(self.pixmap(recipe.product)), self.title(recipe))
                item.setData(Qt.ItemDataRole.UserRole, position)
                self.recipe_list.addItem(item)
                if position == min(index, len(self.recipes) - 1):
                    self.recipe_list.setCurrentItem(item)
        self.show_recipe()

    def show_recipe(self, cell=None):
        recipe = self.recipe()
        cell = self.materials.currentRow() if cell is None else cell
        with QSignalBlocker(self.count), QSignalBlocker(self.rate), QSignalBlocker(self.materials):
            self.square.setText(self.name(recipe.square) if recipe else "")
            self.product.setText(self.name(recipe.product) if recipe else "")
            self.square.setIcon(QIcon(self.pixmap(recipe.square) if recipe else QPixmap()))
            self.product.setIcon(QIcon(self.pixmap(recipe.product) if recipe else QPixmap()))
            self.count.setValue(recipe.count if recipe else 1)
            self.rate.setValue(recipe.rate if recipe else 80)
            materials = recipe.materials if recipe else ()
            self.materials.setRowCount(len(materials))
            for row, (identity, count) in enumerate(materials):
                self.materials.setItem(row, 0, QTableWidgetItem(QIcon(self.pixmap(identity)), self.name(identity)))
                self.materials.setItem(row, 1, QTableWidgetItem(str(count)))
            if materials:
                self.materials.selectRow(max(0, min(cell, len(materials) - 1)))
        self.update_actions()

    def update_actions(self):
        ready = self.path is not None and self.studio.task is None and self.path == self.configured_path()
        recipe = ready and self.recipe() is not None
        named = bool(self.items)
        position = self.index()

        def neighbour(step):
            return (recipe and 0 <= position + step < len(self.recipes)
                    and self.recipes[position + step].square == self.recipes[position].square)
        cells = len(self.recipe().materials) if recipe else 0
        row = self.materials.currentRow()
        selected = recipe and 0 <= row < cells
        for button, enabled in (
            (self.add_button, ready and named),
            (self.duplicate_button, recipe), (self.remove_button, recipe),
            (self.up_button, neighbour(-1)), (self.down_button, neighbour(1)),
            (self.add_cell_button, recipe and named and cells < CELLS), (self.fill_button, selected and cells < CELLS),
            (self.change_cell_button, selected and named), (self.cell_count_button, selected),
            (self.remove_cell_button, selected and cells > 1), (self.reload_button, self.studio.task is None),
            (self.save_button, ready and self.changed()),
        ):
            button.setEnabled(bool(enabled))
        self.detail.setEnabled(bool(recipe))

    # --- editing -------------------------------------------------------
    def pick(self, current=0, allowed=None):
        entries = [ItemEntry(identity, name or appmessage("item_boxes_view_unnamed_item")) for identity, (name, _) in sorted(self.items.items())
                   if allowed is None or identity in allowed]
        dialog = ItemPicker(self, entries, current, self.pixmap)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_id:
            return dialog.selected_id

    def square_items(self):
        return {identity for identity, (_, effect) in self.items.items() if effect == SQUARE_EFFECT}

    def set_recipes(self, recipes, index):
        """Store the recipes grouped and keep the one at index selected."""
        chosen = recipes[min(index, len(recipes) - 1)] if recipes else None
        self.recipes = grouped(recipes)
        self.refresh(next((i for i, recipe in enumerate(self.recipes) if recipe is chosen), 0))

    def change(self, cell=None, **values):
        if (recipe := self.recipe()) is None:
            return
        index = self.index()
        changed = replace(recipe, **values)
        recipes = (*self.recipes[:index], changed, *self.recipes[index + 1:])
        if changed.square != recipe.square:
            self.set_recipes(recipes, index)
            return
        self.recipes = recipes
        self.recipe_list.currentItem().setText(self.title(changed))
        self.recipe_list.currentItem().setIcon(QIcon(self.pixmap(changed.product)))
        self.show_recipe(cell)

    def add_recipe(self):
        squares = self.square_items()
        current = self.recipe()
        if not (square := self.pick(current.square if current else 0, squares)):
            return
        if (product := self.pick()) and (material := self.pick()):
            recipe = Recipe(square, product=product, materials=((material, 1),))
            self.set_recipes((*self.recipes, recipe), len(self.recipes))

    def duplicate(self):
        recipes, row = list(self.recipes), self.index()
        recipes.insert(row + 1, replace(recipes[row]))  # its own object, so the copy gets selected
        self.set_recipes(recipes, row + 1)

    def remove_recipe(self):
        recipes, row = list(self.recipes), self.index()
        del recipes[row]
        self.set_recipes(recipes, row)

    def move_recipe(self, step):
        recipes, row = list(self.recipes), self.index()
        recipes[row], recipes[row + step] = recipes[row + step], recipes[row]
        self.set_recipes(recipes, row + step)

    def pick_square(self):
        if (recipe := self.recipe()) and self.items and (
                identity := self.pick(recipe.square, self.square_items())):
            self.change(square=identity)

    def pick_product(self):
        if (recipe := self.recipe()) and self.items and (identity := self.pick(recipe.product)):
            self.change(product=identity)

    def add_cell(self):
        if identity := self.pick():
            materials = (*self.recipe().materials, (identity, 1))
            self.change(len(materials) - 1, materials=materials)

    def edit_cell(self, function):
        materials, row = list(self.recipe().materials), self.materials.currentRow()
        row = function(materials, row)
        self.change(row, materials=tuple(materials))

    def repeat_cell(self):
        def repeat(materials, row):
            materials.insert(row + 1, materials[row])
            return row + 1
        self.edit_cell(repeat)

    def change_cell(self):
        current = self.recipe().materials[self.materials.currentRow()][0]
        if identity := self.pick(current):
            def put(materials, row):
                materials[row] = (identity, materials[row][1])
                return row
            self.edit_cell(put)

    def cell_count(self):
        current = self.recipe().materials[self.materials.currentRow()][1]
        count, ok = QInputDialog.getInt(self, appmessage("quantity"), appmessage("items_this_cell_takes"), current, 1, 255)
        if ok:
            def put(materials, row):
                materials[row] = (materials[row][0], count)
                return row
            self.edit_cell(put)

    def remove_cell(self):
        def drop(materials, row):
            del materials[row]
            return row
        self.edit_cell(drop)

    def save(self):
        if not self.save_button.isEnabled():
            return
        path, before, recipes = self.path, self.before, self.recipes
        backups = self.studio.backup_folder()

        def write():
            raw = encode(recipes)
            return raw, save(path, before, raw, backups)

        def saved(result):
            raw, backup = result
            self.before = raw
            self.recipes = self.saved = grouped(parse(raw))
            self.refresh()
            self.statusBar().showMessage(appmessage("saved_restart_gx_world_to_apply_backup_0", f'{backup}'))

        self.studio.run_task(appmessage("saving_chaotic_squares"), write, saved)
