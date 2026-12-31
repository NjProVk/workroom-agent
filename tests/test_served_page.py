"""workroom serve: the app's page for a browser at the other end of an SSH line. It is at 127.0.0.1 alone, a code lets one browser in once, and what
is of the app's computer (a path, the clipboard, a link) is not taken for that browser's."""
from __future__ import annotations

import http.client
import json
from pathlib import Path
import socket
import threading

from PySide6.QtCore import QUrl
from PySide6.QtNetwork import QNetworkRequest
from PySide6.QtWebSockets import QWebSocket
import pytest

from sim_gui import served_page
from sim_gui.console_door import Door
from sim_gui.served_page import LIFE, TRIES, Doorkeeper, Files, Served
from test_qt_bridge import bridge_with_chat, spin_until
from test_viewers import Looks


# The code ---------------------------------------------------------------------------------------------------------------------------
def test_a_code_lets_one_in_once_and_for_a_while():
    now = [1000.0]
    door = Doorkeeper(lambda: now[0])
    code = door.current()
    assert len(code) == 9 and code[4] == "-" and door.take("aaaa-aaaa") == ""
    word = door.take(code.upper())
    assert word and door.knows(word) and door.take(code) == "" and door.current() != code
    old = door.current()
    now[0] += LIFE + 1
    assert door.take(old) == "" and door.current() != old and door.knows(word)
    assert not door.knows("") and not door.knows("other")
    now[0] += 13 * 3600
    assert not door.knows(word)  # gone for half a day


def test_a_code_cannot_be_guessed_at_leisure():
    door = Doorkeeper()
    code = door.current()
    for _ in range(TRIES):
        assert door.take("2222-2222") == ""
    assert door.take(code) == "" and door.current() != code


# The page ---------------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def desk(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    from sim_gui.app import FRONTEND
    served = Served(bridge, FRONTEND, port=0)
    yield app, bridge, session, served
    served.close()
    bridge.close()


@pytest.mark.parametrize("own, address", [(True, "0.0.0.0"), (False, "127.0.0.1")])
def test_it_says_whether_others_than_this_computer_may_come(tmp_path, monkeypatch, own, address):
    """In a container's own network it listens to all of that. (The check itself stays at 127.0.0.1: Windows would ask the user about the other one.)"""
    from sim_gui.app import FRONTEND
    asked = []

    class Here(Files):
        def __init__(self, place, made):
            asked.append(place[0])
            super().__init__(("127.0.0.1", place[1]), made)
    monkeypatch.setattr(served_page, "Files", Here)
    monkeypatch.setattr(served_page.container, "own_network", lambda *_: own)
    _app, bridge, _session = bridge_with_chat(tmp_path)
    served = Served(bridge, FRONTEND, port=0)
    try:
        assert asked == [address] and served.state()["open"] is own
    finally:
        served.close()
        bridge.close()


class Page:
    """A browser's socket, with the origin a browser would say."""
    def __init__(self, app, served, origin=None, host=None, **asked):
        self.app, self.heard, self.socket, self.gone = app, [], QWebSocket(origin or f"http://127.0.0.1:{served.port}"), False
        self.socket.textMessageReceived.connect(self.heard.append)
        self.socket.disconnected.connect(lambda: setattr(self, "gone", True))
        self.socket.errorOccurred.connect(lambda _error: setattr(self, "gone", True))
        request = QNetworkRequest(QUrl(f"ws://127.0.0.1:{served.port}/?" + "&".join(f"{name}={value}" for name, value in asked.items())))
        if host:
            request.setRawHeader(b"Host", host.encode())
        self.socket.open(request)
        spin_until(app, lambda: self.heard or self.gone, timeout=20)

    def ask(self, method, paths=None, **args):
        self.socket.sendTextMessage(json.dumps({"id": "7", "method": method, "args": args, **({"paths": paths} if paths else {})}))
        spin_until(self.app, lambda: any(raw[0] == "r" for raw in self.heard), timeout=20)
        found = next(raw for raw in self.heard if raw[0] == "r")
        self.heard.remove(found)
        return json.loads(found[1:])


def get(app, port, path="/", **headers):
    """A request over HTTP, from another thread, while the app's own events go on."""
    found = []

    def ask():
        line = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        line.request("GET", path, headers={"Host": f"127.0.0.1:{port}", **headers})
        answer = line.getresponse()
        found.append((answer.status, answer.read()))
    threading.Thread(target=ask, daemon=True).start()
    spin_until(app, lambda: found, timeout=20)
    return found[0]


