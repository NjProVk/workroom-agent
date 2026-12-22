"""Every theme that comes with the app can be read (WCAG 2.2 AA): text at 4.5:1 on whatever it stands on, the edge of an
input field at 3:1. Worked out from the colours themselves, so a new shade that is too pale fails here, not on a screen."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from test_themes import FRONTEND, css_block

ROOT = Path(__file__).resolve().parents[1]
GROUNDS = ("bg", "card", "sidebar", "panel", "code", "hover")
TEXTS = ("ink", "muted", "subtle", "accent", "green", "danger", "warn")
# A theme's accent that is a fill for white letters, not a colour for text: its links have a colour of their own.
FILLS = {"Strata-Desktop-Dark"}


def rgb(color: str) -> list[int]:
    digits = color.strip().lstrip("#")
    digits = "".join(sign * 2 for sign in digits) if len(digits) == 3 else digits
    return [int(digits[at:at + 2], 16) for at in (0, 2, 4)]


def contrast(one: str, other: str) -> float:
    def light(color):
        red, green, blue = (part / 255 / 12.92 if part / 255 <= 0.03928 else ((part / 255 + 0.055) / 1.055) ** 2.4 for part in rgb(color))
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue
    dim, bright = sorted((light(one), light(other)))
    return (bright + 0.05) / (dim + 0.05)


def built_in() -> dict[str, dict]:
    css = (FRONTEND / "styles.css").read_text(encoding="utf-8")
    light = css_block(css, ":root")
    return {"light": light, "dark": {**light, **css_block(css, ':root[data-theme="dark"]')}}


def shipped() -> dict[str, dict]:
    themes = built_in()
    told = {}
    for path in sorted((ROOT / "themes").glob("*.json")):
        theme = json.loads(path.read_text(encoding="utf-8"))
        told[path.stem] = {**themes[theme.get("base", "light")], **theme["colors"]}
    return told


def test_white_on_black_is_as_far_as_it_goes():
    assert contrast("#000", "#ffffff") == 21 and contrast("#777777", "#fff") == pytest.approx(4.48, abs=0.01)


@pytest.mark.parametrize("name", ["light", "dark"])
def test_text_reads_in_the_built_in_themes(name):
    theme = built_in()[name]
    pale = {f"{text} on {ground}": round(contrast(theme[text], theme[ground]), 2) for text in TEXTS for ground in GROUNDS if contrast(theme[text], theme[ground]) < 4.5}
    pale.update({f"{text} on accent-soft": round(contrast(theme[text], theme["accent-soft"]), 2) for text in ("ink", "muted", "accent") if contrast(theme[text], theme["accent-soft"]) < 4.5})
    pale.update({f"{text} (tool call, difference)": round(contrast(theme[text], theme["panel"]), 2) for text in ("tool-call-error", "diff-removed-marker") if contrast(theme[text], theme["panel"]) < 4.5})
    assert not pale and contrast(theme["on-accent"], theme["accent"]) >= 4.5


@pytest.mark.parametrize("name", ["light", "dark"])
def test_the_edge_of_a_field_is_seen_in_the_built_in_themes(name):
    theme = built_in()[name]
    faint = {ground: round(contrast(theme["field-line"], theme[ground]), 2) for ground in ("bg", "card", "sidebar", "panel") if contrast(theme["field-line"], theme[ground]) < 3}
    assert not faint


@pytest.mark.parametrize("name", sorted(shipped()))
def test_text_reads_in_the_themes_that_come_beside_the_app(name):
    theme = shipped()[name]
    pale = {f"{text} on {ground}": round(contrast(theme[text], theme[ground]), 2) for text in TEXTS if text != "accent" or name not in FILLS
            for ground in ("bg", "card", "sidebar", "panel", "code") if contrast(theme[text], theme[ground]) < 4.5}
    assert not pale and contrast(theme["on-accent"], theme["accent"]) >= 4.5


# The pages with colours of their own: the one on the phone, and a chat saved as a web page -----------------------------
def by_day_and_night(css: str) -> dict[str, dict]:
    day, night = (dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{3,6})", body)) for body in re.findall(r":root\s*{([^}]*)}", css)[:2])
    return {"light": day, "dark": {**day, **night}}


@pytest.mark.parametrize("name", ["light", "dark"])
def test_text_reads_on_the_phone(name):
    css = (FRONTEND / "phone" / "phone.css").read_text(encoding="utf-8")
    colors = by_day_and_night(css)[name]
    where = {"ink": ("bg", "card", "code", "warn-soft"), "muted": ("bg", "card", "code", "warn-soft"), "accent": ("bg", "card"), "danger": ("bg", "card"), "warn": ("card",)}
    pale = {f"{text} on {ground}": round(contrast(colors[text], colors[ground]), 2) for text, grounds in where.items() for ground in grounds if contrast(colors[text], colors[ground]) < 4.5}
    assert not pale and contrast(colors["on-accent"], colors["accent"]) >= 4.5
    # What went wrong is told on a ground of its own.
    told = re.search(r"\.toast\.bad {([^}]*)}", css).group(1)
    assert "background: var(--danger)" in told and contrast(colors[re.search(r"[^-]color: var\(--([\w-]+)\)", told).group(1)], colors["danger"]) >= 4.5
    # What a field asks for is no paler than the rest: a browser's own grey is.
    assert "color: var(--muted)" in re.search(r"::placeholder {([^}]*)}", css).group(1)
    # And the fields have an edge.
    assert all(contrast(colors["field-line"], colors[ground]) >= 3 for ground in ("bg", "card"))
    for rule in ("input.code", ".buttons input", ".dock-row textarea"):
        assert "1px solid var(--field-line)" in re.search(re.escape(rule) + r" {([^}]*border:[^}]*)}", css).group(1), rule


@pytest.mark.parametrize("name", ["light", "dark"])
def test_text_reads_in_a_chat_saved_as_a_page(name):
    from sim_gui.services import export
    colors = by_day_and_night(export.STYLE)[name]
    where = {"ink": ("bg", "agent", "user", "auto", "tool", "code"), "muted": ("bg", "agent", "user", "auto", "tool"), "accent": ("agent", "user"), "warn": ("agent", "tool")}
    pale = {f"{text} on {ground}": round(contrast(colors[text], colors[ground]), 2) for text, grounds in where.items() for ground in grounds if contrast(colors[text], colors[ground]) < 4.5}
    assert not pale
