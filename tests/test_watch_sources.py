"""What a watcher looks at (sim_gui/services/watch_sources): a page and a place on it, a feed, a value of a JSON answer,
a folder, whether something answers, a command, an MCP tool, one's own file. The network is a server of this test."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import socket
import sys
import threading
import time

import pytest

from sim_gui.services import watchers
from sim_gui.services.watch_sources import Context, Trouble, own_kinds, place, read

PAGE = """<html><head><title>Flat in Lesnaya</title><link rel="alternate" type="application/rss+xml" href="/news.xml"></head><body><nav>Menu 1 2 3</nav>
<div id="flat" class="card big"><h2>Two rooms, 54 m&sup2;</h2><p>Lesnaya, 12<p>Price: <b data-testid="price">92&nbsp;000</b> <i hidden>95 000</i></div>
<table><tr><td>Floor<td>3<tr><td>Left<td class="left">7 pieces</table><script>var x = "1 000";</script></body></html>"""
FEED = """<?xml version="1.0"?><rss version="2.0"><channel><title>News of models</title>
<item><title>Muse 5 is out</title><link>https://e.example/5</link><guid>five</guid><description>A new model</description></item>
<item><title>A review</title><link>https://e.example/r</link><guid>review</guid></item></channel></rss>"""


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        site = self.server
        site.asked.append((self.path, dict(self.headers)))
        status, kind, body, headers = site.pages.get(self.path.split("?")[0], (404, "text/plain", "no", {}))
        if status == 0:
            self.connection.close()  # cut off
            return
        if headers.get("ETag") and self.headers.get("If-None-Match") == headers["ETag"]:
            status, body = 304, ""
        self.send_response(status)
        for name, value in {"Content-Type": kind, "Content-Length": str(len(body.encode())), **headers}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *_args):
        pass


@pytest.fixture
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    server.asked, server.url = [], f"http://127.0.0.1:{server.server_port}"
    server.pages = {"/flat": (200, "text/html; charset=utf-8", PAGE, {"ETag": '"1"'}), "/news.xml": (200, "application/rss+xml", FEED, {}),
                    "/coin": (200, "application/json", json.dumps({"ok": True, "data": {"btc.usd": {"price": 92000.5, "name": "BTC"}, "rows": [{"v": "1,234.5"}]}}), {}),
                    "/one": (200, "application/json", '{"price": 7}', {}), "/slow": (429, "text/plain", "", {"Retry-After": "120"}), "/cut": (0, "", "", {}),
                    "/broken": (500, "text/plain", "", {}), "/door": (403, "text/plain", "", {}),
                    "/drawn": (200, "text/html", '<html><body><div id="app"></div><script src="app.js"></script></body></html>', {})}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def look(site, kind, page, context=None, **more):
    return read({"kind": kind, "address": site.url + page, "local": True, **more}, site.url + page, context or Context())


def trouble(*args, **more):
    with pytest.raises(Trouble) as caught:
        look(*args, **more)
    return caught.value


@pytest.mark.parametrize("wanted, text, number", [
    ({"selector": '[data-testid="price"]'}, "92 000", 92000), ({"selector": "#flat > p:nth-of-type(2) b"}, "92 000", 92000), ({"near": "Price"}, "92 000", 92000),
    ({"near": "left"}, "7 pieces", 7), ({"selector": "table > tbody > tr:nth-child(2) > td.left"}, "7 pieces", 7),
    ({"selector": ".gone", "near": "floor"}, "3", 3), ({"selector": "h1, div.card.big > h2"}, "Two rooms, 54 m²", 54)])
def test_a_place_on_a_page_by_its_path_or_by_the_words_beside_it(site, wanted, text, number):
    reading = look(site, "page", "/flat", place=wanted)
    assert (reading.text, reading.number, reading.title) == (text, number, "Flat in Lesnaya")


def test_a_place_that_is_gone_is_said_and_never_guessed(site):
    assert trouble(site, "page", "/flat", place={"selector": ".gone"}).code == "place"
    assert trouble(site, "page", "/flat", place={"selector": "p:has(b)"}).code == "place"  # not a selector known here


def test_a_whole_page_is_its_words_without_the_menu_and_the_scripts(site):
    reading = look(site, "page", "/flat")
    assert "Two rooms" in reading.text and "Menu" not in reading.text and "1 000" not in reading.text and reading.number is None


def test_a_page_drawn_by_scripts_needs_the_hidden_chrome(site):
    assert trouble(site, "page", "/drawn", place={"near": "Price"}).code == "scripts"
    asked = []
    chrome = Context(render=lambda address, local: asked.append((address, local)) or PAGE)
    reading = look(site, "page", "/drawn", chrome, place={"near": "Price"})
    assert reading.number == 92000 and asked == [(site.url + "/drawn", True)]
    assert reading.found["render"] is True  # the next look goes to Chrome at once


def test_an_unchanged_page_is_not_sent_again(site):
    context = Context()
    assert look(site, "page", "/flat", context).text
    assert look(site, "page", "/flat", context) is None
    assert site.asked[-1][1]["If-None-Match"] == '"1"'


