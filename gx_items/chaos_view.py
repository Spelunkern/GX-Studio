"""GX Studio editor for Chaotic Square recipes (server only)."""

from dataclasses import replace

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QSpinBox, QSplitter, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from .chaos import CELLS, FILE_NAME, MAX_RECIPES, SQUARE_EFFECT, Recipe, encode, parse, read, save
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
        self.squares, self.saved, self.items = {}, {}, {}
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

        self.square_list = QListWidget()
        self.square_list.currentItemChanged.connect(lambda *_: self.show_recipes())
        self.add_square_button, self.remove_square_button, self.copy_button = column(
            "Squares", self.square_list, ("Add square…", self.add_square), ("Remove square", self.remove_square),
            ("Copy recipes to…", self.copy_recipes))
        self.recipe_list = QListWidget()
        self.recipe_list.currentRowChanged.connect(lambda *_: self.show_recipe())
        self.add_button, self.duplicate_button, self.remove_button, self.up_button, self.down_button = column(
            "Recipes, in window order", self.recipe_list, ("Add recipe…", self.add_recipe),
            ("Duplicate", self.duplicate), ("Remove", self.remove_recipe), ("Move up", lambda: self.move_recipe(-1)),
            ("Move down", lambda: self.move_recipe(1)))

        self.detail = QWidget()
        form = QVBoxLayout(self.detail)
        form.setContentsMargins(0, 0, 0, 0)
        fields = QFormLayout()
        self.product = QPushButton()
        self.product.clicked.connect(self.pick_product)
        self.count = QSpinBox()
        self.count.setRange(1, 255)
        self.rate = QSpinBox()
        self.rate.setRange(1, 100)
        self.rate.setSuffix(" %")
        self.count.valueChanged.connect(lambda value: self.change(count=value))
        self.rate.valueChanged.connect(lambda value: self.change(rate=value))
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
        columns.setStretchFactor(2, 1)
        columns.setSizes([250, 250, 580])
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
        return self.path is not None and self.squares != self.saved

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
            self.before, squares, self.items = result
            self.path, self.squares, self.saved = path, squares, dict(squares)
            note = "" if self.items else "\nConnect the database to name and add items."
            self.source.setText(f"Server: {path}\nThe client receives the recipes from GX World. A square's window "
                                f"art is its Variant field in Items.{note}")
            self.refresh()
            self.studio.show_editor(self)

        self.studio.run_task("Loading Chaotic Squares…", load, loaded)

    # --- selection -----------------------------------------------------
    def square(self):
        if item := self.square_list.currentItem():
            return item.data(Qt.ItemDataRole.UserRole)

    def recipe(self):
        recipes = self.squares.get(self.square(), ())
        row = self.recipe_list.currentRow()
        return recipes[row] if 0 <= row < len(recipes) else None

    def name(self, identity):
        name = self.items.get(identity, ("Unknown item", 0))[0]
        return f"{identity // 1000}-{identity % 1000}  {name}"

    def refresh(self, square=None, row=None):
        square = square or self.square()
        row = self.recipe_list.currentRow() if row is None else row
        with QSignalBlocker(self.square_list):
            self.square_list.clear()
            for identity in sorted(self.squares):
                item = QListWidgetItem(f"{self.name(identity)}  · {len(self.squares[identity])}")
                item.setData(Qt.ItemDataRole.UserRole, identity)
                self.square_list.addItem(item)
                if identity == square:
                    self.square_list.setCurrentItem(item)
            if self.square_list.currentItem() is None:
                self.square_list.setCurrentRow(0)
        self.show_recipes(row)

    def show_recipes(self, row=0):
        with QSignalBlocker(self.recipe_list):
            self.recipe_list.clear()
            for recipe in self.squares.get(self.square(), ()):
                self.recipe_list.addItem(f"{self.name(recipe.product)}  · {recipe.rate}%")
            if self.recipe_list.count():
                self.recipe_list.setCurrentRow(max(0, min(row or 0, self.recipe_list.count() - 1)))
        self.show_recipe()

    def show_recipe(self, cell=None):
        recipe = self.recipe()
        cell = self.materials.currentRow() if cell is None else cell
        with QSignalBlocker(self.count), QSignalBlocker(self.rate), QSignalBlocker(self.materials):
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
        square = ready and self.square() is not None
        recipe = square and self.recipe() is not None
        named = bool(self.items)
        amount = len(self.squares.get(self.square(), ())) if square else 0
        cells = len(self.recipe().materials) if recipe else 0
        row = self.materials.currentRow()
        selected = recipe and 0 <= row < cells
        for button, enabled in (
            (self.add_square_button, ready and named), (self.remove_square_button, square),
            (self.copy_button, square and len(self.squares) + named > 0),
            (self.add_button, square and named and amount < MAX_RECIPES),
            (self.duplicate_button, recipe and amount < MAX_RECIPES), (self.remove_button, recipe and amount > 1),
            (self.up_button, recipe and self.recipe_list.currentRow() > 0),
            (self.down_button, recipe and self.recipe_list.currentRow() < amount - 1),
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
        self.squares[self.square()] = tuple(recipes)
        self.refresh(row=row)

    def change(self, cell=None, **values):
        recipe = self.recipe()
        if recipe is None:
            return
        row = self.recipe_list.currentRow()
        recipes = list(self.squares[self.square()])
        recipes[row] = replace(recipe, **values)
        self.squares[self.square()] = tuple(recipes)
        self.recipe_list.item(row).setText(f"{self.name(recipes[row].product)}  · {recipes[row].rate}%")
        self.show_recipe(cell)

    def add_square(self):
        identity = self.pick(allowed=self.square_items() - set(self.squares))
        if identity and (first := self.first_recipe()):
            self.squares[identity] = (first,)
            self.refresh(identity, 0)

    def remove_square(self):
        square = self.square()
        if square is not None and QMessageBox.question(
                self, "Remove square", f"Remove every recipe of {self.name(square)}?"
        ) == QMessageBox.StandardButton.Yes:
            del self.squares[square]
            self.refresh(row=0)

    def copy_recipes(self):
        source = self.square()
        targets = sorted((set(self.squares) | self.square_items()) - {source})
        if source is None or not targets:
            return
        labels = ["All other squares", *(self.name(identity) for identity in targets)]
        label, ok = QInputDialog.getItem(self, "Copy recipes", "Replace the recipes of", labels, 0, False)
        if ok:
            for identity in targets if label == labels[0] else [targets[labels.index(label) - 1]]:
                self.squares[identity] = self.squares[source]
            self.refresh()

    def first_recipe(self):
        """A recipe from its product and one material."""
        if product := self.pick():
            if material := self.pick():
                return Recipe(product=product, materials=((material, 1),))

    def add_recipe(self):
        if recipe := self.first_recipe():
            recipes = [*self.squares[self.square()], recipe]
            self.set_recipes(recipes, len(recipes) - 1)

    def duplicate(self):
        recipes, row = list(self.squares[self.square()]), self.recipe_list.currentRow()
        recipes.insert(row + 1, recipes[row])
        self.set_recipes(recipes, row + 1)

    def remove_recipe(self):
        recipes, row = list(self.squares[self.square()]), self.recipe_list.currentRow()
        del recipes[row]
        self.set_recipes(recipes, row)

    def move_recipe(self, step):
        recipes, row = list(self.squares[self.square()]), self.recipe_list.currentRow()
        recipes[row], recipes[row + step] = recipes[row + step], recipes[row]
        self.set_recipes(recipes, row + step)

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
        path, before, squares = self.path, self.before, dict(self.squares)
        backups = self.studio.backup_folder()

        def write():
            raw = encode(squares)
            return raw, save(path, before, raw, backups)

        def saved(result):
            raw, backup = result
            self.before = raw
            self.squares = parse(raw)
            self.saved = dict(self.squares)
            self.refresh()
            self.statusBar().showMessage(f"Saved. Restart GX World to apply. Backup {backup}")

        self.studio.run_task("Saving Chaotic Squares…", write, saved)
