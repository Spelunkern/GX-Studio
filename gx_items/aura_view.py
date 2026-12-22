import re
from pathlib import Path

from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel
from PySide6.QtWidgets import QMessageBox, QPushButton, QVBoxLayout, QWidget

from .appmessage import appmessage
from .catalog import read_file
from .costume_view import CostumePreview
from .effect_preview import MonPreviewRenderer
from .equipment_models import BODIES, HUMAN, ModelAssets
from .install import save_model_table

AURAS_INI = "Item/Auras.ini"


class AuraCatalog:
    """Auras.ini: [Aura_N] sections whose Effect names an EFT of the Effect folder.

    N is the aura item's Model. Saving changes only the Effect lines, so the
    file keeps its comments and order.
    """
    read = staticmethod(read_file)

    def __init__(self, raw):
        self.raw = raw
        self.rows = {}
        key = None
        for line in raw.decode("utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith((";", "//", "#")):
                continue
            if section := re.fullmatch(r"\[Aura_([0-9]+)\]", line, re.I):
                key = int(section[1])
                if key > 255 or key in self.rows:
                    raise ValueError(appmessage("invalid_or_duplicate_aura_id_0_in_auras_ini", f'{key}'))
                self.rows[key] = ""
                continue
            name, _, value = (part.strip() for part in line.partition("="))
            if key is None or name.lower() != "effect" or not re.fullmatch(r"[^\\/]+\.eft", value, re.I):
                raise ValueError(appmessage("invalid_auras_ini_line_0", f'{line}'))
            self.rows[key] = value
        if not all(self.rows.values()):
            raise ValueError(appmessage("every_aura_needs_an_effect_file"))

    @classmethod
    def open(cls, path):
        return cls(cls.read(path))

    def encode(self, rows):
        out, key, written = [], None, set()
        for line in self.raw.decode("utf-8-sig").splitlines():
            if section := re.fullmatch(r"\s*\[Aura_([0-9]+)\]\s*", line, re.I):
                key = int(section[1])
            elif key is not None and re.match(r"\s*Effect\s*=", line, re.I):
                line = f"Effect = {rows[key]}"
                written.add(key)
            out.append(line)
        for new in sorted(set(rows) - written):
            out += ["", f"[Aura_{new}]", f"Effect = {rows[new]}"]
        return ("\r\n".join(out) + "\r\n").encode()


class AuraPreview(CostumePreview):
    """A character with the effect playing at its feet, as in the game."""

    frame_interval = 40

    def __init__(self, assets, parent):
        super().__init__(assets, parent)
        self.renderer = MonPreviewRenderer(assets, assets.root)
        self.renderer.loop_action = True
        self.action = ""

    def effect_options(self):
        return (), self.action, None, 1

    def play(self, effect, body=HUMAN, female=False):
        self.action = effect
        self.set_costume((0, 0, 0, 0, 0, 0, 0), body, female, False)
        self.restart_effects()


def effect_files(assets):
    root = Path(assets.root)
    folder = next((path for path in root.iterdir() if path.name.casefold() == "effect" and path.is_dir()), None)
    if folder is None:
        return []
    names = (path.name for path in folder.iterdir() if path.suffix.casefold() == ".eft")
    return sorted(names, key=lambda name: (not name.casefold().startswith("aura"), name.casefold()))


class AuraVisualEditor(QWidget):
    """Plays the effect of Auras.ini section `offset` and lets it be changed."""

    def __init__(self, parent, assets, offset, backups):
        super().__init__(parent)
        self.offset = offset
        self.backups = backups
        self.source = assets.resolve(AURAS_INI)
        if self.source is None:
            raise ValueError(appmessage("missing_0", f'{AURAS_INI}'))
        self.catalog = AuraCatalog.open(self.source)
        if not 0 < offset <= 255:
            raise ValueError(appmessage("the_aura_model_goes_from_1_to_255"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        layout.addLayout(form)
        form.addRow(QLabel(appmessage("item_model_0_auras_ini_aura_1", f'{offset}', f'{offset}')))
        self.effect = QComboBox()
        files = effect_files(assets)
        current = self.catalog.rows.get(offset, "")
        if not current:
            self.effect.addItem(appmessage("no_effect_yet"), "")
        elif current not in files:
            self.effect.addItem(appmessage("0_missing", f'{current}'), current)
        for name in files:
            self.effect.addItem(name, name)
        self.effect.setCurrentIndex(self.effect.findData(current))
        self.body = QComboBox()
        for body in BODIES:
            self.body.addItem(body.label, body)
        self.body.setCurrentIndex(self.body.findData(HUMAN))
        self.sex = QComboBox()
        self.sex.addItems((appmessage("male"), appmessage("female")))
        form.addRow(appmessage("effect"), self.effect)
        form.addRow(appmessage("reference_character"), self.body)
        form.addRow(appmessage("reference_sex"), self.sex)
        self.preview = AuraPreview(assets, self)
        layout.addWidget(self.preview)
        for control in (self.effect, self.body, self.sex):
            control.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.preview.play(self.effect.currentData(), self.body.currentData(), self.sex.currentIndex() == 1)

    def changed(self):
        return self.effect.currentData() != self.catalog.rows.get(self.offset, "")

    def save(self):
        if not self.changed():
            return True
        try:
            rows = {**self.catalog.rows, self.offset: self.effect.currentData()}
            self.catalog, _ = save_model_table(self.source, self.catalog, self.catalog.encode(rows), self.backups,
                                                format_name="Auras", read=AuraCatalog.read)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, appmessage("save_aura_effect"), str(error))
            return False
        return True


class AuraDialog(QDialog):
    """Auras.ini opened from the file list."""

    def __init__(self, parent, data, backups):
        super().__init__(parent)
        self.setWindowTitle(appmessage("auras_ini"))
        self.assets, self.backups = ModelAssets(data), backups
        self.editor = None
        self.layout_ = QVBoxLayout(self)
        source = self.assets.resolve(AURAS_INI)
        if source is None:
            raise ValueError(appmessage("missing_0", f'{AURAS_INI}'))
        rows = AuraCatalog.open(source).rows
        self.selection = QComboBox()
        for key in sorted(rows):
            self.selection.addItem(appmessage("aura_0", f'{key}'), key)
        top = QHBoxLayout()
        top.addWidget(self.selection, 1)
        add = QPushButton(appmessage("add_aura"))
        add.clicked.connect(self.add)
        top.addWidget(add)
        self.layout_.addLayout(top)
        save = QPushButton(appmessage("save_2"))
        save.clicked.connect(lambda: self.editor and self.editor.save())
        close = QPushButton(appmessage("close_2"))
        close.clicked.connect(self.reject)
        self.layout_.addWidget(save)
        self.layout_.addWidget(close)
        self.selection.currentIndexChanged.connect(self.show_selected)
        self.finished.connect(lambda *_: self.editor and self.editor.preview.stop())
        self.show_selected()

    def discard(self):
        return self.editor is None or not self.editor.changed() or QMessageBox.question(
            self, appmessage("unsaved_aura_change"), appmessage("discard_the_unsaved_change")) == QMessageBox.StandardButton.Yes

    def add(self):
        used = {self.selection.itemData(i) for i in range(self.selection.count())}
        free = next((key for key in range(1, 256) if key not in used), 1)
        key, accepted = QInputDialog.getInt(self, appmessage("new_aura"), appmessage("aura_id_item_model"), free, 1, 255)
        if not accepted:
            return
        if key not in used:
            self.selection.addItem(appmessage("aura_0", f'{key}'), key)
        self.selection.setCurrentIndex(self.selection.findData(key))

    def show_selected(self):
        key = self.selection.currentData()
        if self.editor is not None:
            if self.editor.offset == key:
                return
            if not self.discard():
                self.selection.setCurrentIndex(self.selection.findData(self.editor.offset))
                return
            self.editor.preview.stop()
            self.editor.deleteLater()
            self.editor = None
        if key is None:
            return
        try:
            self.editor = AuraVisualEditor(self, self.assets, key, self.backups)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, appmessage("auras_ini"), str(error))
            return
        self.layout_.insertWidget(1, self.editor)

    def reject(self):
        if self.discard():
            super().reject()
