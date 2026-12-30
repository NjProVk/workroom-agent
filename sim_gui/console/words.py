"""The words of the interface in a terminal: the same files the window reads (frontend/locales), the same numbers and times."""
from __future__ import annotations

from datetime import datetime, timezone
import math
import os
import re

from sim_gui import i18n

SPACED = {"ru", "uk", "pl", "fr"}  # 1 240: a thin space no line is broken at; elsewhere a point or a comma
POINT_THOUSANDS = {"de", "es", "pt", "vi"}
NO_BREAK = "\u00a0"
RIGHT_TO_LEFT = {"ar", "ur"}
VARIABLE = "WORKROOM_LANGUAGE"


def of_the_system() -> str:
    """The language of this computer, for the words before the app has said its own."""
    named = next((os.environ[name] for name in ("LC_ALL", "LC_MESSAGES", "LANG") if os.environ.get(name)), "")
    if not named and os.name == "nt":
        import ctypes
        buffer = ctypes.create_unicode_buffer(85)
        if ctypes.windll.kernel32.GetUserDefaultLocaleName(buffer, 85):
            named = buffer.value
    code = named.split(".")[0].replace("_", "-").split("-")[0].lower()
    return code if (i18n.FOLDER / f"{code}.json").is_file() else "en"


def chosen_here(environment=os.environ) -> str:
    """The language this terminal alone was given; "": none that there is."""
    code = re.split(r"[_.@-]", environment.get(VARIABLE, "").strip().lower())[0]
    return code if re.fullmatch(r"[a-z]{2,3}", code) and (i18n.FOLDER / f"{code}.json").is_file() else ""


def writes_right_to_left(environment=os.environ) -> bool:
    """Whether this terminal lays Arabic letters out as they are read: those made of VTE since 0.58 (GNOME Terminal and its kin), Konsole, mlterm
    and the Terminal of macOS. In the rest they stand in the order they were typed in, from the left."""
    vte = environment.get("VTE_VERSION", "")
    return vte.isdecimal() and int(vte) >= 5800 or bool(environment.get("KONSOLE_VERSION") or environment.get("MLTERM")) or environment.get("TERM_PROGRAM") == "Apple_Terminal"


def spoken(language, environment=os.environ) -> str:
    """What the console speaks when the app speaks this language. Where Arabic and Urdu could not be read it is English, as in the console programs of
    Windows itself."""
    return chosen_here(environment) or ("en" if language in RIGHT_TO_LEFT and not writes_right_to_left(environment) else str(language or ""))


def untouched(settings: dict) -> bool:
    """Nothing was ever set up in the app: there is no model to talk to, and its language is nobody's choice."""
    return not (settings.get("setup_done") or settings.get("model") or settings.get("ollama_host") or settings.get("connections"))


class Words:
    def __init__(self, language: str = "en", environment=os.environ):
        """environment: of the terminal they are said in."""
        self.language, self.environment = language or "en", environment
        self.chosen = self.language  # the user's, whether this terminal can write it or not

    def speak(self, language) -> None:
        """The app has said its language, or another one was chosen."""
        self.chosen = str(language or self.chosen)
        self.language = spoken(self.chosen, self.environment)

    def follow(self, settings: dict) -> None:
        """The language of the app; until something is set up there, the one of this computer."""
        if not untouched(settings):
            self.speak(settings.get("language"))

    def __call__(self, key: str, /, **values) -> str:
        told = i18n.text(self.language, key)
        for name, value in values.items():
            told = told.replace("{" + name + "}", str(value))
        return told

    def minor(self) -> str:
        """The small words that say nothing by themselves, for a search: in this language and in English, which is typed in every one."""
        return " ".join(i18n.text(language, "consoleSmallWords") for language in dict.fromkeys((self.language, "en")))

    def has(self, key: str) -> bool:
        return isinstance(i18n.strings("en").get(key), str)

    def count(self, key: str, number: int, shown: str = "") -> str:
        """"3 files": the number with its word, as shown says it or whole."""
        return i18n.count(self.language, key, number).replace(str(number), shown or self.number(number), 1)

    def also(self, table: str, text: str) -> str:
        """An English sentence of the code in the reader's language (the locales' "errors")."""
        return i18n.phrase(self.language, text, table)

    def said(self, refused) -> str:
        """Why the app said no (link.Refused): its own sentence for it, or the words of the error."""
        told = refused.told
        if told.get("key"):
            return self(told["key"], **told.get("values", {}))
        return self.also("errors", str(refused))

    # Numbers and times ------------------------------------------------------------------------------------------------
    def number(self, value, digits: int = 0) -> str:
        text = f"{float(value):,.{digits}f}"
        if digits and "." in text:
            text = text.rstrip("0").rstrip(".")
        whole, point, part = text.partition(".")
        if self.language in SPACED:
            return whole.replace(",", NO_BREAK) + (point and "," + part)
        if self.language in POINT_THOUSANDS:
            return whole.replace(",", ".") + (point and "," + part)
        return text

    def short(self, value) -> str:
        """2100 -> 2,1K"""
        for size, sign in ((1e6, "M"), (1e3, "K")):
            if value >= size:
                return self.number(math.floor(value / size * 10) / 10, 1) + sign
        return self.number(value)

    def size(self, value) -> str:
        """6,9 КБ, as the window says it."""
        value, unit = float(value or 0), 0
        while value >= 1024 and unit < 2:
            value, unit = value / 1024, unit + 1
        return f"{self.number(value, 1 if unit else 0)} {self(('unitB', 'unitKB', 'unitMB')[unit])}"

    def tokens(self, value) -> str:
        return self.count("watchTokens", int(value or 0), self.short(int(value or 0)))

    def took(self, seconds) -> str:
        """How long something took: 0,8 с; 18 с; 2 мин 5 с."""
        seconds = float(seconds or 0)
        if 0 < seconds < 1:
            return f"{self.number(max(seconds, 0.1), 1)}{NO_BREAK}{self('seconds')}"
        seconds = round(seconds)
        if seconds < 60:
            return f"{seconds}{NO_BREAK}{self('seconds')}"
        minutes, seconds = divmod(seconds, 60)
        if minutes < 60:
            return f"{minutes}{NO_BREAK}{self('timeMinutes')}" + (f" {seconds}{NO_BREAK}{self('seconds')}" if seconds else "")
        hours, minutes = divmod(minutes, 60)
        return f"{hours}{NO_BREAK}{self('timeHours')}" + (f" {minutes}{NO_BREAK}{self('timeMinutes')}" if minutes else "")

    def since(self, moment: str, now: datetime | None = None) -> str:
        """When it was, as short as it is still plain: just now, 5 min, 3 h, yesterday, 26 Dec."""
        try:
            then = datetime.fromisoformat(moment)
        except (TypeError, ValueError):
            return ""
        now = now or datetime.now(timezone.utc)
        then = then if then.tzinfo else then.replace(tzinfo=timezone.utc)
        minutes = (now - then).total_seconds() / 60
        days = (now.astimezone().date() - then.astimezone().date()).days
        if minutes < 1:
            return self("consoleNow")
        if minutes < 60:
            return f"{int(minutes)}{NO_BREAK}{self('timeMinutes')}"
        if days < 1:
            return f"{int(minutes // 60)}{NO_BREAK}{self('timeHours')}"
        if days == 1:
            return self("yesterday").lower()
        local = then.astimezone()
        day = self("consoleDay", day=local.day, month=self("consoleMonths").split()[local.month - 1]).replace(" ", NO_BREAK)
        return day if local.year == now.astimezone().year else f"{day}{NO_BREAK}{local.year}"
