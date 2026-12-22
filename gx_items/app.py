from argparse import ArgumentParser
from collections.abc import Callable
from contextlib import closing
from datetime import datetime
from pathlib import Path
from sqlite3 import Error as SQLiteError
from tempfile import TemporaryDirectory, mkdtemp

from PySide6.QtCore import QObject, QPoint, QRunnable, QSettings, QSize, QThreadPool, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QAction, QActionGroup, QColor, QCloseEvent, QFont, QFontDatabase, QIcon, QPalette, QPixmap
from PySide6.QtWidgets import QApplication, QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox
from PySide6.QtWidgets import QPlainTextEdit, QProxyStyle, QStackedWidget, QStyle, QStyleFactory, QTabBar, QTableView, QToolButton, QTreeView, QTreeWidget
from PySide6.QtWidgets import QTreeWidgetItem, QVBoxLayout, QWidget

from .appmessage import LANGUAGE_KEY, LANGUAGES, RESOURCES, appmessage, display_message, language_code, set_language
from . import themes, utf8_text
from .asset_models import AUDIO_EXTENSIONS, FONT_EXTENSIONS, IMAGE_EXTENSIONS, MODEL_EXTENSIONS
from .asset_view import ASSET_EXTENSIONS, ASSET_FILTER, AssetWindow, read_document
from .binary_sdata import BinarySData, binary_schema
from .binary_sdata_view import BinaryTableDialog
from .cash_catalog import CashCatalog, validate_products
from .cash_view import CashWindow
from .catalog import MAX_BYTES, Catalog, Edits, Item, read_file
from .client_model_view import AUX_FILTER, ClientModelWindow, client_model_type
from .utf8_view import Utf8Dialog
from .world_drops_view import WorldDropsWindow
from .item_sets_view import ItemSetsWindow
from .chaos_view import ChaoticSquareWindow
from .item_boxes_view import ItemBoxesWindow
from .drops_view import DropsWindow
from .starter_items_view import StarterItemsWindow
from .defs_tables import SPECS as DEFS_SPECS
from .defs_tables_view import DefsTableWindow
from .equipment_models import ModelAssets, is_vehicle_mon
from .fields import FIELDS_BY_NAME, PLACEHOLDER_NAME, placeholder_values
from .grade_view import GradeModel
from .gx_connection import DatabaseStatus, connect_gx, detect_server_data, read_catalog, server_data_folder, update_item
from .item_view import ALL_ITEMS, PAGES, ItemDialog, ItemIcons, ItemModel, find_child
from .install import ITEMS, NPC_SKILLS, PRODUCTS, SKILLS, install_catalog, item_rows, product_rows, replace_file
from .itm_catalog import ItmCatalog
from .itm_view import ItmWindow
from .mlt_catalog import MltCatalog
from .mlt_view import MltWindow
from .costume_view import CostumeCatalog, CostumeDialog
from .aura_view import AuraDialog
from .lapis_fields import LAPIS_DEBUFF_FAMILIES
from .legacy_archive import LegacySource, new_output_folder
from .legacy_conversion import (
    CONVERSION_EPISODES, TARGET_CATALOGS, attach_ep8_quest_translation, convert_catalog, inspect_catalog, inspect_source,
)
from .mipmap_view import MipmapDialog
from .mon_catalog import MonCatalog
from .mon_view import MonWindow
from .monster_data import MonsterCatalog, read_monster_db
from .monster_view import MonsterWindow
from .npc_skills import NPCSkillAssets
from .npcquest_data import NPCQuestCatalog
from .npcquest_save import save_quest_catalog, validate_targets
from .npcquest_view import NPCQuestWindow
from .pickers import ItemEntry
from .seed import envelope_message, episode_label, file_envelope
from .skill_catalog import NPCSkillCatalog, SKILL_FIELDS_BY_NAME, SkillCatalog
from .skill_view import SkillWindow
from .sqlite_view import DebuffAssets, SQLiteWindow
from .studio_settings import CLIENT_ROOT_KEY, DATABASE_KEY, LEGACY_SOURCE_KEY, SERVER_FOLDER_KEY
from .studio_settings import ignore_utf8, open_settings, remember_path, studio_directory, utf8_ignored, workspace_path
from .workspace import TABLE, Workspace, read_database
from .workspace_view import WorkspaceDialog

from .studio_icons import studio_icon

USER_ROLE = Qt.ItemDataRole.UserRole
PATH_ROLE = USER_ROLE + 1
POPULATED_ROLE = USER_ROLE + 2
QUEST_SERVER_KEY = "npcQuest/serverPath"
SDATA_EDITORS = {
    "item.sdata": "items", "cash.sdata": "cash", "skill.sdata": "skills",
    "npcskill.sdata": "npc_skills", "npcquest.sdata": "npc_quest", "monster.sdata": "monsters",
}
KNOWN_SDATA = {*SDATA_EDITORS, "guildhouse.sdata"}
MODEL_EDITORS = {".mon": "mon", ".itm": "itm", ".it2": "itm", ".mlt": "mlt"}
CLIENT_SHORTCUTS = (
    ("Character", "Skill.SData"), ("Item", "Item.SData"), ("Item", "Costumes.ini"), ("Item", "Auras.ini"),
    ("Item", "SetItem.SData"), ("Monster", "Monster.mon"), ("Monster", "pet.MON"), ("Character/Wing", "wing.MON"), ("Monster", "Monster.SData"),
    ("Monster", "NpcSkill.SData"), ("Npc", "Npc.mon"), ("Npc", "NpcQuest.SData"),
)
MON_TABLES = (
    ("Monster", "Monster.mon"), ("Monster", "pet.MON"), ("Character/Wing", "wing.MON"), ("Npc", "Npc.mon"),
    *(("Vehicle", f"Vehicle_{race}_01.MON") for race in ("Hu", "El", "De", "Vi")),
)
RESOURCES = Path(__file__).with_name("resources")
APP_ICON = RESOURCES / "workspace.ico"


def file_metadata(path: Path) -> tuple[str, str]:
    try:
        info = path.stat()
    except OSError:
        return "", ""
    return f"{info.st_size / 1_000_000:.2f} MB", datetime.fromtimestamp(info.st_mtime).strftime("%Y-%m-%d %H:%M")


class StudioStyle(QProxyStyle):
    dialog_icons = {
        QStyle.StandardPixmap.SP_DialogOkButton: "accept",
        QStyle.StandardPixmap.SP_DialogApplyButton: "accept",
        QStyle.StandardPixmap.SP_DialogYesButton: "accept",
        QStyle.StandardPixmap.SP_DialogYesToAllButton: "accept",
        QStyle.StandardPixmap.SP_DialogCancelButton: "cancel",
        QStyle.StandardPixmap.SP_DialogCloseButton: "cancel",
        QStyle.StandardPixmap.SP_DialogNoButton: "cancel",
        QStyle.StandardPixmap.SP_DialogNoToAllButton: "cancel",
        QStyle.StandardPixmap.SP_DialogAbortButton: "cancel",
        QStyle.StandardPixmap.SP_DialogDiscardButton: "cancel",
        QStyle.StandardPixmap.SP_DialogSaveButton: "save",
        QStyle.StandardPixmap.SP_DialogSaveAllButton: "save",
        QStyle.StandardPixmap.SP_DialogOpenButton: "folder",
        QStyle.StandardPixmap.SP_DialogResetButton: "retry",
        QStyle.StandardPixmap.SP_DialogRetryButton: "retry",
        QStyle.StandardPixmap.SP_DialogHelpButton: "help",
        QStyle.StandardPixmap.SP_DialogIgnoreButton: "accept",
    }

    def __init__(self, base_style):
        super().__init__(base_style)
        self._dialog_icon_cache = {}

    def standardIcon(self, standard, option=None, widget=None):
        kind = self.dialog_icons.get(standard)
        if kind is None:
            return super().standardIcon(standard, option, widget)
        if kind not in self._dialog_icon_cache:
            self._dialog_icon_cache[kind] = studio_icon(kind)
        return self._dialog_icon_cache[kind]

    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.StyleHint.SH_ComboBox_Popup:
            # Use a scrolling popup anchored to the field, instead of a Fusion menu.
            return 0
        if hint == QStyle.StyleHint.SH_DialogButtonBox_ButtonsHaveIcons:
            return 1
        return super().styleHint(hint, option, widget, returnData)

    def polish(self, target):
        result = super().polish(target)
        if isinstance(target, QComboBox):
            target.setMaxVisibleItems(min(8, target.maxVisibleItems()))
        return result


def set_theme(app: QApplication, name: str = themes.DEFAULT_THEME):
    app.setStyle(StudioStyle("Fusion"))
    app.setFont(QFont("Tahoma" if "Tahoma" in QFontDatabase.families() else "Sans Serif", 9))
    themes.apply_theme(app, name)


class TaskSignals(QObject):
    done = Signal(object)
    failed = Signal(str)


class Task(QRunnable):
    def __init__(self, operation: Callable[[], object]):
        super().__init__()
        self.operation = operation
        self.signals = TaskSignals()

    def run(self):
        try:
            result = self.operation()
        except Exception as error:
            self.signals.failed.emit(str(error))
        else:
            self.signals.done.emit(result)


class FilterMenu(QMenu):
    """A menu that does not hold the window: it closes once the pointer leaves
    it, and a click elsewhere reaches what was clicked."""

    REACH = 48

    def mouseMoveEvent(self, event):
        reach = self.REACH
        if not self.rect().adjusted(-reach, -reach, reach, reach).contains(event.position().toPoint()):
            self.close()
            return
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event):
        self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay, False)
        super().mousePressEvent(event)