def test_the_page_comes_with_its_socket_over_one_port(desk):
    app, bridge, session, served = desk
    code = served.state()["url"].rpartition("#")[2]
    status, body = get(app, served.port)
    assert status == 200 and b"served.js" in body and get(app, served.port, "/app.js")[0] == 200 and get(app, served.port, "/../bridge.py")[0] == 404
    one = Page(app, served, code=code)
    assert one.heard.pop(0)[0] == "w"
    begun = one.ask("bootstrap", incremental=True, own_language=True)["result"]
    assert [row["id"] for row in begun["sessions"]] == [session["id"]] and begun["translations"]["en"] and served.state()["visitors"] == 1
    # The code was good once: another browser needs the next one.
    assert Page(app, served, code=code).heard == ['n{"why": "wrong"}'] and Page(app, served).heard == ['n{"why": "none"}']
    # Both see what goes on, and each has a chat of its own open.
    two = Page(app, served, code=served.state()["url"].rpartition("#")[2])
    word = json.loads(two.heard.pop(0)[1:])["word"]
    one.ask("get_session", id=session["id"])
    bridge.notify("toast", {"text": "hello"})
    spin_until(app, lambda: all(any("hello" in raw for raw in each.heard) for each in (one, two)), timeout=20)
    two.socket.close()
    spin_until(app, lambda: served.state()["visitors"] == 1, timeout=20)
    assert Page(app, served, word=word).heard[0][0] == "w"  # a reload


@pytest.mark.parametrize("headers", [{"Host": "evil.example:80"}, {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}])
def test_other_sites_get_nothing(desk, headers):
    app, _bridge, _session, served = desk
    assert get(app, served.port, "/", **headers)[0] == 404
    assert get(app, served.port, "/", Host=f"127.0.0.1:{served.port + 1}")[0] == 200  # the line may begin at another port there


def test_a_strange_origin_reaches_no_socket(desk):
    app, _bridge, _session, served = desk
    code = served.state()["url"].rpartition("#")[2]
    for origin in ("http://evil.example", "http://127.0.0.1:1"):
        page = Page(app, served, origin=origin, code=code)
        assert page.gone and page.heard == []
    assert served.state()["url"].endswith(code)  # it was not even tried


def test_nobody_reaches_it_from_the_network(desk):
    _app, _bridge, _session, served = desk
    assert served.pages.server_address[0] == "127.0.0.1" and served.sockets.serverAddress().toString() == "127.0.0.1"


def test_a_server_without_a_desktop_shows_the_logo_too(desk):
    """No picture of it can be made there, for want of the libraries: the drawing itself is given then."""
    app, bridge, _session, _served = desk
    from sim_gui.app import FRONTEND
    bare = Served(bridge, FRONTEND, port=0, favicon=b"")
    try:
        status, body = get(app, bare.port, "/favicon.png")
        assert status == 200 and body == (FRONTEND / "brand" / "logo.svg").read_bytes()
    finally:
        bare.close()


def test_a_window_of_the_system_is_a_path_that_is_asked_for(desk, tmp_path):
    app, bridge, session, served = desk
    page = Page(app, served, code=served.state()["url"].rpartition("#")[2])
    refused = page.ask("export", id=session["id"])
    assert refused["wrong"]["key"] == "pathWanted" and refused["wrong"]["values"]["kind"] == "save" and refused["wrong"]["values"]["start"].endswith(".md")
    assert page.ask("export", paths=[str(tmp_path / "talk.md")], id=session["id"])["result"]["path"].endswith("talk.md") and (tmp_path / "talk.md").is_file()
    folder = tmp_path / "other"
    folder.mkdir()
    assert page.ask("choose_project")["wrong"]["values"]["kind"] == "folder"
    assert page.ask("choose_project", paths=[str(folder)])["result"] == str(folder) and bridge.settings.values["default_project"] == str(folder)
    assert "error" in page.ask("terminal", values={}) and "error" in page.ask("serve_page", action="open")
    # Neither a picture of that computer's screen nor a message of its tray is any good here.
    for action in ("pick", "answer"):
        assert page.ask("screen", action=action)["wrong"]["key"] == "servedOpensNothing"
    told = []
    bridge.notifier = lambda *said: told.append(said) or True
    assert page.ask("desktop_notify", title="Готово", body="")["result"] == {"shown": False} and told == []  # the browser says it itself then
    # A folder would open on the other computer: where it is, is said; and a page of the web opens in this browser (served.js).
    refused = page.ask("open_url", url="https://example.com/doc")["wrong"]
    assert refused["key"] == "servedOpensNothing" and refused["values"] == {"what": "https://example.com/doc"}


