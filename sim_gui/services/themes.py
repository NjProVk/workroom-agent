"""The user's own interface themes: a JSON file of colours and fonts laid over the built-in
light or dark theme, which themselves never change. The format is meant to be written by
hand or by another AI from the documentation the app gives out (Settings -> Appearance).

Values are checked strictly: colours in CSS colour syntax, fonts as family names. Nothing in
a theme can load a URL or inject CSS. A key this version does not know (a newer version's,
or a typo) is left out with a warning naming its full path and the closest known key, so a
theme written for a newer Workroom Agent still loads on an older one."""
from __future__ import annotations

import difflib
import re

FORMAT = "agent-sim-theme"
COLORS = ("bg", "sidebar", "panel", "card", "ink", "muted", "subtle", "line", "field-line", "hover", "accent", "accent-hover",
          "accent-soft", "on-accent", "green", "code", "danger", "warn", "focus-ring", "selection-bg", "selection-text")
FONTS = ("ui", "serif", "code")
# Optional parts of the screen; each key falls back to a general colour when left out.
BLOCKS = {
    "chat": ("bg", "user-message-bg", "user-message-text", "user-message-border", "assistant-message-bg",
             "assistant-message-text", "link", "quote-border"),
    "composer": ("bg", "text", "border", "border-focus", "placeholder"),
    "tool-call": ("bg", "border", "name", "output", "running", "done", "error"),
    "sidebar": ("item-hover-bg", "item-active-bg", "item-active-text", "group-label"),
    "code-block": ("bg", "text", "border", "inline-bg", "inline-text"),
    "diff": ("added-bg", "removed-bg", "added-marker", "removed-marker"),
    "panel": ("header-bg", "tab-active-text", "tab-indicator", "divider"),
}
FIELDS = ("format", "version", "id", "name", "description", "base", "colors", "fonts", "font_size", *BLOCKS)
COLOR = re.compile(r"#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})"
                   r"|(?:rgb|rgba|hsl|hsla)\(\s*[0-9.]+%?(?:\s*[,\s/]\s*[0-9.]+%?){2,3}\s*\)"
                   r"|[a-zA-Z]{3,24}")
FONT = re.compile(r"[\w \"',.-]{1,200}")
LIMIT = 50
PATHS = [f"colors.{key}" for key in COLORS] + [f"fonts.{key}" for key in FONTS] + [
    f"{block}.{key}" for block, keys in BLOCKS.items() for key in keys] + list(FIELDS)


def in_use(values: dict, dark_system: bool) -> str:
    """The theme shown now: the one chosen or, following the system, the one picked for its light
    or dark look (Settings -> Appearance)."""
    theme = str(values.get("theme") or "light")
    if theme == "system":
        theme = str(values.get("theme_dark" if dark_system else "theme_light") or ("dark" if dark_system else "light"))
    return theme


def base_of(values: dict, dark_system: bool) -> str:
    """"light" or "dark": the built-in theme under the one shown now (the window's first paint)."""
    theme = in_use(values, dark_system)
    if theme.startswith("custom:"):
        row = next((row for row in values.get("custom_themes") or [] if row.get("id") == theme[7:]), None)
        return "dark" if (row or {}).get("base") == "dark" else "light"
    return "dark" if theme == "dark" else "light"


def words(path):
    """A key's words in any order, so focus-border is found as border-focus."""
    head, _, tail = path.rpartition(".")
    return head, frozenset(re.split(r"[-_ ]+", tail.lower()))


def unknown(path):
    """The warning for a key this version does not know, with the closest known one."""
    same = next((known for known in PATHS if words(known) == words(path)), None)
    close = [same] if same else difflib.get_close_matches(path, PATHS, n=1, cutoff=0.6)
    return f"{path}: unknown key, left out" + (f" (did you mean {close[0]}?)" if close else "")


def check_theme(raw, identifier=None):
    """One theme, checked: returns the theme and warnings for the keys left out; raises
    ValueError naming the full path of the first bad value."""
    if not isinstance(raw, dict):
        raise ValueError("A theme must be a JSON object")
    if raw.get("format", FORMAT) != FORMAT:
        raise ValueError(f"format must be {FORMAT!r}")
    name = str(raw.get("name") or "").strip()[:60]
    if not name:
        raise ValueError("A theme needs a name")
    base = raw.get("base", "light")
    if base not in {"light", "dark"}:
        raise ValueError("base must be \"light\" or \"dark\"")
    warnings = [unknown(key) for key in raw if key not in FIELDS]

    def colour(where, value):
        if not isinstance(value, str) or not COLOR.fullmatch(value.strip()) or value.strip().lower() in {"inherit", "initial", "unset"}:
            raise ValueError(f"{where}: {value!r} is not a CSS colour (use #rrggbb, rgb(), hsl() or a colour name)")
        return value.strip()

    def section(field, keys, check):
        part = raw.get(field) or {}
        if not isinstance(part, dict):
            raise ValueError(f"{field} must be an object")
        kept = {}
        for key, value in part.items():
            if key not in keys:
                warnings.append(unknown(f"{field}.{key}"))
                continue
            kept[key] = check(f"{field}.{key}", value)
        return {key: kept[key] for key in keys if key in kept}

    def font(where, value):
        if not isinstance(value, str) or not FONT.fullmatch(value.strip()) or "url" in value.lower():
            raise ValueError(f"{where}: {value!r} must be a list of installed font family names")
        return value.strip()

    theme = {"format": FORMAT, "version": 1, "id": str(identifier or raw.get("id") or ""), "name": name, "base": base,
             "colors": section("colors", COLORS, colour), "fonts": section("fonts", FONTS, font)}
    if raw.get("description"):
        theme["description"] = str(raw["description"]).strip()[:300]
    for block, keys in BLOCKS.items():
        part = section(block, keys, colour)
        if part:
            theme[block] = part
    if raw.get("font_size") not in (None, ""):
        size = raw["font_size"]
        if isinstance(size, bool) or not isinstance(size, (int, float)) or not 10 <= size <= 24:
            raise ValueError("font_size must be a number from 10 to 24")
        theme["font_size"] = int(size)
    if not re.fullmatch(r"[a-z0-9-]{3,40}", theme["id"]):
        raise ValueError("Invalid theme id")
    return theme, warnings


def clean_theme(raw, identifier=None):
    return check_theme(raw, identifier)[0]


def clean_themes(rows):
    if not isinstance(rows, list) or len(rows) > LIMIT:
        raise ValueError(f"At most {LIMIT} themes")
    themes, seen = [], set()
    for row in rows:
        theme = clean_theme(row)
        if theme["id"] in seen:
            raise ValueError("Two themes share an id")
        seen.add(theme["id"])
        themes.append(theme)
    return themes
