"""Read game text written before UTF-8.

The files do not name their code page, so each text is recognized by how its
bytes are arranged. GX applies the same rules in internal/textwire/legacy.go;
keep both in step.
"""
import re

# Quotes, dashes, ellipsis and similar signs shared by the Windows code pages.
SIGNS = rb"\x82\x84\x85\x8b\x91-\x97\x99\x9b\xa0\xa7\xa9\xab\xad\xae\xb0\xb1\xb5\xb7\xbb"
CYRILLIC = rb"\xa1\xa2\xa5\xa8\xaa\xaf\xb2-\xb4\xb8\xba\xbf-\xff"
CYRILLIC_TEXT = re.compile(rb"[\x00-\x7f%b%b\xb9]*" % (SIGNS, CYRILLIC))
GREEK = rb"\xa2\xb8-\xba\xbc\xbe-\xfe"
GREEK_TEXT = re.compile(rb"[\x00-\x7f%b%b]*" % (SIGNS, GREEK))
# Accented vowels sit inside nearly every Greek word; in Windows-1251 these
# bytes are capitals, which do not follow a small letter.
GREEK_ACCENT = re.compile(rb"[\xe1-\xfe][\xdc-\xdf](?![\xc0-\xdb])")
CAPITAL_AFTER_SMALL = re.compile(rb"[\xe0-\xff][\xc0-\xdf]")
WORD = re.compile(rb"[A-Za-z\x80-\x81\x83\x86-\x8a\x8c-\x90\x98\x9a\x9c-\x9f\xa1-\xa6\xa8\xaa\xac\xaf\xb2-\xb4\xb6\xb8-\xba\xbc-\xff]+")
LATIN = re.compile(rb"[A-Za-z]")

THAI_CONSONANT = rb"\xa1-\xce"
THAI_TEXT = re.compile(rb"(?:[\x00-\x7f\x85\x91-\x97\xa0\xcf\xd0\xd2\xd3\xdf\xe5\xe6\xef-\xfb]"
                       rb"|[\xe0-\xe4](?=[%b])|[%b][\xd1\xd4-\xda\xe7-\xee]*)*" % (THAI_CONSONANT, THAI_CONSONANT))
THAI_VOWEL = re.compile(rb"[%b][\xd1\xd4-\xd9]|[\xe0-\xe4][%b]|[%b][\xd0\xd2\xd3]" % ((THAI_CONSONANT,) * 3))
THAI_ONLY = re.compile(rb"[\xa1-\xa7\xa9-\xb7\xb9-\xbf]")

TURKISH_TEXT = re.compile(rb"[\x00-\x7f%b\xc2\xc7\xce\xd0\xd6\xdb-\xde\xe2\xe7\xee\xf0\xf6\xfb-\xfe]*" % SIGNS)
TURKISH_LETTER = re.compile(rb"[A-Za-z\xc7\xd6\xdc\xe7\xf6\xfc][\xd0\xdd\xde\xf0\xfd\xfe]|[\xdd\xde\xfd\xfe][A-Za-z\xe7\xf6\xfc]")


def is_japanese(text: bytes) -> bool:
    try:
        characters = [character for character in text.decode("cp932") if not character.isascii()]
    except UnicodeDecodeError:
        return False
    kana = sum("\u3041" <= character <= "\u30fe" for character in characters)
    return kana >= 2 and kana * 5 >= len(characters)


def is_korean(text: bytes) -> bool:
    """Whether at least four of every five characters are common Hangul.

    A lone syllable inside a Latin word is a pair of accented letters.
    """
    try:
        text.decode("cp949")
    except UnicodeDecodeError:
        return False
    hangul = other = position = 0
    word = previous = False
    while position < len(text):
        lead = text[position]
        if lead < 0x80:
            previous = False
            position += 1
            continue
        trail, end = text[position + 1], position + 2
        common = 0xb0 <= lead <= 0xc8 and trail >= 0xa1
        if common:
            hangul += 1
            word = word or previous or not (LATIN.match(text[max(position - 1, 0):position]) or LATIN.match(text[end:end + 1]))
        elif not (0xa1 <= lead <= 0xac and trail >= 0xa1):  # Signs, digits and other alphabets
            other += 1
        previous = common
        position = end
    return word and hangul >= 4 * other


def whole_words(text: bytes) -> bool:
    """Whether the high bytes form words of their own, as in Cyrillic or Greek.

    Western languages mix a few accented letters into Latin words.
    """
    own = mixed = longest = 0
    latin = bool(LATIN.search(text))
    for word in WORD.findall(text):
        if word.isascii():
            continue
        if LATIN.search(word):
            mixed += sum(byte > 127 for byte in word)
        else:
            own += len(word)
            longest = max(longest, len(word))
    return own > 3 * mixed and longest >= (3 if latin else 2)


def code_page(text: bytes) -> str:
    if is_japanese(text):
        return "cp932"
    if is_korean(text):
        return "cp949"
    if whole_words(text):
        if THAI_TEXT.fullmatch(text) and THAI_VOWEL.search(text) and THAI_ONLY.search(text):
            return "cp874"
        if GREEK_TEXT.fullmatch(text) and GREEK_ACCENT.search(text):
            return "cp1253"
        letters = sum(byte >= 0xc0 or byte in b"\xa8\xb2\xb3\xb8" for byte in text)  # With Ё, І, і and ё
        if (CYRILLIC_TEXT.fullmatch(text) and letters * 3 >= 2 * sum(byte >= 0xa1 for byte in text)
                and len(CAPITAL_AFTER_SMALL.findall(text)) * 10 <= letters):
            return "cp1251"
    if TURKISH_TEXT.fullmatch(text) and TURKISH_LETTER.search(text):
        return "cp1254"
    return "cp1252"


def decode_legacy(text: bytes) -> str:
    return text.decode(code_page(text), errors="replace")
