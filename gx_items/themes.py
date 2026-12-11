"""Global GX Studio themes: one table of named colors per theme.

Every part of the interface that needs a color takes it from the current
theme, so adding a theme means adding one table. "Classic" is the original
look and the default.
"""

from dataclasses import dataclass

from PySide6.QtGui import QColor, QPalette

DEFAULT_THEME = "Classic"
THEME_KEY = "appearance/theme"


@dataclass(frozen=True, slots=True)
class Theme:
    name: str
    # Qt palette
    window: str
    window_text: str
    base: str
    alt_base: str
    text: str
    button: str
    tooltip_base: str
    highlight: str
    highlighted_text: str
    mid: str
    disabled_text: str
    # Style sheet parts
    rule: str  # menu bar line
    rule_soft: str  # header section divider
    rule_strong: str  # header bottom line
    frame: str  # table and tree frame
    tab: str
    tab_border: str
    tab_disabled: str
    hover: str  # menu item under the pointer
    hover_text: str
    field_border: str
    focus: str
    field_disabled: str
    popup: str
    # Meaning colors for text drawn by the Studio itself
    ok: str  # SQLite value that matches
    bad: str  # SQLite value that differs, errors
    connected: str
    read_only: str
    muted: str
    mark: str  # the "empty" cross in icon grids
    hover_frame: str  # frame around the icon under the pointer
    link: str  # the small close "×" links


CLASSIC = Theme(
    "Classic", window="#eeece7", window_text="#272522", base="#f8f6f1", alt_base="#f1efe9", text="#272522",
    button="#f0eee9", tooltip_base="#faf7e9", highlight="#3974b2", highlighted_text="#fcfaf5", mid="#c8c4ba",
    disabled_text="#827f78", rule="#c9c6be", rule_soft="#d3d0c8", rule_strong="#c4c0b7", frame="#bdbab2",
    tab="#e5e2da", tab_border="#bab6ad", tab_disabled="#e6e3de", hover="#d9e5f0", hover_text="#202020",
    field_border="#b4afa4", focus="#638bb2", field_disabled="#eeece7", popup="#a89f91",
    ok="#20713d", bad="#a82d32", connected="#2a6639", read_only="#74552b", muted="#606060", mark="#9f988b",
    hover_frame="#cb3939", link="#383632",
)

DARK = Theme(
    "Dark", window="#2b2d31", window_text="#dcdde0", base="#1f2125", alt_base="#25272b", text="#dcdde0",
    button="#34373c", tooltip_base="#3b3e44", highlight="#2f6fc0", highlighted_text="#ffffff", mid="#4a4d53",
    disabled_text="#7d8087", rule="#3e4147", rule_soft="#3e4147", rule_strong="#4a4d53", frame="#4a4d53",
    tab="#303338", tab_border="#4a4d53", tab_disabled="#2b2d31", hover="#3a4a60", hover_text="#ffffff",
    field_border="#55585f", focus="#5b97e6", field_disabled="#2b2d31", popup="#1b1c1f",
    ok="#5bbf7a", bad="#ef6b63", connected="#5bbf7a", read_only="#d6a55a", muted="#9aa0a6", mark="#6a6d73",
    hover_frame="#ef6b63", link="#dcdde0",
)





BLUE = Theme(
    "Blue", window="#bcd3ee", window_text="#10243d", base="#e4eefb", alt_base="#d6e5f7", text="#10243d",
    button="#cfe0f5", tooltip_base="#eef5fd", highlight="#1f5fae", highlighted_text="#ffffff", mid="#9cb9dc",
    disabled_text="#5f7794", rule="#8fb0d8", rule_soft="#a3bfe2", rule_strong="#86a8d2", frame="#86a8d2",
    tab="#aac7ea", tab_border="#7f9fc9", tab_disabled="#b4cdec", hover="#9fc2ec", hover_text="#0b1a2e",
    field_border="#7f9fc9", focus="#2f6fc4", field_disabled="#bcd3ee", popup="#6f90bd",
    ok="#146b34", bad="#a5232a", connected="#146b34", read_only="#80500c", muted="#3d5878", mark="#6c8db8",
    hover_frame="#c0282f", link="#10243d",
)

THEMES = {theme.name: theme for theme in (CLASSIC, DARK, BLUE)}
_current = CLASSIC


def current() -> Theme:
    return _current


def resolve(name) -> Theme:
    return THEMES.get(name, CLASSIC)


def build_palette(theme: Theme) -> QPalette:
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: theme.window, QPalette.ColorRole.WindowText: theme.window_text,
        QPalette.ColorRole.Base: theme.base, QPalette.ColorRole.AlternateBase: theme.alt_base,
        QPalette.ColorRole.Text: theme.text, QPalette.ColorRole.Button: theme.button,
        QPalette.ColorRole.ButtonText: theme.window_text,
        QPalette.ColorRole.ToolTipBase: theme.tooltip_base, QPalette.ColorRole.ToolTipText: theme.window_text,
        QPalette.ColorRole.Highlight: theme.highlight, QPalette.ColorRole.HighlightedText: theme.highlighted_text,
        QPalette.ColorRole.Mid: theme.mid,
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(theme.disabled_text))
    return palette


def build_stylesheet(t: Theme) -> str:
    return f"""
        QMenuBar {{ background: {t.window}; border-bottom: 1px solid {t.rule}; }}
        QMenuBar::item {{ padding: 3px 8px; }}
        QMenuBar::item:selected {{ background: {t.hover}; color: {t.hover_text}; }}
        QHeaderView::section {{ background: {t.window}; padding: 2px 5px;
            border: 0; border-right: 1px solid {t.rule_soft}; border-bottom: 1px solid {t.rule_strong}; }}
        QTableView, QTreeWidget {{ background: {t.base}; border: 1px solid {t.frame}; }}
        QTabBar::tab {{ padding: 3px 7px; margin-right: 1px; background: {t.tab};
            border: 1px solid {t.tab_border}; }}
        QTabBar::tab:selected {{ background: {t.base}; border-bottom-color: {t.base}; }}
        QTabBar::tab:disabled {{ background: {t.tab_disabled}; }}
        QStatusBar {{ background: {t.window}; }}
        QLineEdit, QPlainTextEdit {{ selection-background-color: {t.highlight}; }}
        #itemEditor QLineEdit, #itemEditor QPlainTextEdit {{ border: 1px solid {t.field_border}; background: {t.base}; }}
        #itemEditor QLineEdit:focus, #itemEditor QPlainTextEdit:focus {{ border-color: {t.focus}; }}
        #itemEditor QLineEdit:disabled, #itemEditor QPlainTextEdit:disabled {{ background: {t.field_disabled}; }}
        QWidget#inventoryIconPopup {{ background: {t.popup}; }}
        QTableWidget#inventoryIconGrid {{ background: {t.base}; border: 0; }}
    """


def apply_theme(app, name) -> Theme:
    """Switch the whole application to the named theme (unknown names mean Classic)."""
    global _current
    _current = resolve(name)
    app.setPalette(build_palette(_current))
    app.setStyleSheet(build_stylesheet(_current))
    return _current

