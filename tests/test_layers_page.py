"""The card with the eye under an answer, at the screen (frontend/layers.js), with the app's own code and real files behind it."""
import json
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402
from test_layers import BASE, CODE, desk  # noqa: F401,E402 (fixture)
from test_qt_bridge import spin_until  # noqa: E402

METHODS = ["layer_switch", "layer_undo", "layer_variant", "layer_standing", "layer_touched", "layer_settle", "layer_agent", "get_session", "save_settings"]
SHIP = BASE + "const SHIP = 120;\n"


@pytest.fixture
def shown(desk, page):  # noqa: F811
    """A chat with three requests: delivery, a note, and free delivery that is built on the first."""
    answers = {}
    desk.bridge.response.connect(lambda raw: answers.update({json.loads(raw)["id"]: json.loads(raw)}))

    def answer(method, args):
        answers.pop("page", None)
        desk.bridge.request(json.dumps({"id": "page", "method": method, "args": json.loads(args)}))
        spin_until(desk.qt, lambda: "page" in answers)
        told = answers["page"]
        return json.dumps({"error": told.get("error"), "result": told.get("result")})
    setting(page, language="en")
    page.expose_function("fixtureAnswer", answer)
    page.evaluate("(methods) => { window.fixtureAnswers = methods; }", METHODS)
    chat = desk.chat("Shop")

    def show():
        """What the app has now, on the page."""
        for row in chat["messages"]:
            if row["role"] == "assistant":
                row.update(complete=chat["status"] == "idle" or row is not chat["messages"][-1])
        page.evaluate("(chat) => { const f = window.__fixture; f.send('sessions', [chat]); f.send('session', chat); }", chat)

    def turn(text, files, answer="Done.", **more):
        request = desk.begin(chat, text, **more)
        chat["messages"][-1]["blocks"] = [{"type": "content", "text": answer}]
        for name, body in files.items():
            desk.write(chat, name, body)
        desk.end(chat)
        return request
    desk.shop, desk.show, desk.said = chat, show, turn
    desk.ship = turn("Delivery costs 120 ₴", {"cart.js": SHIP})
    desk.note = turn("Add a note.", {"page.html": "<b>Pay</b>\n<small>No fee</small>\n"})
    desk.free = turn("Free from 2 000 ₴", {"cart.js": SHIP.replace("return items.length;", "return items.length > 2000 ? 0 : SHIP;")})
    show()
    page.locator(f'.session-row[data-id="{chat["id"]}"]').click()
    expect(page.locator("#session-title")).to_have_text("Shop")
    return desk


def test_the_eye_answers_the_keyboard_every_time(shown, page):  # noqa: F811
    """Enter puts a request aside, and Enter again brings it back: the card is drawn anew under it."""
    eye = page.locator("#messages .layer-card").nth(1).locator(".layer-eye")  # nothing after it leans on this one
    page.keyboard.press("Shift")
    eye.focus()
    for there in (False, True):
        page.keyboard.press("Enter")
        page.wait_for_function("(there) => window.__fixture.calls.filter((row) => row.method === 'layer_switch').length === (there ? 2 : 1)", arg=there)
        shown.show()
        expect(eye).to_have_attribute("aria-pressed", str(there).lower())
        assert (shown.read("page.html") is not None) is there
        expect(eye).to_be_focused()


def test_one_card_under_the_last_answer_of_each_request(shown, page):  # noqa: F811
    shown.said("[The check failed]", {"cart.js": shown.read("cart.js") + "// mended\n"}, "Mended.", automatic=True)
    shown.show()
    cards = page.locator("#messages .layer-card")
    expect(cards).to_have_count(3)
    expect(cards.locator(".layer-about strong")).to_have_text(["Delivery costs 120 ₴", "Add a note.", "Free from 2 000 ₴"])
    expect(page.locator("#messages .message", has=page.locator(".layer-card")).last).to_contain_text("Mended.")
    expect(cards.first.locator("small")).to_have_text("1 file · +1")
    expect(cards.first.locator(".layer-eye")).to_have_attribute("aria-pressed", "true")
    # While the next turn goes on, the card of the one before stays where it is.
    shown.begin(shown.shop, "And a header")
    shown.show()
    expect(cards).to_have_count(3)
    setting(page, layers=False)
    expect(cards).to_have_count(0)


