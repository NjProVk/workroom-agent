"""The interface's look for the windows Qt draws beside it (the card over other programs, the layer a piece of the
screen is selected on): the colours of the theme, how large letters are, which way a line is read.

The colours are read from the page's own style sheets, so there is one place where they are kept: the built-in theme,
over it a theme of the user's own, and over that what Settings -> Accessibility asks for."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication

from sim_gui import i18n
from . import themes

PAGE = Path(__file__).resolve().parents[1] / "frontend"
BLOCK = re.compile(r'^:root((?:\[data-\w+="\w+"\])*)\s*\{([^}]*)\}', re.M)
GENERIC = {"system-ui", "sans-serif", "serif", "monospace"}


@dataclass
class Look:
    colors: dict[str, QColor]
    families: list[str]
    size: int  # of the text one reads; smaller words take their share of it
    direction: Qt.LayoutDirection
    strong: bool  # high contrast: every edge is to be seen
    glow: QColor  # the accent on a dark ground, whatever the theme

    def small(self) -> int:
        return max(9, round(self.size * 0.86))

    def css(self, name: str) -> str:
        return self.colors[name].name(QColor.NameFormat.HexArgb)


def colour(text: str) -> QColor:
    """A colour as CSS writes it. Qt reads eight digits the other way round, and no rgb() or hsl() at all."""
    text = text.strip().lower()
    if text.startswith("#"):
        digits = text[1:] if len(text) > 5 else "".join(letter * 2 for letter in text[1:])
        return QColor(*(int(digits[place:place + 2], 16) for place in range(0, len(digits), 2)))
    if found := re.fullmatch(r"(rgb|hsl)a?\((.*)\)", text):
        parts = [(float(part.rstrip("%")), part.endswith("%")) for part in re.split(r"[,\s/]+", found[2].strip())]
        share = [value / 100 if percent else value for value, percent in parts]
        alpha = min(1.0, share[3]) if len(share) > 3 else 1.0
        if found[1] == "hsl":
            return QColor.fromHslF(share[0] % 360 / 360, *(min(1.0, value) for value in share[1:3]), alpha)
        return QColor(*(min(255, round(value * 2.55 if percent else value)) for value, percent in parts[:3]), round(alpha * 255))
    return QColor(text)


@lru_cache(maxsize=1)
def sheets() -> list[list[tuple[frozenset, dict]]]:
    """For each sheet of the page its :root blocks: what must be said on the page for one to count, and its colours."""
    return [[(frozenset(re.findall(r'data-(\w+)="(\w+)"', which)), dict(re.findall(r"--([\w-]+):\s*([^;!]+)", body)))
             for which, body in BLOCK.findall((PAGE / name).read_text(encoding="utf-8"))] for name in ("styles.css", "access.css")]


def colours(said: set, own=()) -> dict[str, QColor]:
    page, access = sheets()
    found = {}
    for blocks in (page, [(frozenset(), own)], access):
        for needed, colors in blocks:
            if needed <= said:
                found.update(colors)
    return {name: parsed for name in themes.COLORS if name in found and (parsed := colour(found[name])).isValid()}


def look(values: dict, dark: bool | None = None) -> Look:
    """dark: whether the system's own look is; asked of it when not told."""
    if dark is None:
        dark = QGuiApplication.palette().window().color().lightness() < 128
    base, shown = themes.base_of(values, dark), themes.in_use(values, dark)
    own = next((row for row in values.get("custom_themes") or [] if shown == "custom:" + str(row.get("id"))), {})
    asks = {("contrast", "high" if values.get("high_contrast") else ""), ("colors", "safe" if values.get("safe_colors") else "")}
    colors = colours({("theme", base), *asks}, own.get("colors") or {})
    fonts = [part.strip(" '\"") for part in str((own.get("fonts") or {}).get("ui") or "").split(",")]
    size = values.get("font_size") or 15
    return Look(colors, [name for name in fonts if name and name not in GENERIC], round(size * (values.get("ui_scale") or 100) / 100),
                Qt.LayoutDirection.RightToLeft if i18n.direction(values.get("language")) == "rtl" else Qt.LayoutDirection.LeftToRight,
                bool(values.get("high_contrast")), colours({("theme", "dark"), *asks})["accent"])