def test_a_path_is_taken_as_people_type_it(desk, tmp_path, monkeypatch):
    """"~" is the home folder, and a name alone is in it: not in the folder the app happens to run in. One that leads nowhere is told of."""
    app, _bridge, session, served = desk
    home = tmp_path / "home"
    (home / "notes").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    page = Page(app, served, code=served.state()["url"].rpartition("#")[2])
    start = page.ask("export", id=session["id"])["wrong"]["values"]["start"]
    assert start.startswith(str(home)) and start.endswith(".md") and page.ask("open_text_file")["wrong"]["values"]["start"] == str(home)
    for typed, there in (("~/notes/one.md", home / "notes" / "one.md"), ("two.md", home / "two.md")):
        assert page.ask("export", paths=[typed], id=session["id"])["result"]["path"] == str(there) and there.is_file()
    for method, typed, key, where in (("export", "~/gone/x.md", "trayNoFolder", home / "gone"), ("choose_project", "~/gone", "trayNoFolder", home / "gone"), ("open_text_file", "gone.json", "pathNoFile", home / "gone.json")):
        assert page.ask(method, paths=[typed], id=session["id"])["wrong"] | {"values": None} == {"key": key, "values": None, "field": "", "row": None, "tab": ""}, method
        assert page.ask(method, paths=[typed], id=session["id"])["wrong"]["values"] == {"path": str(where)}
    # What is there already is written over by nobody's mistake: neither as it was typed, nor with the ending it gets.
    mine = home / "three.md"
    mine.write_text("mine", encoding="utf-8")
    for typed in ("three.md", "~/three"):
        refused = page.ask("export", paths=[typed], id=session["id"])["wrong"]
        assert refused["key"] == "consoleFileThere" and refused["values"] == {"name": "three.md"} and mine.read_text(encoding="utf-8") == "mine", typed
    assert page.ask("export", paths=["three"], id=session["id"], write_over=True)["result"]["path"] == str(mine) and mine.read_text(encoding="utf-8") != "mine"
    # A folder: the file goes into it under the name that was offered.
    (home / "kept").mkdir()
    assert page.ask("export", paths=["~/kept"], id=session["id"])["result"]["path"] == str(home / "kept" / Path(start).name)


