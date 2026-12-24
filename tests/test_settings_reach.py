"""Every setting reaches what it changes: what the page reads exists, what the engine reads is sent
to it, what is saved is kept as it was given, and the text size and interface scale show in the
interface whatever theme is on. A setting that silently does nothing is caught here."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from sim_gui.bridge import GUARD_KEYS, PAGE_ONLY
from sim_gui.services.settings import DEFAULTS, MANAGED_KEYS, Settings

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "sim_gui" / "frontend"


def test_the_page_reads_only_settings_that_exist(tmp_path):
    """A setting the page reads under a name that is not a setting would never change anything."""
    known = set(DEFAULTS) | set(Settings(tmp_path).public())
    # What is typed in Settings and never kept there: a key goes out with a save and is emptied from the draft.
    known |= set(re.findall(r'"([a-z_]+)"', re.search(r"const SECRET_FIELDS = \[(.*?)\]", (FRONTEND / "app.js").read_text(encoding="utf-8"), re.S).group(1)))
    read = re.compile(r"\b(?:state\.settings|state\.settingsDraft|settings)\??\.([a-z][a-z0-9_]+)\b"
                      r"|\b(?:state\.settings|state\.settingsDraft|settings)\??\.?\[\"([a-z][a-z0-9_]+)\"\]")
    unknown = []
    for path in sorted(FRONTEND.glob("*.js")):
        text = path.read_text(encoding="utf-8")
        for match in read.finditer(text):
            key = match.group(1) or match.group(2)
            if key not in known and key != "json":  # settings.json, the file, in a comment
                unknown.append(f"{path.name}:{text[:match.start()].count(chr(10)) + 1}: {key}")
    assert unknown == []


def test_the_engine_gets_every_setting_it_reads():
    """The engine reads its settings from its options; one kept for the page only never reaches it
    (terminal_timeout was: the agent's console commands stopped at 600 s whatever was set). The
    turn guard's settings ride on each message instead."""
    read = re.compile(r"options(?:\.get\(|\[)\s*\"([a-z][a-z0-9_]+)\"")
    missing = []
    for path in sorted((ROOT / "sim_gui" / "engine").glob("*.py")):
        for key in read.findall(path.read_text(encoding="utf-8")):
            if key in DEFAULTS and key in PAGE_ONLY and key not in GUARD_KEYS:
                missing.append(f"{path.name}: {key}")
    assert missing == []
    assert {"ui_scale", "font_size", "theme"} <= PAGE_ONLY  # the look never restarts an engine


def changed_value(key, default):
    """Values for a setting other than its default, the likeliest valid first."""
    if isinstance(default, bool):
        return [not default]
    if isinstance(default, int):
        return [default + 1, default - 1, default * 2, default // 2]
    if isinstance(default, float):
        return [round(default + 0.1, 3), round(default - 0.1, 3)]
    if isinstance(default, str):
        return ["x" + default if default else "x"]
    return []


def test_every_setting_is_kept_as_it_was_saved(tmp_path):
    """Saved with another value, each setting is that value afterwards and after a restart: one that
    is refused says so (an error), never takes another value or its default unasked."""
    settings = Settings(tmp_path)
    quiet = []
    for key, default in DEFAULTS.items():
        if key in MANAGED_KEYS or key.startswith("protected_"):
            continue  # saved by their own requests; secrets are stored apart
        for value in changed_value(key, default):
            try:
                settings.save({key: value})
            except ValueError:
                continue  # refused, and said so
            if settings.values[key] != value:
                quiet.append(f"{key}: saved {value!r}, kept {settings.values[key]!r}")
            elif Settings(tmp_path).values[key] != value:
                quiet.append(f"{key}: {value!r} lost on a restart")
            settings.save({key: default})
            break
    assert quiet == []


@pytest.mark.parametrize("size", [10, 24])
def test_the_text_size_shows_whatever_theme_is_on(size):
    """A theme of the user's own carries a text size too (15 in the template): the setting wins."""
    playwright = pytest.importorskip("playwright.sync_api")
    from test_frontend import open_page, preload

    theme = {"id": "mine-abc123", "name": "Mine", "base": "dark", "font_size": 15, "colors": {}, "fonts": {}}
    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        try:
            preload(page, settings={"custom_themes": [theme], "theme": "custom:mine-abc123", "font_size": size})
            assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--font-size').trim()") == f"{size}px"
            assert page.evaluate("getComputedStyle(document.body).fontSize") == f"{size}px"
            assert page.evaluate("window.uiErrors") == []
        finally:
            browser.close()


def test_every_switch_and_number_in_settings_is_saved():
    """Each switch and number field on every Settings page, changed, is in what Save sends."""
    playwright = pytest.importorskip("playwright.sync_api")
    from test_frontend import open_page

    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        try:
            page.locator('[data-action="settings"]').click()
            tabs = page.eval_on_selector_all('#settings-nav-tabs [data-action="settings-tab"]', "nodes => nodes.map((n) => n.dataset.tab)")
            expected = {}
            for tab in tabs:
                page.locator(f'#settings-nav-tabs [data-action="settings-tab"][data-tab="{tab}"]').click()
                for key in page.eval_on_selector_all("#settings-main input.switch[data-setting]", "nodes => nodes.map((n) => n.dataset.setting)"):
                    switch = page.locator(f'#settings-main input.switch[data-setting="{key}"]')
                    if switch.count() != 1 or not switch.is_visible() or switch.is_disabled():
                        continue
                    switch.click()
                    expected[key] = switch.is_checked()
                for key in page.eval_on_selector_all('#settings-main input[type="number"][data-setting]', "nodes => nodes.map((n) => n.dataset.setting)"):
                    field = page.locator(f'#settings-main input[type="number"][data-setting="{key}"]')
                    if field.count() != 1 or not field.is_visible():
                        continue
                    value = int(float(field.input_value() or 0)) + 1
                    field.fill(str(value))
                    field.dispatch_event("change")
                    expected[key] = value
            page.locator('[data-action="save-settings"]').click()
            page.wait_for_function("!document.querySelector('.settings-modal')")  # saved and closed
            saved = page.evaluate("window.__fixture.settings")
            lost = {key: (value, saved.get(key)) for key, value in expected.items() if saved.get(key) != value}
            assert len(expected) > 40 and lost == {}
            assert page.evaluate("window.uiErrors") == []
        finally:
            browser.close()