def test_the_eye_puts_the_lines_away_and_ctrl_z_brings_them_back(shown, page):  # noqa: F811
    eye = page.locator("#messages .layer-eye").nth(1)
    eye.click()
    expect(page.locator(".toast")).to_contain_text("“Add a note” is off, everything else stays")
    assert shown.read("page.html") is None
    shown.show()
    expect(page.locator("#messages .layer-card.off")).to_have_count(1)
    expect(eye).to_have_attribute("aria-pressed", "false")
    page.locator("#prompt").focus()
    page.keyboard.press("Control+z")
    expect(page.locator(".toast")).to_contain_text("As it was before")
    assert shown.read("page.html").endswith("<small>No fee</small>\n")
    shown.show()
    # A word that is being written is the field's own business.
    eye.click()
    expect(page.locator(".toast")).to_contain_text("is off")
    page.locator("#prompt").fill("half a word")
    page.keyboard.press("Control+z")
    page.wait_for_timeout(200)
    assert shown.read("page.html") is None
    page.locator(".toast-do").click()
    expect(page.locator(".toast")).to_contain_text("As it was before")
    assert shown.read("page.html") is not None


def test_when_others_stand_on_it_the_user_says_how(shown, page):  # noqa: F811
    eye = page.locator("#messages .layer-eye").first
    eye.click()
    box = page.locator(".layer-modal")
    expect(box.locator("h2")).to_have_text("Others are built on this request")
    expect(box.locator(".layer-list li")).to_contain_text(["“Free from 2 000 ₴”"])
    expect(box.locator(".layer-list code")).to_have_text("SHIP")
    box.locator(".settings-footer .btn").click()  # leave it as it is
    expect(box).to_have_count(0)
    assert "SHIP = 120" in shown.read("cart.js")
    eye.click()
    box.locator("#layer-always").check()
    box.locator('[data-way="together"]').click()
    expect(page.locator(".toast")).to_contain_text("“Delivery costs 120 ₴” is off, and with it 1 more request")
    assert shown.read("cart.js") == BASE and shown.bridge.settings.values["layers_held"] == "together"
    shown.show()
    expect(page.locator("#messages .layer-card.off")).to_have_count(2)
    # The upper one alone: it needs the lower one, and says so.
    page.locator("#messages .layer-eye").nth(2).click()
    expect(page.locator(".toast")).to_contain_text("“Free from 2 000 ₴” is back, and with it 1 more request")
    assert "> 2000" in shown.read("cart.js")


def test_one_that_stands_on_it_only_through_another_says_through_which(shown, page):  # noqa: F811
    shown.said("Show the price.", {"price.js": "show(SHIP);\n"})
    shown.said("Colour the price", {"colour.js": "import './price.js';\n"})
    shown.show()
    page.locator("#messages .layer-eye").first.click()
    rows = page.locator(".layer-modal .layer-list li")
    expect(rows.filter(has_text="“Show the price”").first).to_contain_text("uses SHIP")
    colour = rows.filter(has=page.locator("strong", has_text="“Colour the price”"))
    expect(colour.locator("small")).to_have_text("stands on “Show the price”")


def test_the_agent_takes_out_one_of_them(shown, page):  # noqa: F811
    shown.shop["status"] = "running"
    shown.show()
    page.locator("#messages .layer-eye").first.click()
    out = page.locator('.layer-modal [data-way="out"]')
    expect(out).to_be_disabled()
    expect(out).to_contain_text("The agent of this chat is at work")
    page.keyboard.press("Escape")
    shown.shop["status"] = "idle"
    shown.show()
    page.locator("#messages .layer-eye").first.click()
    out.click()
    expect(page.locator(".layer-modal")).to_have_count(0)
    mine = shown.shop["messages"][-1]
    assert mine["layer"] == {"kind": "takeout", "of": shown.ship} and "Delivery costs 120 ₴" in mine["text"]
    shown.show()
    expect(page.locator("#messages .layer-mark")).to_have_text("Take out “Delivery costs 120 ₴”")


def test_new_words_for_an_old_request(shown, page):  # noqa: F811
    page.locator('#messages [data-action="layer-reword"]').first.click()
    words, send = page.locator("#layer-words"), page.locator('.layer-modal [data-action="layer-reword-send"]')
    expect(words).to_have_value("Delivery costs 120 ₴")
    expect(words).to_be_focused()
    expect(send).to_be_disabled()
    expect(page.locator("#layer-standing")).to_contain_text("Built on it: “Free from 2 000 ₴”")
    words.press("Control+Enter")  # nothing is new yet
    words.fill("Delivery costs 90 ₴")
    words.press("Control+Enter")
    expect(page.locator(".layer-modal")).to_have_count(0)
    chat = shown.shop
    chat["status"] = "running"
    chat["messages"].append({"id": "new", "role": "assistant", "blocks": [{"type": "content", "text": "It is 90 now."}], "complete": False})
    shown.write(chat, "cart.js", shown.read("cart.js").replace("120", "90"))
    shown.end(chat)
    shown.show()
    expect(page.locator("#messages .layer-mark")).to_have_text("New words for “Delivery costs 120 ₴”")
    card = page.locator("#messages .layer-card").last
    expect(card.locator("strong")).to_have_text("Delivery costs 90 ₴")
    expect(card.locator(".variant-switch")).to_contain_text("2/2")
    card.locator('.variant-step[data-to="1"]').click()
    expect(card.locator('.variant-step[data-to="1"]')).to_be_enabled()
    assert "SHIP = 120" in shown.read("cart.js")
    shown.show()
    expect(card.locator("strong")).to_have_text("Delivery costs 120 ₴")
    expect(card.locator(".variant-switch")).to_contain_text("1/2")
    # Where a message is edited there is the same button, for a request alone; and the same words are no new ones.
    page.locator("#messages .message.user").first.hover()
    page.locator('#messages [data-action="message-edit"]').first.click()
    page.locator('.modal [data-action="layer-reword-send"]').click()
    expect(page.locator(".toast.error")).to_have_text("These are the words it has now")
    page.keyboard.press("Escape")


