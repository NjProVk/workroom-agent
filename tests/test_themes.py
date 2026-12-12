"""The user's own themes: strict checks, and documentation that matches the built-in themes."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from sim_gui.services import themes
from sim_gui.services.settings import Settings

FRONTEND = Path(__file__).resolve().parents[1] / "sim_gui" / "frontend"
GOOD = {"format": "agent-sim-theme", "version": 1, "id": "night-blue-1a2b3c", "name": "Night blue", "base": "dark",
        "colors": {"bg": "#0f1722", "accent": "rgb(90, 169, 255)", "card": "hsl(214 38% 14%)", "ink": "white"},
        "fonts": {"code": '"JetBrains Mono", Consolas, monospace'}, "font_size": 16}


def test_a_good_theme_is_kept_as_written():
    theme = themes.clean_theme(GOOD)
    assert theme["colors"] == GOOD["colors"] and theme["fonts"] == GOOD["fonts"] and theme["font_size"] == 16


@pytest.mark.parametrize("change, message", [
    ({"colors": {"bg": "red; background: url(http://x)"}}, "not a CSS colour"),
    ({"colors": {"bg": "inherit"}}, "not a CSS colour"),
    ({"fonts": {"ui": "url(http://x/font.woff)"}}, "installed font"),
    ({"fonts": {"ui": "Inter; } body { display: none"}}, "installed font"),
    ({"base": "blue"}, "base must be"),
    ({"name": ""}, "needs a name"),
    ({"font_size": 40}, "font_size"),
    ({"format": "other"}, "format must be"),
])
def test_anything_outside_the_format_is_refused_with_the_reason(change, message):
    with pytest.raises(ValueError, match=message):
        themes.clean_theme({**GOOD, **change})


def test_settings_keep_themes_and_only_select_existing_ones(tmp_path):
    settings = Settings(tmp_path)
    saved = settings.save({"custom_themes": [GOOD], "theme": "custom:" + GOOD["id"]})
    assert saved["custom_themes"][0]["name"] == "Night blue" and saved["theme"] == "custom:" + GOOD["id"]
    with pytest.raises(ValueError, match="Invalid theme"):
        settings.save({"custom_themes": [], "theme": "custom:" + GOOD["id"]})
    with pytest.raises(ValueError, match="colors.bg"):
        settings.save({"custom_themes": [{**GOOD, "colors": {"bg": "url(x)"}}]})


def test_following_the_system_picks_a_theme_for_each_look(tmp_path):
    from sim_gui.services.themes import base_of, in_use
    settings = Settings(tmp_path)
    saved = settings.save({"custom_themes": [GOOD], "theme": "system", "theme_dark": "custom:" + GOOD["id"]})
    assert (saved["theme_light"], saved["theme_dark"]) == ("light", "custom:" + GOOD["id"])
    assert in_use(saved, dark_system=True) == "custom:" + GOOD["id"] and in_use(saved, dark_system=False) == "light"
    assert base_of(saved, dark_system=True) == GOOD["base"] and base_of(saved, dark_system=False) == "light"
    assert base_of({**saved, "theme": "dark"}, dark_system=False) == "dark"
    with pytest.raises(ValueError, match="Invalid theme_light"):
        settings.save({"theme_light": "system"})
    with pytest.raises(ValueError, match="Invalid theme_dark"):
        settings.save({"custom_themes": [], "theme": "light", "theme_dark": "custom:" + GOOD["id"]})


def css_block(css, selector):
    body = css.split(selector + " {", 1)[1].split("}", 1)[0]
    return dict(re.findall(r"--([\w-]+):\s*([^;]+);", body))


def test_the_documentation_and_the_built_in_themes_agree():
    # The table handed to another AI lists the real defaults, and every key it may set exists.
    css = (FRONTEND / "styles.css").read_text(encoding="utf-8")
    light, dark = css_block(css, ":root"), {**css_block(css, ":root"), **css_block(css, ':root[data-theme="dark"]')}
    script = (FRONTEND / "themes.js").read_text(encoding="utf-8")
    rows = re.findall(r'\["([\w-]+)", "[^"]*", "(#[0-9a-f]+|system)", "(#[0-9a-f]+|system)"\]', script)
    assert [row[0] for row in rows] == list(themes.COLORS)
    resolve = lambda table, value: resolve(table, table[value[6:-1]]) if value.startswith("var(--") else value
    for key, light_value, dark_value in rows:
        if light_value == "system":
            assert key not in light  # the system's own colour unless a theme sets it
            continue
        assert resolve(light, light[key]) == light_value and resolve(dark, dark[key]) == dark_value, key
    for key in themes.FONTS:
        assert "font-" + key in light


def test_blocks_are_checked_and_each_key_paints_something():
    theme = themes.clean_theme({**GOOD, "composer": {"border-focus": "#00e5ff"}, "tool-call": {"error": "red"},
                                "description": "Calm, with a bright focus"})
    assert theme["composer"] == {"border-focus": "#00e5ff"} and theme["tool-call"] == {"error": "red"}
    assert "chat" not in theme
    with pytest.raises(ValueError, match="composer.border"):
        themes.clean_theme({**GOOD, "composer": {"border": "1px solid red"}})
    css = (FRONTEND / "styles.css").read_text(encoding="utf-8")
    script = (FRONTEND / "themes.js").read_text(encoding="utf-8")
    documented = re.findall(r'\["([\w-]+)", "[^"]*", "[^"]*", "(?:#[0-9a-f]+|transparent)", "(?:#[0-9a-f]+|transparent)"\]', script)
    assert documented == [key for keys in themes.BLOCKS.values() for key in keys]
    for block, keys in themes.BLOCKS.items():
        for key in keys:
            assert f"var(--{block}-{key}" in css, f"{block}.{key} paints nothing"
    assert "var(--on-accent)" in css


def test_unknown_keys_are_left_out_with_their_path_and_the_closest_key():
    # A theme for a newer version, or with a typo, still loads; only the unknown keys go.
    theme, warnings = themes.check_theme({**GOOD, "composer": {"focus-border": "#0ff", "bg": "#111"},
                                          "colors": {"accnet": "#000", "bg": "#0f1722"}, "buttons": {"bg": "#000"}})
    assert theme["composer"] == {"bg": "#111"} and theme["colors"] == {"bg": "#0f1722"}
    assert "composer.focus-border: unknown key, left out (did you mean composer.border-focus?)" in warnings
    assert "colors.accnet: unknown key, left out (did you mean colors.accent?)" in warnings
    assert any(line.startswith("buttons: unknown key") for line in warnings)
    assert themes.check_theme(GOOD)[1] == []


def test_the_new_blocks_are_known():
    theme = themes.clean_theme({**GOOD, "sidebar": {"item-active-bg": "#16324f"}, "code-block": {"inline-text": "#ffd"},
                                "diff": {"added-bg": "#0f02"}, "panel": {"tab-indicator": "#a78bfa"},
                                "chat": {"link": "#7fb", "quote-border": "#345"},
                                "colors": {"focus-ring": "#ff0", "selection-bg": "#335", "selection-text": "#fff"}})
    assert theme["panel"] == {"tab-indicator": "#a78bfa"} and theme["colors"]["selection-bg"] == "#335"
