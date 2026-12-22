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
CATALOG = json.loads((RESOURCES / "appmessage").read_text(encoding="utf-8"))
_language = "en"


def language_code(value):
    return value if value in LANGUAGES else "en"


def appmessage(text_id, *values, locale=None):
    entry = CATALOG[text_id]
    result = entry.get(locale or _language, entry["en"])
    return result.format(*values) if values else result


class Message(str):
    """Keep the English value used by editor metadata and its explicit message ID."""

    def __new__(cls, message_id):
        value = super().__new__(cls, CATALOG[message_id]["en"])
        value.message_id = message_id
        return value

    def __getnewargs__(self):
        return (self.message_id,)


def display_message(value):
    """Resolve a catalog reference at display time. Native and user data pass through."""
    return appmessage(value.message_id) if isinstance(value, Message) else value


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