class ItemWindow(QMainWindow):
    def __init__(self, parent: "Window"):
        super().__init__(parent, Qt.WindowType.Window)
        self.studio = parent
        self.resize(700, 480)
        self.workspace: Workspace | None = None
        self.model: ItemModel | None = None
        self.edits: Edits = {}

        file = self.menuBar().addMenu(appmessage("file"))
        file.addAction(appmessage("close"), "Ctrl+W", self.close)
        self.save = file.addAction(appmessage("save"), "Ctrl+S", parent.review)
        self.install = file.addAction(appmessage("install"), parent.install_items)
        self.install.setVisible(not parent.legacy)
        self.reload = file.addAction(appmessage("reload"), parent.reload_items)
        edit = self.menuBar().addMenu(appmessage("edit"))
        self.edit_item = edit.addAction(appmessage("edit_item"), "Return", self.open_selected)
        self.reset = edit.addAction(appmessage("revert_item"), self.revert_selected)
        self.nullify = edit.addAction(appmessage("nullify_item"), self.nullify_selected)
        edit.addSeparator()
        edit.addAction(appmessage("find"), "Ctrl+F", self.show_search)
        edit.addAction(appmessage("find_next"), "F3", self.next_match)
        tools = self.menuBar().addMenu(appmessage("tools"))
        tools.addAction(appmessage("link_sqlite_for_export_2"), parent.choose_export_database).setVisible(not parent.legacy)
        self.show_empty = tools.addAction(appmessage("show_empty_items"))
        self.show_empty.setCheckable(True)
        self.show_empty.toggled.connect(self.refilter)

        self.tabs = QTabBar()
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setExpanding(False)
        self.tabs.setElideMode(Qt.TextElideMode.ElideNone)
        for title, *_ in PAGES:
            self.tabs.addTab(display_message(title))
        self.tabs.currentChanged.connect(self.change_page)
        self.tabs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabs.customContextMenuRequested.connect(self.tab_filter_menu)
        self.filter_button = QToolButton()
        self.filter_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.filter_menu = FilterMenu(self.filter_button)
        self.filter_menu.aboutToShow.connect(lambda: self.fill_filter_menu(self.filter_menu))
        self.filter_button.setMenu(self.filter_menu)

        self.table = QTableView()
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSortingEnabled(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setIconSize(QSize(16, 16))
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(20)
        self.table.horizontalHeader().setMinimumSectionSize(34)
        self.table.doubleClicked.connect(lambda _: self.open_selected())
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.table_context)
        header = self.table.horizontalHeader()
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(lambda point: self.popup_filters(header.mapToGlobal(point)))

        self.grades = QTreeView()
        grade_style = QStyleFactory.create("Windows")
        if grade_style is not None:
            grade_style.setParent(self.grades)
            self.grades.setStyle(grade_style)
        self.grades.setUniformRowHeights(True)
        self.grades.setIndentation(16)
        self.grades.setIconSize(QSize(16, 16))
        self.grades.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.grades.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        strip = QPixmap(str(RESOURCES / "grades.png"))
        icons = tuple(QIcon(strip.copy(index * 16, 0, 16, 16)) for index in range(3))
        self.grade_model = GradeModel(icons, self.grades)
        self.grades.setModel(self.grade_model)
        for col, width in enumerate((250, 54, 45, 40, 42, 100)):
            self.grades.setColumnWidth(col, width)
        self.grades.doubleClicked.connect(lambda *_: self.open_selected())
        self.grades.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grades.customContextMenuRequested.connect(self.grade_context)
        self.grades.selectionModel().currentChanged.connect(self.update_status)
        self.views = QStackedWidget()
        self.views.addWidget(self.table)
        self.views.addWidget(self.grades)

        self.search_box = QWidget()
        search_layout = QHBoxLayout(self.search_box)
        search_layout.setContentsMargins(4, 2, 4, 2)
        close_search = QLabel(appmessage("a_href_close_style_color_0_text_decoration_none", f'{themes.current().link}'))
        close_search.linkActivated.connect(self.hide_search)
        self.search = QLineEdit()
        self.search.setMaximumWidth(265)
        self.search.setPlaceholderText(appmessage("name_id_or_type_id"))
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(70)
        self.search_timer.timeout.connect(self.refilter)
        self.search.textChanged.connect(lambda _: self.search_timer.start())
        self.search.returnPressed.connect(self.next_match)
        search_layout.addWidget(close_search)
        search_layout.addWidget(QLabel(appmessage("find_2")))
        search_layout.addWidget(self.search)
        search_layout.addStretch()
        self.search_box.hide()

        contents = QWidget()
        layout = QVBoxLayout(contents)
        layout.setContentsMargins(3, 3, 3, 0)
        layout.setSpacing(0)
        top = QHBoxLayout()
        top.addWidget(self.tabs, 1)
        top.addWidget(self.filter_button)
        layout.addLayout(top)
        layout.addWidget(self.views)
        layout.addWidget(self.search_box)
        self.setCentralWidget(contents)
        self.statusBar()

    def load_workspace(self, workspace: Workspace):
        previous = self.model
        self.grade_model.clear()
        self.workspace = workspace
        self.edits = {}
        self.model = ItemModel(workspace, self.edits, ItemIcons(self.studio.data_root), self)
        self.table.setModel(self.model)
        self.table.selectionModel().currentChanged.connect(self.update_status)
        if previous is not None:
            previous.deleteLater()
        self.change_page(self.tabs.currentIndex())
        self.update_status()

    def clear_workspace(self):
        previous = self.model
        self.workspace = self.model = None
        self.edits.clear()
        self.search_timer.stop()
        self.grade_model.clear()
        self.table.setModel(None)
        if previous is not None:
            previous.deleteLater()
        self.hide()

    def show_search(self):
        self.search_box.show()
        self.search.setFocus()
        self.search.selectAll()

    def hide_search(self):
        self.search.clear()
        self.refilter()
        self.search_box.hide()
        self.table.setFocus()

    def next_match(self):
        if self.search_timer.isActive():
            self.refilter()
        if self.model is None or self.views.currentWidget() is self.grades:
            return
        count = self.model.rowCount()
        if count:
            row = (self.table.currentIndex().row() + 1) % count
            self.table.selectRow(row)
            self.table.scrollTo(self.model.index(row, 0))

    def table_context(self, point):
        index = self.table.indexAt(point)
        if not index.isValid():
            return
        self.table.selectRow(index.row())
        menu = QMenu(self)
        menu.addAction(self.edit_item)
        menu.addAction(self.reset)
        menu.addSeparator()
        menu.addAction(self.nullify)
        menu.exec(self.table.viewport().mapToGlobal(point))

    def grade_context(self, point):
        index = self.grades.indexAt(point)
        grade = self.grade_model.grade(index)
        if grade is None or self.workspace is None:
            return
        self.grades.setCurrentIndex(index)
        menu = QMenu(self)
        empty = menu.addAction(appmessage("empty_grade"))
        empty.setEnabled(self.workspace.catalog.writable and self.studio.task is None)
        if menu.exec(self.grades.viewport().mapToGlobal(point)) is empty:
            self.empty_grade(grade)

    def empty_grade(self, grade: int):
        model, workspace = self.model, self.workspace
        if not grade or model is None or workspace is None or not workspace.catalog.writable or self.studio.task is not None:
            return
        items = [item for item in model.items if model.value(item, "Grade") == grade]
        if not items:
            return
        if workspace.database_path is not None and any(item.item_id not in workspace.sql_rows for item in items):
            QMessageBox.warning(self, appmessage("empty_grade_2"), appmessage("some_items_in_this_grade_have_no_unique_row"))
            return
        answer = QMessageBox.question(
            self, appmessage("empty_grade_2"),
            appmessage("set_the_loot_grade_of_all_0_items_in", f'{len(items):,}', f'{grade}'),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel)
        if (answer != QMessageBox.StandardButton.Yes or self.model is not model
                or self.studio.task is not None):
            return

        field = FIELDS_BY_NAME["Grade"]
        for item in items:
            patch = self.edits.setdefault(item.item_id, {})
            if workspace.catalog.value(item, field) == 0:
                patch.pop("Grade", None)
            else:
                patch["Grade"] = 0
            if not patch:
                self.edits.pop(item.item_id)
        self.finish_filter()

    def change_page(self, page: int):
        if self.model is None or not self.tabs.isTabEnabled(page):
            return
        title, _, columns, _ = PAGES[page]
        self.show_empty.setEnabled(title != ALL_ITEMS)
        self.views.setCurrentIndex(0 if columns else 1)
        search, show_empty = self.filter_values()
        self.model.set_page(page, search, show_empty)
        self.show_filter_state()
        if columns:
            self.table.horizontalHeader().setSortIndicator(0, Qt.SortOrder.AscendingOrder)
            header = self.table.horizontalHeader()
            for col, field in enumerate(columns):
                width = {"Type": 68, "TypeID": 76, "Name": 200, "Faction": 80, "Country": 60}.get(field, 56)
                if "LapisLevel" in columns:
                    width = {"Name": 155, "Icon": 45, "LapisLevel": 48, "LapisCost": 150}.get(field, width)
                if field in ("Type", "TypeID"):
                    width = max(width, header.sectionSizeHint(col) + 8)
                self.table.setColumnWidth(col, width)
        self.finish_filter()

    def tab_filter_menu(self, point: QPoint):
        page = self.tabs.tabAt(point)
        if page >= 0 and self.tabs.isTabEnabled(page):
            self.tabs.setCurrentIndex(page)
            self.popup_filters(self.tabs.mapToGlobal(point))

    def popup_filters(self, position: QPoint):
        if self.model is None or not self.model.filter_groups():
            return
        menu = FilterMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.fill_filter_menu(menu)
        menu.popup(position)

    def fill_filter_menu(self, menu: QMenu):
        menu.clear()
        if self.model is None:
            return
        for group, (title, choices) in enumerate(self.model.filter_groups()):
            menu.addSection(display_message(title))
            for choice, (label, _) in enumerate(choices):
                action = menu.addAction(appmessage("all_0", display_message(title).lower()) if choice == 0 else display_message(label))
                action.setCheckable(True)
                action.setChecked(choice == self.model.choice(group))
                action.triggered.connect(lambda _=False, g=group, c=choice: self.choose_filter(g, c))

    def choose_filter(self, group: int, choice: int):
        self.model.set_choice(group, choice)
        self.show_filter_state()
        self.finish_filter()

    def show_filter_state(self):
        groups = self.model.filter_groups()
        chosen = [choices[self.model.choice(group)][0]
                  for group, (_, choices) in enumerate(groups) if self.model.choice(group)]
        self.filter_button.setText(appmessage("filter_0", ", ".join(map(display_message, chosen)) or appmessage("all")))
        self.filter_button.setEnabled(bool(groups))

    def filter_values(self):
        self.search_timer.stop()
        return self.search.text().strip().casefold(), self.show_empty.isChecked()

    def refilter(self, *_):
        if self.model is None:
            return
        selected = self.selected_item()
        self.model.set_filter(*self.filter_values())
        if selected is not None and self.views.currentWidget() is self.table:
            index = self.model.index_for_item(selected)
            if index.isValid() and not self.table.currentIndex().isValid():
                self.table.selectRow(index.row())
        self.finish_filter()

    def finish_filter(self):
        if self.views.currentWidget() is self.grades:
            self.fill_grades()
        elif self.model.rowCount() and not self.table.currentIndex().isValid():
            self.table.selectRow(0)
        self.update_status()

    def fill_grades(self):
        assert self.model is not None
        grades = self.grade_model
        old_root = grades.index(0, 0)
        root_open = not old_root.isValid() or self.grades.isExpanded(old_root)
        expanded = {
            grade for row, grade in enumerate(grades.grades)
            if self.grades.isExpanded(grades.index(row, 0, old_root))
        }
        selected = grades.item(self.grades.currentIndex())
        grades.rebuild(self.model)
        root = grades.index(0, 0)
        self.grades.setExpanded(root, root_open or bool(self.model.search))
        for row, grade in enumerate(grades.grades):
            if grade in expanded or self.model.search:
                self.grades.expand(grades.index(row, 0, root))
        if selected is not None:
            item = self.model.workspace.catalog.items.get(selected.item_id)
            if item is not None and (index := grades.index_for_item(item)).isValid():
                self.grades.expand(index.parent())
                self.grades.setCurrentIndex(index)

    def selected_item(self) -> Item | None:
        if self.model is None:
            return None
        if self.views.currentIndex() == 1:
            return self.grade_model.item(self.grades.currentIndex())
        return self.model.item(self.table.currentIndex())

    def update_status(self, *_):
        if self.workspace is None or self.model is None:
            return
        changed = sum(map(len, self.edits.values()))
        item = self.selected_item()
        self.setWindowTitle(f"{self.workspace.source.name}{' *' if changed else ''}")
        self.save.setEnabled(bool(changed) and self.studio.task is None)
        self.install.setEnabled(self.studio.task is None and
                                self.studio.install_database() is not None)
        self.reload.setEnabled(self.studio.task is None)
        self.edit_item.setEnabled(item is not None)
        self.reset.setEnabled(item is not None and item.item_id in self.edits)
        self.nullify.setEnabled(item is not None)
        if self.views.currentIndex() == 1:
            summary = appmessage("0_grades", f"{len(self.grade_model.grades):,}")
        else:
            summary = appmessage("0_items", f"{self.model.rowCount():,}")
        if item is not None:
            summary += "    " + appmessage("item_type_summary", item.family, item.type_id)
        if changed:
            summary += "    " + appmessage("pending_changes_count", changed)
        if getattr(self.workspace.catalog, "legacy_preview", False):
            summary += "    " + appmessage("ep54_preview_read_only")
        elif getattr(self.workspace.catalog, "archive_preview", False):
            summary += "    " + appmessage("archive_preview_read_only")
        elif not self.workspace.catalog.writable:
            summary += "    " + appmessage("encrypted_read_only")
        self.statusBar().showMessage(summary)

    def open_selected(self):
        item = self.selected_item()
        if item is not None:
            self.edit_catalog_item(item)

    def edit_catalog_item(self, item, *, parent=None):
        if self.model is None or self.workspace is None or self.studio.task is not None:
            return False
        dialog = ItemDialog(parent if parent is not None else self, self.model, item, self.studio.connection.path,
                            backups=self.studio.backup_folder() if item.family in (120, 121, 125) else None)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        result = dialog.result_edits
        dialog.deleteLater()
        if accepted and result:
            patch = self.edits.setdefault(item.item_id, {})
            for name, value in result.items():
                if value == self.workspace.catalog.value(item, FIELDS_BY_NAME[name]):
                    patch.pop(name, None)
                else:
                    patch[name] = value
            if not patch:
                self.edits.pop(item.item_id)
            self.model.refresh(item)
            self.finish_filter()
            return True
        return False

    def nullify_selected(self):
        """Turns the item into a hidden native placeholder, as a pending edit
        that Save or Install writes to the client table and the database."""
        item = self.selected_item()
        if item is None or self.model is None or self.workspace is None or self.studio.task is not None:
            return
        name = self.model.value(item, "Name")
        answer = QMessageBox.question(
            self, appmessage("nullify_item_2"),
            appmessage("nullify_0_1_the_item_is_not_deleted_it", f'{name}', f'{item.item_id}', f'{PLACEHOLDER_NAME}'),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel)
        if answer != QMessageBox.StandardButton.Yes:
            return
        patch = self.edits.setdefault(item.item_id, {})
        for field_name, value in placeholder_values().items():
            if value == self.workspace.catalog.value(item, FIELDS_BY_NAME[field_name]):
                patch.pop(field_name, None)
            else:
                patch[field_name] = value
        if not patch:
            self.edits.pop(item.item_id)
        self.model.refresh(item)
        self.finish_filter()

    def revert_selected(self):
        item = self.selected_item()
        if item is not None and self.model is not None:
            self.edits.pop(item.item_id, None)
            self.model.refresh(item)
            self.finish_filter()


