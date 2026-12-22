from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QMessageBox, QProgressDialog, QPushButton,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from .appmessage import appmessage
from . import mipmaps


class MipmapDialog(QDialog):
    """Lists model and scenery textures with an incomplete mip chain and fixes the checked ones."""

    def __init__(self, parent, data: Path, backups: Path):
        super().__init__(parent)
        self.data, self.backups, self.fixed = data, backups, []
        self.setWindowTitle(appmessage("texture_mipmaps"))
        self.resize(760, 520)
        layout = QVBoxLayout(self)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels((appmessage("texture"), appmessage("missing_levels"), appmessage("bytes_added")))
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
        self.rescan_button = buttons.addButton(appmessage("rescan"), QDialogButtonBox.ButtonRole.ResetRole)
        self.apply_button = buttons.addButton(appmessage("fix_selected"), QDialogButtonBox.ButtonRole.AcceptRole)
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
        note = appmessage("mipmap_view_0_unsupported_file_s_were_skipped", len(skipped)) if skipped else ""
        self.summary.setText(appmessage("checked_0_textures_1_lack_part_of_their_mip", f'{checked}', f'{len(missing)}', f'{note}'))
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
        self.apply_button.setText(appmessage("fix_selected_0", f'{count}') if count else appmessage("fix_selected"))

    def confirm(self):
        files = self.selected()
        if not files:
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(appmessage("complete_mipmaps"))
        box.setText(appmessage("complete_the_mip_chain_of_0_texture_s", f'{len(files)}'))
        box.setInformativeText(appmessage("originals_are_copied_to_0_before_any_file_is", f'{self.backups}'))
        box.setDetailedText("\n".join(files))
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if box.exec() != QMessageBox.StandardButton.Yes:
            return
        progress = QProgressDialog(appmessage("mipmap_view_generating_mipmaps"), None, 0, len(files), self)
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
            QMessageBox.warning(self, appmessage("complete_mipmaps"), appmessage("stopped_after_0_of_1_file_s_2", f'{len(done)}', f'{len(files)}', f'{error}'))
        else:
            progress.close()
            QMessageBox.information(self, appmessage("complete_mipmaps"), appmessage("completed_0_texture_s_backups_1", f'{len(done)}', f'{folder}'))
        self.fixed += done
        self.scan()
