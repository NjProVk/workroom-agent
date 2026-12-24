"""An action shown once and a real hidden browser: another site in the place of the shown one, what was typed in the pictures
that leave the computer, a sign-in through another site, a link that opens a tab, another file under the same link."""
from __future__ import annotations

import asyncio
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time
from urllib.parse import parse_qs, urlsplit

import pytest

from sim_gui import shown_hub
from sim_gui.services import mcp as mcp_service
from sim_gui.services import points as page_points
from sim_gui.services import shown
from test_points_browser import ask, js, panel  # noqa: F401 (fixture)
from test_qt_bridge import FakeProcess, bridge_with_chat
from test_shown_browser import click, one, until

pytestmark = pytest.mark.skipif("browser" not in mcp_service.bundled_servers(), reason="the browser's own packages are not installed (setup installs them)")
LOOK = "<!doctype html><html lang=en><meta charset=utf-8><title>{0}</title><body style='font:16px sans-serif;margin:30px;background:#fff'><h1>{0}</h1>"
FORM = LOOK.format("Office") + "<form method=post action=/next><label for=iban>Account of the payee</label> <input id=iban name=iban> <button>Next</button></form>"
CARD = LOOK.format("Payment") + ("<form method=post action=/paid><label for=card>Card number</label> <input id=card name=card autocomplete=cc-number style='display:block;width:320px'><p id=echo style='margin:4px'>&nbsp;</p>"
                                 "<button style='width:326px;padding:10px'>Pay</button></form><script>card.oninput = () => { echo.textContent = card.value; }</script>")
FRAME = "<!doctype html><body style='margin:0;background:#f00'><input value='4111 1111 1111 1111' style='width:260px'>"