def test_the_feed_of_a_site_is_found_by_itself(site):
    direct = look(site, "feed", "/news.xml")
    assert [(item["id"], item["title"]) for item in direct.items] == [("five", "Muse 5 is out"), ("review", "A review")] and direct.title == "News of models"
    found = look(site, "feed", "/flat")
    assert found.items == direct.items and found.found == {"address": site.url + "/news.xml"}
    assert trouble(site, "feed", "/coin").code == "noFeed"


def test_a_value_of_a_json_answer_and_what_there_is_to_choose_from(site):
    reading = look(site, "json", "/coin", path="data.btc.usd.price")
    assert (reading.number, reading.text) == (92000.5, "92000.5")
    assert look(site, "json", "/coin", path="data.rows[0].v").number == 1234.5
    whole = look(site, "json", "/coin")
    assert whole.choices[0] == {"path": "data.btc.usd.price", "value": "92000.5"} and whole.number is None
    only = look(site, "json", "/one")  # a single value needs no choosing
    assert only.number == 7 and only.found == {"path": "price"}
    assert trouble(site, "json", "/coin", path="data.eth").code == "path"
    assert trouble(site, "json", "/flat").code == "noJson"


def test_what_went_wrong_has_a_name(site):
    slow = trouble(site, "json", "/slow")
    assert (slow.code, slow.wait) == ("slow", 120)
    assert [trouble(site, "page", path).code for path in ("/cut", "/broken", "/door", "/nowhere")] == ["away", "server", "refused", "missing"]


def test_the_local_network_opens_only_at_the_users_word(site):
    for kind in ("page", "feed", "json", "alive"):
        with pytest.raises(Trouble) as caught:
            read({"kind": kind, "local": False}, site.url + "/coin", Context())
        assert caught.value.code == "local" and "127.0.0.1" in caught.value.detail
    assert site.asked == []
    # And only that address: where it sends us is not what the user allowed.
    site.pages["/away"] = (302, "text/plain", "", {"Location": "http://127.0.0.2:9/x"})
    assert trouble(site, "page", "/away").code == "blocked"


def test_whether_something_answers(site):
    assert look(site, "alive", "/coin").up and look(site, "alive", "/door").up  # a refusal is an answer too
    assert look(site, "alive", "/broken").up is False and look(site, "alive", "/cut").up is False
    port = site.url.rpartition(":")[2]
    assert read({"kind": "alive", "local": True}, f"127.0.0.1:{port}", Context()).up
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        closed = free.getsockname()[1]
    assert read({"kind": "alive", "local": True}, f"127.0.0.1:{closed}", Context()).up is False


def aged(path, text="x", seconds=60):
    path.write_text(text, encoding="utf-8")
    os.utime(path, (time.time() - seconds,) * 2)


def test_a_folder_gives_whole_files_by_a_mask_and_knows_a_changed_one(tmp_path):
    source = {"kind": "folder", "folder": str(tmp_path), "mask": "*.pdf; *.docx", "deep": False}
    aged(tmp_path / "old.pdf")
    aged(tmp_path / "note.txt")
    (tmp_path / "in").mkdir()
    aged(tmp_path / "in" / "deep.pdf")
    first = read(source, "", Context())
    assert [item["title"] for item in first.items] == ["old.pdf"] and not first.again
    assert len(read({**source, "deep": True}, "", Context()).items) == 2
    watcher = watchers.clean({"name": "Bills", "source": source, "when": [{"is": "new"}], "do": [{"do": "app"}]})
    state = watchers.fresh()
    watchers.look(watcher, state, first)
    (tmp_path / "bill.pdf").write_text("half", encoding="utf-8")  # this very moment: still being written
    (tmp_path / "load.pdf.crdownload").write_text("half", encoding="utf-8")
    writing = read(source, "", Context())
    assert writing.again and watchers.look(watcher, state, writing) is None
    aged(tmp_path / "bill.pdf", "whole", 10)
    assert [item["title"] for item in watchers.look(watcher, state, read(source, "", Context()))["items"]] == ["bill.pdf"]
    aged(tmp_path / "old.pdf", "changed", 5)
    assert [item["title"] for item in watchers.look(watcher, state, read(source, "", Context()))["items"]] == ["old.pdf"]
    (tmp_path / "old.pdf").unlink()
    assert watchers.look(watcher, state, read(source, "", Context())) is None  # gone is not new
    changes = watchers.clean({**watcher, "when": [{"is": "change"}]})
    state = watchers.fresh()
    watchers.look(changes, state, read(source, "", Context()))
    (tmp_path / "bill.pdf").unlink()
    assert watchers.look(changes, state, read(source, "", Context()))["left"] == [str(tmp_path / "bill.pdf")]


