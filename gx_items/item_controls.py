from collections.abc import Callable
from html import escape
import re

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QIntValidator, QPainter, QPixmap
from PySide6.QtWidgets import QComboBox, QLabel, QStyle, QToolTip

from .appmessage import Message, appmessage, display_message
from .consumable_fields import REUSE_SECONDS, spell_group_label
from .lapis_fields import NPC_EFFECT_NAMES, choices_for_lapis, cost_label
from .npc_skills import NPCSkillAssets

# GX's ItemNameRGB palette. The index is the low byte of ReqDex.
NAME_COLORS = (
    (Message("white_default"), "#ffffff"), (Message("light_blue"), "#80ffff"), (Message("dark_blue"), "#0080ff"),
    (Message("green"), "#00ff40"), (Message("yellow"), "#ffff00"), (Message("orange"), "#ff8000"),
    (Message("light_purple"), "#c8c8ff"), (Message("magenta"), "#ff00ff"), (Message("dark_purple"), "#8000ff"),
    (Message("light_pink"), "#ff80ff"),
)


def color_swatch(color: str) -> QIcon:
    pixmap = QPixmap(28, 28)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(QColor("#96938d"))
    painter = QPainter(pixmap)
    painter.fillRect(1, 1, 12, 12, QColor(color))
    painter.end()
    return QIcon(pixmap)


class NameColorCombo(QComboBox):
    def __init__(self, current: int | None):
        super().__init__()
        self.setAccessibleName(appmessage("name_color"))
        self.setIconSize(QSize(14, 14))
        for code, (name, color) in enumerate(NAME_COLORS):
            # GX uses the same color for 8 and 10. Preserve 10 in existing items.
            self.addItem(color_swatch(color), display_message(name), 10 if code == 8 and current == 10 else code)
        index = self.findData(current) if current is not None else -1
        if index < 0:
            index = self.count()
            native = current & 0xFF if current is not None else 0
            if native == 10:
                native = 8
            color = NAME_COLORS[native][1] if native < len(NAME_COLORS) else NAME_COLORS[0][1]
            label = appmessage("unset") if current is None else appmessage("0_original", current)
            self.addItem(color_swatch(color), label, current)
        self.setCurrentIndex(index)


class ForgeCostCombo(QComboBox):
    def __init__(self, family: int, current: int | None):
        super().__init__()
        self.setAccessibleName(appmessage("forge_cost"))
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        for code, label in choices_for_lapis(family, "ReqIg"):
            self.addItem(label, code)
        index = self.findData(current) if current is not None else -1
        if index < 0:
            index = self.count()
            label = appmessage("unset") if current is None else f"{cost_label(family, current)} (#{current})"
            self.addItem(label, current)
        self.setCurrentIndex(index)
        # Calculate after populating the longest price, before the form is fixed.
        width = self.sizeHint().width() + 10
        self.setMinimumWidth(width)
        self.view().setMinimumWidth(width)
        self.view().setTextElideMode(Qt.TextElideMode.ElideNone)


class LapisiaSuccessCombo(QComboBox):
    def __init__(self, current: int | None):
        super().__init__()
        self.setAccessibleName(appmessage("upgrade_success_special"))
        self.addItem(appmessage("standard_rate_0"), 0)
        self.addItem(appmessage("guaranteed_100_71"), 71)
        index = self.findData(current) if current is not None else -1
        if index < 0:
            index = self.count()
            self.addItem(appmessage("unset") if current is None else appmessage("0_original", f'{current}'), current)
        self.setCurrentIndex(index)


class SpellGroupCombo(QComboBox):
    def __init__(self, current: int | None):
        super().__init__()
        self.setAccessibleName(appmessage("spell_group"))
        for group in REUSE_SECONDS:
            self.addItem(spell_group_label(group), group)
        index = self.findData(current) if current is not None else -1
        if index < 0:
            index = self.count()
            self.addItem(appmessage("unset") if current is None else spell_group_label(current), current)
        self.setCurrentIndex(index)


