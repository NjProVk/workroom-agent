"""Places of a page pointed at in the app's browser panel (sim_gui/engine/point_probe.js, browser_points.py): asked for
through the same relay as the panel asks, of a real hidden browser."""
from __future__ import annotations

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from sim_gui.services import browser as browser_service
from sim_gui.services import mcp as mcp_service
from sim_gui.services.browser import relay_request
from test_agent_tabs import Chat

pytestmark = pytest.mark.skipif("browser" not in mcp_service.bundled_servers(),
                                reason="the browser's own packages are not installed (setup installs them)")

CARD = '<div class="card css-1a2b3c"><h3>{0}</h3><p>{1}</p><button class="order">Order</button></div>'
HOME = """<!doctype html><title>Grain</title><link rel=stylesheet href=/look.css><style>
 .cta { padding: 10px 20px }</style>
<body style="margin:0"><header><nav aria-label="Site menu"><a href=/menu>Menu</a> <a href=/about>About</a></nav></header>
<main id=main style="padding:20px"><h1>Coffee that waits</h1>
<button class="cta" onclick="document.title='pressed'"><span>Order now</span></button>
<section id=cards>%s</section>
<form><label for=mail>Your mail</label><input id=mail value="maria@example.com"><input type=password placeholder=Password value="hunter2!">
<textarea aria-label=Note>private words</textarea><div contenteditable aria-label=Letter>dear diary</div><input type=submit value=Send></form>
<my-card></my-card>
<iframe id=own src=/inner style="border:3px solid;padding:5px;width:300px;height:80px"></iframe>
<iframe id=other src="%s" title="Map" style="width:300px;height:80px"></iframe>
<div style="height:1500px"></div><p id=far>At the bottom</p></main>
<script>customElements.define('my-card', class extends HTMLElement { constructor() { super();
  this.attachShadow({mode:'open'}).innerHTML = '<div><button>Inside the shadow</button></div>'; } });</script>"""
PAGES = {"/inner": "<body style='margin:0'><button>Framed</button>",
         "/look.css": "/* the look */\nbody { color: #222 }\n\n.cta {\n  background: %s;\n}\n"}


