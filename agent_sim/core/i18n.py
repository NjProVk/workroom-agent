"""The console's words in the user's language.

Strings live in agent_sim/locales/<language>.json with en.json as the source; a key missing from a
language falls back to English. {name} in a string is filled from t()'s keyword arguments.
What the model reads (tool results, errors, prompts) is English in the code and is not here:
models follow English best, and an answer does not change with the interface language.

The language is, in order: set_language() (an app passes its own), the language setting
(config.ini or AGENT_SIM_LANGUAGE), the system's language, English.
"""
from __future__ import annotations

import json
import locale
import os
import re
import threading
from pathlib import Path

LOCALES = Path(__file__).resolve().parents[1] / "locales"
# English is the source; the others by their code.
LANGUAGES = ("en", "ar", "bn", "de", "es", "fr", "hi", "ko", "pl", "pt", "ru", "uk", "ur", "vi", "zh")
_PLACEHOLDER = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")
_lock = threading.Lock()
_tables: dict[str, dict[str, str]] = {}
_chosen: str | None = None
_asked = threading.local()


def _normalize(code) -> str:
    code = str(code or "").strip().replace("-", "_").lower()
    base = code.split("_")[0].split(".")[0]
    return base if base in LANGUAGES else ""


def system_language() -> str:
    for name in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        found = _normalize(os.environ.get(name, "").split(":")[0])
        if found:
            return found
    try:
        found = _normalize(locale.getlocale()[0])
        if found:
            return found
    except (ValueError, TypeError):
        pass
    if os.name == "nt":
        try:
            import ctypes
            return _normalize(locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), ""))
        except Exception:
            pass
    return ""


def set_language(code: str | None) -> None:
    """The language an app chose; None goes back to the settings and the system's language."""
    global _chosen
    _chosen = _normalize(code) or None


def _from_settings() -> str:
    from agent_sim.core.config import get_settings, written_language
    if getattr(_asked, "now", False):  # the settings are being read, and look for the words of what is wrong with them
        return written_language()
    _asked.now = True
    try:
        return getattr(get_settings(), "language", "")
    except Exception:
        return written_language()
    finally:
        _asked.now = False


def language() -> str:
    if _chosen:
        return _chosen
    configured = os.environ.get("AGENT_SIM_LANGUAGE", "")
    if not configured:
        try:
            configured = _from_settings()
        except Exception:
            configured = ""
    return _normalize(configured) or system_language() or "en"


def table(code: str) -> dict[str, str]:
    with _lock:
        if code not in _tables:
            path = LOCALES / f"{code}.json"
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            _tables[code] = {key: value for key, value in data.items() if isinstance(value, str)}
        return _tables[code]


def t(key: str, **params) -> str:
    """The text for key in the current language (English when it has none), {name}s filled in."""
    text = table(language()).get(key) or table("en").get(key) or key
    if not params:
        return text
    return _PLACEHOLDER.sub(lambda match: str(params[match.group(1)]) if match.group(1) in params else match.group(0), text)
