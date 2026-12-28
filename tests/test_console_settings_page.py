"""The console's table of settings is what the window's pages show, and its search finds what theirs does."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")
from test_frontend import launch, playwright

from sim_gui import i18n
from sim_gui.console.finder import Finder

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("console_settings", ROOT / "scripts" / "console_settings.py")
table = importlib.util.module_from_spec(spec)
spec.loader.exec_module(table)


def test_the_table_is_what_the_pages_show():
    new, had = table.written(*table.table()).splitlines(), table.TABLE.read_text(encoding="utf-8").splitlines()
    changed = [f"- {line[:200]}" for line in had if line not in new] + [f"+ {line[:200]}" for line in new if line not in had]
    assert not changed, "Settings have changed in the window. Run: python scripts/console_settings.py\n" + "\n".join(changed)


@pytest.mark.parametrize("language, queries", [("ru", ["тема", "темная", "обновлений", "не спрашивать", "ключ", "и", "чат модель"]), ("en", ["theme", "Update", "key", "not ask"]), ("vi", ["chủ đề", "chu de", "mô hình"]), ("de", ["größe", "grosse"])])
def test_the_search_finds_what_the_windows_does(language, queries):
    strings = i18n.strings(language)
    rows = [[key, value, (strings.get("searchAlso") or {}).get(key, ""), strings.get(key + "Help", "")] for key, value in strings.items() if isinstance(value, str) and 2 < len(value) < 60][:1500]
    with playwright.sync_playwright() as pw:
        browser = launch(pw)
        page = browser.new_page()
        page.add_script_tag(path=ROOT / "sim_gui/frontend/finder.js")
        theirs = page.evaluate("([rows, queries]) => queries.map((query) => Finder.pick(query, rows, (row) => row.slice(1)).map((row) => row[0]))", [rows, queries])
        browser.close()
    finder = Finder(rows, lambda row: row[1:])
    for query, found in zip(queries, theirs):
        assert [row[0] for row in finder.pick(query)] == found, json.dumps(query, ensure_ascii=False)
