"""config.ini as it is written: read whichever editor saved it, and told of in words where it cannot be. What may stand in it is
config.py's to know. The app reads the file with this alone: its window opens before the engine's settings are loaded."""
from __future__ import annotations

import configparser
from pathlib import Path
import re
from typing import Callable

from . import hosts

SECTION = "agent_sim"


class SettingsError(ValueError):
    """config.ini, or an AGENT_SIM_ variable, that cannot be taken as it stands. What is wrong is put into words when it is shown,
    in the language of the reader."""

    def __init__(self, words: Callable[[], str]):
        super().__init__()
        self.words = words

    def __str__(self) -> str:
        return self.words()


def text_of(path: Path) -> str:
    """The file as text (Notepad and PowerShell put a mark before the first line, or write UTF-16)."""
    data = path.read_bytes()
    try:
        return data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        raise SettingsError(lambda: _t("settings.encoding", file=path)) from None


def line_of(text: str, key: str) -> int:
    found = re.search(rf"^[ \t]*{re.escape(key)}[ \t]*[=:]", text, re.I | re.M)
    return text.count("\n", 0, found.start()) + 1 if found else 0


def values_of(text: str, path: Path | str = "config.ini") -> dict[str, str]:
    """name -> what stands behind it, without a comment and without the quotes around it."""
    # Only settings and no [section] line: it is clear what is meant.
    bare = not re.search(r"^[ \t]*\[", text, re.M)
    parser = configparser.ConfigParser(interpolation=None)

    def wrong(*rows) -> SettingsError:
        return SettingsError(lambda: _t("settings.bad", file=path) + "".join("\n  " + _t(key, **params) for key, params in rows))
    try:
        parser.read_string(f"[{SECTION}]\n{text}" if bare else text)
    except configparser.DuplicateOptionError as error:
        raise wrong(("settings.twice", {"line": error.lineno - bare, "name": error.option})) from None
    except configparser.DuplicateSectionError as error:
        raise wrong(("settings.twice", {"line": error.lineno, "name": f"[{error.section}]"})) from None
    except configparser.MissingSectionHeaderError:
        parser.clear()
    except configparser.ParsingError as error:
        lines = text.splitlines()
        raise wrong(*(("settings.notASetting", {"line": line - bare, "text": lines[line - bare - 1].strip()}) for line, _ in error.errors)) from None
    if not parser.has_section(SECTION):
        raise SettingsError(lambda: _t("settings.noSection", file=path, name=f"[{SECTION}]"))
    values = {}
    for key, value in parser[SECTION].items():
        value = re.sub(r"\s+;\s.*$", "", value.strip()).strip()  # a comment after the value
        values[key] = value[1:-1] if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'" else value
    return values


def with_a_scheme(address) -> str:
    """127.0.0.1:8080/v1 is an address to everybody who writes it."""
    address = str(address or "").strip()
    if not address or re.match(r"[a-z][a-z0-9+.-]*://", address, re.I):
        return address
    plain = hosts.is_local("http://" + address) or re.match(r"[^/]+:(?!443(?:/|$))\d+", address)
    return ("http://" if plain else "https://") + address


def _t(key: str, **params) -> str:
    from agent_sim.core.i18n import t
    return t(key, **params)
