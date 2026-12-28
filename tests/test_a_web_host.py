"""The browser host: what reaches Python, and what a local stranger cannot do.

Named to run first: it needs a QApplication, which must exist before other tests make a QCoreApplication.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import types
import urllib.error
import urllib.request

import pytest
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtNetwork import QNetworkRequest
from PySide6.QtWebSockets import QWebSocket
from PySide6.QtWidgets import QApplication

from sim_gui.app import FRONTEND
from sim_gui.bridge import Bridge
from sim_gui.services.settings import Settings
from sim_gui.web_host import PROFILE_PREFERENCES, WebHost, find_browser, prepare_profile
from test_qt_bridge import spin_until
from test_frontend import launch

playwright = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def host(tmp_path):
    app = QApplication.instance() or QApplication([])
    if not isinstance(app, QApplication):
        pytest.skip("Needs its own QApplication; run this file separately")
    pixmap = QPixmap(16, 16)
    pixmap.fill()
    settings = Settings(tmp_path / "data")
    # The first-run setup is done: its dialog would cover the page on a fresh machine.
    settings.save({"default_project": str(tmp_path), "setup_done": True})
    bridge = Bridge(settings)
    server = WebHost(bridge, FRONTEND, QIcon(pixmap), "dark", settings.directory)
    server.idle.timeout.disconnect()
    yield app, server, bridge
    server.close()
    bridge.close()


def connect(app, server, origin, token):
    request = QNetworkRequest(QUrl(f"ws://127.0.0.1:{server.sockets.serverPort()}/?token={token}"))
    socket = QWebSocket(origin)
    received = []
    socket.textMessageReceived.connect(received.append)
    socket.open(request)
    return socket, received


def fetch(server, path):
    with urllib.request.urlopen(server.origin + path, timeout=5) as response:
        return response.read(), response.headers


def test_no_port_is_taken_that_browsers_shun(monkeypatch, tmp_path):
    """Windows may give ports out from 1024 up, and at some of those a browser opens no page: it would say so in place of the app."""
    from sim_gui import page_server, web_host
    assert {2049, 6000, 10080} <= page_server.SHUNNED

    class First(list):
        """In place of those ports: the first that is asked about, whichever it is."""
        def __contains__(self, port):
            self.append(port)
            return len(self) == 1
    pages, sockets = First(), First()
    monkeypatch.setattr(page_server, "SHUNNED", pages)
    monkeypatch.setattr(web_host, "SHUNNED", sockets)
    QApplication.instance() or QApplication([])
    pixmap = QPixmap(16, 16)
    pixmap.fill()
    server = WebHost(None, FRONTEND, QIcon(pixmap), "dark", tmp_path)
    try:
        assert len(pages) == len(sockets) == 2 and server.pages.server_port == pages[1] and server.sockets.serverPort() == sockets[1] and server.sockets.isListening()
    finally:
        server.close()


def test_static_pages_stay_inside_the_frontend(host):
    _app, server, _bridge = host
    body, _ = fetch(server, "/index.html")
    assert b'data-theme="dark"' in body
    assert fetch(server, "/favicon.png")[1]["Content-Type"] == "image/png"
    for path in ("/../bridge.py", "/%2e%2e/bridge.py", "/locales/../../app.py", "/missing.js"):
        with pytest.raises(urllib.error.HTTPError):
            fetch(server, path)


def test_socket_needs_the_token_and_the_page_origin(host):
    app, server, _bridge = host
    for origin, token in ((server.origin, "wrong"), ("http://example.com", server.token)):
        socket, _ = connect(app, server, origin, token)
        closed = []
        socket.disconnected.connect(lambda: closed.append(True))
        spin_until(app, lambda: closed, timeout=5)
        assert server.client is None
    socket, received = connect(app, server, server.origin, server.token)
    spin_until(app, lambda: server.client is not None and socket.state().name == "ConnectedState", timeout=5)
    socket.sendTextMessage(json.dumps({"id": "1", "method": "bootstrap", "args": {}}))
    spin_until(app, lambda: received, timeout=5)
    assert received[0][0] == "r" and json.loads(received[0][1:])["result"]["version"]
    socket.close()


def test_closing_the_window_ends_the_application_but_reloading_does_not(host):
    app, server, _bridge = host
    socket, _ = connect(app, server, server.origin, server.token)
    spin_until(app, lambda: server.client is not None, timeout=5)
    socket.close()
    spin_until(app, lambda: server.idle.isActive(), timeout=5)
    again, _ = connect(app, server, server.origin, server.token)
    spin_until(app, lambda: server.client is not None and not server.idle.isActive(), timeout=5)
    again.close()


def test_full_interface_runs_over_the_socket(host):
    app, server, bridge = host
    opened = []
    finished = threading.Event()
    failures = []
    step = ["starting the browser"]

    def drive():
        try:
            with playwright.sync_playwright() as pw:
                browser = launch(pw)
                step[0] = "loading the page"
                # Only the test's own helper needs eval; the page keeps its CSP in the application.
                page = browser.new_context(bypass_csp=True).new_page()
                page.goto(server.url)
                page.wait_for_function("window.agentSimReady === true")
                step[0] = "opening Settings"
                page.locator('[data-action="settings"]').click()
                page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
                page.locator('[data-setting="interface_gpu"]').wait_for(state="attached")
                page.locator('.modal-header [data-action="close-modal"]').click()
                step[0] = "following a web link"
                page.evaluate("""() => {
                  const link = document.createElement('a');
                  link.href = 'https://example.com/docs';
                  link.textContent = 'x';
                  document.body.append(link);
                  link.click();
                }""")
                page.wait_for_timeout(300)
                opened.append(page.url)
                assert page.evaluate("window.uiErrors") == []
                browser.close()
        except Exception as exc:
            failures.append(exc)
        finally:
            finished.set()

    from PySide6.QtGui import QDesktopServices
    links = []
    original = QDesktopServices.openUrl
    QDesktopServices.openUrl = lambda url: links.append(url.toString())
    try:
        # Playwright runs beside the Qt loop, which answers the page. This is the run's first browser:
        # on a CI machine the whole test usually takes ~11 s but has taken over 40, so the wait is
        # long, and a timeout says which step never ended.
        threading.Thread(target=drive, daemon=True).start()
        try:
            spin_until(app, finished.is_set, timeout=150)
        except AssertionError:
            raise AssertionError(f"the page never finished {step[0]}") from None
    finally:
        QDesktopServices.openUrl = original
    assert not failures, failures
    assert links == ["https://example.com/docs"]
    assert opened[0].startswith(server.origin), "a web link must not navigate the application window"


def test_browser_is_found_on_windows():
    assert find_browser() is None or Path(find_browser()).is_file()
    edge = find_browser("edge")
    assert edge is None or "msedge" in edge or "microsoft-edge" in edge  # msedge.exe, or Linux's microsoft-edge


def test_private_profile_keeps_window_size_and_stays_clean(tmp_path):
    prefs = tmp_path / "Default" / "Preferences"
    prefs.parent.mkdir()
    prefs.write_text(json.dumps({"browser": {"window_placement": {"left": 7}, "enable_spellchecking": True},
                                 "profile": {"exit_type": "Crashed"}, "edge": {"compose_inline_enabled": True}}), encoding="utf-8")
    prepare_profile(tmp_path)
    saved = json.loads(prefs.read_text(encoding="utf-8"))
    assert saved["browser"]["window_placement"] == {"left": 7}
    assert saved["browser"]["enable_spellchecking"] is False and saved["profile"]["exit_type"] == "Normal"
    assert saved["edge"]["compose_inline_enabled"] is False and saved["translate"]["enabled"] is False
    prepare_profile(tmp_path / "new")
    assert json.loads((tmp_path / "new" / "Default" / "Preferences").read_text(encoding="utf-8"))["translate"] == PROFILE_PREFERENCES["translate"]


SCREENS = [(0, 0, 2560, 1392), (2560, 0, 1920, 1040)]  # the main monitor first, a second one to its right


def test_the_window_opens_as_it_was_left(tmp_path):
    from sim_gui.web_host import read_window_state, save_window_state, window_flags
    assert window_flags(None, SCREENS) == ["--window-position=560,226", "--window-size=1440,940"]
    save_window_state(tmp_path, {"x": 100, "y": 50, "width": 1600, "height": 1000, "maximized": False})
    assert window_flags(read_window_state(tmp_path), SCREENS) == ["--window-position=100,50", "--window-size=1600,1000"]
    # Maximized: it opens maximized, and the size it had before is kept for when it is restored.
    save_window_state(tmp_path, {"x": 0, "y": 0, "width": 2560, "height": 1392, "maximized": True})
    state = read_window_state(tmp_path)
    assert state == {"x": 100, "y": 50, "width": 1600, "height": 1000, "maximized": True}
    assert window_flags(state, SCREENS) == ["--start-maximized"]
    # On the second monitor it stays there.
    save_window_state(tmp_path, {"x": 2700, "y": 100, "width": 1200, "height": 800, "maximized": False})
    assert window_flags(read_window_state(tmp_path), SCREENS) == ["--window-position=2700,100", "--window-size=1200,800"]
    # A minimized or broken report never replaces a good size.
    for broken in ({"x": -32000, "y": -32000, "width": 160, "height": 28}, {"width": 3, "height": 2}, "nonsense"):
        save_window_state(tmp_path, broken)
    assert read_window_state(tmp_path)["x"] == 2700
    (tmp_path / "window.json").write_text("{broken", encoding="utf-8")
    assert read_window_state(tmp_path) is None


def test_a_window_never_opens_tiny_huge_or_off_screen():
    from sim_gui.web_host import window_flags
    # Larger than the screen: as large as the screen, whole on it.
    assert window_flags({"x": -500, "y": -300, "width": 9000, "height": 5000}, SCREENS) == \
        ["--window-position=0,0", "--window-size=2560,1392"]
    # Too small to use: at least 640x420.
    assert window_flags({"x": 300, "y": 200, "width": 310, "height": 205}, SCREENS) == \
        ["--window-position=300,200", "--window-size=640,420"]
    # Hanging off the right edge: moved back so all of it shows.
    assert window_flags({"x": 2000, "y": 1000, "width": 1200, "height": 800}, SCREENS[:1]) == \
        ["--window-position=1360,592", "--window-size=1200,800"]
    # Left on a monitor that is gone: centred on the main one, no larger than it.
    assert window_flags({"x": 5000, "y": 100, "width": 3000, "height": 900}, SCREENS) == \
        ["--window-position=0,246", "--window-size=2560,900"]
    # A screen smaller than the minimum: the window takes the screen.
    assert window_flags({"x": 0, "y": 0, "width": 800, "height": 600}, [(0, 0, 600, 400)]) == \
        ["--window-position=0,0", "--window-size=600,400"]


def test_the_window_is_opened_before_the_app_behind_it_is_loaded(tmp_path, monkeypatch):
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication
    from sim_gui import web_host
    from sim_gui.services.settings import Settings
    app = QApplication.instance() or QApplication([])  # noqa: F841
    order = []
    monkeypatch.setattr(web_host.WebHost, "launch", lambda self, *_: order.append("window"))
    monkeypatch.setattr(web_host.WebHost, "close", lambda self, close=web_host.WebHost.close: (order.append("closed"), close(self)))

    def start():
        order.append("app")
        raise ValueError("a broken database")
    with pytest.raises(ValueError, match="a broken database"):
        web_host.run(Settings(tmp_path), start, FRONTEND, QIcon(), "chrome")
    assert order == ["window", "app", "closed"]  # no window is left without an app behind it


@pytest.mark.parametrize("values, system, told", [
    ({"language": "ru", "setup_done": True}, "en-US", ["--lang=ru"]),
    ({"language": "pt", "setup_done": True}, "de-DE", ["--lang=pt-BR"]),
    ({"language": "en", "setup_done": True}, "ru-RU", ["--lang=en-US"]),
    ({"language": "en", "setup_done": True}, "en-GB", []),   # the day before the month, as this person writes it
    ({"language": "en", "setup_done": False}, "ru-RU", []),  # nobody has chosen yet: the first start asks the browser
    ({"language": "ru", "setup_done": False}, "en-US", ["--lang=ru"])])
def test_the_browsers_own_fields_speak_the_apps_language(tmp_path, monkeypatch, values, system, told):
    """11:00 PM and 12/27/2026 stood in a Russian window opened by an English browser."""
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication
    from sim_gui import web_host
    from sim_gui.services.settings import Settings
    app = QApplication.instance() or QApplication([])  # noqa: F841
    settings, opened = Settings(tmp_path), []
    settings.values.update(values)
    monkeypatch.setattr(web_host, "system_languages", lambda: [system, "en"])
    monkeypatch.setattr(web_host.subprocess, "Popen", lambda args, **more: opened.append((args, more)) or types.SimpleNamespace(pid=1, poll=lambda: 0))

    def start():
        raise ValueError("enough")
    with pytest.raises(ValueError, match="enough"):
        web_host.run(settings, start, FRONTEND, QIcon(), "chrome")
    [(args, more)] = opened
    assert [one for one in args if one.startswith("--lang")] == told
    if os.name != "nt":  # there the browser asks the environment
        assert (more.get("env") or {}).get("LANGUAGE") == (told[0].removeprefix("--lang=") if told else None)


def test_closing_the_window_asks_while_only_subagents_work(host):
    """The main agent has answered and its subagents go on: they would end with the app, so the page asks as for a working chat."""
    app, server, bridge = host
    bridge.settings.save({"tray_enabled": False})
    chat = bridge.store.create(bridge.settings.values["default_project"], {})
    chat.update(status="idle", messages=[{"id": "m1", "role": "user", "text": "look at the cart", "attachments": [], "images": []}])
    bridge.sessions[chat["id"]] = chat
    finished, asked, failures = threading.Event(), [], []

    def working(status):
        bridge.receive(chat["id"], {"type": "subagent_status", "payload": {"id": "one", "name": "one", "status": status}})
        bridge.publish_dirty()
    working("running")
    turn = QTimer()  # the page's thread asks, Qt's thread does
    turn.timeout.connect(lambda: over.is_set() and not done.is_set() and (working("completed"), done.set()))
    over, done = threading.Event(), threading.Event()
    turn.start(50)

    def drive():
        try:
            with playwright.sync_playwright() as pw:
                browser = launch(pw)
                for round_ in range(2):
                    page, seen = browser.new_context(bypass_csp=True).new_page(), []
                    page.on("dialog", lambda dialog, seen=seen: (seen.append(dialog.type), dialog.accept()))
                    page.goto(server.url)
                    page.wait_for_function("window.agentSimReady === true")
                    page.wait_for_selector(".session-row .row-agents", state="detached" if round_ else "attached")
                    page.mouse.click(700, 300)  # a page nobody has touched may not ask
                    page.close(run_before_unload=True)
                    waiting = browser.new_page()
                    waiting.wait_for_timeout(500)
                    waiting.close()
                    asked.append(seen)
                    over.set()
                    done.wait(10)
                browser.close()
        except Exception as exc:
            failures.append(exc)
        finally:
            finished.set()
    threading.Thread(target=drive, daemon=True).start()
    spin_until(app, finished.is_set, timeout=150)
    turn.stop()
    assert not failures, failures
    assert asked == [["beforeunload"], []]