def test_a_folder_with_a_whole_disk_in_it_is_not_gone_through(tmp_path, monkeypatch):
    from sim_gui.services.watch_sources import near
    monkeypatch.setattr(near, "WALKED", 30)
    for number in range(8):
        (tmp_path / str(number)).mkdir()
        for name in "abcde":
            (tmp_path / str(number) / f"{name}.txt").write_text("", encoding="utf-8")
    with pytest.raises(Trouble) as caught:  # none of them is what the mask asks for
        read({"kind": "folder", "folder": str(tmp_path), "mask": "*.pdf", "deep": True}, "", Context())
    assert caught.value.code == "largeFolder"


def test_a_closed_folder_is_not_looked_into(tmp_path):
    aged(tmp_path / "a.txt")
    aged(tmp_path / "secret.txt")
    closed = Context(closed=lambda path: "secret" in str(path))
    assert [item["title"] for item in read({"kind": "folder", "folder": str(tmp_path)}, "", closed).items] == ["a.txt"]
    with pytest.raises(Trouble) as caught:
        read({"kind": "folder", "folder": str(tmp_path)}, "", Context(closed=lambda path: True))
    assert caught.value.code == "closed"


def test_a_command_gives_what_it_printed(tmp_path):
    run = lambda code: read({"kind": "command", "command": f"""{'& ' if os.name == 'nt' else ''}'{sys.executable}' -c "{code}\"""", "cwd": str(tmp_path)}, "", Context())  # noqa: E731
    reading = run("print('free: 42 GB')")
    assert (reading.text, reading.number) == ("free: 42 GB", 42)
    with pytest.raises(Trouble) as caught:
        run("import sys; print('no disk'); sys.exit(3)")
    assert caught.value.code == "command" and "3: no disk" in caught.value.detail


def test_a_tool_of_ones_own_mcp_server(tmp_path):
    script = tmp_path / "server.py"
    script.write_text("""from mcp.server.fastmcp import FastMCP
mcp = FastMCP("shop")
@mcp.tool()
def stock(item: str) -> str:
    if item == "none":
        raise ValueError("no such thing")
    return f"{item}: 12 left"
mcp.run()
""", encoding="utf-8")
    context = Context(servers={"shop": {"transport": "stdio", "command": sys.executable, "args": [str(script)]}})
    source = {"kind": "mcp", "server": "shop", "tool": "stock", "args": {"item": "lamp"}}
    reading = read(source, "", context)
    assert (reading.text, reading.number, reading.title) == ("lamp: 12 left", 12, "shop / stock")
    for wrong, code in (({"args": {"item": "none"}}, "tool"), ({"server": "other"}, "noServer")):
        with pytest.raises(Trouble) as caught:
            read({**source, **wrong}, "", context)
        assert caught.value.code == code


OWN = '''from sim_gui.services.watch_sources import Field, Reading, Source

class Tank(Source):
    kind = "tank"
    title = {"en": "Water tank", "ru": "Бак с водой"}
    fields = [Field("litres", "Litres", "number", default=5)]
    def read(self):
        if self.value("litres") == 0:
            raise RuntimeError("dry")
        return Reading(text=f"{self.value('litres')} l", number=float(self.value("litres")))
'''


def test_a_source_of_ones_own_is_one_file(tmp_path):
    folder = tmp_path / "watch_sources"
    folder.mkdir()
    (folder / "tank.py").write_text(OWN, encoding="utf-8")
    (folder / "broken.py").write_text("import nothing_like_that", encoding="utf-8")
    kinds, errors = own_kinds(folder)
    assert list(kinds) == ["own:tank"] and len(errors) == 1 and "broken.py" in errors[0]
    context = Context(data=str(tmp_path))
    assert read({"kind": "own:tank", "config": {"litres": 7}}, "", context).number == 7
    for source, code in (({"kind": "own:tank", "config": {"litres": 0}}, "ownFailed"), ({"kind": "own:gone"}, "own")):
        with pytest.raises(Trouble) as caught:
            read(source, "", context)
        assert caught.value.code == code


def test_a_page_with_a_million_open_tags_costs_no_time():
    began = time.monotonic()
    root = place.tree("<div><p><b>" * 60_000 + "Price: 5")
    assert place.beside(root, "price") == "5" and time.monotonic() - began < 10


def test_a_page_drawn_by_scripts_in_the_real_chrome(site):
    from sim_gui.services import mcp
    from sim_gui.services.watch_sources.render import drawn
    server = mcp.bundled_servers().get("network")
    if server is None:
        pytest.skip("the network server's own packages are not installed (setup installs them)")
    site.pages["/live"] = (200, "text/html", '<html><body><div id="app"></div><script>app.innerHTML = "<p>Price: <b>" + 184 / 2 + "</b></p>"</script></body></html>', {})
    chrome = Context(render=lambda address, local: drawn(address, local, {"web_render": True, "proxies": []}))
    assert look(site, "page", "/live", chrome, place={"near": "Price"}).number == 92
    with pytest.raises(Trouble) as caught:  # the page's way into the local network is as closed as the watcher's own
        drawn(site.url + "/live", False, {"web_render": True, "proxies": []})
    assert "local network" in caught.value.detail