def test_lines_of_others_are_shown_and_given_back(shown, page):  # noqa: F811
    chat = shown.shop
    shown.said("Make a help text", {"help.txt": "add\nfind\n"})
    shown.said("Tell the order", {"help.txt": "add\nfind\nFirst add, then find, then list.\n"})
    find = next(row["id"] for row in chat["messages"] if row.get("text") == "Make a help text")
    shown.ask("layer_agent", chat, request=find, kind="reword", text="Make a help text with search")
    chat["status"] = "running"
    chat["messages"].append({"id": "new", "role": "assistant", "blocks": [], "complete": False})
    shown.write(chat, "help.txt", "add\nsearch\nFirst add, then search, then list.\n")
    shown.end(chat)
    shown.show()
    card = page.locator("#messages .layer-card").last
    expect(card.locator(".layer-touched")).to_contain_text("On the way the agent changed 1 line of other requests")
    card.locator('[data-action="layer-touched"]').click()
    box = page.locator(".layer-modal")
    expect(box.locator("li strong")).to_have_text("“Tell the order”")
    expect(box.locator(".was code")).to_have_text("First add, then find, then list.")
    expect(box.locator(".now code")).to_have_text("First add, then search, then list.")
    box.locator('[data-back="1"]').click()
    expect(box).to_have_count(0)
    assert shown.read("help.txt") == "add\nsearch\nFirst add, then find, then list.\n"
    shown.show()
    expect(card.locator(".layer-touched")).to_have_count(0)


@pytest.mark.parametrize("language", ["ar", "ur"])
def test_the_card_and_its_windows_are_read_from_right_to_left(shown, page, language):  # noqa: F811
    look = (Path(__file__).parent / "mirror_look.js").read_text(encoding="utf-8")
    shown.said("Tell the order", {"cart.js": shown.read("cart.js") + "// 120, then 90\n"})
    shown.ask("layer_agent", shown.shop, request=shown.ship, kind="reword", text="Delivery costs 90 ₴")
    shown.shop["status"] = "running"
    shown.shop["messages"].append({"id": "new", "role": "assistant", "blocks": [{"type": "content", "text": "90"}], "complete": False})
    shown.write(shown.shop, "cart.js", shown.read("cart.js").replace("120", "90"))
    shown.end(shown.shop)
    setting(page, language=language)
    shown.show()
    card = page.locator("#messages .layer-card").last
    expect(card.locator(".layer-touched")).to_be_visible()
    assert page.evaluate(look) == []
    page.locator("#messages .layer-eye").first.click()
    expect(page.locator(".layer-modal .layer-choice")).to_have_count(2)
    assert page.evaluate(look) == []
    page.keyboard.press("Escape")
    card.locator('[data-action="layer-reword"]').click()
    expect(page.locator("#layer-standing")).to_be_visible()
    assert page.evaluate(look) == []
    page.keyboard.press("Escape")
    card.locator('[data-action="layer-touched"]').click()
    expect(page.locator(".layer-modal .layer-lines")).to_have_count(1)
    assert page.evaluate(look) == []
    page.keyboard.press("Escape")


@pytest.mark.parametrize("width", [1280, 420, 330])
def test_the_card_fits_wherever_the_chat_is(shown, page, width):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 800})
    card = page.locator("#messages .layer-card").first
    card.scroll_into_view_if_needed()
    inside = card.evaluate("""(node) => { const box = node.getBoundingClientRect();
      return [...node.querySelectorAll('button')].filter((one) => { const row = one.getBoundingClientRect(); return row.left < box.left - 1 || row.right > box.right + 1; }).length; }""")
    assert not inside and card.evaluate("(node) => node.scrollWidth <= node.clientWidth + 1") and card.bounding_box()["height"] < 80


def test_the_settings_have_the_lasting_answers(page):  # noqa: F811
    setting(page, language="en")
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    page.locator("#setting-layers_held").select_option("out")
    page.locator("#setting-layers_touched").select_option("keep")
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator(".modal")).to_have_count(0)
    assert page.evaluate("[window.__fixture.settings.layers_held, window.__fixture.settings.layers_touched]") == ["out", "keep"]