class Site(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        here = self.server.pages
        text = here.get(self.path) or f"<title>{self.path}</title><h1>Page {self.path}</h1>"
        body = text.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/css" if self.path.endswith(".css") else "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(pages):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    server.pages, server.address = pages, f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture(scope="module")
def panel(tmp_path_factory):
    """The chat's browser with the app's panel on it: one for all the checks, it takes a while to start."""
    from agent_sim.mcp_client import client
    from agent_sim.mcp_client.manager import MCPManager
    patch, folder = pytest.MonkeyPatch(), tmp_path_factory.mktemp("points")
    patch.setattr(client, "_prepare_mcp_servers", client._prepare_mcp_servers)
    browser_service.instrument_mcp(folder, folder / "runtime", {"embedded_browser": True})
    manager = MCPManager({"browser": mcp_service.bundled_servers()["browser"]}, False)
    patch.setattr(client, "_global_mcp_client", manager)
    assert manager.submit(manager._restart("browser")).result(90), manager.status()
    chat = Chat(manager, folder / "runtime")
    asyncio.run(chat.ask("", "browser_init", headless=True))
    yield chat
    manager.close()
    patch.undo()


@pytest.fixture
def site(panel):
    other = serve({"/": "<button>Another site's</button>"})
    cards = "".join(CARD.format(*row) for row in [("Espresso", "dense"), ("Flat white", "soft"), ("Filter", "light")])
    server = serve({**PAGES, "/look.css": PAGES["/look.css"] % "brown", "/": HOME % (cards, other.address)})
    server.panel, server.other = panel, other
    ask(server, "navigate", url=server.address + "/")
    yield server
    for one in (server, other):
        one.shutdown()
        one.server_close()


def ask(site, action, **args):
    return relay_request(site.panel.runtime, action, args)


def js(site, code):
    # The tab the person records in is theirs meanwhile (browser_tabs.PERSON).
    whose = "show:you" if ask(site, "record_take")["on"] else ""
    return asyncio.run(site.panel.ask(whose, "browser_execute_js", js_code=code))["result"]


def at(site, code):
    """The place under the middle of the element this code gives, as the pointer would find it."""
    return ask(site, "point_look", **js(site, f"(() => {{ const r = ({code}).getBoundingClientRect(); return {{x: (r.x + r.width / 2) / innerWidth, "
                                              "y: (r.y + r.height / 2) / innerHeight}; })()"))


def test_a_place_is_named_the_way_it_is_seen(site):
    # The letters of a button stand for the button.
    button = at(site, "document.querySelector('.cta span')")
    assert (button["role"], button["name"], button["tag"], button["selector"]) == ("button", "Order now", "button", "button.cta")
    assert (button["url"], button["title"]) == (site.address + "/", "Grain")
    left, top, width, height = button["box"]
    assert 0 < left < 1 and 0 < top < 1 and 0 < width < 1 and 0 < height < 1
    assert ask(site, "point_step", place=button, way="down")["tag"] == "span"  # and the way into it is there
    # The heading stands right over it: a name put there would cover it.
    assert 0 < button["room"][0] < 0.05
    # A link of a menu has another right after it, and nothing before it.
    link = at(site, "document.querySelector('nav a')")
    assert link["room"][3] < 0.03
    heading = at(site, "document.querySelector('h1')")
    assert (heading["role"], heading["name"]) == ("heading", "Coffee that waits")
    mail = at(site, "document.querySelector('#mail')")
    assert (mail["role"], mail["name"], mail["selector"]) == ("field", "Your mail", "#mail")
    assert js(site, "document.title") == "Grain"  # nothing was pressed


def test_the_arrows_go_to_the_blocks_around(site):
    third = at(site, "document.querySelectorAll('.card button')[2]")
    card = ask(site, "point_step", place=third, way="up")
    assert (card["role"], card["name"]) == ("block", "Filter")
    before = ask(site, "point_step", place=card, way="left")
    assert before["name"] == "Flat white" and ask(site, "point_step", place=before, way="right")["path"] == card["path"]
    assert ask(site, "point_step", place=before, way="down")["name"] == "Flat white"  # its heading
    assert ask(site, "point_step", place=card, way="right")["path"] == card["path"]  # the last one stays
    # What is out of the window comes into it, unless the page is the agent's at the moment.
    far = {"role": "text", "name": "At the bottom", "tag": "p", "selector": "#far", "path": ""}
    spacer = ask(site, "point_step", place=far, way="left", still=True)
    assert js(site, "scrollY") == 0 and spacer["box"][1] < 1
    assert ask(site, "point_step", place=spacer, way="right")["box"][1] < 1 and js(site, "scrollY") > 0
    js(site, "scrollTo(0, 0)")


def test_shadow_trees_and_frames(site):
    inside = at(site, "document.querySelector('my-card').shadowRoot.querySelector('button')")
    assert inside["name"] == "Inside the shadow" and inside["selector"] == "my-card >>> button"
    js(site, "document.querySelector('#own').scrollIntoView({block: 'center'})")
    framed = ask(site, "point_look", **js(site, "(() => { const r = document.querySelector('#own').getBoundingClientRect(); return {x: (r.x + 20) / innerWidth, y: (r.y + 15) / innerHeight}; })()"))
    assert (framed["name"], framed["selector"]) == ("Framed", "#own >>> button")
    assert ask(site, "point_pick", place=framed)["html"] == "<button>Framed</button>"
    assert ask(site, "point_step", place=framed, way="up")["selector"] == "#own >>> body"
    # Another site's frame is one place.
    foreign = at(site, "document.querySelector('#other')")
    assert (foreign["role"], foreign["name"], foreign["selector"]) == ("frame", "Map", "#other")
    assert "Another site" not in json.dumps(ask(site, "point_pick", place=foreign))


def test_what_was_typed_is_never_told(site):
    form = ask(site, "point_step", place=at(site, "document.querySelector('#mail')"), way="up")
    assert form["role"] == "form"
    told = ask(site, "point_pick", place=form)
    said = json.dumps({key: value for key, value in told.items() if key not in {"image", "thumb"}})
    for typed in ("maria@example.com", "hunter2", "private words", "dear diary"):
        assert typed not in said
    assert "Password" in told["html"] and 'value=\\"Send\\"' in said  # a button's caption is not typed


def test_a_place_is_described_with_its_styles_files_and_picture(site):
    told = ask(site, "point_pick", place=at(site, "document.querySelector('.cta')"))
    assert told["html"].startswith('<button class="cta"') and told["text"] == "Order now" and told["parents"] == ["main#main"]
    assert told["styles"]["background-color"] == "rgb(165, 42, 42)" and told["styles"]["padding"] == "10px 20px"
    own, linked = told["rules"][:2]
    assert (own["selector"], own["css"]) == (".cta", "padding: 10px 20px")
    assert (linked["selector"], linked["file"], linked["line"]) == (".cta", "/look.css", 4) and "brown" in linked["css"]
    for name in ("image", "thumb"):
        assert base64.b64decode(told[name].removeprefix("data:image/jpeg;base64,")).startswith(b"\xff\xd8\xff")
    # A framework's word on where the element was written is kept on it by the page itself.
    js(site, "document.querySelector('.cta').__vueParentComponent = {type: {__file: 'src/Hero.vue', __name: 'Hero'}}")
    assert ask(site, "point_pick", place=told)["source"] == {"file": "src/Hero.vue", "line": 0, "component": "Hero"}


def test_pictures_asked_for_at_once_leave_the_page_as_it_stands(site):
    """The panel asks for the page's picture every second, also while a place on it is pictured for a mark or a step."""
    place, before = at(site, "document.querySelector('.cta')"), ask(site, "frame")["image"]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda turn: ask(site, "point_pick", place=place) if turn % 2 else ask(site, "frame"), range(8)))
    assert ask(site, "frame")["image"] == before


