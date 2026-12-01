"""Application colors shared by every Studio window."""

import re

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette

THEME_COLOR_KEY = "appearance/themeColor"
DEFAULT_COLOR = "#eeece7"
ROLE = QPalette.ColorRole
DEFAULT_COLORS = {
    ROLE.Window: "#eeece7",
    ROLE.WindowText: "#272522",
    ROLE.Base: "#f8f6f1",
    ROLE.AlternateBase: "#f1efe9",
    ROLE.Text: "#272522",
    ROLE.Button: "#f0eee9",
    ROLE.ButtonText: "#272522",
    ROLE.ToolTipBase: "#faf7e9",
    ROLE.ToolTipText: "#272522",
    ROLE.Highlight: "#3974b2",
    ROLE.HighlightedText: "#fcfaf5",
    ROLE.Mid: "#c8c4ba",
}
DEFAULT_STYLE = """
        QMenuBar { background: #eeece7; border-bottom: 1px solid #c9c6be; }
        QMenuBar::item { padding: 3px 8px; }
        QMenuBar::item:selected { background: #d9e5f0; color: #202020; }
        QHeaderView::section { background: #eeece7; padding: 2px 5px;
            border: 0; border-right: 1px solid #d3d0c8; border-bottom: 1px solid #c4c0b7; }
        QTableView, QTreeWidget { background: #f8f6f1; border: 1px solid #bdbab2; }
        QTabBar::tab { padding: 3px 7px; margin-right: 1px; background: #e5e2da;
            border: 1px solid #bab6ad; }
        QTabBar::tab:selected { background: #f8f6f1; border-bottom-color: #f8f6f1; }
        QTabBar::tab:disabled { background: #e6e3de; }
        QStatusBar { background: #eeece7; }
        QLineEdit, QPlainTextEdit { selection-background-color: #3974b2; }
        QDialog#itemDefinition QLineEdit, QDialog#itemDefinition QPlainTextEdit {
            border: 1px solid #b4afa4; background: #f8f6f1; }
        QDialog#itemDefinition QLineEdit:focus, QDialog#itemDefinition QPlainTextEdit:focus {
            border-color: #638bb2; }
        QDialog#itemDefinition QLineEdit:disabled, QDialog#itemDefinition QPlainTextEdit:disabled {
            background: #eeece7; }
        QWidget#inventoryIconPopup { background: #a89f91; }
        QTableWidget#inventoryIconGrid { background: #f8f6f1; border: 0; }
"""


def theme_color(settings):
    value = settings.value(THEME_COLOR_KEY, "", type=str)
    return QColor(value if re.fullmatch(r"#[0-9a-fA-F]{6}", value) else DEFAULT_COLOR)


def mix(first, second, fraction):
    return QColor.fromRgbF(*(a * (1 - fraction) + b * fraction
                             for a, b in zip(first.getRgbF()[:3], second.getRgbF()[:3])))


def luminance(color):
    def linear(channel):
        return channel / 12.92 if channel <= .04045 else ((channel + .055) / 1.055) ** 2.4

    rgb = color.getRgbF()[:3]
    return sum(weight * linear(channel) for weight, channel in zip((.2126, .7152, .0722), rgb))


def foreground(color):
    return QColor("#ffffff" if luminance(color) < .179 else "#000000")


def readable_color(preferred, background):
    ink = foreground(background)
    backdrop = luminance(background)
    for step in range(10):
        candidate = mix(preferred, ink, step / 10)
        low, high = sorted((luminance(candidate), backdrop))
        if (high + .05) / (low + .05) >= 4.5:
            return candidate
    return ink


def apply_theme(app, color):
    palette = QPalette()
    colors = {role: QColor(value) for role, value in DEFAULT_COLORS.items()}
    disabled = QColor("#827f78")
    style = DEFAULT_STYLE
    if color.name() != DEFAULT_COLOR:
        ink = foreground(color)
        dark = ink.red() != 0
        surface = QColor("#080808" if dark else "#ffffff")
        base = mix(color, surface, .26)
        button = mix(color, surface, .10)
        border = mix(color, ink, .26)
        hue, saturation, _, _ = color.getHslF()
        accent = (QColor.fromHslF(hue, min(.92, max(.46, saturation)), .68 if dark else .38)
                  if hue >= 0 else mix(color, ink, .60))
        highlight = foreground(accent)
        disabled = mix(color, ink, .62)
        colors.update({
            ROLE.Window: color, ROLE.WindowText: ink, ROLE.Text: ink, ROLE.Base: base,
            ROLE.AlternateBase: mix(color, surface, .16), ROLE.Button: button, ROLE.ButtonText: ink,
            ROLE.ToolTipBase: base, ROLE.ToolTipText: ink, ROLE.Highlight: accent,
            ROLE.HighlightedText: highlight, ROLE.Mid: border, ROLE.Link: ink, ROLE.PlaceholderText: disabled,
        })
        overrides = {
            "#eeece7": color, "#f8f6f1": base, "#e5e2da": button, "#e6e3de": color,
            "#c9c6be": border, "#d3d0c8": border, "#c4c0b7": border, "#bdbab2": border,
            "#bab6ad": border, "#b4afa4": border, "#a89f91": border,
            "#d9e5f0": accent, "#638bb2": accent, "#3974b2": accent, "#202020": highlight,
        }
        style = re.sub(r"#[0-9a-f]{6}", lambda match: overrides[match[0]].name(), style)
    for role, value in colors.items():
        palette.setColor(role, value)
    for role in (ROLE.Text, ROLE.ButtonText, ROLE.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, disabled)
    app.setPalette(palette)
    app.setStyleSheet(style)


def configure_theme(app, settings):
    app.setStyle("Fusion")
    app.setFont(QFont("Tahoma" if "Tahoma" in QFontDatabase.families() else "Sans Serif", 9))
    apply_theme(app, theme_color(settings))