class DebuffIcon(QLabel):
    def enterEvent(self, event):
        if self.toolTip():
            QToolTip.showText(self.mapToGlobal(QPoint(self.width() + 4, self.height())), self.toolTip(), self, self.rect())
        super().enterEvent(event)


class DebuffCombo(QComboBox):
    def __init__(
        self, current: int | None, assets: NPCSkillAssets | None = None,
        fallback_icon: Callable[[int], QPixmap] | None = None,
    ):
        super().__init__()
        self.assets = assets or NPCSkillAssets()
        self.fallback_icon = fallback_icon
        self.preview = DebuffIcon()
        self.preview.setFixedSize(26, 26)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAccessibleName(appmessage("debuff"))
        names = dict(NPC_EFFECT_NAMES)
        for code, skill in self.assets.skills.items():
            if code != 16 and skill.effect in (1, 3):
                old = names.get(code, "")
                rank = old.rpartition(" Lv ")[2]
                names[code] = f"{skill.name} Lv {rank}" if rank.isdecimal() else skill.name
        for code, name in sorted(names.items()):
            self.addItem(f"{code} · {name}", code)
            if code:
                _, tip = self.describe(code)
                self.setItemData(self.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
        index = self.findData(current) if current is not None else self.findData(0)
        if index < 0:
            index = self.count()
            self.addItem(appmessage("0_original", f'{current}'), current)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setValidator(QIntValidator(0, 255, self))
        self.lineEdit().setPlaceholderText(appmessage("npc_skill_id"))
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(16)
        self.setCurrentIndex(index)
        if current is None:
            self.setEditText("")
        self.currentTextChanged.connect(self.update_preview)
        self.update_preview()

    def value(self) -> str:
        if self.currentText() == self.itemText(self.currentIndex()) and self.currentData() is not None:
            return str(self.currentData())
        return self.currentText().strip()

    def describe(self, code: int) -> tuple[str, str]:
        skill = self.assets.skills.get(code) if code != 16 else None
        title = skill.name if skill else NPC_EFFECT_NAMES.get(code, appmessage("item_controls_npc_skill"))
        lines = [f"<b>{escape(title)} · {code}</b>"]
        if skill is not None:
            description = re.sub(r"\{/?c\d*\}", "", skill.description).replace(r"\n", "\n")
            if description:
                lines.append(escape(description).replace("\n", "<br>"))
            if skill.effect == 3 and skill.success_type in (1, 2, 3):
                lines.append(appmessage("item_controls_base_chance_0", skill.success_value))
        elif code == 16:
            lines.append(appmessage("item_controls_applies_the_lapis_hp_sp_and_mp_bonuses_to"))
        else:
            lines.append(appmessage("item_controls_this_npc_skill_is_missing_from_the_client_catalog"))
        return title, "<br>".join(lines)

    def update_preview(self, *_):
        text = self.value()
        if not text.isascii() or not text.isdecimal() or len(text) > 3 or not 1 <= int(text) <= 255:
            self.preview.clear()
            self.preview.setAccessibleName("")
            self.set_effect_tooltip("")
            return
        code = int(text)
        title, tip = self.describe(code)
        skill = self.assets.skills.get(code) if code != 16 else None
        pixmap = self.assets.pixmap(skill.icon) if skill else QPixmap()
        if pixmap.isNull() and self.fallback_icon is not None:
            pixmap = self.fallback_icon(code)
        if pixmap.isNull():
            pixmap = self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxInformation).pixmap(24, 24)
        self.preview.setPixmap(pixmap.scaled(24, 24, Qt.AspectRatioMode.KeepAspectRatio))
        self.preview.setAccessibleName(f"{title} · {code}")
        self.set_effect_tooltip(tip)

    def set_effect_tooltip(self, tip: str):
        self.setToolTip(tip)
        self.lineEdit().setToolTip(tip)
        self.preview.setToolTip(tip)