def test_a_place_is_found_again_after_the_page_has_changed(site):
    second = at(site, "document.querySelectorAll('.card h3')[1]")
    assert second["selector"] == "div.card:nth-of-type(2) > h3"
    js(site, "document.querySelector('#cards').prepend(document.querySelectorAll('.card')[1])")
    told = ask(site, "point_pick", place=second)
    assert told["name"] == "Flat white" and "nth-of-type(1)" in told["selector"]
    # Other words in it and another class: the place is the same.
    js(site, "(() => { const el = document.querySelector('.cta'); el.className = 'big'; el.textContent = 'Order a cup'; })()")
    place = {"role": "button", "name": "Order now", "tag": "button", "selector": "button.cta", "path": "html > body > main > button"}
    assert ask(site, "point_pick", place=place)["name"] == "Order a cup"
    js(site, "document.querySelector('.big').remove()")
    # The picture of the panel says where each place is, and that one is gone.
    places = ask(site, "frame", places=[second, place])["places"]
    assert places[0][1] > 0 and places[1] is None


def test_the_places_are_seen_again_after_the_turn(site):
    ask(site, "navigate", url=site.address + "/about")
    site.pages["/about"] = "<title>About</title><h1>About us</h1><p>Since 1990</p>"
    ask(site, "history", direction="refresh")
    since = {"role": "text", "name": "Since 1990", "tag": "p", "selector": "p", "path": "html > body > p"}
    ask(site, "navigate", url=site.address + "/")
    cta = ask(site, "point_pick", place=at(site, "document.querySelector('.cta')"))
    gone = {**since, "name": "Never here", "tag": "aside", "selector": "aside", "path": "aside"}
    tabs = len(ask(site, "frame")["tabs"])
    site.pages["/look.css"] = PAGES["/look.css"] % "green"
    pages = [{"url": site.address + "/about", "places": [since]}, {"url": site.address + "/", "places": [cta, gone]},
             {"url": "https://example.com/", "places": [since]}]
    about, home, foreign = ask(site, "point_again", pages=pages)
    # The open page was loaded anew; the other one was looked at aside; another site's is left alone.
    assert home[0]["image"].startswith("data:image/jpeg") and home[0]["image"] != cta["thumb"] and home[1] == {"missing": True}
    assert "image" in about[0] and foreign == [{"closed": True}]
    frame = ask(site, "frame")
    assert len(frame["tabs"]) == tabs and frame["url"] == site.address + "/"
    assert js(site, "getComputedStyle(document.querySelector('.cta')).backgroundColor") == "rgb(0, 128, 0)"
    # Nothing changed: the same picture, to the byte.
    [[same]] = ask(site, "point_again", pages=[{"url": site.address + "/#top", "places": [cta]}])
    assert same["image"] == home[0]["image"]
