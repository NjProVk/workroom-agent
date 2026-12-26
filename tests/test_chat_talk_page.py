"""Chats that write to each other, at the screen (frontend/talk.js), with the app's own code behind it: the strip of a chat that
waits, the card of what was said, the mark in the list, the question, the setting, and a chat of an earlier version."""
import json
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_chat_talk import ASK, desk  # noqa: F401,E402 (fixture)
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402
from test_qt_bridge import FakeProcess, spin_until  # noqa: E402

HOLD = "no new builds: the driver is being updated"


@pytest.fixture
def shown(desk, page):  # noqa: F811
    """The page has the app's two chats: Site and Game."""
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
    page.evaluate("window.fixtureAnswers = ['chat_talk', 'get_session']")

    def show(chat=None):
        """What the app has now, on the page; opens the chat when it is named."""
        page.evaluate("(chats) => { const f = window.__fixture; f.send('sessions', chats); for (const chat of chats) f.send('session', chat); }", [desk.site, desk.game])
        if chat is not None:
            page.locator(f'.session-row[data-id="{chat["id"]}"]').click()
            expect(page.locator("#session-title")).to_have_text(chat["title"])
    desk.game = desk.chat("Game")
    desk.show, desk.page = show, page
    return desk


def asked(shown, **more):
    """Site asked Game to wait, and the two came to terms."""
    site, game = shown.site, shown.game
    game["background_running"] = 1  # something runs there: it is told at once
    shown.calls(site, "r1", action="send", chat=game["id"], text=ASK, hold=HOLD, reply=True)
    game["status"] = "running"
    game["messages"].append({"id": "g", "role": "assistant", "blocks": []})
    shown.calls(game, "g1", action="send", chat=site["id"], text="One build runs. Wait or stop it?", reply=True)
    shown.calls(site, "r2", action="send", chat=game["id"], text="I will wait.", reply=True)
    shown.calls(game, "g2", action="send", chat=site["id"], text="Built. No new ones.", reply=False)
    for chat in (site, game):
        for block in chat["messages"][-1]["blocks"]:
            block.update(state="done", result="ok", ended=block["started"] + 1)


def test_what_two_agents_said_is_one_card_in_the_chat_that_asked(shown, page):  # noqa: F811
    asked(shown)
    shown.show(shown.site)
    card = page.locator("#messages .talk-card")
    expect(card).to_have_count(1)
    expect(card.locator("header")).to_contain_text("Talk with the chat “Game”")
    expect(card.locator(".talk-text")).to_have_text([ASK, "One build runs. Wait or stop it?", "I will wait.", "Built. No new ones."])
    expect(card.locator(".talk-who")).to_have_text(["This chat", "Game", "This chat", "Game"])
    expect(page.locator("#messages .tool-sequence")).to_have_count(0)  # not among the calls as well
    # A finished answer folds its work away, and leaves this.
    shown.ends(shown.site, "You can update the driver now.")
    shown.site["messages"][-1]["blocks"].insert(0, {"type": "tool", "name": "read_file", "args": {}, "state": "done", "result": "x", "started": 1, "ended": 2})
    shown.show()
    expect(page.locator("#messages .work-group")).to_have_count(1)
    expect(card).to_be_visible()
    # The card leads to the other chat.
    card.get_by_role("button", name="Open chat").click()
    expect(page.locator("#session-title")).to_have_text("Game")
    theirs = page.locator("#messages .talk-card")
    expect(theirs).to_have_count(2)
    expect(theirs.nth(0).locator("header")).to_contain_text("Request from the chat “Site”")
    expect(theirs.nth(0).locator(".talk-text")).to_have_text([ASK])
    expect(theirs.nth(1).locator(".talk-text")).to_have_text(["One build runs. Wait or stop it?", "I will wait.", "Built. No new ones."])


def test_the_strip_stands_in_both_chats_and_ends_with_a_press(shown, page):  # noqa: F811
    asked(shown)
    shown.ends(shown.site, "You can update the driver now.")
    shown.ends(shown.game, "I wait.")
    shown.show(shown.game)
    strip = page.locator("#talk-bars .talk-bar")
    expect(strip).to_contain_text("Waiting for the word of the chat “Site”")
    expect(strip).to_contain_text(HOLD)
    expect(strip.get_by_role("button", name="Do not wait")).to_be_visible()
    # In the list the one that waits says for whom; the other keeps its folder.
    expect(page.locator(f'.session-row[data-id="{shown.game["id"]}"] .row-waits')).to_have_text("waits for “Site”")
    expect(page.locator(f'.session-row[data-id="{shown.site["id"]}"] .row-waits')).to_have_count(0)
    shown.show(shown.site)
    expect(strip).to_contain_text("The chat “Game” is waiting for your word")
    strip.get_by_role("button", name="All done").click()
    spin_until(shown.qt, lambda: not shown.site["holds"])
    shown.show()
    expect(page.locator("#talk-bars")).to_be_hidden()
    expect(page.locator("#messages .talk-card .talk-text").last).to_have_text("All done, you can go on.")
    assert shown.game["messages"][-1]["chat"]["done"] and len(shown.sent(shown.site)) == 0


