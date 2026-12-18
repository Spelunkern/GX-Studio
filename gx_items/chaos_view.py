"""GX Studio editor for Chaotic Square recipes (server only)."""

from dataclasses import replace

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QSpinBox, QSplitter, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from .chaos import CELLS, FILE_NAME, SQUARE_EFFECT, Recipe, encode, parse, read, save
from .gx_connection import read_catalog
from .item_view import find_child
from .pickers import ItemEntry, ItemPicker


def item_index(database):
    """Item id to (name, effect)."""
    if database is None:
        return {}
    return {identity: (str(item.get("ItemName") or "").strip(), int(item.get("Special") or 0))
            for identity, item in read_catalog(database).items()}


class ChaoticSquareWindow(QMainWindow):
    def __init__(self, studio):
        super().__init__(studio, Qt.WindowType.Window)
        self.studio = studio
        self.path = self.before = None
        self.recipes, self.saved, self.items = (), (), {}
        self.setWindowTitle("Chaotic Squares")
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
        self.product.clicked.connect(self.pick_product)
        self.count = QSpinBox()
        self.count.setRange(1, 255)
        self.rate = QSpinBox()
        self.rate.setRange(1, 100)
        self.rate.setSuffix(" %")
        self.count.valueChanged.connect(lambda value: self.change(count=value))
        self.rate.valueChanged.connect(lambda value: self.change(rate=value))
        fields.addRow("Chaotic Square", self.square)
        fields.addRow("Product", self.product)
        fields.addRow("Quantity", self.count)
        fields.addRow("Success rate", self.rate)
        form.addLayout(fields)
        form.addWidget(QLabel(f"Material cells (up to {CELLS}), filled left to right, top to bottom, around the product."))
        self.materials = QTableWidget(0, 2)
        self.materials.setHorizontalHeaderLabels(["Material", "Quantity"])
        self.materials.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.materials.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.materials.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.materials.itemSelectionChanged.connect(self.update_actions)
        form.addWidget(self.materials, 1)
        row = QHBoxLayout()
        self.add_cell_button = QPushButton("Add cell…")
        self.fill_button = QPushButton("Repeat cell")
        self.change_cell_button = QPushButton("Change item…")
        self.cell_count_button = QPushButton("Set quantity…")
        self.remove_cell_button = QPushButton("Remove cell")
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
        self.reload_button = QPushButton("Reload")
        self.save_button = QPushButton("Save server")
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
            QMessageBox.warning(self.studio, "Chaotic Squares", "Select Server Data.")
            return
        connection = self.studio.connection
        database = connection.path if connection.connected else None
        if not reload and self.path == path and self.changed():
            self.studio.show_editor(self)
            return
        if reload and self.changed() and QMessageBox.question(
            self, "Unsaved recipes", "Discard staged edits and load the file?",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Discard:
            return

        def load():
            before = read(path)
            return before, parse(before or b""), item_index(database)

        def loaded(result):
            self.before, recipes, self.items = result
            self.path, self.recipes, self.saved = path, recipes, recipes
            note = "" if self.items else "\nConnect the database to name and add items."
            self.source.setText(f"Server: {path}\nThe client receives the recipes from GX World. A square's window "
                                f"art is its Variant field in Items.{note}")
            self.refresh()
            self.studio.show_editor(self)

        self.studio.run_task("Loading Chaotic Squares…", load, loaded)

    # --- selection -----------------------------------------------------
    def recipe(self):
        row = self.recipe_list.currentRow()
        return self.recipes[row] if 0 <= row < len(self.recipes) else None

    def name(self, identity):
        name = self.items.get(identity, ("Unknown item", 0))[0]
        return f"{identity // 1000}-{identity % 1000}  {name}"

    def title(self, recipe):
        square = self.items.get(recipe.square, (str(recipe.square), 0))[0]
        product = self.items.get(recipe.product, ("Unknown item", 0))[0]
        return f"{product}  · {recipe.rate}%  · {square}"

    def refresh(self, row=None):
        row = self.recipe_list.currentRow() if row is None else row
        with QSignalBlocker(self.recipe_list):
            self.recipe_list.clear()
            self.recipe_list.addItems([self.title(recipe) for recipe in self.recipes])
            if self.recipes:
                self.recipe_list.setCurrentRow(max(0, min(row, len(self.recipes) - 1)))
        self.show_recipe()

    def show_recipe(self, cell=None):
        recipe = self.recipe()
        cell = self.materials.currentRow() if cell is None else cell
        with QSignalBlocker(self.count), QSignalBlocker(self.rate), QSignalBlocker(self.materials):
            self.square.setText(self.name(recipe.square) if recipe else "")
            self.product.setText(self.name(recipe.product) if recipe else "")
            self.count.setValue(recipe.count if recipe else 1)
            self.rate.setValue(recipe.rate if recipe else 80)
            materials = recipe.materials if recipe else ()
            self.materials.setRowCount(len(materials))
            for row, (identity, count) in enumerate(materials):
                self.materials.setItem(row, 0, QTableWidgetItem(self.name(identity)))
                self.materials.setItem(row, 1, QTableWidgetItem(str(count)))
            if materials:
                self.materials.selectRow(max(0, min(cell, len(materials) - 1)))
        self.update_actions()

    def update_actions(self):
        ready = self.path is not None and self.studio.task is None and self.path == self.configured_path()
        recipe = ready and self.recipe() is not None
        named = bool(self.items)
        position = self.recipe_list.currentRow()
        cells = len(self.recipe().materials) if recipe else 0
        row = self.materials.currentRow()
        selected = recipe and 0 <= row < cells
        for button, enabled in (
            (self.add_button, ready and named),
            (self.duplicate_button, recipe), (self.remove_button, recipe),
            (self.up_button, recipe and position > 0),
            (self.down_button, recipe and position < len(self.recipes) - 1),
            (self.add_cell_button, recipe and named and cells < CELLS), (self.fill_button, selected and cells < CELLS),
            (self.change_cell_button, selected and named), (self.cell_count_button, selected),
            (self.remove_cell_button, selected and cells > 1), (self.reload_button, self.studio.task is None),
            (self.save_button, ready and self.changed()),
        ):
            button.setEnabled(bool(enabled))
        self.detail.setEnabled(bool(recipe))

    # --- editing -------------------------------------------------------
    def pick(self, current=0, allowed=None):
        entries = [ItemEntry(identity, name or "Unnamed item") for identity, (name, _) in sorted(self.items.items())
                   if allowed is None or identity in allowed]
        dialog = ItemPicker(self, entries, current)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_id:
            return dialog.selected_id

    def square_items(self):
        return {identity for identity, (_, effect) in self.items.items() if effect == SQUARE_EFFECT}

    def set_recipes(self, recipes, row):
        self.recipes = tuple(recipes)
        self.refresh(row)

    def change(self, cell=None, **values):
        if (recipe := self.recipe()) is None:
            return
        row = self.recipe_list.currentRow()
        changed = replace(recipe, **values)
        self.recipes = (*self.recipes[:row], changed, *self.recipes[row + 1:])
        self.recipe_list.item(row).setText(self.title(changed))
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
        recipes, row = list(self.recipes), self.recipe_list.currentRow()
        recipes.insert(row + 1, recipes[row])
        self.set_recipes(recipes, row + 1)

    def remove_recipe(self):
        recipes, row = list(self.recipes), self.recipe_list.currentRow()
        del recipes[row]
        self.set_recipes(recipes, row)

    def move_recipe(self, step):
        recipes, row = list(self.recipes), self.recipe_list.currentRow()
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
        count, ok = QInputDialog.getInt(self, "Quantity", "Items this cell takes", current, 1, 255)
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
            self.recipes = self.saved = parse(raw)
            self.refresh()
            self.statusBar().showMessage(f"Saved. Restart GX World to apply. Backup {backup}")

        self.studio.run_task("Saving Chaotic Squares…", write, saved)
