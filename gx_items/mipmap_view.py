from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QMessageBox, QProgressDialog, QPushButton,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from . import mipmaps


class MipmapDialog(QDialog):
    """Lists model and scenery textures with an incomplete mip chain and fixes the checked ones."""

    def __init__(self, parent, data: Path, backups: Path):
        super().__init__(parent)
        self.data, self.backups, self.fixed = data, backups, []
        self.setWindowTitle("Texture Mipmaps")
        self.resize(760, 520)
        layout = QVBoxLayout(self)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(("Texture", "Missing levels", "Bytes added"))
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setColumnWidth(0, 440)
        self.tree.itemChanged.connect(self.update_buttons)
        layout.addWidget(self.tree)
        row = QHBoxLayout()
        for text, state in (("Select all", Qt.CheckState.Checked), ("Select none", Qt.CheckState.Unchecked)):
            button = QPushButton(text)
            button.clicked.connect(lambda _=False, state=state: self.select(state))
            row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        buttons = QDialogButtonBox()
        self.rescan_button = buttons.addButton("Rescan", QDialogButtonBox.ButtonRole.ResetRole)
        self.apply_button = buttons.addButton("Fix selected…", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(QDialogButtonBox.StandardButton.Close)
        self.rescan_button.clicked.connect(self.scan)
        self.apply_button.clicked.connect(self.confirm)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.scan()

    def scan(self):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            missing, skipped, checked = mipmaps.scan(self.data)
        finally:
            QApplication.restoreOverrideCursor()
        self.tree.blockSignals(True)
        self.tree.clear()
        for name, levels, added in missing:
            item = QTreeWidgetItem((name, str(levels), f"{added:,}"))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(0, Qt.CheckState.Checked)
            item.setData(0, Qt.ItemDataRole.UserRole, name)
            self.tree.addTopLevelItem(item)
        self.tree.blockSignals(False)
        note = f" {len(skipped)} unsupported file(s) were skipped." if skipped else ""
        self.summary.setText(f"Checked {checked} textures: {len(missing)} lack part of their mip chain.{note}\n"
                             "Missing levels are generated like the GX client tool, in each texture's own format.")
        self.update_buttons()

    def selected(self):
        return [item.data(0, Qt.ItemDataRole.UserRole) for item in map(self.tree.topLevelItem, range(self.tree.topLevelItemCount()))
                if item.checkState(0) == Qt.CheckState.Checked]

    def select(self, state):
        for index in range(self.tree.topLevelItemCount()):
            self.tree.topLevelItem(index).setCheckState(0, state)

    def update_buttons(self, *_):
        count = len(self.selected())
        self.apply_button.setEnabled(count > 0)
        self.apply_button.setText(f"Fix selected ({count})…" if count else "Fix selected…")

    def confirm(self):
        files = self.selected()
        if not files:
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Complete Mipmaps")
        box.setText(f"Complete the mip chain of {len(files)} texture(s)?")
        box.setInformativeText(f"Originals are copied to\n{self.backups}\nbefore any file is replaced.")
        box.setDetailedText("\n".join(files))
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if box.exec() != QMessageBox.StandardButton.Yes:
            return
        progress = QProgressDialog("Generating mipmaps…", None, 0, len(files), self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        done, folder = [], None
        try:
            for index, name in enumerate(files):
                progress.setValue(index)
                QApplication.processEvents()
                folder = mipmaps.apply(self.data, [name], self.backups / "Mipmaps", folder)
                done.append(name)
        except (OSError, ValueError) as error:
            progress.close()
            QMessageBox.warning(self, "Complete Mipmaps", f"Stopped after {len(done)} of {len(files)} file(s):\n{error}")
        else:
            progress.close()
            QMessageBox.information(self, "Complete Mipmaps", f"Completed {len(done)} texture(s).\nBackups: {folder}")
        self.fixed += done
        self.scan()