def test_do_not_wait_is_the_users_word_in_the_chat_that_waits(shown, page):  # noqa: F811
    asked(shown)
    shown.ends(shown.game, "I wait.")
    shown.show(shown.game)
    page.locator("#talk-bars").get_by_role("button", name="Do not wait").click()
    spin_until(shown.qt, lambda: not shown.game["holds"])
    shown.show()
    expect(page.locator("#talk-bars")).to_be_hidden()
    expect(page.locator("#messages .talk-card").last).to_have_text("No need to wait for the chat “Site” any more" + "Open chat")


def test_a_chat_that_does_nothing_is_said_to_read_it_later_and_a_long_message_is_cut(shown, page):  # noqa: F811
    text = "\n".join(f"{at}. A thing I found" for at in range(1, 31))
    shown.calls(shown.site, "r1", action="send", chat=shown.game["id"], text=text, hold=HOLD, reply=True)
    shown.show(shown.site)
    card = page.locator("#messages .talk-card")
    expect(card).to_contain_text("That chat is doing nothing now")
    expect(card.locator(".talk-waits")).to_have_count(0)
    height = lambda: card.locator(".talk-text").bounding_box()["height"]  # noqa: E731
    cut = height()
    card.get_by_role("button", name="Show more").click()
    assert height() > 2 * cut
    expect(card.locator('[data-action="talk-more"]')).to_have_count(0)
    # In the other chat nothing was said yet, and the strip tells of it.
    shown.show(shown.game)
    expect(page.locator("#talk-bars .talk-bar")).to_contain_text("Waiting for the word of the chat “Site”")
    expect(page.locator("#messages .talk-card")).to_have_count(0)


def test_an_answer_that_is_waited_for_says_so_and_a_message_in_the_middle_of_work_too(shown, page):  # noqa: F811
    shown.game["status"] = "running"
    shown.bridge.processes[shown.game["id"]] = FakeProcess()
    shown.game["messages"] = [{"id": "u", "role": "user", "text": "Work", "attachments": [], "images": []}, {"id": "a", "role": "assistant", "blocks": [{"type": "content", "text": "Working."}]}]
    shown.calls(shown.site, "r1", action="send", chat=shown.game["id"], text="<b>Which</b> port?", reply=True)
    shown.show(shown.site)
    expect(page.locator(".talk-waits")).to_contain_text("Waiting for the answer")
    expect(page.locator(".talk-text").first).to_have_text("<b>Which</b> port?")  # as written, never as markup
    shown.show(shown.game)
    card = page.locator("#messages .message.steering .talk-card")
    expect(card).to_contain_text("Message from the chat “Site”")
    expect(card.locator(".talk-pending")).to_be_visible()
    expect(page.locator('[data-action="steering-take"]')).to_be_hidden()  # it is not the user's to take back


def test_the_question_names_the_chat_and_what_would_be_sent(shown, page):  # noqa: F811
    look = shown.calls(shown.site, "q", action="look", chat="Game", text=ASK, hold=HOLD)
    shown.site.update(status="waiting", question={"id": "q1", "kind": "chat_talk", "purpose": "chat_talk", "message": "raw", "view": {
        "title": look["card"]["title"], "rows": look["card"]["rows"], "notes": look["card"]["notes"], "options": {"a": look["card"]["always"]}, "args": 0}})
    shown.show(shown.site)
    card = page.locator("#question")
    expect(card.locator(".question-header")).to_have_text("Write to another chat?")
    expect(card.locator("dd")).to_have_text(["Game · game", ASK, HOLD])
    expect(card.locator(".question-actions .btn")).to_have_text(["Send", "Always between these two chats", "Deny", re.compile("reason")])
    assert "mono" not in card.locator("dd").nth(1).evaluate("(node) => getComputedStyle(node).fontFamily").lower().split(",")[0]
    card.get_by_role("button", name="Always between these two chats").click()
    assert page.evaluate("window.__fixture.calls.filter((one) => one.method === 'answer').at(-1).args.value") == "a"


