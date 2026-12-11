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

SLATE = Theme(
    "Slate", window="#2e3440", window_text="#e5e9f0", base="#3b4252", alt_base="#434c5e", text="#eceff4",
    button="#434c5e", tooltip_base="#4c566a", highlight="#4c6f9c", highlighted_text="#ffffff", mid="#4c566a",
    disabled_text="#8892a5", rule="#434c5e", rule_soft="#434c5e", rule_strong="#4c566a", frame="#4c566a",
    tab="#3b4252", tab_border="#4c566a", tab_disabled="#2e3440", hover="#4c566a", hover_text="#ffffff",
    field_border="#59647a", focus="#88c0d0", field_disabled="#2e3440", popup="#242933",
    ok="#a3be8c", bad="#d08770", connected="#a3be8c", read_only="#ebcb8b", muted="#a7b0c0", mark="#6c7794",
    hover_frame="#bf616a", link="#e5e9f0",
)

SAND = Theme(
    "Sand", window="#eee8d5", window_text="#3b4d54", base="#fdf6e3", alt_base="#f6efdb", text="#3b4d54",
    button="#f3ecd8", tooltip_base="#fffbe9", highlight="#22709f", highlighted_text="#fffdf6", mid="#d3cbb5",
    disabled_text="#93a1a1", rule="#d3cbb5", rule_soft="#ddd6c0", rule_strong="#cfc7ae", frame="#c9c1a8",
    tab="#e7e0cb", tab_border="#c9c1a8", tab_disabled="#ece6d2", hover="#d6e4ea", hover_text="#1e2b30",
    field_border="#c2baa0", focus="#2a7fc0", field_disabled="#eee8d5", popup="#a59c84",
    ok="#5f7a00", bad="#c42b28", connected="#5f7a00", read_only="#946f00", muted="#657b83", mark="#a59f8c",
    hover_frame="#c42b28", link="#3b4d54",
)

TWILIGHT = Theme(
    "Twilight", window="#282a36", window_text="#f1f1ea", base="#21222c", alt_base="#2b2d3a", text="#f8f8f2",
    button="#343746", tooltip_base="#44475a", highlight="#7b61c4", highlighted_text="#ffffff", mid="#44475a",
    disabled_text="#7b80a0", rule="#383a4b", rule_soft="#383a4b", rule_strong="#44475a", frame="#44475a",
    tab="#2f3140", tab_border="#44475a", tab_disabled="#282a36", hover="#44475a", hover_text="#ffffff",
    field_border="#565a74", focus="#bd93f9", field_disabled="#282a36", popup="#1b1c26",
    ok="#50fa7b", bad="#ff6e6e", connected="#50fa7b", read_only="#ffb86c", muted="#9aa0c3", mark="#6272a4",
    hover_frame="#ff5555", link="#f1f1ea",
)

CONTRAST = Theme(
    "High Contrast", window="#000000", window_text="#ffffff", base="#000000", alt_base="#141414", text="#ffffff",
    button="#000000", tooltip_base="#000000", highlight="#ffd400", highlighted_text="#000000", mid="#ffffff",
    disabled_text="#a0a0a0", rule="#ffffff", rule_soft="#ffffff", rule_strong="#ffffff", frame="#ffffff",
    tab="#000000", tab_border="#ffffff", tab_disabled="#000000", hover="#ffd400", hover_text="#000000",
    field_border="#ffffff", focus="#00e5ff", field_disabled="#000000", popup="#000000",
    ok="#00ff7f", bad="#ff6666", connected="#00ff7f", read_only="#ffd400", muted="#d0d0d0", mark="#ffffff",
    hover_frame="#ff6666", link="#ffffff",
)

THEMES = {theme.name: theme for theme in (CLASSIC, DARK, SLATE, SAND, TWILIGHT, CONTRAST)}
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

