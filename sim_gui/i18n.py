"""The interface's translations for the app's Python side: native dialogs, the turn guard's
questions, notification channels. The page reads the same files (frontend/locales); en.json is the
source and the fallback for a key a language does not have yet."""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re

FOLDER = Path(__file__).resolve().parent / "frontend" / "locales"
# Languages read from right to left: the page (applyTheme in app.js has the same two), the tray's
# menu and an exported chat turn round with them.
RIGHT_TO_LEFT = frozenset({"ar", "ur"})


def direction(language: str | None) -> str:
    return "rtl" if language in RIGHT_TO_LEFT else "ltr"


def turn_windows(language: str | None) -> None:
    """The app's native windows (the tray's menu, a question before it closes) are read as its interface is."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QApplication.setLayoutDirection(Qt.LayoutDirection.RightToLeft if direction(language) == "rtl" else Qt.LayoutDirection.LeftToRight)


@lru_cache(maxsize=1)
def names() -> dict:
    """Every language there is, by its code: its own name for itself. The files are not read whole:
    fifteen of them take as long as the rest of the settings."""
    result = {}
    for path in sorted(FOLDER.glob("*.json")):
        if re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", path.stem):
            with path.open(encoding="utf-8") as source:
                found = next((found for line in source if (found := re.search(r'"languageName"\s*:\s*("(?:[^"\\]|\\.)*")', line))), None)
            result[path.stem] = json.loads(found[1]) if found else path.stem
    return result


@lru_cache(maxsize=None)
def strings(language: str) -> dict:
    """A language's strings; none for one there is not."""
    if language not in names():
        return {}
    try:
        data = json.loads((FOLDER / f"{language}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def phrase(language: str | None, english: str, table: str = "channelTexts") -> str:
    """An English text written in code, in the language: each file holds a map of such texts
    ({English: translation}) under `table`. Unknown texts stay English."""
    if english and language and language != "en":
        found = strings(language).get(table)
        translated = found.get(english) if isinstance(found, dict) else None
        if isinstance(translated, str) and translated.strip():
            return translated
    return english


def _form(language: str, number: int) -> str:
    """The plural form of a whole number, as the page's Intl.PluralRules gives it."""
    ten, hundred = number % 10, number % 100
    if language in {"ru", "uk", "pl"}:
        if number == 1 if language == "pl" else ten == 1 and hundred != 11:
            return "one"
        return "few" if 2 <= ten <= 4 and not 12 <= hundred <= 14 else "many"
    if language == "ar":
        return {0: "zero", 1: "one", 2: "two"}.get(number) or ("few" if 3 <= hundred <= 10 else "many" if hundred >= 11 else "other")
    return "one" if number == 1 or (number == 0 and language in {"fr", "pt", "hi", "bn"}) else "other"


def count(language: str | None, key: str, number: int) -> str:
    """"3 errors": a number with its word, from a string that has plural forms."""
    language = language if isinstance(strings(language or "en").get(key), dict) else "en"
    forms = strings(language).get(key) or {}
    return f"{number} {forms.get(_form(language, number)) or forms.get('other') or ''}".strip()


def text(language: str | None, key: str, default: str | None = None, **values) -> str:
    """One string in the language, English when it has none; {name} placeholders filled in."""
    value = strings(language or "en").get(key) or strings("en").get(key)
    if not isinstance(value, str):
        value = key if default is None else default
    for name, filling in values.items():
        value = value.replace("{" + name + "}", str(filling))
    return value
