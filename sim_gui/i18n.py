"""The interface's translations for the app's Python side: native dialogs, the turn guard's
questions, notification channels. The page reads the same files (frontend/locales); en.json is the
source and the fallback for a key a language does not have yet."""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re

FOLDER = Path(__file__).resolve().parent / "frontend" / "locales"


@lru_cache(maxsize=1)
def tables() -> dict:
    """Every language's strings, by language code."""
    result = {}
    for path in FOLDER.glob("*.json"):
        if not re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", path.stem):
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            result[path.stem] = data
    return result


def phrase(language: str | None, english: str, table: str = "channelTexts") -> str:
    """An English text written in code, in the language: each file holds a map of such texts
    ({English: translation}) under `table`. Unknown texts stay English."""
    if english and language and language != "en":
        found = tables().get(language, {}).get(table)
        translated = found.get(english) if isinstance(found, dict) else None
        if isinstance(translated, str) and translated.strip():
            return translated
    return english


def text(language: str | None, key: str, default: str | None = None, **values) -> str:
    """One string in the language, English when it has none; {name} placeholders filled in."""
    found = tables()
    value = found.get(language or "en", {}).get(key) or found.get("en", {}).get(key)
    if not isinstance(value, str):
        value = key if default is None else default
    for name, filling in values.items():
        value = value.replace("{" + name + "}", str(filling))
    return value