def test_a_chat_of_an_earlier_version_is_given_the_tools_when_it_is_asked_to_write(shown, page):  # noqa: F811
    shown.site.update(status="idle", began=1, talk_tool=False)
    shown.show(shown.site)
    dialog = page.locator(".settings-confirm")
    page.locator("#prompt").fill("Tell the chat Game to wait")
    page.locator("#prompt").press("Enter")
    expect(dialog).to_contain_text("This chat cannot write to others yet")
    dialog.get_by_role("button", name="Cancel").click()
    expect(page.locator("#prompt")).to_have_value("Tell the chat Game to wait")
    page.locator("#prompt").press("Enter")
    dialog.get_by_role("button", name="Give them and send").click()
    page.wait_for_function("window.__fixture.calls.some((one) => one.method === 'send')")
    assert shown.site["began"] == 2 and "talk_tool" not in shown.site
    # Only where it is asked for: a word about something else goes as ever, and so does the next message of this chat.
    page.evaluate("window.__fixture.calls.length = 0")
    page.locator("#prompt").fill("Tell the chat Game to go on")
    page.locator("#prompt").press("Enter")
    page.wait_for_function("window.__fixture.calls.some((one) => one.method === 'send')")
    expect(dialog).to_have_count(0)


def test_an_older_chat_that_is_to_stay_as_it_is_is_asked_about_once(shown, page):  # noqa: F811
    """A name with another ending counts too: the user speaks of the chat, and does not quote its title."""
    setting(page, language="ru")
    shown.game["title"] = "Игра: погоня по крышам"
    shown.site.update(status="idle", began=1)
    dialog = page.locator(".settings-confirm")
    for text, times in (("Напиши чату с игрой, чтобы подождал", 1), ("Напиши чату с игрой ещё раз", 0)):
        shown.show(shown.game)
        shown.show(shown.site)
        page.evaluate("window.__fixture.calls.length = 0")
        page.locator("#prompt").fill(text)
        page.locator("#prompt").press("Enter")
        if times:
            dialog.get_by_role("button", name="Отправить так").click()
        page.wait_for_function("window.__fixture.calls.some((one) => one.method === 'send')")
        expect(dialog).to_have_count(0)
    assert shown.site["began"] == 1


def test_the_menu_of_an_older_chat_has_the_offer_and_other_messages_go_as_ever(shown, page):  # noqa: F811
    shown.site.update(status="idle", began=1)
    shown.show(shown.site)
    page.locator('#session-topline [data-action="session-menu"]').click()
    page.locator('#popover [data-action="tools-renew"]').click()
    dialog = page.locator(".settings-confirm")
    expect(dialog).to_contain_text("will read the whole chat once more")
    dialog.get_by_role("button", name="Give them").click()
    expect(page.locator("#toasts .toast")).to_contain_text("from the next message on")
    assert shown.site["began"] == 2
    page.locator('#session-topline [data-action="session-menu"]').click()
    expect(page.locator('#popover [data-action="tools-renew"]')).to_have_count(0)
    page.keyboard.press("Escape")
    shown.site["began"] = 1
    shown.show(shown.game)
    shown.show(shown.site)
    page.locator("#prompt").fill("Build the game now")  # no chat is spoken of
    page.locator("#prompt").press("Enter")
    page.wait_for_function("window.__fixture.calls.some((one) => one.method === 'send')")
    expect(dialog).to_have_count(0)


def test_what_was_allowed_for_good_stands_in_settings_until_it_is_taken_back(shown, page):  # noqa: F811
    shown.calls(shown.site, "r1", action="send", chat=shown.game["id"], text=ASK, reply=False, always=True)
    page.locator('[data-action="settings"]').first.click()
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    row = page.locator("#talk-pairs li")
    expect(row).to_have_count(1)
    expect(row).to_contain_text("Site")
    expect(row).to_contain_text("Game")
    row.get_by_role("button", name="Ask again").click()
    expect(row).to_have_count(0)
    assert not shown.talk.kept.lasting()


def test_the_setting(page):  # noqa: F811
    setting(page, language="en", chat_talk="ask", chat_talk_limit=10)
    page.locator('[data-action="settings"]').first.click()
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    expect(page.locator("#settings-main")).to_contain_text("Messages between chats")
    expect(page.locator('[data-setting="chat_talk"] option')).to_have_text(["Ask me the first time", "Do not ask", "Off"])
    page.locator('[data-setting="chat_talk"]').select_option("off")
    expect(page.locator('[data-setting="chat_talk_limit"]')).to_have_value("10")