def test_a_window_over_an_app_without_a_screen_is_asked_for_paths_too(tmp_path, monkeypatch):
    """Started from an SSH line, the app has no screen; then somebody opens it at the computer. A dialog of its own would open nowhere, and wait."""
    from sim_gui import bridge as bridge_module
    from test_viewers import Page as Window
    app, bridge, session = bridge_with_chat(tmp_path)
    window, started = Window(bridge), []
    monkeypatch.setattr(bridge, "blind", lambda: True)
    monkeypatch.setattr(bridge, "on_that_screen", lambda: {"DISPLAY": ":1"})
    assert window.ask("bootstrap", incremental=True)["result"]["screenless"] is True
    assert window.ask("export", id=session["id"])["wrong"]["key"] == "pathWanted"
    window.answers.clear()
    window.send(json.dumps({"id": "2", "method": "export", "args": {"id": session["id"]}, "paths": [str(tmp_path / "talk.md")]}))
    spin_until(app, lambda: window.answers, timeout=20)
    assert window.answers["2"]["result"]["path"].endswith("talk.md") and (tmp_path / "talk.md").is_file()
    monkeypatch.setattr(bridge_module.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(bridge_module.subprocess, "Popen", lambda command, env=None, **_about: started.append((command, env["DISPLAY"])))
    assert window.ask("open_url", url="https://example.com/doc")["result"] is True and started == [(["/usr/bin/xdg-open", "https://example.com/doc"], ":1")]
    # A file is shown by its folder: the file manager that would show it selected is asked over a bus this process is not on.
    monkeypatch.setattr(bridge_module.workspace, "reveal", lambda path: pytest.fail("asked for a file manager"))
    bridge.reveal(tmp_path / "talk.md")
    assert started[-1] == (["/usr/bin/xdg-open", str(tmp_path)], ":1")
    monkeypatch.setattr(bridge_module.shutil, "which", lambda name: None)
    assert window.ask("open_url", url="https://example.com/doc")["wrong"]["key"] == "servedOpensNothing"
    bridge.close()


def test_another_port_when_the_usual_one_is_taken(tmp_path):
    _app, bridge, _session = bridge_with_chat(tmp_path)
    from sim_gui.app import FRONTEND
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        served = Served(bridge, FRONTEND, port=port)
        assert port < served.port < port + 30
        served.close()
    bridge.close()


# The folder it was typed in -------------------------------------------------------------------------------------------------------------
def test_a_new_chat_begins_in_the_folder_serve_was_typed_in(tmp_path, monkeypatch):
    """As with every other command; and what is chosen there is that page's own: a window open at the computer keeps its folder."""
    from test_viewers import Page as Window
    app, bridge, _session = bridge_with_chat(tmp_path)
    before = str(tmp_path)
    shop, other, home = tmp_path / "shop", tmp_path / "other", tmp_path / "home"
    for folder in (shop, other, home):
        folder.mkdir()
    monkeypatch.setattr("pathlib.Path.home", lambda: home)
    bridge.settings.save({"default_project": before, "workspaces": [{"id": "w", "name": "Магазин", "folders": [str(shop), str(other)]}]})
    window, console = Window(bridge), Looks(bridge)
    console.ask("terminal", values={"VIRTUAL_ENV": "/srv/venv"})
    console.ask("serve_page", action="open", folder=str(shop))

    def come(**asked):
        page = Page(app, bridge.served, **(asked or {"code": bridge.served.door.current()}))
        page.word = json.loads(page.heard.pop(0)[1:])["word"]
        page.settings = page.ask("bootstrap", incremental=True, own_language=True)["result"]["settings"]
        return page
    page = come()
    assert page.settings["default_project"] == str(shop) and page.settings["active_workspace"] == "w"
    assert bridge.served.visitors[0].viewer.terminal == console.viewer.terminal != ""  # its engines have what that terminal has
    assert page.ask("choose_project")["wrong"]["values"]["start"] == str(shop)
    # Another one, a workspace put aside, none at all: each time the page is told of its own, and nobody else is.
    window.news.clear()
    chosen = page.ask("use_folder", folder=str(other))["result"]
    assert chosen["default_project"] == str(other) and chosen["active_workspace"] == "w"
    assert page.ask("workspace", action="select", id="")["result"]["active_workspace"] == ""
    assert page.ask("workspace", action="select", id="w", folder=str(shop))["result"]["default_project"] == str(shop)
    assert page.ask("use_temporary")["result"]["default_project"] == ""
    assert page.ask("choose_project", paths=[str(other)])["result"] == str(other)
    assert bridge.settings.values["default_project"] == before and {row["payload"]["default_project"] for row in window.news} <= {before}
    # What is a setting is for everybody, and comes to the page with its own folder in it.
    page.heard.clear()
    window.news.clear()
    assert page.ask("save_settings", theme="dark")["result"]["default_project"] == str(other)
    told = [json.loads(raw[1:])["payload"] for raw in page.heard if raw[0] == "c" and '"settings"' in raw[:40]]
    assert [row["default_project"] for row in told] == [str(other)] and [row["payload"]["default_project"] for row in window.news if row["type"] == "settings"] == [before]
    # A reload keeps it, another browser begins where the command was typed.
    page.socket.close()
    spin_until(app, lambda: not bridge.served.visitors, timeout=20)
    assert come(word=page.word).settings["default_project"] == str(other) and come().settings["default_project"] == str(shop)
    # Nobody works on the whole of a home folder or a disk: there it is what the app itself has chosen.
    for nowhere in (home, home.parent, home.anchor):
        console.ask("serve_page", action="open", folder=str(nowhere))
        assert come().settings["default_project"] == before
    bridge.close()


# As long as a terminal holds it open --------------------------------------------------------------------------------------------------
def test_the_page_is_there_while_a_console_holds_it_open(tmp_path):
    _app, bridge, _session = bridge_with_chat(tmp_path)
    Door(bridge, tmp_path / "data")
    bridge.settings.save({"schedules": [{"id": "morning", "name": "Утренний отчёт", "enabled": True, "prompt": "x", "repeat": "daily", "time": "09:00", "folder": ""}]})
    first, second = Looks(bridge), Looks(bridge)
    state = first.ask("serve_page", action="open")["result"]
    assert state["page"]["url"].startswith("http://127.0.0.1:") and state["schedule"]["name"] == "Утренний отчёт" and state["webhooks"] == {"on": False, "url": "", "count": 0, "error": "", "open": False} and state["phone"] == ""
    assert second.ask("serve_page", action="open")["result"]["page"]["port"] == state["page"]["port"]
    bridge.leave(first.viewer)
    assert bridge.served is not None
    bridge.leave(second.viewer)
    assert bridge.served is None and second.ask is not None
    bridge.close()
