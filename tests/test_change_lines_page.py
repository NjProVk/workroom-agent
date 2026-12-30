"""The change of a file looks the same wherever it is shown: where a part stands is said in words, in a band apart from the
code on both sides of it; what git and "diff" write for programs is left out, and every sign is seen as it is."""
from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from sim_gui.engine.turn_support import question_view  # noqa: E402
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402
from test_live_check_page import ASK, LEGEND, open_chat  # noqa: E402

TWO = """--- a/cart.js
+++ b/cart.js
@@ -3,3 +3,4 @@
 const items = [
   { name: 'Чай улун', price: 390 },
+  { name: 'Ложка', price: 60 },
 ];
@@ -18,2 +19,2 @@
 const ready = (list) => list.length >= 1 && list !== null;
-document.querySelector('.pay').textContent = 'Оплатить';
+document.querySelector('.pay').textContent = 'Заплатить';
"""
# What is seen of the lines: the kind, the words, the room above and below, and whose letters they are.
SEEN = """(node) => [...node.children].map((line) => { const at = line.getBoundingClientRect(), before = line.previousElementSibling?.getBoundingClientRect(), after = line.nextElementSibling?.getBoundingClientRect(), style = getComputedStyle(line);
  return { kind: line.className.replace('diff-line', '').replace(' diff-', ''), text: line.textContent, above: before ? at.top - before.bottom : at.top - node.getBoundingClientRect().top - 1, below: after ? after.top - at.bottom : 0,
    mono: /Cascadia|Consolas|mono/.test(style.fontFamily), solid: style.opacity === '1' && style.borderLeftWidth === '0px', joined: style.fontVariantLigatures }; })"""


def card(page, change, name="q"):  # noqa: F811
    message = f"Правка файла (diff)\nИнструмент: edit_file\nИзменить файл: cart.js\n\n{change}\n\n{LEGEND}"
    page.evaluate(ASK, {"id": name, "kind": "tool_confirm", "message": message, "view": question_view(message)})
    expect(page.locator(f'#question[data-id="{name}"] .question-diff')).to_be_visible()
    return page.locator(f'#question[data-id="{name}"] .question-diff')


def apart(lines):
    """Each band has air on both sides, the first one closes the frame, and the code is in the code's letters."""
    for at, line in enumerate(lines):
        assert line["solid"] and line["joined"] == "none", line
        if line["kind"] != "place":
            assert line["mono"], line
            continue
        assert not line["mono"] and line["below"] >= 6 and (line["above"] >= 6 if at else line["above"] <= 1), line


def test_the_card_says_where_each_part_stands_and_keeps_it_apart(page):  # noqa: F811
    open_chat(page)
    lines = card(page, TWO).evaluate(SEEN)
    assert [line["text"] for line in lines if line["kind"] == "place"] == ["Строки 3–6", "Строки 19–20"]
    assert [line["kind"] for line in lines] == ["place", "", "", "add", "", "place", "", "remove", "add"]
    apart(lines)
    assert "@@" not in page.locator("#question").inner_text()
    # A new file, the one that looked stuck to the top of its frame.
    lines = card(page, "--- /dev/null\n+++ b/ceny.txt\n@@ -0,0 +1 @@\n+цены сходятся", "q2").evaluate(SEEN)
    assert [(line["kind"], line["text"]) for line in lines] == [("place", "новый файл"), ("add", "+цены сходятся")]
    apart(lines)


@pytest.mark.parametrize("height", [960, 620])
def test_a_long_change_is_read_to_its_end_in_one_scroll_and_the_buttons_stay(page, height):  # noqa: F811
    page.set_viewport_size({"width": 1280, "height": height})
    open_chat(page)
    change = card(page, "--- /dev/null\n+++ b/long.txt\n@@ -0,0 +1,900 @@\n" + "\n".join(f"+row {n}" for n in range(900)))
    allow, whole = page.locator('#question [data-action="answer"][data-value="y"]'), page.locator("#question")
    assert whole.evaluate("(node) => node.scrollHeight > node.clientHeight * 5 && node.clientHeight < innerHeight")
    assert whole.evaluate("(node) => [...node.querySelectorAll('.question-body, .question-diff')].every((box) => !/auto|scroll/.test(getComputedStyle(box).overflowY))")
    expect(allow).to_be_in_viewport()
    whole.hover()
    page.mouse.wheel(0, 200000)
    expect(change.locator(".diff-add").last).to_have_text("+row 899")
    expect(change.locator(".diff-add").last).to_be_in_viewport()
    expect(allow).to_be_in_viewport()
    assert allow.bounding_box()["y"] >= change.locator(".diff-add").last.bounding_box()["y"] + change.locator(".diff-add").last.bounding_box()["height"]
    # One that is longer still says how much of it is left out.
    left = card(page, "--- /dev/null\n+++ b/n.py\n@@ -0,0 +1,90 @@\n+one\n+two\n... [preview truncated: 88 more line(s)] ...", "q3")
    expect(left.locator(".diff-note")).to_have_text("… ещё строк: 88 (в файл попадут все)")