class Window(QMainWindow):
    def __init__(self, database: Path | None = None, *, settings: QSettings | None = None, legacy=False):
        super().__init__()
        self.legacy = legacy
        self.legacy_window: Window | None = None
        self.legacy_source = self.legacy_temp = self.legacy_episode = None
        self.legacy_layouts = {}
        self.setWindowTitle(appmessage("gx_studio_legacy_data") if legacy else appmessage("gx_studio"))
        self.resize(731, 350)
        self.setMinimumWidth(570)
        self.setWindowIcon(QIcon(str(APP_ICON)))
        self.workspace: Workspace | None = None
        self.data_root = Path()
        self.studio_dir = studio_directory()
        self.settings = settings if settings is not None else open_settings(self.studio_dir)
        self.last_legacy_source = workspace_path(self.settings, LEGACY_SOURCE_KEY, self.studio_dir) if legacy else None
        self.client_data = None if legacy else workspace_path(self.settings, CLIENT_ROOT_KEY, self.studio_dir)
        self.server_folder = None if legacy else workspace_path(self.settings, SERVER_FOLDER_KEY, self.studio_dir)
        self.server_data = server_data_folder(self.server_folder) if self.server_folder else None
        self.quest_link_path = None
        self.client_catalog = self.find_client_catalog(self.client_data)
        self.client_cash = self.find_client_cash(self.client_data)
        self.client_skills = self.find_client_skills(self.client_data)
        self.client_npc_skills = self.find_client_skills(self.client_data, npc=True)
        self.client_quests = self.find_client_npcquest(self.client_data)
        self.task: Task | None = None
        self.task_message = ""
        self.connection_task: Task | None = None
        self.text_tasks: list[Task] = []  # Kept alive until their threads finish
        self.text_prompt: QMessageBox | None = None
        self.text_prompt_folder: Path | None = None
        self.text_prompt_convert = False
        self.text_prompt_ignore: QCheckBox | None = None
        self.on_success: Callable[[object], None] | None = None
        self.manual_database = None if legacy else database.resolve() if database else workspace_path(
            self.settings, DATABASE_KEY, self.studio_dir,
        )
        self.connection_request = None
        self.connection = DatabaseStatus(None, "Client only" if legacy else "Detecting…", "" if legacy else appmessage("looking_for_gx_server"))
        self.item_window = ItemWindow(self)
        self.cash_window = CashWindow(self)
        self.skill_window = SkillWindow(self)
        self.npc_skill_window = SkillWindow(self, npc=True)
        self.quest_window = NPCQuestWindow(self)
        self.mon_window = MonWindow(self)
        self.itm_window = ItmWindow(self)
        self.mlt_window = MltWindow(self)
        self.client_model_window = ClientModelWindow(self)
        self.monster_window = MonsterWindow(self)
        self.drops_window = DropsWindow(self)
        self.starter_window = StarterItemsWindow(self)
        self.defs_windows = {kind: DefsTableWindow(self, spec) for kind, spec in DEFS_SPECS.items()}
        self.world_drops_window = WorldDropsWindow(self)
        self.item_sets_window = ItemSetsWindow(self)
        self.chaos_window = ChaoticSquareWindow(self)
        self.boxes_window = ItemBoxesWindow(self)
        self.asset_window = AssetWindow(self)
        self.model_tables = {
            "mon": (self.mon_window, MonCatalog),
            "itm": (self.itm_window, ItmCatalog),
            "mlt": (self.mlt_window, MltCatalog),
        }
        self.sqlite_window = SQLiteWindow(
            self, self.show_sqlite, self.save_sqlite, self.client_descriptions, self.client_debuff_assets,
            self.client_assets, self.workspace_server_quest,
        )
        self.sized_windows = (
            ("windows/workspaceSize", self), ("windows/itemsSize", self.item_window),
            ("windows/cashSize", self.cash_window), ("windows/skillSize", self.skill_window),
            ("windows/npcSkillSize", self.npc_skill_window),
            ("windows/npcQuestSize", self.quest_window),
            ("windows/monSize", self.mon_window),
            ("windows/itmSize", self.itm_window),
            ("windows/mltSize", self.mlt_window),
            ("windows/clientModelSize", self.client_model_window),
            ("windows/monsterSize", self.monster_window),
            ("windows/dropsSize", self.drops_window),
            ("windows/starterItemsSize", self.starter_window),
            *((f"windows/{kind}DefsSize", w) for kind, w in self.defs_windows.items()),
            ("windows/worldDropsSize", self.world_drops_window),
            ("windows/itemSetsSize", self.item_sets_window),
            ("windows/chaoticSquareSize", self.chaos_window),
            ("windows/itemBoxesSize", self.boxes_window),
            ("windows/assetSize", self.asset_window),
            ("windows/sqliteSize", self.sqlite_window),
        )
        for key, window in self.sized_windows:
            window.setWindowIcon(self.windowIcon())
            saved_size = self.settings.value(key, window.size(), type=QSize)
            if not saved_size.isEmpty():
                window.resize(saved_size)

        file = self.menuBar().addMenu(appmessage("file"))
        self.open_workspace = file.addAction(
            appmessage("open_client_folder") if legacy else appmessage("open_workspace"), "Ctrl+O", self.choose_workspace,
        )
        self.workspace_settings = file.addAction(appmessage("workspace_settings"), lambda: self.configure_workspace())
        if not legacy:
            file.addAction(appmessage("open_legacy_data"), self.open_legacy_workspace)
        self.open_source = file.addAction(appmessage("open_item_sdata"), "Ctrl+Shift+O", self.choose_source)
        self.open_cash_source = file.addAction(appmessage("open_cash_sdata"), self.choose_cash_source)
        self.open_skill_source = file.addAction(appmessage("open_skill_sdata"), self.choose_skill_source)
        self.open_npc_skill_source = file.addAction(appmessage("open_npcskill_sdata"), lambda: self.choose_skill_source(npc=True))
        self.open_quest_source = file.addAction(appmessage("open_npcquest_sdata"), self.choose_npcquest_source)
        self.open_mon_source = file.addAction(appmessage("open_mon"), self.choose_mon_source)
        self.open_itm_source = file.addAction(appmessage("open_itm"), self.choose_itm_source)
        self.open_mlt_source = file.addAction(appmessage("open_mlt"), self.choose_mlt_source)
        self.open_client_model_source = file.addAction(appmessage("open_alt_cloak_or_emblem_table"), self.choose_client_model)
        self.open_monster_source = file.addAction(appmessage("open_monster_sdata"), self.choose_monsters)
        self.open_asset_source = file.addAction(appmessage("open_asset"), self.choose_asset_source)
        self.open_world_layout = file.addAction(appmessage("open_world_layout"), self.choose_world_layout)
        self.open_world_layout.setVisible(not legacy)
        self.new_world_layout = file.addAction(appmessage("new_world_layout"), self.create_world_layout)
        self.new_world_layout.setVisible(not legacy)
        self.open_server_map_source = file.addAction(appmessage("open_server_map"), self.choose_server_map)
        self.open_server_map_source.setVisible(not legacy)
        self.close_workspace = file.addAction(
            appmessage("close_client_data") if legacy else appmessage("close_client_workspace"), "Ctrl+W", self.close_current_workspace,
        )
        file.addSeparator()
        file.addAction(appmessage("e_xit"), "Ctrl+Q", self.close)
        edit = self.menuBar().addMenu(appmessage("edit"))
        self.open_editor = edit.addAction(appmessage("open_item_sdata_2"), self.open_client_catalog)
        self.open_cash_editor = edit.addAction(appmessage("open_cash_sdata_2"), self.open_client_cash)
        self.open_skill_editor = edit.addAction(appmessage("open_skill_sdata_2"), self.open_client_skills)
        self.open_npc_skill_editor = edit.addAction(appmessage("open_npcskill_sdata_2"), lambda: self.open_client_skills(npc=True))
        self.open_quest_editor = edit.addAction(appmessage("open_npcquest_sdata_2"), self.open_client_npcquest)
        self.mipmap_action = edit.addAction(appmessage("check_texture_mipmaps"), self.check_mipmaps)
        self.utf8_action = edit.addAction(appmessage("convert_text_to_utf_8"), self.convert_utf8)
        self.utf8_action.setVisible(not legacy)
        self.add_theme_menu()
        views = self.menuBar().addMenu(appmessage("views"))
        self.open_database = views.addAction(appmessage("select_sqlite"), self.choose_database)
        self.detect_database = views.addAction(appmessage("detect_gx_database"), "F5", self.detect_automatically)
        self.edit_database = views.addAction(appmessage("open_sqlite_items"), self.show_sqlite)
        self.add_language_menu()
        if legacy:
            self.workspace_settings.setVisible(False)
            self.reopen_legacy_action = self.make_legacy_action(appmessage("open_last_client_data"), self.reopen_legacy)
            file.insertAction(self.open_source, self.reopen_legacy_action)
            file.insertAction(self.open_source, self.make_legacy_action(appmessage("open_client_table_2"), self.choose_binary_sdata))
            views.menuAction().setVisible(False)
            file.insertAction(self.open_source, self.make_legacy_action(appmessage("open_client_archive_2"), self.choose_legacy_archive))
            self.extract_legacy_action = self.make_legacy_action(appmessage("extract_client_data"), self.extract_legacy)
            file.insertAction(self.open_source, self.extract_legacy_action)
            self.convert_legacy_action = self.make_legacy_action(appmessage("convert_catalogs_to_ep5_4"), self.convert_legacy)
            file.insertAction(self.open_source, self.convert_legacy_action)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels((appmessage("filename"), appmessage("size"), appmessage("date"), appmessage("status"), appmessage("encryption"), appmessage("format")))
        self.tree.setUniformRowHeights(True)
        self.tree.setIconSize(QSize(16, 16))
        self.tree_icons = {}
        self.tree.header().setStretchLastSection(False)
        for col, width in enumerate((200, 72, 114, 91, 128, 102)):
            self.tree.setColumnWidth(col, width)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.itemDoubleClicked.connect(self.open_node)
        self.sdata_formats = {}
        for editor in self.sdata_editors():
            label = QLabel()
            label.setTextFormat(Qt.TextFormat.RichText)
            label.hide()
            editor.statusBar().addPermanentWidget(label)
            self.sdata_formats[editor] = label
        self.tree.itemExpanded.connect(self.expand_data_folder)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.client_menu)
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.tree)
        self.setCentralWidget(central)
        self.setAcceptDrops(True)
        self.populate_tree()
        self.update_actions()
        self.connection_timer = QTimer(self)
        self.connection_timer.setInterval(8000)
        self.connection_timer.timeout.connect(self.refresh_connection)
        if not legacy:
            self.connection_timer.start()
            QTimer.singleShot(0, self.refresh_connection)
            QTimer.singleShot(0, self.check_text_encoding)

    def tree_icon(self, kind: str) -> QIcon:
        if kind not in self.tree_icons:
            self.tree_icons[kind] = studio_icon(kind)
        return self.tree_icons[kind]

    def file_tree_icon(self, extension: str, kind: str) -> QIcon:
        if kind == "sqlite" or extension in (".db", ".sqlite", ".sqlite3"):
            return self.tree_icon("database")
        if extension == ".sdata" or kind in ("ep8_table", "world_drops", "item_sets", "chaotic_square", "item_boxes", "server_quest"):
            return self.tree_icon("table")
        if extension in (".wld", ".svmap"):
            return self.tree_icon("map")
        if extension in MODEL_EXTENSIONS or kind in MODEL_EDITORS.values() or kind == "client_model":
            return self.tree_icon("model")
        if extension in IMAGE_EXTENSIONS:
            return self.tree_icon("image")
        if extension in AUDIO_EXTENSIONS:
            return self.tree_icon("audio")
        if extension in FONT_EXTENSIONS:
            return self.tree_icon("font")
        if extension in (".sah", ".saf", ".zip", ".tar", ".gz", ".7z"):
            return self.tree_icon("archive")
        if extension in (".ini", ".txt", ".cfg", ".csv", ".json", ".xml", ".md", ".ctl"):
            return self.tree_icon("text")
        return self.tree_icon("file")

    def populate_tree(self):
        self.tree.clear()
        self.catalog_nodes = {}
        self.standalone_nodes = []
        self.browser_catalogs = {}
        self.client_node = QTreeWidgetItem(self.tree, (appmessage("client"),))
        self.client_node.setData(0, USER_ROLE, "client")
        self.client_node.setIcon(0, self.tree_icon("monitor"))
        self.shortcuts_node = QTreeWidgetItem(self.client_node, (appmessage("shortcuts"),))
        self.shortcuts_node.setIcon(0, self.tree_icon("shortcut"))
        self.all_files_node = QTreeWidgetItem(self.client_node, (appmessage("all_files"),))
        self.all_files_node.setIcon(0, self.tree_icon("folder"))
        self.server_node = QTreeWidgetItem(self.tree, (appmessage("server_data"),))
        self.server_node.setIcon(0, self.tree_icon("folder"))
        self.server_node.setData(0, USER_ROLE, "server")
        self.update_server_node()
        self.database_node = QTreeWidgetItem(self.tree, (appmessage("sqlite"),))
        self.database_node.setIcon(0, self.file_tree_icon(".sqlite", "sqlite"))
        self.database_node.setData(0, USER_ROLE, "sqlite")
        self.update_database_node()
        self.server_node.setHidden(self.legacy)
        self.database_node.setHidden(self.legacy)
        self.drops_node = QTreeWidgetItem(self.tree, (appmessage("drops_editor"),))
        self.drops_node.setData(0, USER_ROLE, "drops")
        self.drops_node.setIcon(0, self.tree_icon("table"))
        self.drops_node.setHidden(self.legacy)
        self.starter_node = QTreeWidgetItem(self.tree, (appmessage("starter_items"),))
        self.starter_node.setData(0, USER_ROLE, "starter_items")
        self.starter_node.setIcon(0, self.tree_icon("table"))
        self.starter_node.setHidden(self.legacy)
        self.defs_nodes = []
        for kind, window in self.defs_windows.items():
            node = QTreeWidgetItem(self.tree, (display_message(window.spec.title),))
            node.setData(0, USER_ROLE, f"defs_{kind}")
            node.setIcon(0, self.tree_icon("table"))
            node.setHidden(self.legacy)
            self.defs_nodes.append(node)
        if self.client_data is not None:
            self.client_node.setToolTip(0, str(self.client_data))
            available = self.client_data.is_dir()
            self.client_node.setText(3, appmessage("selected") if available else appmessage("unavailable"))
            self.client_node.setExpanded(True)
            if available:
                self.set_folder(self.all_files_node, self.client_data)
                shortcuts = [self.client_cash]
                if self.legacy:
                    shortcuts.extend(self.client_data / path for path in self.legacy_layouts if binary_schema(path.name))
                shortcuts.extend(find_child(find_child(self.client_data, folder), name)
                                 for folder, name in CLIENT_SHORTCUTS)
                for path in shortcuts:
                    if path is not None and path.is_file():
                        node = self.make_catalog_node(self.shortcuts_node, path)
                        self.catalog_nodes[path.resolve()] = node
        else:
            self.client_node.setText(3, appmessage("select_folder"))
        self.shortcuts_node.setExpanded(True)
        self.update_catalog_nodes()

    def set_folder(self, node, path):
        node.setIcon(0, self.tree_icon("folder"))
        node.setData(0, USER_ROLE, "folder")
        node.setData(0, PATH_ROLE, str(path))
        node.setToolTip(0, str(path))
        node.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)

    def expand_data_folder(self, node):
        if node.data(0, USER_ROLE) != "folder" or node.data(0, POPULATED_ROLE):
            return
        path = Path(node.data(0, PATH_ROLE))
        try:
            entries = [(entry.is_dir(), entry) for entry in path.iterdir()]
        except OSError as error:
            node.setText(3, appmessage("unavailable"))
            node.setToolTip(3, str(error))
            return
        node.setData(0, POPULATED_ROLE, True)
        ancestor = node
        ancestors = set()
        while ancestor is not None and (value := ancestor.data(0, PATH_ROLE)):
            ancestors.add(Path(value).resolve())
            ancestor = ancestor.parent()
        def file_order(item):
            is_dir, entry = item
            stem = entry.stem
            number = (int(stem) if entry.suffix.casefold() in (".svmap", ".wld") and stem.isascii()
                      and stem.isdecimal() else -1)
            return not is_dir, number < 0, number, entry.name.casefold()

        for is_dir, entry in sorted(entries, key=file_order):
            if is_dir:
                child = QTreeWidgetItem(node, (entry.name,))
                if entry.resolve() not in ancestors:
                    self.set_folder(child, entry)
                else:
                    child.setText(3, appmessage("folder_link"))
            else:
                child = self.make_catalog_node(node, entry)
                if child.data(0, USER_ROLE) not in ("file", "asset"):
                    resolved = entry.resolve()
                    self.browser_catalogs.setdefault(resolved, []).append(child)
                    if resolved in self.opened_catalogs().values():
                        child.setText(3, appmessage("loaded"))
        node.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.DontShowIndicatorWhenChildless)

    def make_catalog_node(self, parent, path, status="", *, kind=None):
        extension = path.suffix.casefold()
        kind = kind or MODEL_EDITORS.get(extension) or SDATA_EDITORS.get(path.name.casefold())
        if kind is None and path.name.casefold() == "costumes.ini":
            kind = "costumes"
        if kind is None and path.name.casefold() == "auras.ini":
            kind = "auras"
        if kind is None and self.legacy and binary_schema(path.name):
            kind = "ep8_table"
        if kind is None and client_model_type(path) is not None:
            kind = "client_model"
        if kind is None and not self.legacy and extension in (".svmap", ".wld"):
            kind = "asset"
        kind = kind or ("asset" if extension in ASSET_EXTENSIONS else "file")
        size, modified = file_metadata(path)
        node = QTreeWidgetItem(parent, (path.name, size, modified, status))
        node.setIcon(0, self.file_tree_icon(extension, kind))
        self.update_encryption(node, path)
        node.setToolTip(0, str(path))
        node.setData(0, USER_ROLE, kind)
        node.setData(0, PATH_ROLE, str(path))
        if kind == "ep8_table":
            node.setText(5, appmessage("ep8"))
        if kind in SDATA_EDITORS.values():
            self.update_sdata_format(node, self.loaded_sdata().get(path.resolve()))
        return node

    def update_encryption(self, node, path):
        if path.suffix.casefold() == ".sdata":
            value = file_envelope(path, known=path.name.casefold() in KNOWN_SDATA or
                                  (self.legacy and binary_schema(path.name) is not None))
            text = envelope_message(value)
            node.setText(4, text)
            node.setToolTip(4, text)

    def sdata_editors(self):
        return (self.item_window, self.cash_window, self.skill_window, self.npc_skill_window,
                self.quest_window, self.monster_window)

    def loaded_sdata(self):
        return {path: catalog for path, catalog in (
            (self.workspace.source, self.workspace.catalog) if self.workspace else (None, None),
            *((editor.source, editor.catalog) for editor in self.sdata_editors()[1:]),
        ) if path is not None and catalog is not None}

    def catalog_format(self, catalog, path):
        if not self.legacy:
            return episode_label(catalog)
        relative = path.relative_to(self.client_data) if self.client_data and path.is_relative_to(self.client_data) else None
        episode = (getattr(catalog, "legacy_episode", None) or self.legacy_layouts.get(relative)
                   or (self.legacy_episode if relative in self.legacy_layouts else None))
        if episode == "5.4":
            return episode_label(catalog, canonical=True)
        if episode:
            return f"EP{episode}"
        return appmessage("shared_format") if catalog is not None else ""

    def update_sdata_format(self, node, catalog):
        path = Path(node.data(0, PATH_ROLE)).resolve()
        text = self.catalog_format(catalog, path)
        rich = "<span" in text
        node.setText(5, "" if rich else text)
        node.setToolTip(5, appmessage("ep5_4_gx") if rich else text)
        if not rich:
            if self.tree.itemWidget(node, 5) is not None:
                self.tree.removeItemWidget(node, 5)
            return
        label = self.tree.itemWidget(node, 5)
        if label is None:
            label = QLabel()
            label.setTextFormat(Qt.TextFormat.RichText)
            label.setAccessibleName(appmessage("ep5_4_gx"))
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.tree.setItemWidget(node, 5, label)
        label.setText(text)

    def opened_catalogs(self):
        return {
            "items": self.workspace.source if self.workspace else None, "cash": self.cash_window.source,
            "skills": self.skill_window.source, "npc_skills": self.npc_skill_window.source,
            "npc_quest": self.quest_window.source,
            "monsters": self.monster_window.source, "client_model": self.client_model_window.source,
            **{kind: editor.source for kind, (editor, _) in self.model_tables.items()},
        }

    def update_catalog_nodes(self):
        opened = self.opened_catalogs()
        loaded = self.loaded_sdata()
        for editor, label in self.sdata_formats.items():
            catalog = self.workspace.catalog if editor is self.item_window and self.workspace else getattr(editor, "catalog", None)
            path = self.workspace.source if editor is self.item_window and self.workspace else getattr(editor, "source", None)
            label.setText(self.catalog_format(catalog, path) if path else "")
            label.setVisible(catalog is not None)
        if self.legacy and self.legacy_source is None:
            self.convert_legacy_action.setEnabled(any(path.name.casefold() in TARGET_CATALOGS
                                                       and getattr(catalog, "legacy_episode", None) != "8"
                                                       for path, catalog in loaded.items()))
        for node in self.standalone_nodes:
            self.shortcuts_node.removeChild(node)
        self.standalone_nodes.clear()
        for path in self.catalog_nodes.keys() | self.browser_catalogs.keys():
            for node in [self.catalog_nodes.get(path), *self.browser_catalogs.get(path, ())]:
                if node is None:
                    continue
                kind = node.data(0, USER_ROLE)
                node.setText(3, appmessage("loaded") if opened.get(kind) == path else "")
                for column, value in enumerate(file_metadata(path), 1):
                    node.setText(column, value)
                self.update_encryption(node, path)
                if kind in SDATA_EDITORS.values():
                    self.update_sdata_format(node, loaded.get(path))
        for kind, path in opened.items():
            if path is not None and path not in self.catalog_nodes:
                if kind in ("itm", "mlt", "client_model") or is_vehicle_mon(path):
                    continue
                self.client_node.setExpanded(True)
                self.standalone_nodes.append(self.make_catalog_node(self.shortcuts_node, path, appmessage("loaded"), kind=kind))

    def client_menu(self, position):
        node = self.tree.itemAt(position)
        menu = QMenu(self)
        if node is self.client_node:
            menu.addAction(self.open_workspace)
            if self.client_data is not None:
                menu.addAction(self.close_workspace)
        elif node is self.server_node:
            menu.addAction(appmessage("select_server_data"), lambda: self.configure_workspace("server"))
        elif node is self.database_node:
            menu.addAction(self.open_database)
            menu.addAction(self.detect_database)
        else:
            return
        if not self.legacy:
            menu.addAction(self.workspace_settings)
        menu.exec(self.tree.viewport().mapToGlobal(position))

    def update_server_node(self):
        node = self.server_node
        folder = self.server_data or self.server_folder
        status = (appmessage("selected") if self.server_folder else appmessage("detected")) if self.server_data else (
            appmessage("unavailable") if self.server_folder else appmessage("select_folder")
        )
        node.setText(3, status)
        detail = str(folder) if folder else appmessage("select_gx_server_folder")
        node.setToolTip(0, detail)
        node.setToolTip(3, detail)
        expanded = node.isExpanded() or node.childCount() == 0
        node.takeChildren()
        if (source := self.workspace_server_quest()) is not None and source.is_file():
            self.make_catalog_node(node, source, kind="server_quest")
        if self.server_data:
            path = find_child(find_child(self.server_data, "game"), "WorldDrops.ini")
            if path.is_file():
                self.make_catalog_node(node, path, kind="world_drops")
            if (folder := find_child(self.server_data, "game")).is_dir():
                self.make_catalog_node(node, find_child(folder, "ChaoticSquare.ini"), kind="chaotic_square")
                self.make_catalog_node(node, find_child(folder, "ItemBoxes.ini"), kind="item_boxes")
            if self.client_data is not None and (folder := find_child(self.server_data, "game")).is_dir():
                self.make_catalog_node(node, find_child(folder, "Synergy.ini"), kind="item_sets")
        if self.server_data and (maps := find_child(self.server_data, "maps")).is_dir():
            self.set_folder(QTreeWidgetItem(node, (maps.name,)), maps)
        node.setExpanded(expanded)

    def update_database_node(self):
        node = self.database_node
        connection = self.connection
        node.setText(3, connection.display_status)
        color = themes.current().connected if connection.editable else themes.current().read_only
        node.setForeground(3, QColor(color))
        tooltip = "\n".join(filter(None, (str(connection.path) if connection.path else "", connection.detail)))
        node.setToolTip(0, tooltip)
        node.setToolTip(3, tooltip)
        expanded = node.isExpanded() or not node.childCount()
        node.takeChildren()
        if connection.path:
            size, modified = file_metadata(connection.path)
            filename = QTreeWidgetItem(node, (connection.path.name, size, modified, ""))
            filename.setIcon(0, self.file_tree_icon(connection.path.suffix.casefold(), "sqlite"))
            filename.setData(0, USER_ROLE, "sqlite")
            filename.setToolTip(0, tooltip)
            filename.setToolTip(3, tooltip)
            if connection.connected:
                table = QTreeWidgetItem(filename, (TABLE, "", "", appmessage("editable") if connection.editable else appmessage("read_only")))
                table.setIcon(0, self.file_tree_icon(".sdata", "table"))
                table.setData(0, USER_ROLE, "sqlite")
                filename.setExpanded(True)
            node.setExpanded(expanded)

    def open_node(self, item, _):
        kind = item.data(0, USER_ROLE)
        if kind == "items":
            self.open_catalog(Path(item.data(0, PATH_ROLE)))
        elif kind == "cash":
            self.open_cash(Path(item.data(0, PATH_ROLE)))
        elif kind == "skills":
            self.open_skills(Path(item.data(0, PATH_ROLE)))
        elif kind == "npc_skills":
            self.open_skills(Path(item.data(0, PATH_ROLE)), npc=True)
        elif kind == "npc_quest":
            self.open_npcquest(Path(item.data(0, PATH_ROLE)))
        elif kind == "monsters":
            self.open_monsters(Path(item.data(0, PATH_ROLE)))
        elif kind == "world_drops":
            self.world_drops_window.open()
        elif kind == "item_sets":
            self.item_sets_window.open()
        elif kind == "chaotic_square":
            self.chaos_window.open()
        elif kind == "item_boxes":
            self.boxes_window.open()
        elif kind == "drops":
            self.drops_window.open()
        elif kind == "starter_items":
            self.starter_window.open()
        elif kind.startswith("defs_"):
            self.defs_windows[kind[5:]].open()
        elif kind == "auras":
            self.open_auras(Path(item.data(0, PATH_ROLE)))
        elif kind == "costumes":
            self.open_costumes(Path(item.data(0, PATH_ROLE)))
        elif kind == "ep8_table":
            self.open_binary_sdata(Path(item.data(0, PATH_ROLE)))
        elif kind == "client_model":
            self.open_client_model(Path(item.data(0, PATH_ROLE)))
        elif kind in self.model_tables:
            self.open_model_table(Path(item.data(0, PATH_ROLE)), kind=kind)
        elif kind == "asset":
            self.open_asset(Path(item.data(0, PATH_ROLE)))
        elif kind == "client":
            self.choose_workspace()
        elif kind == "server":
            self.configure_workspace("server")
        elif kind == "server_quest":
            if self.client_quests is not None:
                self.open_npcquest(self.client_quests)
            else:
                QMessageBox.information(self, appmessage("server_npcquest_sdata"),
                                        appmessage("select_client_data_with_npcquest_sdata_to_edit_and"))
        elif kind == "sqlite":
            if self.connection.connected:
                self.show_sqlite()
            else:
                self.choose_database()

    def show_catalog(self):
        if self.workspace is None or self.task is not None:
            return
        if not self.item_window.isVisible():
            self.item_window.move(self.frameGeometry().topLeft() + QPoint(60, 50))
        self.item_window.showNormal()
        self.item_window.raise_()
        self.item_window.activateWindow()

    def open_auras(self, path):
        try:
            dialog = AuraDialog(self, self.client_data or path.parent.parent, self.backup_folder())
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, appmessage("open_auras"), str(error))
            return
        dialog.exec()
        dialog.deleteLater()

    def open_costumes(self, path):
        try:
            catalog = CostumeCatalog.open(path)
            dialog = CostumeDialog(self, path, catalog, self.client_data or path.parent.parent, self.backup_folder())
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, appmessage("open_costumes"), str(error))
            return
        dialog.exec()
        dialog.deleteLater()
        self.update_catalog_nodes()

    def open_data_path(self, path, database=None):
        if self.legacy:
            database = None
            if path.is_dir() or path.suffix.casefold() == ".sah":
                self.open_legacy_client(path)
                return
            if binary_schema(path.name):
                self.open_binary_sdata(path)
                return
        filename = path.name.casefold()
        if filename == "auras.ini":
            self.open_auras(path)
            return
        if filename == "costumes.ini":
            self.open_costumes(path)
        elif filename == "cash.sdata":
            self.open_cash(path, database)
        elif filename == "skill.sdata":
            self.open_skills(path, database)
        elif filename == "npcskill.sdata":
            self.open_skills(path, database, npc=True)
        elif filename == "npcquest.sdata":
            self.open_npcquest(path)
        elif filename == "monster.sdata":
            self.open_monsters(path)
        elif client_model_type(path) is not None:
            self.open_client_model(path)
        elif path.suffix.casefold() in MODEL_EDITORS:
            self.open_model_table(path)
        elif path.suffix.casefold() in ASSET_EXTENSIONS or (not self.legacy and path.suffix.casefold() in (".svmap", ".wld")):
            self.open_asset(path)
        else:
            self.load(path, database)

    def open_catalog(self, source: Path):
        if self.task is not None:
            return
        if self.workspace is not None and self.workspace.source == source.resolve():
            self.show_catalog()
        elif not self.item_window.edits or self.confirm_discard(items_only=True):
            self.load(source)

    def open_client_catalog(self):
        if self.workspace is not None:
            self.show_catalog()
        elif self.client_catalog is not None:
            self.open_catalog(self.client_catalog)

    def open_client_cash(self):
        if source := self.cash_window.source or self.client_cash:
            self.open_cash(source)

    def open_client_skills(self, *, npc: bool = False):
        editor = self.npc_skill_window if npc else self.skill_window
        if source := editor.source or (self.client_npc_skills if npc else self.client_skills):
            self.open_skills(source, npc=npc)

    def open_client_npcquest(self):
        if source := self.quest_window.source or self.client_quests:
            self.open_npcquest(source)

    def update_actions(self):
        busy = self.task is not None
        self.open_source.setEnabled(not busy)
        self.open_cash_source.setEnabled(not busy)
        self.open_skill_source.setEnabled(not busy)
        self.open_npc_skill_source.setEnabled(not busy)
        self.open_quest_source.setEnabled(not busy)
        self.open_mon_source.setEnabled(not busy)
        self.open_itm_source.setEnabled(not busy)
        self.open_mlt_source.setEnabled(not busy)
        self.open_client_model_source.setEnabled(not busy)
        self.open_monster_source.setEnabled(not busy)
        self.open_asset_source.setEnabled(not busy)
        self.open_server_map_source.setEnabled(not busy)
        self.open_world_layout.setEnabled(not busy)
        self.new_world_layout.setEnabled(not busy)
        self.open_workspace.setEnabled(not busy)
        self.workspace_settings.setEnabled(not busy)
        self.close_workspace.setEnabled(not busy and (self.workspace is not None or self.cash_window.source is not None
                                                       or self.skill_window.source is not None
                                                       or self.npc_skill_window.source is not None
                                                       or self.quest_window.source is not None
                                                       or self.mon_window.source is not None
                                                       or self.itm_window.source is not None
                                                       or self.mlt_window.source is not None
                                                       or self.client_model_window.source is not None
                                                       or self.monster_window.source is not None
                                                       or self.client_data is not None))
        self.open_editor.setEnabled(not busy and (self.workspace is not None or self.client_catalog is not None))
        self.open_cash_editor.setEnabled(not busy and (self.cash_window.source is not None or self.client_cash is not None))
        self.open_skill_editor.setEnabled(not busy and (self.skill_window.source is not None or self.client_skills is not None))
        self.open_npc_skill_editor.setEnabled(not busy and (self.npc_skill_window.source is not None or self.client_npc_skills is not None))
        self.open_quest_editor.setEnabled(not busy and (self.quest_window.source is not None or self.client_quests is not None))
        self.open_database.setEnabled(not busy and self.connection_task is None)
        self.detect_database.setEnabled(not busy and self.connection_task is None)
        self.edit_database.setEnabled(not busy and self.connection.connected)
        if self.legacy:
            self.reopen_legacy_action.setEnabled(not busy and self.last_legacy_source is not None
                                                 and self.last_legacy_source.exists())
            self.extract_legacy_action.setEnabled(not busy and self.legacy_source is not None)
            if self.legacy_source is not None:
                convertible = any(path.name.casefold() in TARGET_CATALOGS and episode != "8"
                                  for path, episode in self.legacy_layouts.items())
            else:
                convertible = any(path.name.casefold() in TARGET_CATALOGS
                                  and getattr(catalog, "legacy_episode", None) != "8"
                                  for path, catalog in self.loaded_sdata().items())
            self.convert_legacy_action.setEnabled(not busy and convertible)
        self.item_window.setEnabled(not busy)
        self.cash_window.setEnabled(not busy)
        self.skill_window.setEnabled(not busy)
        self.npc_skill_window.setEnabled(not busy)
        self.quest_window.setEnabled(not busy)
        self.mon_window.setEnabled(not busy)
        self.itm_window.setEnabled(not busy)
        self.mlt_window.setEnabled(not busy)
        self.client_model_window.setEnabled(not busy)
        self.monster_window.setEnabled(not busy)
        self.sqlite_window.setEnabled(not busy)
        self.asset_window.setEnabled(not busy)
        self.asset_window.update_map_status()
        self.item_window.update_status()
        self.cash_window.update_actions()
        self.skill_window.update_actions()
        self.npc_skill_window.update_actions()
        self.quest_window.update_actions()
        self.mon_window.update_actions()
        self.itm_window.update_actions()
        self.mlt_window.update_actions()
        self.client_model_window.update_actions()
        self.monster_window.update_actions()
        self.drops_window.update_actions()
        self.starter_window.update_actions()
        for window in self.defs_windows.values():
            window.update_actions()
        self.world_drops_window.setEnabled(not busy)
        self.world_drops_window.update_actions()
        self.item_sets_window.setEnabled(not busy)
        self.item_sets_window.update_actions()
        self.chaos_window.setEnabled(not busy)
        self.chaos_window.update_actions()
        self.boxes_window.setEnabled(not busy)
        self.boxes_window.update_actions()
        if not busy and self.legacy_source:
            episode = f"EP{self.legacy_episode} · " if self.legacy_episode else ""
            self.statusBar().showMessage(f"{episode}{self.legacy_source.path}")
        elif not busy:
            directory = self.client_data or (self.data_root if self.workspace is not None else None)
            self.statusBar().showMessage(str(directory) if directory else appmessage("ready"))

    def confirm_discard(self, *, items_only: bool = False) -> bool:
        if not self.item_window.edits and (items_only or not any(
            editor.changed() for editor in (
                self.cash_window, self.skill_window, self.npc_skill_window, self.quest_window,
                self.mon_window, self.itm_window, self.mlt_window, self.client_model_window, self.monster_window,
                self.asset_window, self.drops_window, self.world_drops_window, self.item_sets_window, self.chaos_window, self.boxes_window,
                self.starter_window,
                *self.defs_windows.values(),
            )
        )):
            return True
        return QMessageBox.question(
            self, appmessage("unsaved_changes"), appmessage("discard_changes_to_item_sdata") if items_only else appmessage("discard_the_current_changes"),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) == QMessageBox.StandardButton.Discard

    def add_language_menu(self):
        chosen = language_code(self.settings.value(LANGUAGE_KEY, "en", type=str))
        country, _ = LANGUAGES[chosen]
        flag = "".join(chr(0x1F1E6 + ord(letter) - ord("A")) for letter in country)
        menu = self.languages_menu = QMenu(f"{flag} {appmessage('languages')}", self)
        self.menuBar().addMenu(menu)
        group = QActionGroup(menu)
        for code, (country, name) in LANGUAGES.items():
            action = menu.addAction(QIcon(str(RESOURCES / f"flag-{country}.png")), appmessage(name, locale=code))
            action.setCheckable(True)
            action.setChecked(code == chosen)
            action.triggered.connect(lambda checked=False, code=code: self.choose_language(code))
            group.addAction(action)

    def choose_language(self, code):
        previous = language_code(self.settings.value(LANGUAGE_KEY, "en", type=str))
        if code == previous:
            return
        self.settings.setValue(LANGUAGE_KEY, code)
        self.settings.sync()
        QMessageBox.information(self, appmessage("languages"), appmessage("language_restart"))

    def add_theme_menu(self):
        """Global appearance: the chosen theme is remembered in studio.ini."""
        menu = self.menuBar().addMenu(appmessage("theme"))
        group = QActionGroup(self)
        group.setExclusive(True)
        chosen = themes.resolve(self.settings.value(themes.THEME_KEY, themes.DEFAULT_THEME)).name
        for name in themes.THEMES:
            action = menu.addAction(appmessage(f"theme_{name.lower()}"))
            action.setCheckable(True)
            action.setChecked(name == chosen)
            action.triggered.connect(lambda _checked=False, name=name: self.choose_theme(name))
            group.addAction(action)

    def choose_theme(self, name):
        themes.apply_theme(QApplication.instance(), name)
        self.settings.setValue(themes.THEME_KEY, name)
        self.settings.sync()
        self.update_database_node()
        self.statusBar().showMessage(appmessage(f"theme_{name.lower()}"), 4000)

    def make_legacy_action(self, text, callback):
        action = QAction(text, self)
        action.triggered.connect(callback)
        return action

    def choose_legacy_archive(self):
        file, _ = QFileDialog.getOpenFileName(
            self, appmessage("open_client_archive"), str(self.legacy_open_directory()), "SAH (*.sah *.SAH)",
        )
        if file:
            self.open_legacy_client(Path(file))

    def open_legacy_client(self, path):
        if self.task is not None or not self.confirm_discard():
            return

        def read():
            source = LegacySource.open(path)
            if source.archive is None:
                try:
                    directory = self.resolve_client_data(source.path)
                except ValueError:
                    if not any(binary_schema(entry.path.name) for entry in source.entries):
                        raise
                else:
                    if directory != source.path:
                        source = LegacySource.open(directory)
            layouts, episode = inspect_source(source)
            temporary = None
            directory = source.path
            if source.archive:
                temporary = TemporaryDirectory(prefix="gx-client-")
                try:
                    directory = Path(temporary.name) / "data"
                    source.extract(directory)
                except Exception:
                    temporary.cleanup()
                    raise
            return source, directory, temporary, layouts, episode

        def loaded(result):
            source, directory, temporary, layouts, episode = result
            old_temp = self.legacy_temp
            self.legacy_source, self.legacy_temp = source, temporary
            self.legacy_layouts, self.legacy_episode = layouts, episode
            self.set_client_data(directory)
            self.save_legacy_source(path)
            self.update_actions()
            if old_temp is not None:
                old_temp.cleanup()

        self.run_task(appmessage("opening_client_data"), read, loaded)

    def legacy_open_directory(self):
        if self.last_legacy_source is not None:
            path = self.last_legacy_source
            if path.is_dir():
                return path
            if path.parent.is_dir():
                return path.parent
        return Path.home()

    def remember_legacy_source(self, path):
        if not self.legacy or (self.client_data and path.is_relative_to(self.client_data)):
            return
        self.save_legacy_source(path)

    def save_legacy_source(self, path):
        self.last_legacy_source = path.resolve()
        remember_path(self.settings, LEGACY_SOURCE_KEY, self.last_legacy_source, self.studio_dir)
        self.save_workspace_settings()
        self.reopen_legacy_action.setEnabled(self.task is None and self.last_legacy_source.exists())

    def reopen_legacy(self):
        if self.last_legacy_source is not None:
            self.open_data_path(self.last_legacy_source)

    def choose_binary_sdata(self):
        path, _ = QFileDialog.getOpenFileName(
            self, appmessage("open_ep8_client_table"), str(self.legacy_open_directory()), "SData (*.sdata *.SData *.SDATA)",
        )
        if path:
            self.open_binary_sdata(Path(path))

    def open_binary_sdata(self, source):
        if self.task is not None:
            return
        source = source.resolve()

        def loaded(table):
            self.remember_legacy_source(source)
            self.update_actions()
            dialog = BinaryTableDialog(source.name, table, self)
            dialog.exec()
            dialog.deleteLater()

        self.run_task(appmessage("loading_0", f'{source.name}'), lambda: BinarySData.open(source), loaded)

    def read_client_catalog(self, path, parser):
        if not self.legacy:
            return parser.open(path)
        name = next(name for name, catalog_type in TARGET_CATALOGS.items() if parser is catalog_type)
        catalog, episode = inspect_catalog(name, read_file(path))
        catalog.legacy_episode = episode
        if episode == "8" and parser is NPCQuestCatalog:
            translations = sorted((candidate for candidate in path.parent.iterdir()
                                   if candidate.name.casefold().startswith("npcquesttrans")
                                   and candidate.suffix.casefold() == ".sdata"),
                                  key=lambda candidate: (candidate.name.casefold() != "npcquesttrans_usa.sdata",
                                                         candidate.name.casefold()))
            for translation in translations:
                try:
                    attach_ep8_quest_translation(catalog, translation.name, read_file(translation))
                except (OSError, ValueError):
                    continue
                break
            else:
                catalog.legacy_text_status = appmessage("app_no_matching_translation_loaded")
        if self.legacy_temp and path.resolve().is_relative_to(Path(self.legacy_temp.name)):
            catalog.writable = False
            catalog.archive_preview = True
        return catalog

    def choose_legacy_output(self, title, name):
        path, _ = QFileDialog.getSaveFileName(self, title, str(Path.home() / name))
        return Path(path) if path else None

    def extract_legacy(self):
        if self.task is not None or self.legacy_source is None:
            return
        destination = self.choose_legacy_output(appmessage("choose_a_new_extraction_folder"), "legacy-data")
        if destination:
            source = self.legacy_source
            working_directory = self.client_data
            self.run_task(appmessage("extracting_client_data"),
                          lambda: (LegacySource.open(working_directory) if source.archive else source).extract(destination),
                          lambda count: self.statusBar().showMessage(appmessage("extracted_0_files_to_1", f'{count:,}', f'{destination}')))

    def convert_legacy(self):
        if self.task is not None:
            return
        source = self.legacy_source
        detected_episode = self.legacy_episode
        if source is not None:
            inputs = [(entry.path, lambda entry=entry: source.read_catalog(entry, MAX_BYTES))
                      for entry in source.entries if entry.path.name.casefold() in TARGET_CATALOGS]
        else:
            inputs = [(Path(path.name), lambda path=path: read_file(path)) for path in self.loaded_sdata()
                      if path.name.casefold() in TARGET_CATALOGS]

        def prepare():
            results = []
            for path, read in inputs:
                try:
                    raw = read()
                    _, episode = inspect_catalog(path.name, raw)
                    if episode == "8":
                        raise ValueError(appmessage("ep8_conversion_to_ep5_4_is_unavailable"))
                    episode = episode if episode in CONVERSION_EPISODES else detected_episode
                    if episode not in CONVERSION_EPISODES:
                        episode = "4.5"  # A validated shared layout needs only decryption.
                    data, losses = convert_catalog(path.name, raw, episode)
                except (OSError, ValueError) as error:
                    results.append((path, None, str(error)))
                else:
                    detail = "\n".join(f"  {count:,} {label}" for label, count in losses.items())
                    results.append((path, data, detail))
            return results

        self.run_task(appmessage("checking_catalogs_for_ep5_4_conversion"), prepare, self.review_legacy_conversion)

    def review_legacy_conversion(self, results):
        converted = [(path, data) for path, data, _ in results if data is not None]
        box = QMessageBox(self)
        box.setWindowTitle(appmessage("convert_to_ep5_4_gx"))
        box.setText(appmessage("0_of_1_catalogs_can_be_written_in_gx", f'{len(converted)}', f'{len(results)}'))
        box.setDetailedText("\n\n".join(f"{path}\n{detail or '  Ready for EP5.4'}" for path, _, detail in results))
        if not converted:
            box.setIcon(QMessageBox.Icon.Warning)
            box.exec()
            return
        if any(detail for _, _, detail in results):
            box.setInformativeText(appmessage("show_details_lists_values_that_will_change_and_catalogs"))
        save = box.addButton(appmessage("choose_output_folder"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        if box.clickedButton() != save:
            return
        destination = self.choose_legacy_output(appmessage("choose_a_new_ep5_4_output_folder"), "gx-ep5.4")
        if destination:
            source = self.legacy_source

            def write():
                if source is not None:
                    source.validate_destination(destination)
                with new_output_folder(destination) as staging:
                    for relative, data in converted:
                        output = staging / relative
                        output.parent.mkdir(parents=True, exist_ok=True)
                        with output.open("xb") as file:
                            file.write(data)

            self.run_task(appmessage("writing_ep5_4_catalogs"), write,
                          lambda _: self.statusBar().showMessage(appmessage("saved_0_catalogs_to_1", f'{len(converted)}', f'{destination}')))

    def configure_workspace(self, focus="client"):
        if self.task is None:
            WorkspaceDialog(self, focus).exec()

    def resolve_client_data(self, directory: Path) -> Path:
        directory = directory.resolve(strict=True)
        for candidate in (directory, find_child(directory, "data"), find_child(find_child(directory, "Client"), "data")):
            if candidate.is_dir() and (
                any(find(candidate) is not None for find in (
                    self.find_client_catalog, self.find_client_cash, self.find_client_skills,
                    self.find_client_npcquest, self.find_client_monsters,
                )) or self.find_client_skills(candidate, npc=True) is not None
                or self.find_client_models(candidate) or self.has_client_model_tables(candidate)
            ):
                return candidate.resolve()
        client = "Shaiya" if self.legacy else "Shaiya GX"
        raise ValueError(appmessage("select_a_0_client_install_folder_or_its_data", f'{client}'))

    def choose_workspace(self):
        if self.task is not None:
            return
        initial = (self.legacy_open_directory() if self.legacy else
                   self.client_data if self.client_data and self.client_data.is_dir() else Path.home())
        path = QFileDialog.getExistingDirectory(self, appmessage("select_client_data_folder"), str(initial))
        if not path:
            return
        if self.legacy:
            self.open_legacy_client(Path(path))
            return
        try:
            directory = self.resolve_client_data(Path(path))
        except (OSError, RuntimeError, ValueError) as error:
            QMessageBox.warning(self, appmessage("open_client_data") if self.legacy else appmessage("open_workspace_2"), str(error))
            return
        if directory == self.client_data or self.confirm_discard():
            self.set_client_data(directory)

    def apply_workspace(self, client, server, database) -> bool:
        if self.task is not None or (client != self.client_data and not self.confirm_discard()):
            return False
        changed = (server, database) != (self.server_folder, self.manual_database)
        self.server_folder, self.manual_database = server, database
        remember_path(self.settings, SERVER_FOLDER_KEY, server, self.studio_dir)
        remember_path(self.settings, DATABASE_KEY, database, self.studio_dir)
        if changed:
            self.server_data = server_data_folder(server) if server else None
            self.connection = DatabaseStatus(None, "Detecting…", appmessage("looking_for_gx_sqlite"))
            self.sqlite_window.hide()
        if client != self.client_data:
            self.set_client_data(client)
        else:
            self.save_workspace_settings()
            if changed:
                self.update_server_node()
                self.update_database_node()
                self.update_actions()
        if changed:
            self.refresh_connection()
        return True

    @staticmethod
    def find_client_catalog(directory: Path | None) -> Path | None:
        if directory is None:
            return None
        try:
            source = find_child(find_child(directory, "Item"), "Item.SData")
            return source.resolve() if source.is_file() else None
        except OSError:
            return None

    @staticmethod
    def find_client_cash(directory: Path | None) -> Path | None:
        if directory is None:
            return None
        try:
            for folder in (find_child(directory, "Item"), directory):
                source = find_child(folder, "Cash.SData")
                if source.is_file():
                    return source.resolve()
        except OSError:
            pass
        return None

    @staticmethod
    def find_client_skills(directory: Path | None, *, npc: bool = False) -> Path | None:
        if directory is None:
            return None
        try:
            catalog = NPCSkillCatalog if npc else SkillCatalog
            source = find_child(find_child(directory, "Monster" if npc else "Character"), catalog.filename)
            return source.resolve() if source.is_file() else None
        except OSError:
            return None

    @staticmethod
    def find_client_npcquest(directory: Path | None) -> Path | None:
        if directory is None:
            return None
        source = find_child(find_child(directory, "Npc"), NPCQuestCatalog.filename)
        return source.resolve() if source.is_file() else None

    @staticmethod
    def find_client_monsters(directory: Path):
        source = find_child(find_child(directory, "Monster"), "Monster.SData")
        return source.resolve() if source.is_file() else None

    @staticmethod
    def find_client_models(directory: Path | None):
        if directory is None:
            return ()
        return tuple(path for folder, name in MON_TABLES
                     if (path := find_child(find_child(directory, folder), name)).is_file())

    @staticmethod
    def has_client_model_tables(directory: Path):
        items, characters = (find_child(directory, folder) for folder in ("Item", "Character"))
        if items.is_dir() and any(path.suffix.casefold() in (".itm", ".it2") and path.is_file() for path in items.iterdir()):
            return True
        if characters.is_dir() and any(
            path.suffix.casefold() in (".mlt", ".alt") and path.is_file()
            for race in characters.iterdir() if race.is_dir()
            for path in race.iterdir()
        ):
            return True
        return find_child(directory, "cloak").is_dir()

    def set_client_data(self, directory: Path | None, *, check_text=True):
        if directory != self.client_data or directory is None:
            self.item_window.clear_workspace()
            self.cash_window.clear()
            self.skill_window.clear()
            self.npc_skill_window.clear()
            self.quest_window.clear()
            self.mon_window.clear()
            self.itm_window.clear()
            self.mlt_window.clear()
            self.client_model_window.clear()
            self.monster_window.clear()
            self.drops_window.clear()
            self.starter_window.clear()
            for window in self.defs_windows.values():
                window.clear()
            self.asset_window.clear()
            self.asset_window.close()
            self.workspace = None
        self.client_data = directory
        self.client_catalog = self.find_client_catalog(directory)
        self.client_cash = self.find_client_cash(directory)
        self.client_skills = self.find_client_skills(directory)
        self.client_npc_skills = self.find_client_skills(directory, npc=True)
        self.client_quests = self.find_client_npcquest(directory)
        if not self.legacy:
            remember_path(self.settings, CLIENT_ROOT_KEY, directory, self.studio_dir)
            self.save_workspace_settings()
        self.populate_tree()
        self.update_actions()
        if check_text:
            self.check_text_encoding()

    def save_workspace_settings(self):
        self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            QMessageBox.warning(self, appmessage("workspace_settings_2"), appmessage("could_not_save_the_workspace_settings_in_0", f'{self.settings.fileName()}'))

    def choose_source(self):
        initial = str(self.legacy_open_directory()) if self.legacy else str(self.client_data or "")
        path, _ = QFileDialog.getOpenFileName(self, appmessage("open_item_sdata_2"), initial, "SData (*.sdata *.SData);;All Files (*)")
        if path:
            self.open_catalog(Path(path))

    def choose_cash_source(self):
        initial = str(self.legacy_open_directory()) if self.legacy else str(self.client_data or "")
        path, _ = QFileDialog.getOpenFileName(self, appmessage("open_cash_sdata_2"), initial, "SData (*.sdata *.SData)")
        if path:
            self.open_cash(Path(path))

    def choose_skill_source(self, *, npc: bool = False):
        initial = str(self.legacy_open_directory()) if self.legacy else str(self.client_data or "")
        filename = NPCSkillCatalog.filename if npc else SkillCatalog.filename
        path, _ = QFileDialog.getOpenFileName(self, appmessage("open_0", f'{filename}'), initial, "SData (*.sdata *.SData)")
        if path:
            self.open_skills(Path(path), npc=npc)

    def choose_npcquest_source(self):
        initial = str(self.legacy_open_directory()) if self.legacy else str(self.client_data or "")
        path, _ = QFileDialog.getOpenFileName(self, appmessage("open_client_npcquest_sdata"), initial, "SData (*.sdata *.SData)")
        if path:
            self.open_npcquest(Path(path))

    def check_mipmaps(self):
        if self.client_data is None:
            QMessageBox.information(self, appmessage("texture_mipmaps"), appmessage("open_a_client_data_folder_first"))
            return
        MipmapDialog(self, self.client_data, self.backup_folder()).exec()

    def convert_utf8(self):
        """Close the client data, convert it and open it again."""
        data, title = self.client_data, appmessage("convert_text_to_utf_8_2")
        if data is None:
            QMessageBox.information(self, title, appmessage("open_a_client_data_folder_first"))
            return
        if self.task is not None:
            QMessageBox.information(self, title, appmessage("wait_for_the_current_operation_to_finish"))
            return
        if not self.confirm_discard():
            return
        server_quest = self.workspace_server_quest()
        self.set_client_data(None)
        remember_path(self.settings, CLIENT_ROOT_KEY, data, self.studio_dir)  # Kept if Studio is interrupted
        self.save_workspace_settings()
        try:
            Utf8Dialog(self, data, self.backup_folder(), server_quest).exec()
        finally:
            self.set_client_data(data, check_text=False)

    def check_text_encoding(self):
        """Look for text outside UTF-8 in the background and offer to convert it."""
        data = self.client_data
        if self.legacy or data is None or not data.is_dir() or str(data) in utf8_ignored(self.settings):
            return
        server_quest = self.workspace_server_quest()
        task = Task(lambda: (data, len(utf8_text.scan(data, server_quest)[0])))
        self.text_tasks.append(task)
        task.signals.done.connect(self.text_encoding_checked)
        QThreadPool.globalInstance().start(task)

    @Slot(object)
    def text_encoding_checked(self, result):
        data, count = result
        if not count or data != self.client_data or self.text_prompt is not None or not self.isVisible():
            return
        box = self.text_prompt = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(appmessage("text_in_an_older_encoding"))
        box.setText(appmessage("0_file_s_in_this_client_data_contain_text", f'{count}'))
        box.setInformativeText(
            appmessage("gx_uses_utf_8_so_names_and_dialogue_may")
        )
        convert = box.addButton(appmessage("convert"), QMessageBox.ButtonRole.AcceptRole)
        box.setEscapeButton(box.addButton(appmessage("not_now"), QMessageBox.ButtonRole.RejectRole))
        box.setDefaultButton(convert)
        # The message box does not keep the Python object of its checkbox alive.
        self.text_prompt_ignore = QCheckBox(appmessage("do_not_ask_again_for_this_folder"), box)
        box.setCheckBox(self.text_prompt_ignore)

        self.text_prompt_folder = data
        box.accepted.connect(self.text_prompt_accepted)
        # Handled once the message box has finished closing.
        box.finished.connect(self.text_prompt_closed, Qt.ConnectionType.QueuedConnection)
        box.open()

    @Slot()
    def text_prompt_accepted(self):
        self.text_prompt_convert = True

    @Slot()
    def text_prompt_closed(self):
        box, self.text_prompt = self.text_prompt, None
        convert, self.text_prompt_convert = self.text_prompt_convert, False
        if self.text_prompt_ignore.isChecked():
            ignore_utf8(self.settings, self.text_prompt_folder)
            self.save_workspace_settings()
        self.text_prompt_ignore = None
        box.deleteLater()
        if convert and self.text_prompt_folder == self.client_data:
            self.convert_utf8()

    def choose_mon_source(self):
        initial = str(self.legacy_open_directory()) if self.legacy else str(self.client_data or "")
        path, _ = QFileDialog.getOpenFileName(self, appmessage("open_mon_model_table"), initial, "MON files (*.mon *.MON)")
        if path:
            self.open_mon(Path(path))

    def open_mon(self, source: Path, *, reload=False):
        self.open_model_table(source, reload=reload, kind="mon")

    def choose_itm_source(self):
        initial = str(find_child(self.client_data, "Item")) if self.client_data else ""
        path, _ = QFileDialog.getOpenFileName(self, appmessage("open_itm_model_table"), initial, ItmWindow.file_filter)
        if path:
            self.open_itm(Path(path))

    def open_itm(self, source: Path, *, reload=False):
        self.open_model_table(source, reload=reload, kind="itm")

    def choose_mlt_source(self):
        initial = str(find_child(self.client_data, "Character")) if self.client_data else ""
        path, _ = QFileDialog.getOpenFileName(self, appmessage("open_mlt_model_table"), initial, MltWindow.file_filter)
        if path:
            self.open_mlt(Path(path))

    def open_mlt(self, source: Path, *, reload=False):
        self.open_model_table(source, reload=reload, kind="mlt")

    def choose_client_model(self):
        initial = self.client_model_window.source
        initial = str(initial.parent if initial else self.client_data or "")
        path, _ = QFileDialog.getOpenFileName(self, appmessage("open_animation_or_cloak_table"), initial, AUX_FILTER)
        if path:
            self.open_client_model(Path(path))

    def open_client_model(self, source: Path, *, reload=False):
        if self.task is not None:
            return
        source = source.resolve()
        catalog_type = client_model_type(source)
        if catalog_type is None:
            QMessageBox.warning(self, appmessage("open_client_table"), appmessage("select_an_alt_pc_ctl_or_cloak_emblem_table"))
            return
        editor = self.client_model_window
        if source == editor.source and not reload:
            self.show_editor(editor)
            return
        if editor.changed() and QMessageBox.question(
            editor, appmessage("unsaved_changes"), appmessage("discard_the_staged_client_table_edits"),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Discard:
            return
        selected = max(0, editor.table.currentRow()) if source == editor.source else 0

        def loaded(catalog):
            editor.load(source, catalog, selected)
            self.update_catalog_nodes()
            self.show_editor(editor)

        self.run_task(appmessage("loading_0", f'{source.name}'), lambda: catalog_type.open(source), loaded)

    def choose_monsters(self):
        initial = str(find_child(self.client_data, "Monster")) if self.client_data else ""
        path, _ = QFileDialog.getOpenFileName(self, appmessage("open_monster_sdata_2"), initial, "SData (*.sdata *.SData)")
        if path:
            self.open_monsters(Path(path))

    def open_monsters(self, source: Path, *, reload=False):
        if self.task is not None:
            return
        source = source.resolve()
        editor = self.monster_window
        same = source == editor.source
        if same and not reload:
            self.show_editor(editor)
            return
        if (bool(editor.client_edits) if same else editor.changed()) and QMessageBox.question(
            editor, appmessage("unsaved_changes"), appmessage("discard_staged_client_edits") if same else appmessage("discard_the_staged_monster_edits"),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Discard:
            return
        database = self.connection.path if self.connection.connected else None
        workspace = self.client_data
        selected = editor.selected()

        def read():
            catalog = self.read_client_catalog(source, MonsterCatalog)
            model_path = find_child(source.parent, "monster.MON")
            if not model_path.is_file() and workspace is not None:
                model_path = find_child(find_child(workspace, "Monster"), "monster.MON")
            models = ()
            if model_path.is_file():
                try:
                    models = MonCatalog.open(model_path).records
                except (OSError, ValueError):
                    pass
            references = self.monster_references(model_path.parent, workspace or model_path.parent.parent)
            rows, drops, status = {}, None, ""
            if database is not None and not same:
                try:
                    rows, drops = read_monster_db(database)
                except (OSError, ValueError, SQLiteError) as error:
                    status = str(error)
            return catalog, model_path.parent, models, rows, drops, status, references

        def loaded(result):
            catalog, folder, models, rows, drops, status, references = result
            if same:
                editor.load_client(source, catalog, folder, models, references)
                editor.refresh(selected)
            else:
                editor.load(source, catalog, folder, models, database if not status else None, rows, drops, status, references)
            self.remember_legacy_source(source)
            self.update_catalog_nodes()
            self.show_editor(editor)
            if editor.database is None and not editor.database_status:
                editor.reload_sqlite()

        self.run_task(appmessage("loading_monster_sdata"), read, loaded)

    def monster_references(self, folder, workspace):
        skill_names, grades = {}, {}
        try:
            skills = self.read_client_catalog(find_child(folder, "NpcSkill.SData"), NPCSkillCatalog)
            for identifier in sorted(skills.records):
                skill_names.setdefault(identifier[0], str(skills.value(identifier, SKILL_FIELDS_BY_NAME["Name"])))
        except (OSError, ValueError):
            pass
        try:
            items_source = self.find_client_catalog(workspace)
            if items_source is not None:
                catalog = self.read_client_catalog(items_source, Catalog)
                for item_id, item in catalog.items.items():
                    grade = catalog.value(item, FIELDS_BY_NAME["Grade"])
                    if grade:
                        grades.setdefault(grade, []).append((item_id, str(catalog.value(item, FIELDS_BY_NAME["Name"]))))
        except (OSError, ValueError):
            pass
        return skill_names, grades

    def choose_asset_source(self):
        initial = str(self.asset_window.source.parent if self.asset_window.source else self.client_data or "")
        path, _ = QFileDialog.getOpenFileName(self, appmessage("open_client_asset") if self.legacy else appmessage("open_gx_asset"), initial, ASSET_FILTER)
        if path:
            self.open_asset(Path(path))

    def choose_world_layout(self):
        if self.task is not None or self.legacy:
            return
        initial = find_child(self.client_data, "world") if self.client_data else Path.home()
        path, _ = QFileDialog.getOpenFileName(self, appmessage("open_world_layout_2"), str(initial), "World Layout (*.wld *.WLD)")
        if path:
            self.open_asset(Path(path))

    def create_world_layout(self):
        from PySide6.QtWidgets import QInputDialog

        from .wld import WorldLayout

        if self.task is not None or self.legacy or not self.asset_window.confirm_discard():
            return
        kind, ok = QInputDialog.getItem(self, appmessage("new_world_layout_2"), appmessage("map_type"), ("Field", "Dungeon"), 0, False)
        if not ok:
            return
        size = 1024
        if kind == "Field":
            size, ok = QInputDialog.getInt(self, appmessage("new_field"), appmessage("even_map_size"), size, 2, 8192, 2)
            if not ok:
                return
        initial = find_child(self.client_data, "world") if self.client_data else Path.home()
        path, _ = QFileDialog.getSaveFileName(
            self, appmessage("new_world_layout_2"), str(initial), "World Layout (*.wld)", options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not path:
            return
        source = Path(path)
        if source.suffix.casefold() != ".wld":
            source = source.with_suffix(".wld")
        if source.exists():
            QMessageBox.warning(self, appmessage("new_world_layout_2"), appmessage("choose_a_filename_that_does_not_exist"))
            return
        try:
            data = WorldLayout.new(b"FLD" if kind == "Field" else b"DUN", size)
        except ValueError as error:
            QMessageBox.warning(self, appmessage("new_world_layout_2"), str(error))
            return
        self.asset_window.load(source.resolve(), ("world_layout", (data, True)))
        self.show_editor(self.asset_window)

    def choose_server_map(self):
        if self.task is not None or self.legacy:
            return
        initial = find_child(self.server_data, "maps") if self.server_data else Path.home()
        path, _ = QFileDialog.getOpenFileName(self, appmessage("open_server_map_2"), str(initial), "Server Map (*.svmap *.SVMAP)")
        if path:
            self.open_asset(Path(path))

    def open_asset(self, source: Path):
        if self.task is not None:
            return
        source = source.resolve()
        viewer = self.asset_window
        if viewer.source == source and viewer.mode in ("server_map", "world_layout"):
            self.show_editor(viewer)
            return
        if not viewer.confirm_discard():
            return
        workspace = self.client_data

        def loaded(document):
            viewer.load(source, document)
            self.show_editor(viewer)

        server_data = self.server_data
        self.run_task(appmessage("opening_asset"), lambda: read_document(source, workspace, server_data), loaded)

    def open_model_table(self, source: Path, *, reload=False, kind=None):
        if self.task is not None:
            return
        kind = kind or MODEL_EDITORS.get(source.suffix.casefold())
        source = source.resolve()
        if kind not in self.model_tables or (kind == "mlt" and source.suffix.casefold() != ".mlt"):
            QMessageBox.warning(self, appmessage("open_model_table"), appmessage("select_a_mon_itm_it2_or_mlt_file"))
            return
        editor, catalog_type = self.model_tables[kind]
        filename = kind.upper()
        if source == editor.source and not reload:
            self.show_editor(editor)
            return
        if editor.changed() and QMessageBox.question(
            editor, appmessage("unsaved_changes"), appmessage("discard_the_current_0_edits", f'{filename}'),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Discard:
            return

        def loaded(catalog):
            editor.load(source, catalog)
            self.update_catalog_nodes()
            self.show_editor(editor)

        self.run_task(appmessage("loading_0", f'{filename}'), lambda: catalog_type.open(source), loaded)

    def open_npcquest(self, source: Path, *, reload=False):
        if self.task is not None:
            return
        editor = self.quest_window
        source = source.resolve()
        if editor.source == source and not reload:
            self.show_editor(editor)
            return
        if editor.changed() and QMessageBox.question(
            editor, appmessage("unsaved_changes"), appmessage("discard_changes_to_npcquest_sdata"),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Discard:
            return
        target = self.quest_server_target(source)

        def read():
            client = self.read_client_catalog(source, NPCQuestCatalog)
            return client, self.read_quest_server(source, target)

        def loaded(result):
            client, (server_path, server, failure) = result
            self.quest_link_path = target
            editor.load(source, client, server_path, server, failure)
            self.remember_legacy_source(source.resolve())
            self.update_catalog_nodes()
            self.show_editor(editor)

        self.run_task(appmessage("loading_npcquest_sdata"), read, loaded)

    @staticmethod
    def quest_server_key(source: Path) -> str:
        root = source.parent.parent if source.parent.name.casefold() == "npc" else source.parent
        return f"{QUEST_SERVER_KEY}/{root.as_posix()}"

    def quest_server_target(self, source: Path) -> Path | None:
        if self.legacy:
            return None
        if source == self.client_quests and (self.server_folder or self.server_data):
            return self.workspace_server_quest()
        return workspace_path(self.settings, self.quest_server_key(source), self.studio_dir)

    def workspace_server_quest(self) -> Path | None:
        return self.server_data / "game" / NPCQuestCatalog.filename if self.server_data else None

    @staticmethod
    def read_quest_server(source: Path, target: Path | None):
        if target is None:
            return None, None, ""
        try:
            validate_targets([source, target])
            return target.resolve(), NPCQuestCatalog.open(target), ""
        except (OSError, ValueError) as error:
            return None, None, f"{target}\n{error}"

    def refresh_quest_link(self):
        editor = self.quest_window
        if self.task is not None or editor.source is None:
            return
        source = editor.source
        target = self.quest_server_target(source)
        if target == self.quest_link_path:
            return
        if target is None:
            self.quest_link_path = None
            editor.link_server(None, None)
            return

        def linked(result):
            self.quest_link_path = target
            editor.link_server(*result)

        self.run_task(appmessage("reading_server_npcquest_sdata"), lambda: self.read_quest_server(source, target), linked)

    def choose_npcquest_server(self):
        editor = self.quest_window
        if self.task is not None or editor.source is None:
            return
        if editor.source == self.client_quests:
            self.configure_workspace("server")
            return
        candidate = editor.server_path or self.quest_server_target(editor.source)
        path, _ = QFileDialog.getOpenFileName(
            editor, appmessage("select_gx_world_npcquest_sdata"),
            str(candidate.parent if candidate else editor.source.parent), "SData (*.sdata *.SData)",
        )
        if not path:
            return
        source, server_path = editor.source, Path(path).resolve()

        def read():
            validate_targets([source, server_path])
            return NPCQuestCatalog.open(server_path)

        def linked(catalog):
            remember_path(self.settings, self.quest_server_key(source), server_path, self.studio_dir)
            self.save_workspace_settings()
            self.quest_link_path = server_path
            editor.link_server(server_path, catalog)

        self.run_task(appmessage("reading_server_npcquest_sdata"), read, linked)

    def reload_npcquest(self):
        if self.quest_window.source is not None:
            self.open_npcquest(self.quest_window.source, reload=True)

    def save_npcquest(self):
        self.write_npcquest(full=False)

    def install_npcquest(self):
        self.write_npcquest(full=True)

    def write_npcquest(self, *, full):
        editor = self.quest_window
        if (self.task is not None or editor.source is None or not (editor.install if full else editor.save).isEnabled()):
            return
        source, catalog, draft = editor.source, editor.catalog, editor.draft.draft()
        if self.quest_server_target(source) != self.quest_link_path:
            self.refresh_quest_link()
            return
        server_path, server = editor.server_path, editor.server
        title = appmessage("install_npcquest_rules") if full else appmessage("save_npcquest")
        text = appmessage("confirm_install_npcquest_rules") if full else (
            appmessage("confirm_sync_npcquest_rules") if server else
            appmessage("confirm_save_npcquest_client") if self.legacy else
            appmessage("confirm_save_npcquest_client_only")
        )
        confirmation = QMessageBox(QMessageBox.Icon.Question, title, "", parent=editor)
        confirmation.setTextFormat(Qt.TextFormat.PlainText)
        confirmation.setText(text)
        details = f"{appmessage('client_0', envelope_message(file_envelope(source)))}\n{source}"
        if server_path:
            server_label = appmessage("server_envelope", envelope_message(file_envelope(server_path)))
            details += f"\n\n{server_label}\n{server_path}\n\n" + appmessage("npcquest_envelope_note")
        confirmation.setInformativeText(appmessage("0_dated_backups_1", f'{details}', f'{self.backup_folder()}'))
        confirmation.setStandardButtons(QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel)
        confirmation.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if full:
            confirmation.button(QMessageBox.StandardButton.Save).setText(appmessage("install_2"))
        if confirmation.exec() != QMessageBox.StandardButton.Save:
            return
        backups = self.backup_folder()

        def write():
            return save_quest_catalog(source, catalog, draft, backups, server_path, server, full=full)

        def saved(result):
            backup, client, server_result = result
            editor.load(source, client, server_path, server_result)
            self.update_server_node()
            self.update_catalog_nodes()
            restart = appmessage("app_restart_gx_world_to_load_the_updated_server_rules") if server_result and server_result.raw != server.raw else ""
            QMessageBox.information(editor, title, appmessage("saved_backups_0_1", f'{backup}', f'{restart}'))

        self.run_task(appmessage("writing_npcquest_files"), write, saved)

    def export_npcquest(self):
        editor = self.quest_window
        if self.task is not None or editor.source is None:
            return
        filename, _ = QFileDialog.getSaveFileName(
            editor, appmessage("export_client_npcquest_copy"), str(editor.source.with_name("NpcQuest-copy.SData")), "SData (*.sdata *.SData)",
        )
        if not filename:
            return
        destination, catalog, draft = Path(filename).resolve(), editor.catalog, editor.draft.draft()
        if any(destination == path or (destination.exists() and destination.samefile(path))
               for path in (editor.source, editor.server_path) if path is not None):
            QMessageBox.warning(editor, appmessage("export_npcquest"), appmessage("choose_a_new_path_for_the_export_use_save"))
            return
        self.run_task(appmessage("exporting_npcquest_sdata"), lambda: replace_file(destination, catalog.encode(draft), allow_create=True),
                      lambda _: QMessageBox.information(editor, appmessage("export_npcquest"), appmessage("exported_to_0", f'{destination}')))

    def open_cash(self, source: Path, database: Path | None = None, *, reload: bool = False):
        if self.task is not None:
            return
        source = source.resolve()
        if self.cash_window.source == source and not reload:
            self.show_cash()
            return
        if self.cash_window.changed() and QMessageBox.question(
            self.cash_window, appmessage("unsaved_changes"), appmessage("discard_changes_to_cash_sdata"),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Discard:
            return

        def loaded(catalog):
            data = source.parent.parent if source.parent.name.casefold() == "item" else source.parent
            if not find_child(data, "interface").is_dir() and self.client_data:
                data = self.client_data
            self.cash_window.load(source, catalog, data, database)
            self.remember_legacy_source(source.resolve())
            self.update_catalog_nodes()
            self.show_cash()

        self.run_task(appmessage("loading_cash_sdata"), lambda: self.read_client_catalog(source, CashCatalog), loaded)

    def show_cash(self):
        self.show_editor(self.cash_window)

    def show_editor(self, editor):
        has_geometry = isinstance(editor, (SkillWindow, NPCQuestWindow, MonWindow, ItmWindow, MltWindow,
                                           ClientModelWindow, MonsterWindow))
        if not editor.isVisible():
            if not has_geometry or not editor.restore_window():
                editor.move(self.frameGeometry().topLeft() + QPoint(60, 50))
        if editor is self.asset_window and editor.mode == "world_layout":
            editor.showMaximized()
            if editor.preview_temp is None:
                editor.open_world_preview()
        elif has_geometry and not editor.isMinimized():
            editor.show()
        else:
            editor.showNormal()
        editor.raise_()
        editor.activateWindow()

    def open_skills(self, source: Path, database: Path | None = None, *, reload: bool = False, npc: bool = False):
        if self.task is not None:
            return
        editor = self.npc_skill_window if npc else self.skill_window
        other = SkillCatalog.filename if npc else NPCSkillCatalog.filename
        if source.name.casefold() == other.casefold():
            QMessageBox.warning(self, appmessage("open_skill_catalog"), appmessage("use_open_0_for_this_catalog", f'{other}'))
            return
        source = source.resolve()
        if editor.source == source and not reload:
            self.show_editor(editor)
            return
        if editor.changed() and QMessageBox.question(
            editor, appmessage("unsaved_changes"), appmessage("discard_changes_to_0", f'{editor.filename}'),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Discard:
            return

        def loaded(catalog):
            data = source.parent.parent if source.parent.name.casefold() == editor.folder.casefold() else source.parent
            if not find_child(data, "interface").is_dir() and self.client_data:
                data = self.client_data
            editor.load(source, catalog, data, database)
            self.remember_legacy_source(source.resolve())
            self.update_catalog_nodes()
            self.show_editor(editor)

        self.run_task(appmessage("loading_0", f'{editor.filename}'), lambda: self.read_client_catalog(source, editor.catalog_type), loaded)

    def reload_skills(self, editor: SkillWindow | None = None):
        editor = editor or self.skill_window
        if editor.source is not None:
            self.open_skills(editor.source, editor.database_path, reload=True, npc=editor.npc)

    def reload_cash(self):
        if self.cash_window.source is not None:
            self.open_cash(self.cash_window.source, self.cash_window.database_path, reload=True)

    def reload_items(self):
        if self.workspace is not None and self.task is None and (
            not self.item_window.edits or self.confirm_discard(items_only=True)
        ):
            self.load(self.workspace.source, self.workspace.database_path, keep_data=True)

    def choose_database(self):
        if self.task is not None or self.connection_task is not None:
            return
        directory = str(self.connection.path.parent) if self.connection.path else ""
        path, _ = QFileDialog.getOpenFileName(
            self, appmessage("select_gx_sqlite"), directory, "SQLite (*.sqlite *.sqlite3 *.db);;All Files (*)",
        )
        if path:
            self.apply_workspace(self.client_data, self.server_folder, Path(path).resolve())

    def detect_automatically(self):
        if self.manual_database is not None:
            self.apply_workspace(self.client_data, self.server_folder, None)
        else:
            self.refresh_connection()

    def refresh_connection(self):
        if self.connection_task is not None:
            return
        manual, server = self.manual_database, self.server_folder
        self.connection_request = manual, server

        def detect():
            status = connect_gx(manual, server)
            folder = server_data_folder(server) if server else detect_server_data(status.path if status.connected else None)
            return status, folder

        self.connection_task = Task(detect)
        self.connection_task.signals.done.connect(self.connection_finished)
        self.connection_task.signals.failed.connect(self.connection_failed)
        self.update_actions()
        QThreadPool.globalInstance().start(self.connection_task)

    @Slot(object)
    def connection_finished(self, payload):
        request = self.connection_request
        self.connection_task = None
        self.connection_request = None
        if request != (self.manual_database, self.server_folder):
            self.refresh_connection()
            return
        result, folder = payload
        if folder != self.server_data:
            self.server_data = folder
            self.update_server_node()
        changed = self.connection != result
        if changed:
            previous_path = self.connection.path
            self.connection = result
            self.update_database_node()
            if self.sqlite_window.isVisible():
                if previous_path != result.path or not result.connected:
                    self.sqlite_window.hide()
                else:
                    self.sqlite_window.connection = result
                    self.sqlite_window.path.setText(f"{result.display_status} · {result.path}")
        self.update_actions()
        editor = self.monster_window
        if changed and editor.source is not None:
            editor.refresh(editor.selected())
            if (editor.isVisible() and result.connected and not editor.sqlite_loaded()
                    and not editor.sql_edits and not editor.drop_edits):
                editor.reload_sqlite()
        self.refresh_quest_link()

    @Slot(str)
    def connection_failed(self, message: str):
        self.connection_finished((DatabaseStatus(None, "Unavailable", message), self.server_data))

    def client_descriptions(self) -> dict[int, str]:
        model = self.item_window.model
        if model is not None:
            return {item.item_id: str(model.value(item, "Description")) for item in model.items}
        if self.client_catalog is None:
            return {}
        try:
            catalog = Catalog.open(self.client_catalog)
        except (OSError, ValueError):
            return {}
        field = FIELDS_BY_NAME["Description"]
        return {item.item_id: str(catalog.value(item, field)) for item in catalog.items.values()}

    def cash_item_entries(self) -> dict[int, ItemEntry]:
        model = self.item_window.model
        cash_assets = self.cash_window.icons
        item_source = self.find_client_catalog(cash_assets.data) if cash_assets is not None else self.client_catalog
        if model is not None and model.workspace.source == item_source:
            items, value = model.items, model.value
        else:
            catalog = None
            if item_source is not None:
                try:
                    catalog = Catalog.open(item_source)
                except (OSError, ValueError):
                    pass
            if catalog is None:
                return self.cash_database_item_entries()
            items = catalog.items.values()

            def value(item, name):
                return catalog.value(item, FIELDS_BY_NAME[name])

        return {
            item.item_id: ItemEntry(item.item_id, str(value(item, "Name")).strip() or appmessage("item_boxes_view_unnamed_item"),
                                    str(value(item, "Description")), int(value(item, "Icon")))
            for item in items
        }

    def cash_database_item_entries(self) -> dict[int, ItemEntry]:
        path = self.cash_window.database_path or (self.connection.path if self.connection.connected else None)
        if path is None:
            return {}
        try:
            with closing(read_database(path)) as database:
                rows = database.execute(
                    f'SELECT "ItemID", "ItemName" FROM "{TABLE}" '
                    'WHERE "Type" BETWEEN 1 AND 255 AND "TypeID" BETWEEN 1 AND 255 '
                    'AND "ItemID" = "Type" * 1000 + "TypeID"',
                )
                return {item_id: ItemEntry(item_id, str(name or "").strip() or appmessage("item_boxes_view_unnamed_item")) for item_id, name in rows}
        except (OSError, SQLiteError):
            return {}

    def client_assets(self) -> ModelAssets | None:
        model = self.item_window.model
        if model is not None:
            return model.assets
        return ModelAssets(self.client_data) if self.client_data is not None else None

    def client_debuff_assets(self) -> DebuffAssets | None:
        model = self.item_window.model
        if model is not None:
            return model.npc_skills, model.debuff_item_icon
        if self.client_data is None:
            return None
        skills = NPCSkillAssets(ModelAssets(self.client_data))
        if self.client_catalog is None:
            return skills, None
        try:
            catalog = Catalog.open(self.client_catalog)
        except (OSError, ValueError):
            return skills, None
        lapis = [item for item in catalog.items.values() if item.family in LAPIS_DEBUFF_FAMILIES]
        icons = ItemIcons(self.client_data)

        def debuff_icon(code: int) -> QPixmap:
            return icons.debuff_icon(lapis, lambda item, field: catalog.value(item, FIELDS_BY_NAME[field]), code)

        return skills, debuff_icon

    def show_sqlite(self, *, activate: bool = True):
        connection = self.connection
        if not connection.connected or connection.path is None or self.task is not None:
            return
        path = connection.path

        def loaded(rows):
            if self.connection.connected and self.connection.path == path:
                self.sqlite_window.load(self.connection, rows, activate=activate)

        self.run_task(appmessage("reading_sqlite"), lambda: read_catalog(path), loaded)

    def save_sqlite(self, path, item_id, before, changes):
        if self.task is not None or not self.connection.editable or self.connection.path != path:
            QMessageBox.warning(self.sqlite_window, appmessage("sqlite"), appmessage("the_database_connection_changed"))
            return

        def saved(backup):
            self.sqlite_window.apply_changes(item_id, changes)
            self.sqlite_window.statusBar().showMessage(appmessage("sqlite_saved_backup_0", f'{backup}'))
            if self.workspace and self.workspace.database_path == path and not self.item_window.edits:
                row = self.workspace.sql_rows.get(item_id)
                if row is not None:
                    row.update(changes)

        backups = self.backup_folder()
        self.run_task(appmessage("saving_to_sqlite"), lambda: update_item(path, item_id, before, changes, backups=backups), saved)

    def choose_export_database(self):
        if self.workspace is None or self.task is not None:
            return
        directory = str(self.connection.path) if self.connection.connected else str(self.workspace.source.parent)
        path, _ = QFileDialog.getOpenFileName(
            self.item_window, appmessage("link_sqlite_for_export"), directory,
            "SQLite (*.sqlite *.sqlite3 *.db);;All Files (*)",
        )
        if path and self.confirm_discard(items_only=True):
            self.load(self.workspace.source, Path(path), show_items=self.item_window.isVisible())

    def load(self, source: Path, database: Path | None = None, *, show_items: bool = True, keep_data: bool = False,
             on_loaded: Callable[[Workspace], None] | None = None):
        def loaded(workspace):
            self.workspace = workspace
            if not keep_data:
                source_root = workspace.source.parent.parent
                has_models = find_child(source_root, "Character").is_dir() or find_child(
                    find_child(source_root, "Item"), "3DO"
                ).is_dir()
                self.data_root = source_root if has_models or self.client_data is None else self.client_data
            self.item_window.load_workspace(workspace)
            self.remember_legacy_source(source.resolve())
            self.update_catalog_nodes()
            if show_items:
                self.show_catalog()
            if on_loaded is not None:
                on_loaded(workspace)

        self.run_task(appmessage("loading_item_sdata"), lambda: Workspace(source, database, read_catalog=lambda path: self.read_client_catalog(path, Catalog)), loaded)

    def run_task(self, message, operation, on_success):
        self.task = Task(operation)
        self.on_success = on_success
        self.task.signals.done.connect(self.task_done)
        self.task.signals.failed.connect(self.task_failed)
        self.update_actions()
        self.task_message = message
        for window in self.status_windows():
            window.statusBar().showMessage(message)
        QThreadPool.globalInstance().start(self.task)

    def status_windows(self):
        return (self, self.item_window, self.cash_window, self.skill_window, self.npc_skill_window,
                self.quest_window, self.mon_window, self.itm_window, self.mlt_window, self.client_model_window,
                self.monster_window, self.drops_window, self.starter_window, *self.defs_windows.values())

    def clear_task_message(self):
        for window in self.status_windows():
            if window is not self and window.statusBar().currentMessage() == self.task_message:
                window.statusBar().clearMessage()

    @Slot(object)
    def task_done(self, value):
        action = self.on_success
        self.task = None
        self.on_success = None
        self.update_actions()
        self.clear_task_message()
        if action:
            action(value)

    @Slot(str)
    def task_failed(self, message):
        self.task = None
        self.on_success = None
        self.update_actions()
        self.clear_task_message()
        parent = next((window for _, window in self.sized_windows if window.isActiveWindow()), self)
        QMessageBox.warning(parent, appmessage("gx_studio"), message)

    def install_database(self) -> Path | None:
        return self.connection.path if self.connection.editable else None

    def backup_folder(self) -> Path:
        return self.studio_dir / "backups"

    def confirm_install(self, parent, source, database, table, count, pending_edits):
        box = QMessageBox(QMessageBox.Icon.Warning, appmessage("install_complete_catalog"), "", parent=parent)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(appmessage("install_all_0_records_from_1_into_2", f'{count:,}', f'{source.name}', f'{table.name}'))
        edits = appmessage("app_pending_edits_will_also_be_saved_to_the_client") if pending_edits else ""
        box.setInformativeText(
            appmessage("app_rows_missing_from_this_catalog_will_be_removed_from") + edits +
            appmessage("app_client_file_0_sqlite_database_1_dated_backups_2", source, database, self.backup_folder())
        )
        install = box.addButton(appmessage("install_2"), QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(cancel)
        box.exec()
        return box.clickedButton() is install

    def install_items(self):
        workspace = self.workspace
        if workspace is None or self.task is not None:
            return
        database = self.install_database()
        if database is None:
            return
        edits = {item_id: patch.copy() for item_id, patch in self.item_window.edits.items()}
        if self.confirm_install(self.item_window, workspace.source, database, ITEMS, len(workspace.catalog.items), bool(edits)):
            self.write_items(workspace, database, edits, full=True)

    def write_items(self, workspace: Workspace, database: Path, edits: Edits, *, full: bool):
        backups = self.backup_folder()

        def write():
            before = workspace.catalog
            after = Catalog(before.encode(edits)) if edits else before
            backup = install_catalog(workspace.source, before.raw, after.raw, database, backups, ITEMS,
                                     item_rows(after), None if full else item_rows(before))
            return backup, Workspace(workspace.source, workspace.database_path)

        def done(result):
            backup, updated = result
            self.workspace = updated
            if edits:
                self.item_window.load_workspace(updated)
            else:
                self.item_window.workspace = updated
                self.item_window.model.workspace = updated
            self.write_complete(self.item_window, database, ITEMS, backup, full)

        self.run_task(appmessage("installing_item_sdata") if full else appmessage("saving_item_sdata_and_sqlite"), write, done)

    def install_cash(self):
        cash = self.cash_window
        if cash.catalog is None or self.task is not None:
            return
        database = self.install_database()
        if database is None:
            return
        if self.confirm_install(cash, cash.source, database, PRODUCTS, len(cash.rows), cash.changed()):
            self.write_cash(database, full=True)

    def write_cash(self, database: Path, *, full: bool):
        cash = self.cash_window
        source, before, rows, data, linked = cash.source, cash.catalog, cash.rows.copy(), cash.icons.data, cash.database_path
        backups = self.backup_folder()

        def write():
            after = CashCatalog(before.encode(rows))
            if full:
                validate_products(after.products, for_database=True)
            backup = install_catalog(source, before.raw, after.raw, database, backups, PRODUCTS, product_rows(after.products),
                                     None if full else product_rows(before.products))
            return backup, after

        def done(result):
            backup, catalog = result
            cash.load(source, catalog, data, linked)
            self.write_complete(cash, database, PRODUCTS, backup, full)

        self.run_task(appmessage("installing_cash_sdata") if full else appmessage("saving_cash_sdata_and_sqlite"), write, done)

    def install_skills(self, editor: SkillWindow | None = None):
        editor = editor or self.skill_window
        if editor.catalog is None or self.task is not None:
            return
        database = self.install_database()
        table = NPC_SKILLS if editor.npc else SKILLS
        if database is not None and self.confirm_install(
            editor, editor.source, database, table, len(editor.catalog.records), editor.changed(),
        ):
            self.write_skills(database, full=True, editor=editor)

    def write_skills(self, database: Path, *, full: bool, editor: SkillWindow | None = None):
        editor = editor or self.skill_window
        table = NPC_SKILLS if editor.npc else SKILLS
        source, before, linked = editor.source, editor.catalog, editor.database_path
        edits = {key: patch.copy() for key, patch in editor.edits.items()}
        data = editor.icons.assets.root
        backups = self.backup_folder()

        def write():
            after = editor.catalog_type(before.encode(edits)) if edits else before
            backup = install_catalog(source, before.raw, after.raw, database, backups, table, after.sql_rows(),
                                     None if full else before.sql_rows())
            return backup, after

        def done(result):
            backup, after = result
            editor.load(source, after, data, linked)
            model = self.item_window.model
            if editor.npc and model is not None and self.find_client_skills(model.assets.root, npc=True) == source:
                model.npc_skills = NPCSkillAssets(model.assets)
            self.write_complete(editor, database, table, backup, full)

        filename = editor.filename
        self.run_task(appmessage("installing_0", f'{filename}') if full else appmessage("saving_0_and_sqlite", f'{filename}'), write, done)

    def write_complete(self, parent, database, table, backup, full):
        self.update_catalog_nodes()
        title = appmessage("install_2") if full else appmessage("save_2")
        QMessageBox.information(parent, title, appmessage("verified_0_in_1_verified_backups_2_restart_the", f'{table.name}', f'{database}', f'{backup}'))
        if table == ITEMS and self.sqlite_window.isVisible() and self.connection.path == database:
            self.show_sqlite(activate=False)

    def review(self):
        workspace = self.workspace
        if workspace is None or self.task is not None:
            return
        edits = {item_id: patch.copy() for item_id, patch in self.item_window.edits.items()}
        database = self.install_database()
        try:
            changes = workspace.changes(edits, include_sql=database == workspace.database_path)
        except ValueError as error:
            QMessageBox.warning(self.item_window, appmessage("save_2"), str(error))
            return
        if not changes:
            return
        dialog = QDialog(self.item_window)
        dialog.setWindowTitle(appmessage("save_item_sdata"))
        dialog.resize(700, 415)
        layout = QVBoxLayout(dialog)
        label = QLabel(appmessage("save_the_listed_changes_to_item_sdata_and_0", f'{database}') if database else
                       appmessage("export_a_new_copy_of_item_sdata_with_the"))
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)
        lines = []
        for change in changes:
            lines.append(f"{change.item.item_id}  {change.field}: {change.before!r} → {change.after!r}")
            if change.column:
                lines.append(f"    SQLite  {change.column}: {change.sql_before!r} → {change.sql_after!r}")
        preview = QPlainTextEdit("\n".join(lines))
        preview.setReadOnly(True)
        layout.addWidget(preview)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        if database is not None:
            buttons.addButton(appmessage("save_2"), QDialogButtonBox.ButtonRole.ActionRole).clicked.connect(lambda: dialog.done(2))
        buttons.addButton(appmessage("export_copy"), QDialogButtonBox.ButtonRole.ActionRole).clicked.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        result = dialog.exec()
        if result == 2:
            self.write_items(workspace, database, edits, full=False)
            return
        if result != QDialog.DialogCode.Accepted:
            return
        folder = QFileDialog.getExistingDirectory(self.item_window, appmessage("choose_export_folder"))
        if folder:
            self.run_task(appmessage("saving"), lambda: workspace.export(Path(folder), edits), self.export_done)

    def review_cash(self):
        cash = self.cash_window
        if cash.catalog is None or self.task is not None or not cash.changed():
            return
        database = self.install_database()
        box = QMessageBox(QMessageBox.Icon.Question, appmessage("save_cash_sdata"), appmessage("save_the_edited_cash_products"), parent=cash)
        box.setTextFormat(Qt.TextFormat.PlainText)
        save = None
        if database:
            box.setInformativeText(appmessage("save_changed_fields_to_0_1_backups_2", f'{cash.source}', f'{database}', f'{self.backup_folder()}'))
            save = box.addButton(appmessage("save_2"), QMessageBox.ButtonRole.AcceptRole)
        export = box.addButton(appmessage("export_copy"), QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        if save is not None and box.clickedButton() is save:
            self.write_cash(database, full=False)
        elif box.clickedButton() is export:
            folder = QFileDialog.getExistingDirectory(cash, appmessage("choose_export_folder"))
            if folder:
                catalog, rows, data = cash.catalog, cash.rows.copy(), cash.icons.data

                def write():
                    encoded = catalog.encode(rows)
                    directory = Path(mkdtemp(prefix="GX-Cash-", dir=folder))
                    path = directory / "Cash.SData"
                    path.write_bytes(encoded)
                    return path, CashCatalog(encoded)

                def done(result):
                    path, exported = result
                    cash.load(path, exported, data)
                    self.update_catalog_nodes()
                    QMessageBox.information(cash, appmessage("save_2"), appmessage("verified_export_0", f'{path}'))

                self.run_task(appmessage("exporting_cash_sdata"), write, done)

    def review_skills(self, editor: SkillWindow | None = None):
        editor = editor or self.skill_window
        if not editor.changed() or self.task is not None:
            return
        database = self.install_database()
        filename = editor.filename
        dialog = QDialog(editor)
        dialog.setWindowTitle(appmessage("save_0", f'{filename}'))
        dialog.resize(650, 390)
        layout = QVBoxLayout(dialog)
        label = QLabel(appmessage("save_the_listed_changes_to_0_and_1", f'{filename}', f'{database}') if database else
                       appmessage("export_a_new_copy_of_0_with_the_listed", f'{filename}'))
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)
        lines = []
        for (skill_id, rank), changes in sorted(editor.edits.items()):
            for name, value in changes.items():
                field = SKILL_FIELDS_BY_NAME[name]
                before = editor.catalog.value((skill_id, rank), field)
                suffix = f" · SQLite {field.column}" if database and field.column else ""
                lines.append(f"{skill_id}/{rank}  {field.label}: {before!r} → {value!r}{suffix}")
        preview = QPlainTextEdit("\n".join(lines))
        preview.setReadOnly(True)
        layout.addWidget(preview)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        if database is not None:
            buttons.addButton(appmessage("save_2"), QDialogButtonBox.ButtonRole.ActionRole).clicked.connect(lambda: dialog.done(2))
        buttons.addButton(appmessage("export_copy"), QDialogButtonBox.ButtonRole.ActionRole).clicked.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        result = dialog.exec()
        if result == 2:
            self.write_skills(database, full=False, editor=editor)
        elif result == QDialog.DialogCode.Accepted:
            folder = QFileDialog.getExistingDirectory(editor, appmessage("choose_export_folder"))
            if not folder:
                return
            catalog, data = editor.catalog, editor.icons.assets.root
            edits = {key: patch.copy() for key, patch in editor.edits.items()}

            def write():
                after = editor.catalog_type(catalog.encode(edits))
                prefix = "GX-NpcSkills-" if editor.npc else "GX-Skills-"
                directory = Path(mkdtemp(prefix=prefix, dir=folder)) / "data" / editor.folder
                directory.mkdir(parents=True)
                path = directory / filename
                path.write_bytes(after.raw)
                return path, after

            def done(result):
                path, after = result
                editor.load(path, after, data, None)
                self.update_catalog_nodes()
                QMessageBox.information(editor, appmessage("save_2"), appmessage("verified_export_0", f'{path}'))

            self.run_task(appmessage("exporting_0", f'{filename}'), write, done)

    def export_done(self, destination: Path):
        QMessageBox.information(self.item_window, appmessage("save_2"), appmessage("verified_export_0", f'{destination}'))
        database = destination / "rapture.sqlite"
        self.load(destination / "data" / "Item" / "Item.SData",
                  database if database.is_file() else None, keep_data=True)

    def open_legacy_workspace(self):
        if self.legacy_window is None:
            window = Window(settings=self.settings, legacy=True)
            window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            window.destroyed.connect(self.legacy_workspace_closed)
            self.legacy_window = window
        self.legacy_window.show()
        self.legacy_window.raise_()
        self.legacy_window.activateWindow()

    def legacy_workspace_closed(self):
        self.legacy_window = None

    def close_current_workspace(self):
        if self.task is not None or not self.confirm_discard():
            return
        self.legacy_source = self.legacy_episode = None
        self.legacy_layouts = {}
        self.set_client_data(None)
        if self.legacy_temp is not None:
            self.legacy_temp.cleanup()
            self.legacy_temp = None

    def closeEvent(self, event: QCloseEvent):
        if self.task is not None or not self.confirm_discard():
            event.ignore()
        else:
            for key, window in self.sized_windows:
                size = window.normalGeometry().size() if window.isMaximized() or window.isFullScreen() else window.size()
                if not size.isEmpty():
                    self.settings.setValue(key, size)
            self.settings.sync()
            self.connection_timer.stop()
            self.item_window.close()
            self.cash_window.close()
            self.skill_window.close()
            self.npc_skill_window.close()
            self.quest_window.close()
            self.mon_window.close()
            self.itm_window.close()
            self.mlt_window.close()
            self.client_model_window.close()
            self.monster_window.close()
            self.drops_window.close()
            self.starter_window.close()
            for window in self.defs_windows.values():
                window.close()
            self.world_drops_window.close()
            self.item_sets_window.close()
            self.chaos_window.close()
            self.boxes_window.close()
            self.asset_window.clear()
            self.asset_window.close()
            self.sqlite_window.close()
            if self.legacy_temp is not None:
                self.legacy_temp.cleanup()
                self.legacy_temp = None
            event.accept()


def main() -> int:
    parser = ArgumentParser(description="GX Studio data editor and asset viewer")
    parser.add_argument("catalog", type=Path, nargs="?")
    parser.add_argument("--sqlite", type=Path)
    parser.add_argument("--mode", choices=("gx", "legacy"), default="gx")
    parser.add_argument("--check-startup", action="store_true", help="Open the workspace briefly to verify a build.")
    arguments = parser.parse_args()
    app = QApplication([])
    app.setApplicationName("gx-data-editor")
    app.setApplicationDisplayName("GX Studio")
    app.setDesktopFileName("gx-data-editor")
    app.setWindowIcon(QIcon(str(APP_ICON)))
    set_theme(app)
    settings = open_settings(studio_directory())
    set_language(app, settings.value(LANGUAGE_KEY, "en", type=str))
    window = Window(arguments.sqlite, settings=settings, legacy=arguments.mode == "legacy")
    themes.apply_theme(app, window.settings.value(themes.THEME_KEY, themes.DEFAULT_THEME))
    window.show()
    if arguments.check_startup:
        QTimer.singleShot(300, app.exit)
    if arguments.catalog:
        window.open_data_path(arguments.catalog, arguments.sqlite)
    result = app.exec()
    QThreadPool.globalInstance().waitForDone()
    return result
