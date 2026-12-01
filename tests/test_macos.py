"""macOS: the app in ~/Applications, ⌘ as the Ctrl of the shortcuts, and the console on BSD tools."""
from __future__ import annotations

import plistlib

import pytest
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QApplication

from sim_gui.services import shortcut
from sim_gui.services.terminal import BASH_LOOP


def test_the_mac_app_launches_main_py_with_quoted_paths(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    root = tmp_path / "my apps" / "agent's gui"
    (root / ".venv" / "bin").mkdir(parents=True)
    (root / ".venv" / "bin" / "python3").write_text("", encoding="utf-8")
    monkeypatch.setattr(shortcut, "ROOT", root)
    pixmap = QPixmap(64, 64)
    pixmap.fill()
    [bundle] = shortcut.make_mac_app(QIcon(pixmap), tmp_path / "Applications")
    contents = tmp_path / "Applications" / "Workroom Agent.app" / "Contents"
    assert bundle == str(contents.parent)
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    assert info["CFBundleExecutable"] == "workroom-agent" and info["CFBundleName"] == "Workroom Agent"
    assert (contents / "Resources" / info["CFBundleIconFile"]).is_file()
    launcher = (contents / "MacOS" / "workroom-agent").read_text(encoding="utf-8")
    assert launcher.startswith("#!/bin/sh")
    # A folder name with a space and a quote stays one argument.
    assert "cd '" in launcher and "'\"'\"'" in launcher and launcher.rstrip().endswith('main.py\' "$@"')


def test_the_console_decodes_with_a_flag_both_gnu_and_bsd_know():
    assert "base64 --decode" in BASH_LOOP and "base64 -d" not in BASH_LOOP


def test_command_works_as_ctrl_on_a_mac():
    playwright = pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect
    from test_frontend import launch, ROOT
    import json

    with playwright.sync_playwright() as pw:
        browser = launch(pw, args=["--allow-file-access-from-files"])
        context = browser.new_context(viewport={"width": 1280, "height": 860}, bypass_csp=True)
        context.add_init_script("Object.defineProperty(Navigator.prototype, 'platform', {get: () => 'MacIntel'})")
        translations = {path.stem: json.loads(path.read_text(encoding="utf-8"))
                        for path in (ROOT / "sim_gui" / "frontend" / "locales").glob("*.json")}
        context.add_init_script("window.__fixtureTranslations = " + json.dumps(translations))
        context.add_init_script(path=str(ROOT / "tests" / "ui_fixture.js"))
        page = context.new_page()
        try:
            page.goto((ROOT / "sim_gui" / "frontend" / "index.html").as_uri())
            page.wait_for_function("window.agentSimReady === true")
            expect(page.locator('[data-action="search"] kbd')).to_have_text("⌘K")
            page.keyboard.press("Meta+k")
            expect(page.locator("#session-search")).to_be_visible()
            assert page.evaluate("window.uiErrors") == []
        finally:
            browser.close()
