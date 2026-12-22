from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from .appmessage import appmessage
from . import utf8_text

PREVIEW_LIMIT = 300


class Utf8Dialog(QDialog):
    """Lists the data files with text outside UTF-8, previews the result and converts the checked ones."""

    def __init__(self, parent, data: Path, backups: Path, server_quest: Path | None = None):
        super().__init__(parent)
        self.data, self.backups, self.server_quest = data, backups, server_quest
        self.files, self.converted = [], []
        self.setWindowTitle(appmessage("convert_text_to_utf_8_2"))
        self.resize(820, 560)
        layout = QVBoxLayout(self)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        row = QHBoxLayout()
        row.addWidget(QLabel(appmessage("original_language")))
        self.language = QComboBox()
        for name, page in utf8_text.LANGUAGES:
            self.language.addItem(name, page)
        self.language.currentIndexChanged.connect(self.update_preview)
        row.addWidget(self.language, 1)
        layout.addLayout(row)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels((appmessage("file_and_converted_text"), appmessage("read_as")))
        self.tree.setUniformRowHeights(True)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.setColumnWidth(1, 170)
        self.tree.itemChanged.connect(self.update_buttons)
        layout.addWidget(self.tree)
        buttons = QDialogButtonBox()
        self.rescan_button = buttons.addButton(appmessage("rescan"), QDialogButtonBox.ButtonRole.ResetRole)
        self.apply_button = buttons.addButton(appmessage("convert_selected"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(QDialogButtonBox.StandardButton.Close)
        self.rescan_button.clicked.connect(self.scan)
        self.apply_button.clicked.connect(self.confirm)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.scan()

    def scan(self):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.files, problems, checked = utf8_text.scan(self.data, self.server_quest)
        finally:
            QApplication.restoreOverrideCursor()
        self.tree.blockSignals(True)
        self.tree.clear()
        for file in self.files:
            node = QTreeWidgetItem(self.tree)
            node.setFlags(node.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            node.setCheckState(0, Qt.CheckState.Checked)
            texts = list(dict.fromkeys(file.legacy()))
            node.setText(0, appmessage("0_1_different_text_s", f'{file.name}', f'{len(texts):,}'))
            for text in texts[:PREVIEW_LIMIT]:
                child = QTreeWidgetItem(node)
                child.setData(0, Qt.ItemDataRole.UserRole, text)
            if len(texts) > PREVIEW_LIMIT:
                QTreeWidgetItem(node, (appmessage("0_more", f'{len(texts) - PREVIEW_LIMIT:,}'),))
        self.tree.blockSignals(False)
        if len(self.files) == 1:
            self.tree.topLevelItem(0).setExpanded(True)
        summary = appmessage("utf8_view_checked_0_files_1_contain_text_that_is_not", checked, len(self.files))
        if self.files:
            summary += appmessage("utf8_view_expand_each_file_and_check_that_its_text_reads")
        if problems:
            summary += appmessage("utf8_view_0_file_s_could_not_be_checked_1", len(problems), ', '.join((name for name, _ in problems[:4])))
            summary += "…" if len(problems) > 4 else "."
        self.summary.setText(summary)
        self.summary.setToolTip("\n".join(f"{name}: {error}" for name, error in problems))
        self.update_preview()

    def update_preview(self, *_):
        page = self.language.currentData()
        self.tree.blockSignals(True)
        for index in range(self.tree.topLevelItemCount()):
            node = self.tree.topLevelItem(index)
            for row in range(node.childCount()):
                child = node.child(row)
                text = child.data(0, Qt.ItemDataRole.UserRole)
                if text is None:
                    continue
                text = bytes(text)
                shown = utf8_text.decode(text, page)
                child.setText(0, " ".join(shown.split()))
                child.setToolTip(0, shown[:2000])
                child.setText(1, utf8_text.PAGE_NAMES[utf8_text.resolve_page(text, page)])
        self.tree.blockSignals(False)
        self.update_buttons()

    def selected(self):
        return [file for index, file in enumerate(self.files)
                if self.tree.topLevelItem(index).checkState(0) == Qt.CheckState.Checked]

    def update_buttons(self, *_):
        count = len(self.selected())
        self.language.setEnabled(bool(self.files))
        self.apply_button.setEnabled(count > 0)
        self.apply_button.setText(appmessage("convert_selected_0", f'{count}') if count else appmessage("convert_selected"))

    def confirm(self):
        files = self.selected()
        if not files:
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(self.windowTitle())
        box.setText(appmessage("convert_the_text_of_0_file_s_to_utf", f'{len(files)}'))
        box.setInformativeText(appmessage("original_language_0_originals_are_copied_to_1_before", f'{self.language.currentText()}', f'{self.backups}'))
        box.setDetailedText("\n".join(file.name for file in files))
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if box.exec() == QMessageBox.StandardButton.Yes:
            self.convert(files)

    def convert(self, files):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        failure = folder = None
        try:
            folder = utf8_text.apply(files, self.language.currentData(), self.backups / "UTF-8")
        except (OSError, ValueError) as error:
            failure = str(error)
        finally:
            QApplication.restoreOverrideCursor()
        if failure:
            QMessageBox.warning(self, self.windowTitle(), failure)
        else:
            self.converted += [file.name for file in files]
            QMessageBox.information(self, self.windowTitle(), appmessage("converted_0_file_s_backups_1", f'{len(files)}', f'{folder}'))
        self.scan()
