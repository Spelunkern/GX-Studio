"""Load GX Studio's UTF-8 interface text by stable ID."""

import json
from pathlib import Path

LANGUAGE_KEY = "appearance/language"
LANGUAGES = {
    "en": ("US", "english"),
    "es": ("ES", "spanish"),
    "pt": ("BR", "portuguese"),
    "de": ("DE", "german"),
    "fr": ("FR", "french"),
    "tr": ("TR", "turkish"),
    "ru": ("RU", "russian"),
}

RESOURCES = Path(__file__).with_name("resources")
CATALOG = json.loads((RESOURCES / "apptext").read_text(encoding="utf-8"))
_LABEL_IDS = {entry["en"]: text_id for text_id, entry in CATALOG.items()}
_language = "en"


def language_code(value):
    return value if value in LANGUAGES else "en"


def apptext(text_id, *values, locale=None):
    entry = CATALOG[text_id]
    result = entry.get(locale or _language, entry["en"])
    return result.format(*values) if values else result


def labeltext(label):
    """Localize metadata labels while leaving their original keys available to editors."""
    text_id = _LABEL_IDS.get(label)
    return apptext(text_id) if text_id else label


def set_language(app, locale):
    from PySide6.QtCore import QLibraryInfo, QTranslator

    global _language
    _language = language_code(locale)
    previous = getattr(app, "studio_translator", None)
    if previous is not None:
        app.removeTranslator(previous)
        previous.deleteLater()
    translator = QTranslator(app)
    qt_locale = "pt_BR" if _language == "pt" else _language
    if _language != "en" and translator.load(
        f"qtbase_{qt_locale}", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath),
    ):
        app.installTranslator(translator)
    app.studio_translator = translator
