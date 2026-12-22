"""One editor window for the status, experience and class-progression tables."""

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGridLayout, QSpinBox, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from .appmessage import appmessage, display_message
from . import defs_tables as dt


class DefsTableWindow(QMainWindow):
    def __init__(self, studio, spec):
        super().__init__(studio, Qt.WindowType.Window)
        self.studio, self.spec = studio, spec
        self.database = None
        self.baseline, self.rows = [], []
        self.skip = len(spec.hidden)
        self.setWindowTitle(display_message(spec.title))
        self.resize(900 if len(spec.columns) < 8 else 1280, 640)
        page = QWidget()
        layout = QVBoxLayout(page)
        top = QHBoxLayout()
        self.source = QLabel(appmessage("select_a_gx_sqlite_database_to_edit_0", display_message(spec.title).lower()))
        self.source.setTextFormat(Qt.TextFormat.PlainText)
        top.addWidget(self.source, 1)
        self.filter = QComboBox()
        if spec.group:
            self.filter.addItems([display_message(name) for name in spec.group_names])
            self.filter.currentIndexChanged.connect(self.fill)
            top.addWidget(self.filter)
        else:
            self.filter.hide()
        self.reload_button = QPushButton(appmessage("reload_2"), clicked=lambda: self.open(reload=True))
        self.save_button = QPushButton(appmessage("save_0", display_message(spec.title)), clicked=self.save)
        top.addWidget(self.reload_button)
        top.addWidget(self.save_button)
        layout.addLayout(top)
        note = QLabel(display_message(spec.info))
        note.setWordWrap(True)
        layout.addWidget(note)
        self.table = QTableWidget(0, len(spec.columns))
        self.table.setHorizontalHeaderLabels([display_message(c.label) for c in spec.columns])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().hide()
        self.table.itemChanged.connect(self.edited)
        layout.addWidget(self.table, 1)
        buttons = QHBoxLayout()
        self.add_button = QPushButton(appmessage("add_level"), clicked=self.add)
        self.remove_button = QPushButton(appmessage("remove_last_level"), clicked=self.remove)
        if spec.grows:
            buttons.addWidget(self.add_button)
            buttons.addWidget(self.remove_button)
        else:
            self.add_button.hide()
            self.remove_button.hide()
        self.formula_button = QPushButton(appmessage("per_level_formula"), clicked=self.formula)
        if spec is dt.STATUS:
            buttons.addWidget(self.formula_button)
        else:
            self.formula_button.hide()
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self.setCentralWidget(page)
        self.shown = []  # row index behind each table line

    # --- state ---

    def changed(self):
        return self.rows != self.baseline

    def can_write(self):
        c = self.studio.connection
        return self.database is not None and c.connected and c.editable and c.path == self.database

    def group_value(self):
        return self.filter.currentIndex() if self.spec.group else None

    def group_of(self, row):
        return row[self.skip + self.spec.index(self.spec.group)] if self.spec.group else None

    def update_actions(self):
        ready = self.studio.task is None
        writable = ready and self.can_write()
        self.reload_button.setEnabled(ready)
        self.save_button.setEnabled(writable and self.changed())
        self.table.setEnabled(ready and self.database is not None)
        self.formula_button.setEnabled(writable and bool(self.rows))
        self.add_button.setEnabled(writable and bool(self.shown or self.spec.group))
        self.remove_button.setEnabled(writable and bool(self.shown))

    # --- loading ---

    def open(self, *, reload=False):
        studio, spec = self.studio, self.spec
        if studio.task is not None:
            return
        if not studio.connection.connected:
            QMessageBox.warning(studio, display_message(spec.title), appmessage("select_a_connected_gx_sqlite_database_first"))
            return
        database = studio.connection.path
        if not reload and database == self.database:
            studio.show_editor(self)
            return
        if self.changed() and QMessageBox.question(
            self, appmessage("unsaved_0", display_message(spec.title)), appmessage("discard_the_staged_0_edits_and_reload", display_message(spec.title).lower()),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Discard:
            return

        def loaded(rows):
            if studio.connection.path != database:
                return
            self.database, self.baseline, self.rows = database, rows, list(rows)
            self.source.setText(str(database))
            self.fill()
            studio.show_editor(self)

        studio.run_task(appmessage("loading_0", display_message(spec.title).lower()), lambda: dt.read_rows(database, spec), loaded)

    def clear(self):
        self.close()
        self.database, self.baseline, self.rows, self.shown = None, [], [], []
        self.source.setText(appmessage("select_a_gx_sqlite_database_to_edit_0", display_message(self.spec.title).lower()))
        self.fill()

    # --- table ---

    def fill(self, *_):
        spec, group = self.spec, self.group_value()
        self.shown = [i for i, r in enumerate(self.rows) if group is None or self.group_of(r) == group]
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(self.shown))
            for line, index in enumerate(self.shown):
                for col, (column, value) in enumerate(zip(spec.columns, self.rows[index][self.skip:])):
                    text = column.names[value] if column.key and column.names and value < len(column.names) else str(value)
                    cell = QTableWidgetItem(text)
                    cell.setData(Qt.ItemDataRole.UserRole, value)
                    flags = cell.flags()
                    cell.setFlags(flags & ~Qt.ItemFlag.ItemIsEditable if column.key else flags | Qt.ItemFlag.ItemIsEditable)
                    if column.key:
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    else:
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    self.table.setItem(line, col, cell)
        self.table.resizeColumnsToContents()
        self.update_actions()

    def edited(self, cell):
        spec, line, col = self.spec, cell.row(), cell.column()
        index, column = self.shown[line], spec.columns[col]
        old = self.rows[index][self.skip + col]
        try:
            value = int(cell.text().strip().replace(",", "").replace(" ", ""))
            if not column.low <= value <= column.high:
                raise ValueError
        except ValueError:
            self.statusBar().showMessage(appmessage("0_must_be_a_whole_number_from_1_to", display_message(column.label), f'{column.low:,}', f'{column.high:,}'))
            value = old
        row = list(self.rows[index])
        row[self.skip + col] = value
        self.rows[index] = tuple(row)
        with QSignalBlocker(self.table):
            cell.setText(str(value))
            cell.setData(Qt.ItemDataRole.UserRole, value)
        self.update_actions()

    def formula(self):
        """Fill HP, SP and/or MP of every level as start + step x (level - 1)."""
        group = self.group_value()
        sample = next((r for r in self.rows if self.group_of(r) == group and r[1] == 1), None)
        dialog = QDialog(self)
        dialog.setWindowTitle(appmessage("per_level_formula_2"))
        grid = QGridLayout(dialog)
        grid.addWidget(QLabel(appmessage("stat")), 0, 0)
        grid.addWidget(QLabel(appmessage("level_1_value")), 0, 1)
        grid.addWidget(QLabel(appmessage("added_per_level")), 0, 2)
        controls = {}
        for line, (name, column) in enumerate((("HP", 3), ("SP", 4), ("MP", 5)), 1):
            use = QCheckBox(name)
            start, step = QSpinBox(), QSpinBox()
            start.setRange(0, 2**31 - 1)
            step.setRange(-1_000_000, 1_000_000)
            start.setValue(sample[column] if sample else 0)
            step.setValue(100)
            for control in (start, step):
                control.setEnabled(False)
                use.toggled.connect(control.setEnabled)
            grid.addWidget(use, line, 0)
            grid.addWidget(start, line, 1)
            grid.addWidget(step, line, 2)
            controls[name] = (use, start, step)
        scope = QComboBox()
        scope.addItems((appmessage("only_0", f'{dt.JOBS[group]}'), appmessage("all_classes")))
        grid.addWidget(QLabel(appmessage("apply_to")), 4, 0)
        grid.addWidget(scope, 4, 1, 1, 2)
        hint = QLabel(appmessage("value_level_1_value_added_per_level_level_1"))
        hint.setWordWrap(True)
        grid.addWidget(hint, 5, 0, 1, 3)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        grid.addWidget(buttons, 6, 0, 1, 3)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        rules = {name: (start.value(), step.value()) for name, (use, start, step) in controls.items() if use.isChecked()}
        if not rules:
            return
        jobs = set(range(len(dt.JOBS))) if scope.currentIndex() == 1 else {group}
        try:
            self.rows = dt.apply_per_level(self.rows, jobs, rules)
        except ValueError as error:
            QMessageBox.warning(self, display_message(self.spec.title), str(error))
            return
        self.fill()

    def add(self):
        spec, group = self.spec, self.group_value()
        pool = [r for r in self.rows if group is None or self.group_of(r) == group]
        last = pool[-1] if pool else None
        if spec is dt.EXP:
            row = (len(self.rows) + 1, last[1] if last else 1)
        else:
            level = max((r[1] for r in pool), default=0) + 1
            values = last[3:] if last else (1, 1, 1)
            if level > 65535:
                return
            row = (0, level, group, *values)
        self.rows.append(row)
        self.fill()
        self.table.scrollToBottom()

    def remove(self):
        if not self.shown:
            return
        index = self.shown[-1] if self.spec is not dt.STATUS else max(
            self.shown, key=lambda i: self.rows[i][1])
        if self.spec is dt.EXP and len(self.rows) <= 1:
            return
        del self.rows[index]
        self.fill()

    def save(self):
        spec = self.spec
        if not self.can_write() or not self.changed() or self.studio.task is not None:
            return
        try:
            dt.check_rows(spec, self.rows)
        except ValueError as error:
            QMessageBox.warning(self, display_message(spec.title), str(error))
            return
        if QMessageBox.question(self, appmessage("save_0", display_message(spec.title)), appmessage("save_0_to_sqlite", display_message(spec.title).lower()),
                                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
                                QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Save:
            return
        path, baseline, edited, backups = self.database, list(self.baseline), list(self.rows), self.studio.backup_folder()

        def saved(result):
            folder, rows = result
            self.baseline, self.rows = rows, list(rows)
            self.fill()
            self.statusBar().showMessage(appmessage("0_saved_backup_1", display_message(spec.title), f'{folder}'))

        self.studio.run_task(appmessage("saving_0", display_message(spec.title).lower()), lambda: dt.save_rows(path, spec, baseline, edited, backups), saved)