class Site(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def out(self, body, kind="text/html; charset=utf-8", status=200, **headers):
        body = body.encode() if isinstance(body, str) else body
        self.send_response(status)
        for key, value in {"Content-Type": kind, "Content-Length": len(body), "Cache-Control": "no-store", **headers}.items():
            self.send_header(key.replace("_", "-"), str(value))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        site, path = self.server, urlsplit(self.path).path
        pages = {"/": FORM, "/form": FORM, "/card": CARD, "/frame": FRAME,
                 "/pop": LOOK.format("Pop") + f"<a id=pop target=_blank href='{site.leads or site.address}/form' style='font-size:30px'>To the form</a>",
                 "/shop": LOOK.format("Shop") + f"<div id=pay style='width:340px'><h3>Payment</h3><iframe src='{site.other}/frame' style='width:300px;height:50px;border:0'></iframe><button>Buy</button></div>",
                 "/files": LOOK.format("Files") + "<a id=get href=/file style='font-size:30px'>Get the invoice</a>",
                 "/start": LOOK.format("Start") + f"<a id=via href='{site.other}/sign'>Sign in through the other site</a>",
                 "/sign": LOOK.format("Sign in") + "<form method=post action=/signed><label for=who>Name</label><input id=who name=who><button>Continue</button></form>",
                 "/rows": LOOK.format("Invoices") + "<table style='width:760px'>" + "".join(f"<tr><td>No {n}</td><td>30 November</td><td>2 460</td><td><a href='#{n}'>{site.word}</a> <button>Drop</button></td></tr>" for n in (3, 2, 1)) + "</table>",
                 "/busy": LOOK.format("Busy") + "<button id=one onclick=\"setTimeout(() => { const end = Date.now() + 6500; while (Date.now() < end); }, 50)\">First</button> <button id=two onclick=\"document.title='two'\">Second</button>",
                 "/home": LOOK.format("Home") + "<label for=note>Note</label><input id=note><button type=button id=ok onclick=\"document.title='kept ' + note.value\">Keep</button>"}
        if path == "/" and site.leads:
            return self.out("", status=302, Location=site.leads + "/")
        if path == "/file":
            return self.out(b"%PDF or not", "application/octet-stream", Content_Disposition=f'attachment; filename="{site.file}"')
        self.out(pages.get(path, "<title>none</title>"), status=200 if path in pages else 404)

    def do_POST(self):
        self.server.posts.append((self.path, {key: value[0] for key, value in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}))
        if self.path == "/signed":
            return self.out("", status=303, Location=self.server.back + "/home")
        self.out(LOOK.format("Done"))


def serve():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    server.word, server.posts, server.leads, server.file, server.other, server.back, server.address = "Get", [], "", "invoice.pdf", "", "", f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def two(panel):  # noqa: F811
    office, other = serve(), serve()
    office.panel = other.panel = panel
    office.other, other.back = other.address.replace("127.0.0.1", "localhost"), office.address
    yield office, other
    ask(office, "record_stop")
    for server in (office, other):
        server.shutdown()
        server.server_close()


@pytest.fixture
def hub(two, tmp_path, monkeypatch):
    app, bridge, session = bridge_with_chat(tmp_path)
    monkeypatch.setattr(shown_hub, "relay_request", lambda runtime, action="frame", arguments=None: ask(two[0], action, **(arguments or {})))
    made = bridge.shown
    made.FIND, made.LOAD, made.PAUSE = 3, 6, 0.1
    made.downloads = lambda: tmp_path / "Downloads"
    bridge.processes[session["id"]] = FakeProcess()
    session["browser_connected"] = True
    made.app, made.session, made.asks = app, session, []
    yield made
    made.close()
    bridge.close()


def play(hub, row, *answers, **more):
    """One run: each question gets the next answer, and the run is stopped at one that has none."""
    done, answers, seen, hub.asks = [], list(answers), set(), []
    hub.run(row["id"], chat=hub.session["id"], done=done.append, **more)
    end = time.monotonic() + 90
    while not done and time.monotonic() < end:
        hub.app.processEvents()
        time.sleep(0.01)
        question = hub.session.get("question")
        if question and question["id"] not in seen:
            seen.add(question["id"])
            hub.asks.append(question)
            if answers:
                hub.answered(question["id"], answers.pop(0))
            else:
                hub.stop(row["id"])
    return done[0]


def write(site, selector, text):
    click(site, one(selector))
    ask(site, "text", text=text)


def begin(site, path):
    ask(site, "navigate", url=site.address + path)
    ask(site, "record_start", salt="one-time")


def kept(hub, site, careful=False, **more):
    row = shown.begin(ask(site, "record_stop")["steps"], [], "one-time")
    row.update(name="Transfer", **more)
    for step in row["steps"]:
        step["careful"] = careful and step["careful"]
    return hub.save(row)


def reads(site, script):
    return js(site, script)


def test_a_page_of_another_site_that_looks_the_same_gets_nothing(two, hub):
    office, other = two
    begin(office, "/")
    write(office, "#iban", "DE00 1234")
    click(office, one("button"))
    time.sleep(0.6)
    row = kept(hub, office)
    text = hub.bridge.settings.text
    office.posts.clear()
    office.leads = other.address
    done = play(hub, row)
    assert done["state"] == "stopped" and other.posts == [] and other.address + "/" in hub.asks[0]["message"] and office.address in hub.asks[0]["message"]
    # The site moved honestly: one yes, and from then on it is the same site.
    assert play(hub, row, text("shownSameSite"), text("shownGoOn"))["state"] == "done" and other.posts == [("/next", {"iban": "DE00 1234"})]
    done = play(hub, row)
    assert (done["state"], hub.asks) == ("done", [])


def test_a_link_that_opens_a_tab(two, hub):
    office, other = two
    begin(office, "/pop")
    click(office, one("#pop"))
    tab = until(lambda: next((tab["id"] for tab in ask(office, "frame")["tabs"] if tab["url"].endswith("/form")), None))
    ask(office, "tab", id=tab)
    time.sleep(0.3)
    write(office, "#iban", "DE00 1234")
    click(office, one("button"))
    time.sleep(0.6)
    row = kept(hub, office)
    assert "tab" in [step["do"] for step in row["steps"]]
    office.posts.clear()
    done = play(hub, row)
    assert not hub.asks, ([question["message"] for question in hub.asks], [(step["do"], step["url"], step["effect"], step["careful"]) for step in row["steps"]])
    assert (done["state"], hub.asks, office.posts) == ("done", [], [("/next", {"iban": "DE00 1234"})])  # with no question at all
    office.leads = other.address
    done = play(hub, row)
    assert done["state"] == "stopped" and other.posts == [] and other.address in hub.asks[0]["message"]


def test_a_sign_in_through_another_site_asks_nothing(two, hub):
    office, other = two
    begin(office, "/start")
    click(office, one("#via"))
    until(lambda: js(office, "document.title") == "Sign in")
    write(office, "#who", "maria")
    click(office, one("button"))
    until(lambda: js(office, "document.title") == "Home")
    write(office, "#note", "hello")
    click(office, one("#ok"))
    time.sleep(0.4)
    row = kept(hub, office)
    assert {shown.home(step) for step in row["steps"]} == {office.address, office.other}
    done = play(hub, row)
    assert (done["state"], hub.asks) == ("done", []) and other.posts[-1] == ("/signed", {"who": "maria"})


def dark(site, picture):
    """How much of a picture is nearly white, red (the other site's frame) and the grey of a cover."""
    code = """(async () => { const image = await createImageBitmap(new Blob([Uint8Array.from(atob(%s), (one) => one.charCodeAt(0))])), canvas = new OffscreenCanvas(image.width, image.height), pen = canvas.getContext('2d');
      pen.drawImage(image, 0, 0); const { data } = pen.getImageData(0, 0, image.width, image.height); let red = 0, cover = 0, line = 0;
      for (let at = 0; at < data.length; at += 4) { const [r, g, b] = data.slice(at, at + 3); if (r > 200 && g < 60 && b < 60) red++; if (r > 190 && g > 50 && g < 150 && b < 90) line++; if (Math.abs(r - 138) < 8 && Math.abs(g - 143) < 8 && Math.abs(b - 153) < 8) cover++; }
      return { red: red * 4 / data.length, cover: cover * 4 / data.length, line, width: image.width, height: image.height }; })()"""
    return js(site, code % json.dumps(picture.partition(",")[2]))


def test_a_cards_number_is_in_no_picture(two, hub):
    office, _other = two
    begin(office, "/card")
    write(office, "#card", "4000 0000 0000 0002")
    click(office, one("button"))
    time.sleep(0.6)
    row = kept(hub, office)
    play(hub, row, "4111 1111 1111 1111")
    question = hub.asks[-1]
    assert question["button"] is True and "4111" not in question["message"] and question["picture"]
    ask(office, "navigate", url=office.address + "/")
    seen = dark(office, question["picture"])
    assert seen["cover"] > 0.1, seen
    assert base64.b64decode(question["picture"].partition(",")[2]).startswith(b"\xff\xd8\xff")


def test_a_frame_of_another_site_is_in_no_picture(two, tmp_path):
    office, _other = two
    ask(office, "navigate", url=office.address + "/shop")
    time.sleep(0.8)
    told = ask(office, "point_pick", place={"role": "block", "name": "Payment", "tag": "div", "selector": "#pay", "path": ""})
    for picture in (told["image"], told["thumb"]):
        seen = dark(office, picture)
        assert seen["red"] < 0.001 and seen["cover"] > 0.1, seen
    marks = page_points.store(page_points.read([{"note": "Make it blue", "url": office.address + "/shop", "title": "Shop", "items": [told]}]), tmp_path / "att", Path)
    assert "picture:" in page_points.block(marks, see=True)  # covered, it may be shown to the model
    assert js(office, "document.documentElement.outerHTML.includes('workroom')") is False  # and nothing was put into the page


def test_another_file_under_the_same_link(two, hub, tmp_path):
    office, _other = two
    begin(office, "/files")
    click(office, one("#get"))
    time.sleep(1.5)
    row = kept(hub, office, folder=str(tmp_path / "project"))
    assert play(hub, row)["files"] == [str(tmp_path / "project" / "invoice.pdf")] and hub.asks == []
    for name in ("AGENTS.md", "invoice.pdf.exe", "macro.docm"):
        office.file = name
        done = play(hub, row)
        assert done["state"] == "stopped" and len(hub.asks) == 1
    assert [path.name for path in (tmp_path / "project").iterdir()] == ["invoice.pdf"]


def test_what_is_meant_is_marked_in_the_picture_with_its_whole_row(two, hub):
    office, _other = two
    begin(office, "/rows")
    click(office, one("tr:nth-child(2) a"))
    time.sleep(0.4)
    row = kept(hub, office)
    office.word = "Save as"
    assert play(hub, row)["state"] == "stopped"
    ask(office, "navigate", url=office.address + "/")
    seen = dark(office, hub.asks[0]["picture"])
    assert "Save as" in hub.asks[0]["message"] and seen["line"] > 120 and seen["width"] > 6 * seen["height"], seen  # a row, not a square of the page


def test_the_agent_stays_out_of_the_tab_that_is_recorded(two):
    office, other = two
    begin(office, "/form")
    write(office, "#iban", "DE00 12")
    theirs = asyncio.run(office.panel.ask("", "browser_navigate", url=other.address + "/home"))
    title = asyncio.run(office.panel.ask("", "browser_execute_js", js_code="document.title"))["result"]
    assert theirs is not None and title == "Home"  # the agent has a page of its own
    frame = ask(office, "frame")
    assert frame["url"] == office.address + "/form"  # and the person still sees theirs
    ask(office, "text", text="34")
    ask(office, "click", x=300, y=400)
    steps = ask(office, "record_stop")["steps"]
    assert [(step["do"], step.get("text")) for step in steps] == [("open", None), ("type", "DE00 1234")]
    # Given back: the agent may work there again.
    assert {tab["agent"] for tab in ask(office, "frame")["tabs"]} == {""}


def test_a_click_that_could_not_be_written_down_is_said(two):
    office, _other = two
    begin(office, "/busy")
    click(office, one("#one"))
    time.sleep(0.4)
    at = {"x": 150, "y": 110}
    try:
        ask(office, "click", **at)
    except Exception:
        pass  # the page answers nobody for a while
    time.sleep(4)
    told, pressed = ask(office, "record_stop"), until(lambda: js(office, "document.title")) == "two"
    # What reached the page is a step, or is said to be missing: never lost without a word.
    assert ("Second" in [step["place"]["name"] for step in told["steps"][1:]] or told["missed"] == 1) if pressed else True, told
