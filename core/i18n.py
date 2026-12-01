import ctypes
import json
import locale
import os
from functools import lru_cache
from pathlib import Path


LANGUAGES = {"en": "English", "ru": "Русский", "fr": "Français"}
WINDOWS_PRIMARY_LANGUAGES = {0x09: "en", 0x0C: "fr", 0x19: "ru"}
LOCALES = Path(__file__).resolve().parent.parent / "locales"
_language = "en"


def system_language():
    if os.name == "nt":
        try:
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        except (AttributeError, OSError):
            return "en"
        # The low ten bits identify the base language regardless of region.
        return WINDOWS_PRIMARY_LANGUAGES.get(lang_id & 0x3FF, "en")
    language = locale.getlocale()[0] or ""
    code = language.replace("-", "_").split("_", 1)[0].lower()
    return code if code in LANGUAGES else "en"


@lru_cache(maxsize=None)
def catalog(code):
    try:
        data = json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def language():
    return _language


def set_language(code):
    global _language
    _language = code if code in LANGUAGES else "en"


class Formatted:
    def __init__(self, value, spec="", conversion=""):
        self.value = value
        self.spec = spec
        self.conversion = conversion

    def render(self, code):
        value = self.value
        if self.conversion:
            value = {"s": str, "r": repr, "a": ascii}[self.conversion](value)
        if isinstance(value, Text) and not self.spec:
            return resolve(value, code)
        result = format(value, self.spec)
        if code != "en" and isinstance(value, (int, float)) and not isinstance(value, bool):
            if not self.spec or self.spec[-1] not in "xXobc":
                result = result.translate(str.maketrans({",": "\u202f", ".": ","}))
        return result

    def __str__(self):
        return self.render("en")


class Literal(str):
    """Names and paths supplied by the operating system stay verbatim."""


class Text(str):
    """An English message ID and arguments, resolved only when presented."""

    def __new__(cls, key, *args):
        value = super().__new__(cls, interpolate(catalog("en").get(key, key), args, "en"))
        value.key = key
        value.args = args
        return value


def interpolate(template, args, code):
    if not args:
        return template
    return template.format(*(resolve_argument(arg, code) for arg in args))


def resolve_argument(value, code):
    if isinstance(value, Text):
        return resolve(value, code)
    if isinstance(value, Formatted):
        return value.render(code)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return Formatted(value).render(code)
    return value


def tr(key, *args):
    if isinstance(key, (Text, Literal)) and not args:
        return key
    return Text(key, *args)


def quantity(value, unit="", digits=1):
    cleaned = unit.lstrip()
    prefix = unit[:len(unit) - len(cleaned)]
    return tr("{0}{1}{2}", Formatted(value, f".{digits}f"), prefix, tr(cleaned))


def count(value):
    return tr("{0}", Formatted(value, ","))


def resolve(value, code=None):
    code = code or _language
    if isinstance(value, Literal) or not isinstance(value, str):
        return value
    key, args = (value.key, value.args) if isinstance(value, Text) else (value, ())
    english = catalog("en").get(key, key)
    template = catalog(code).get(key, english)
    try:
        return interpolate(template, args, code)
    except (IndexError, KeyError, ValueError):
        return interpolate(english, args, "en")
