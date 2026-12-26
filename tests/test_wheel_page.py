"""The wheel over a block that scrolls by itself. The browser gives a whole turn of the wheel to the thing it began over; at the
end of an opened tool result the chat stood still in its middle, as if it ended there, until the hand made a pause."""
import pytest

playwright = pytest.importorskip("playwright.sync_api")

from test_frontend import page  # noqa: F401,E402 (fixture)

WORDS = "Слова ответа, которых хватает на несколько строк. "
PLACE = """(name) => { const s = document.querySelector('#conversation-scroll'), n = name && document.querySelector('#messages ' + name);
  return { chat: s.scrollTop, left: s.scrollHeight - s.scrollTop - s.clientHeight, inner: n ? n.scrollTop : 0, innerLeft: n ? n.scrollHeight - n.scrollTop - n.clientHeight : 0 }; }"""


@pytest.fixture
def chat(page):  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    page.evaluate("""(words) => { const f = window.__fixture; f.session.status = 'idle'; f.session.messages = [
        { id: 'u', role: 'user', text: 'Проверь', attachments: [], images: [] },
        { id: 'a', role: 'assistant', complete: false, blocks: [{ type: 'content', text: words.repeat(8) }, { type: 'thinking', text: words.repeat(90) },
          { type: 'tool', name: 'read_file', args: { path: 'a.py' }, call_id: 'c', state: 'done', result: 'строка вывода\\n'.repeat(80) }, { type: 'content', text: words.repeat(160) }] }]; f.emit(); }""", WORDS)
    page.wait_for_timeout(200)
    for _ in range(3):
        page.evaluate("() => { for (const one of document.querySelectorAll('#messages details')) one.open = true; }")
        page.wait_for_timeout(120)
    return page


def turn(page, name, distance, speed=2500):  # noqa: F811
    """One turn of the wheel without a pause, begun over this block, as a hand makes it."""
    page.evaluate("(name) => document.querySelector('#messages ' + name).scrollIntoView({ block: 'center' })", name)
    page.wait_for_timeout(250)
    x, y = page.evaluate("(name) => { const box = document.querySelector('#messages ' + name).getBoundingClientRect(); return [box.left + box.width / 2, box.top + Math.min(box.height / 2, 120)]; }", name)
    before = page.evaluate(PLACE, name)
    page.mouse.move(x, y)
    page.context.new_cdp_session(page).send("Input.synthesizeScrollGesture", {"x": x, "y": y, "yDistance": -distance, "speed": speed, "gestureSourceType": "mouse", "preventFling": True})
    page.wait_for_timeout(250)
    return before, page.evaluate(PLACE, name)


@pytest.mark.parametrize("name", [".thought-body", "pre.tool-result"])
def test_the_chat_goes_on_when_the_block_under_the_wheel_has_come_to_its_end(chat, name):
    before, after = turn(chat, name, 2600)
    assert before["inner"] == 0 and after["innerLeft"] < 2  # first the block, all of it
    assert after["chat"] > before["chat"] + 400, (before, after)
    # And no further than the hand turned.
    assert after["chat"] - before["chat"] + after["inner"] < 2600 * 1.15


def test_up_it_goes_the_same_way(chat):
    chat.evaluate("() => { const one = document.querySelector('#messages pre.tool-result'); one.scrollTop = 200; }")
    before, after = turn(chat, "pre.tool-result", -1500)
    assert after["inner"] < 2 and after["chat"] < before["chat"] - 200


def test_a_block_with_room_keeps_the_wheel_and_the_chat_stays(chat):
    before, after = turn(chat, "pre.tool-result", 300)
    assert after["inner"] > 200 and abs(after["chat"] - before["chat"]) < 2


def test_over_plain_text_the_wheel_moves_the_chat_once(chat):
    before, after = turn(chat, ".markdown p", 700)
    assert 600 < after["chat"] - before["chat"] < 800


def test_a_number_that_is_written_in_does_not_turn_under_the_wheel(page):  # noqa: F811
    """The page was scrolled on with the pointer still over the field, and the number went down by one with every turn."""
    page.set_viewport_size({"width": 1200, "height": 600})
    page.locator('[data-action="settings"]').first.click()
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    field = page.locator('#settings-main input[type="number"]').first
    field.click()
    page.keyboard.type("50000")
    before = page.evaluate("document.getElementById('settings-main').scrollTop")
    box = field.bounding_box()
    page.mouse.move(box["x"] + 12, box["y"] + 8)
    page.mouse.wheel(0, 120)
    page.wait_for_function("(before) => document.getElementById('settings-main').scrollTop > before", arg=before)
    assert field.input_value() == "50000" and field.evaluate("(node) => node === document.activeElement && !node.readOnly")
    page.keyboard.type("1")
    page.keyboard.press("ArrowUp")  # the arrows still turn it
    assert field.input_value() == "500002"