def test_the_changes_of_a_chat_and_of_a_turn_look_like_the_card(page):  # noqa: F811
    open_chat(page)
    sql = "--- a/q.sql\n+++ b/q.sql\n@@ -1,3 +1,2 @@\n select 1\n--- a comment of SQL\n-select 2\n+select 3\n"
    page.evaluate("""(content) => { const s = window.__fixture.session; s.messages[1].turn_files = [{ path: 'F:/work/atlas/q.sql', backup: 'b', after_hash: 'h' }]; s.messages = [...s.messages];
      s.changes = { count: 1, added: 1, removed: 2, files: [{ path: 'q.sql', status: 'M', added: 1, removed: 2 }] }; window.__fixture.emit();
      window.__fixtureReply = (method) => method === 'turn_diff' ? { result: { content } } : method === 'session_diff' ? { result: { path: 'q.sql', content, added: 1, removed: 2, chars_added: 9, chars_removed: 32 } } : null; }""", sql)
    page.locator('.message.assistant').first.hover()
    page.locator('.message.assistant').first.locator('[data-action="turn-files"]').click()
    page.locator('.turn-files-modal .change-file').first.click()
    turn = page.locator("#turn-diff")
    expect(turn.locator(".diff-place")).to_have_text("Строки 1–2")
    lines = turn.locator(".file-preview").evaluate(SEEN)
    apart(lines)
    # The names of the file and the last empty line are gone; a line that only looks like a name is not.
    assert [(line["kind"], line["text"]) for line in lines] == [("place", "Строки 1–2"), ("", " select 1"), ("remove", "--- a comment of SQL"), ("remove", "-select 2"), ("add", "+select 3")]
    page.keyboard.press("Escape")
    page.locator('[data-action="toggle-details"]').first.click()
    page.locator('.details-tabs [data-tab="changes"]').click()
    page.locator('#details-content [data-action="open-session-diff"]').first.click()
    panel = page.locator("#details-content .file-preview")
    assert [line["text"] for line in panel.evaluate(SEEN)] == [line["text"] for line in lines]
    apart(panel.evaluate(SEEN))
    expect(page.locator("#details-content .diff-statline")).to_have_text("+1 строка · +9 символов−2 строки · −32 символа")


def test_the_review_by_parts_names_the_place_too(page):  # noqa: F811
    open_chat(page)
    page.evaluate(ASK, {"id": "h", "kind": "hunks", "message": "", "hunks": {"path": "cart.js", "items": [
        {"header": "@@ -8,7 +8,7 @@", "added": 1, "removed": 1, "lines": [" a", "-b", "+c"], "cut": 12}]}})
    head = page.locator("#question .hunk-head")
    expect(head).to_contain_text("Кусок 1")
    expect(head.locator("small")).to_have_text("Строки 8–14")
    expect(page.locator("#question .hunk-diff .diff-note")).to_have_text("… ещё строк: 12 (в файл попадут все)")
    assert "@@" not in page.locator("#question").inner_text()


@pytest.mark.parametrize("language, words", [("ar", "الأسطر من 3 إلى 6"), ("ko", "3~6번째 줄"), ("zh", "第 3–6 行")])
def test_the_place_is_said_in_the_language_of_the_window(page, language, words):  # noqa: F811
    open_chat(page)
    setting(page, language=language)
    said = card(page, TWO).locator(".diff-place").first.inner_text()
    assert "".join(sign for sign in said if sign not in "\u2068\u2069") == words  # the numbers stand apart in a line from right to left
    # Where the numbers are seen: after the words, whichever way the line goes; the code goes from left to right in all.
    three, six, first, code = card(page, TWO, "q4").evaluate("""(node) => { const place = node.querySelector('.diff-place'), text = place.firstChild, at = (sign) => { const range = document.createRange(), start = text.data.indexOf(sign); range.setStart(text, start); range.setEnd(text, start + 1); return range.getBoundingClientRect().left; };
      const line = node.querySelector('.diff-add'), range = document.createRange(); range.selectNodeContents(line); return [at('3'), at('6'), at(text.data[0]), range.getBoundingClientRect().left - node.getBoundingClientRect().left]; }""")
    assert (first > three > six) if language == "ar" else (first <= three < six)
    assert code < 40
