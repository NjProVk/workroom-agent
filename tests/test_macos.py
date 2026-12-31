"""macOS: the app in ~/Applications, ⌘ as the Ctrl of the shortcuts, and the console on BSD tools."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import plistlib
import subprocess
import sys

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
    # A script, which macOS would run as an app of Intel's.
    assert info["LSArchitecturePriority"][0] == "arm64" and info["LSRequiresNativeExecution"] is True
    assert (contents / "Resources" / info["CFBundleIconFile"]).is_file()
    # Why it asks for the microphone, in each language: without a word of it macOS refuses, and ends a program of the agent's that has asked.
    said = {path.parent.stem: plistlib.loads(path.read_bytes()) for path in (contents / "Resources").glob("*.lproj/InfoPlist.strings")}
    assert len(said) == 15 and {"en", "ru", "zh-Hans"} <= set(said) and "микрофон" not in said["ru"]["NSCameraUsageDescription"]
    for asked in ("NSMicrophoneUsageDescription", "NSCameraUsageDescription", "NSBluetoothAlwaysUsageDescription"):
        assert info[asked] == said["en"][asked] and all(words[asked] for words in said.values())
    launcher = (contents / "MacOS" / "workroom-agent").read_text(encoding="utf-8")
    assert launcher.startswith("#!/bin/sh")
    # A folder name with a space and a quote stays one argument.
    assert "cd '" in launcher and "'\"'\"'" in launcher and launcher.rstrip().endswith('main.py\' "$@"')


@pytest.mark.skipif(sys.platform != "darwin", reason="made by a Mac's compiler")
def test_the_program_of_a_build_hands_over_all_it_was_given(tmp_path):
    spec = importlib.util.spec_from_file_location("build_bundle", Path(__file__).resolve().parents[1] / "packaging" / "build_bundle.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    contents = tmp_path / "Work room.app" / "Contents"
    python = contents / "Resources" / "runtime" / "python" / "bin" / "python3"
    python.parent.mkdir(parents=True)
    python.write_text('#!/bin/sh\nfor word in "$@"; do echo "$word"; done\nexit 7\n')
    python.chmod(0o755)
    (contents / "MacOS").mkdir()
    build.mac_launcher(contents / "MacOS" / "Workroom Agent", (13, 0))
    done = subprocess.run([contents / "MacOS" / "Workroom Agent", "--data-dir", "two words"], capture_output=True, text=True)
    assert done.stdout.splitlines() == [*build.ALONE.split(), str(contents.resolve() / "Resources" / "app" / "main.py"), "--data-dir", "two words"]
    assert done.returncode == 7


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
