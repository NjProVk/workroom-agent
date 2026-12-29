"""Code in a message, in a block of its own (code_blocks.js): how it is opened and left, when ``` stay words, what the message is then,
and that the browser's undo goes through all of it."""
import json
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from sim_gui.services import chat_titles  # noqa: E402
from test_frontend import page, preload  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402
from test_qt_bridge import bridge_with_chat  # noqa: E402

# The pieces of the field from above: words as they are, code as [its language, the code].
PIECES = """(at) => { const own = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').get;
  return [...document.querySelectorAll(at + ' .prompt-parts > :not(.gone)')].map((one) => { const words = own.call(one.querySelector('textarea'));
    return one.classList.contains('code-part') ? [one.querySelector('.code-lang').textContent.trim(), words] : words; }); }"""


def pieces(page, at="#composer"):  # noqa: F811
    return page.evaluate(PIECES, at)


def message(page, field="#prompt"):  # noqa: F811
    return page.evaluate("(at) => document.querySelector(at).value", field)


def caret(page):  # noqa: F811
    """The piece the caret is in and where: ["code" or "words", its place among the pieces, from, to]."""
    return page.evaluate("""() => { const at = document.activeElement, own = (name) => Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, name).get.call(at);
      if (!at.matches('textarea')) return at.tagName; const all = [...at.closest('.prompt-parts').children].filter((one) => !one.classList.contains('gone'));
      return [at.matches('.code-area') ? 'code' : 'words', all.findIndex((one) => one.contains(at)), own('selectionStart'), own('selectionEnd')]; }""")


def copied(page):  # noqa: F811
    return page.evaluate("window.__fixture.calls.findLast(({ method }) => method === 'copy')?.args.text")


def chat(page, *texts):  # noqa: F811
    """The open chat with these messages of the user's, u1, u2 and so on."""
    page.locator('[data-action="session"]').first.click()
    page.locator("#messages .message").first.wait_for()
    page.evaluate("""(texts) => { const f = window.__fixture; f.session.status = 'done'; f.session.messages = texts.map((text, at) => ({ id: 'u' + (at + 1), role: 'user', text })); f.emit(); }""", list(texts))
    page.locator(f'[data-message="u{len(texts)}"] .message-text').wait_for()


@pytest.fixture
def keys(page):  # noqa: F811
    page.locator("#prompt").click()
    return page.keyboard


def open_block(keys, code="", mark="```"):
    keys.type(mark + " ")
    if code:
        keys.insert_text(code)


# Opening ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("key", [" ", "Shift+Enter", "Enter"])
def test_three_marks_and_a_key_open_a_block_where_they_stand(page, keys, key):  # noqa: F811
    keys.type("Вот функция:")
    keys.press("Shift+Enter")
    keys.type("```")
    keys.press("Space") if key == " " else keys.press(key)
    assert pieces(page) == ["Вот функция:", ["код", ""], ""] and caret(page) == ["code", 1, 0, 0]
    keys.type("print(1)")
    assert message(page) == "Вот функция:\n```python\nprint(1)\n```\n"
    assert not page.evaluate("window.__fixture.calls.some(({ method }) => method === 'send')")


def test_the_language_after_the_marks_is_the_blocks(page, keys):  # noqa: F811
    open_block(keys, "x = 1", "```py")
    assert pieces(page) == ["", ["python", "x = 1"], ""]
    expect(page.locator(".code-part .code-count")).to_have_text("1 строка")


def test_what_stands_below_goes_under_the_block_and_code_with_its_end_goes_into_it(page, keys):  # noqa: F811
    keys.insert_text("сверху\n```\nснизу")
    page.evaluate("document.querySelector('#prompt').setSelectionRange(10, 10)")
    keys.press("Space")
    assert pieces(page) == ["сверху", ["код", ""], "снизу"]
    page.evaluate("document.querySelector('#prompt').value = ''")
    keys.insert_text("сверху\n```js\nlet a = 1;\n```\nснизу")
    page.evaluate("document.querySelector('#prompt').setSelectionRange(12, 12)")
    keys.press("Shift+Enter")
    assert pieces(page) == ["сверху", ["javascript", "let a = 1;"], "снизу"]


@pytest.mark.parametrize("words", ["```npm run build", "пиши ``` в ответе", "    ``` ", "`` "])
def test_three_marks_that_are_words_open_nothing(page, keys, words):  # noqa: F811
    keys.type(words)
    assert pieces(page) == [words]


# Words that are to stay words ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("way", ["Backspace", "Control+z"])
def test_the_marks_come_back_as_words_and_stay_so(page, keys, way):  # noqa: F811
    keys.type("Напиши")
    keys.press("Shift+Enter")
    open_block(keys)
    keys.press(way)
    assert pieces(page) == ["Напиши\n```"] and caret(page) == ["words", 0, 10, 10]
    keys.type(" и текст")
    assert pieces(page) == ["Напиши\n``` и текст"]
    for _ in range(8):
        keys.press("Backspace")
    keys.press("Shift+Enter")
    keys.type("npm test")
    keys.press("Shift+Enter")
    keys.type("``` ")  # closes the one above
    keys.press("Shift+Enter")
    keys.type("дальше")
    assert pieces(page) == ["Напиши\n```\nnpm test\n``` \nдальше"]
    # Three more on a new line are a block again: only that line was to stay words.
    keys.press("Shift+Enter")
    open_block(keys)
    assert pieces(page) == ["Напиши\n```\nnpm test\n``` \nдальше", ["код", ""], ""]


def test_words_with_their_marks_come_back_from_a_draft_as_words(page, keys):  # noqa: F811
    open_block(keys)
    keys.press("Backspace")
    for line in ("npm test", "```"):
        keys.press("Shift+Enter")
        keys.type(line)
    kept = message(page)
    page.evaluate("(text) => { const field = document.querySelector('#prompt'); field.value = ''; field.value = text; }", kept)
    assert kept == "```\nnpm test\n```" and pieces(page) == [kept]
    page.evaluate("document.querySelector('#prompt').value = '```\\nother\\n```'")
    assert pieces(page) == ["", ["код", "other"], ""]


def test_a_draft_says_which_of_its_marks_are_words(page, keys):  # noqa: F811
    open_block(keys)
    keys.press("Backspace")
    for line in ("npm test", "```"):
        keys.press("Shift+Enter")
        keys.type(line)
    keys.press("Shift+Enter")
    open_block(keys, "x = 1")
    page.wait_for_function("window.__fixture.calls.findLast(({ method }) => method === 'save_draft')?.args.text.includes('x = 1')")
    kept = page.evaluate("window.__fixture.calls.findLast(({ method }) => method === 'save_draft').args")
    assert kept["text"] == "```\nnpm test\n```\n```\nx = 1\n```\n" and kept["words"] == ["```\nnpm test\n```"]
    page.evaluate("document.querySelector('#prompt').value = 'слова'")
    page.wait_for_timeout(50)
    page.locator("#prompt").press("End")
    keys.type("!")
    page.wait_for_function("window.__fixture.calls.findLast(({ method }) => method === 'save_draft').args.text === 'слова!'")
    assert "words" not in page.evaluate("window.__fixture.calls.findLast(({ method }) => method === 'save_draft').args")


def test_the_switch_in_settings_leaves_all_marks_words(page, keys):  # noqa: F811
    setting(page, composer_code_blocks=True)
    open_block(keys, "x = 1")
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    switch = page.locator('[data-setting="composer_code_blocks"]')
    expect(switch).to_be_checked()
    switch.uncheck()
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator(".settings-modal")).to_have_count(0)
    assert pieces(page) == ["\n```\nx = 1\n```\n"]
    page.locator("#prompt").fill("")
    page.locator("#prompt").click()
    keys.type("``` ")
    assert pieces(page) == ["``` "]
    expect(page.locator("#composer-hint")).not_to_contain_text("```")


# Leaving -------------------------------------------------------------------------------------------------------------------
def test_backspace_twice_on_the_empty_last_line_goes_on_under_the_block(page, keys):  # noqa: F811
    open_block(keys, "import os")
    keys.press("Enter")
    keys.press("Backspace")
    assert pieces(page) == ["", ["python", "import os"], ""] and caret(page) == ["code", 1, 9, 9]
    expect(page.locator("#composer-hint")).to_have_text("Ещё раз Backspace — выйти из блока в обычный текст")
    keys.press("Backspace")
    assert caret(page) == ["words", 2, 0, 0]
    keys.type("что делает этот код?")
    assert message(page) == "\n```python\nimport os\n```\nчто делает этот код?"
    expect(page.locator("#composer-hint")).to_contain_text("отправить")


def test_a_press_too_many_does_not_go_back_into_the_code(page, keys):  # noqa: F811
    open_block(keys, "import os")
    keys.press("Enter")
    for _ in range(5):
        keys.press("Backspace")
    assert pieces(page) == ["", ["python", "import os"], ""] and caret(page) == ["words", 2, 0, 0]
    # After any other key it is the way back into it.
    keys.press("ArrowRight")
    keys.press("Backspace")
    assert caret(page) == ["code", 1, 9, 9]


def test_an_indent_goes_first_and_two_empty_lines_go_at_once(page, keys):  # noqa: F811
    open_block(keys)
    keys.type("def f():")
    keys.press("Enter")
    assert pieces(page)[1] == ["python", "def f():\n    "]
    keys.press("Backspace")
    assert pieces(page)[1] == ["python", "def f():\n"]
    keys.type("g()")
    for _ in range(3):
        keys.press("Enter")
    keys.press("Backspace")
    keys.press("Backspace")
    assert pieces(page)[1] == ["python", "def f():\ng()"] and caret(page) == ["words", 2, 0, 0]


def test_a_key_held_down_and_an_empty_line_in_the_middle_only_erase(page, keys):  # noqa: F811
    open_block(keys)
    keys.type("ab")
    keys.press("Enter")
    for _ in range(3):
        keys.down("Backspace")
    keys.up("Backspace")
    assert pieces(page) == ["", ["код", ""], ""] and caret(page)[0] == "code"
    keys.type("a")
    keys.press("Enter")
    keys.press("Enter")
    keys.type("b")
    keys.press("ArrowUp")
    keys.press("Backspace")
    keys.press("Backspace")
    assert pieces(page)[1][1] == "\nb" and caret(page)[0] == "code"
    # And another key in between is no second press.
    keys.press("Control+End")
    keys.press("Enter")
    keys.press("Backspace")
    keys.press("ArrowLeft")
    keys.press("ArrowRight")
    keys.press("Backspace")
    assert pieces(page)[1][1] == "\n" and caret(page)[0] == "code"


@pytest.mark.parametrize("key", ["Enter", "Space"])
def test_the_closing_marks_close_it(page, keys, key):  # noqa: F811
    open_block(keys, "x")
    keys.press("Enter")
    keys.type("```")
    keys.press(key)
    assert pieces(page) == ["", ["код", "x"], ""] and caret(page) == ["words", 2, 0, 0]


def test_escape_and_the_arrows_lead_from_piece_to_piece(page, keys):  # noqa: F811
    keys.type("сверху")
    keys.press("Shift+Enter")
    open_block(keys, "a\nb")
    keys.press("Escape")
    assert caret(page) == ["words", 2, 0, 0]
    keys.type("снизу")
    keys.press("ArrowUp")
    page.wait_for_function("document.activeElement.matches('.code-area')")
    assert caret(page) == ["code", 1, 3, 3]
    keys.press("ArrowUp")
    keys.press("ArrowUp")
    assert caret(page) == ["words", 0, 6, 6]
    keys.press("ArrowRight")
    assert caret(page) == ["code", 1, 0, 0]
    keys.press("ArrowLeft")
    assert caret(page) == ["words", 0, 6, 6]
    keys.press("Control+End")
    assert caret(page) == ["words", 2, 5, 5]
    keys.press("Control+Home")
    keys.press("Control+Home")
    assert caret(page) == ["words", 0, 0, 0]


# In the block ------------------------------------------------------------------------------------------------------------
def test_tab_moves_the_code_in_and_out(page, keys):  # noqa: F811
    open_block(keys, "a = 1\nb = 2")
    keys.press("Tab")
    assert pieces(page)[1][1] == "a = 1\nb = 2    "
    keys.press("Control+a")
    keys.press("Tab")
    assert pieces(page)[1][1] == "    a = 1\n    b = 2    "
    keys.press("Shift+Tab")
    assert pieces(page)[1][1] == "a = 1\nb = 2    "
    assert caret(page)[0] == "code"


def test_a_long_piece_shows_ten_lines_until_it_is_opened_wide(page, keys):  # noqa: F811
    open_block(keys, "\n".join(f"line_{n} = {n}" for n in range(1, 31)))
    area, more = page.locator(".code-part .code-area"), page.locator(".code-part .code-more")
    expect(more).to_have_text("Развернуть: 30 строк")
    low = area.bounding_box()["height"]
    assert 190 < low < 212
    more.click()
    expect(more).to_have_text("Свернуть")
    assert area.bounding_box()["height"] > low * 2
    more.click()
    assert area.bounding_box()["height"] == pytest.approx(low, abs=0.1)
    # The numbers go with the code.
    page.evaluate("document.querySelector('.code-part .code-area').scrollTop = 120")
    page.wait_for_function("document.querySelector('.code-part .code-lines').scrollTop === 120")
    assert page.locator(".code-part .code-lines").inner_text().split()[-1] == "30"


def test_a_press_beside_the_code_keeps_the_caret_in_it(page, keys):  # noqa: F811
    open_block(keys, "a = 1\nb = 2\nc = 3")
    page.locator(".code-part .code-count").click()
    assert caret(page) == ["code", 1, 17, 17]
    page.locator(".code-part .code-copy").click()
    assert caret(page) == ["code", 1, 17, 17]
    lines = page.locator(".code-part .code-lines")
    lines.click(position={"x": 12, "y": 9 + 19.2 * 1.5})
    assert caret(page) == ["code", 1, 6, 6]


def test_the_language_is_guessed_and_can_be_said(page, keys):  # noqa: F811
    open_block(keys, "const a = () => 1;")
    name = page.locator(".code-part .code-lang")
    expect(name).to_have_text("javascript")
    name.click()
    page.locator("#popover").get_by_role("menuitem", name="typescript").or_(page.locator('#popover [data-value="typescript"]')).first.click()
    expect(name).to_have_text("typescript")
    assert message(page).startswith("\n```typescript\n") and caret(page)[0] == "code"
    name.click()
    page.locator('#popover [data-value=""]').click()
    expect(name).to_have_text("код")
    assert message(page).startswith("\n```\n")


def test_the_copy_says_it_is_done(page, keys):  # noqa: F811
    open_block(keys, "x = 1")
    button = page.locator(".code-part .code-copy")
    button.click()
    expect(button).to_have_class(re.compile("copied"))
    assert copied(page) == "x = 1"
    expect(button).not_to_have_class(re.compile("copied"))


# The block goes ----------------------------------------------------------------------------------------------------------
def test_the_cross_takes_it_away_and_two_ways_bring_it_back(page, keys):  # noqa: F811
    keys.type("сверху")
    keys.press("Shift+Enter")
    open_block(keys, "x = 1")
    keys.press("Escape")
    keys.type("снизу")
    whole = pieces(page)
    page.locator(".code-part .code-drop").click()
    assert pieces(page) == ["сверху\nснизу"] and caret(page) == ["words", 0, 6, 6]
    expect(page.locator("#toasts")).to_contain_text("Блок кода убран")
    keys.press("Control+z")
    assert pieces(page) == whole
    expect(page.locator("#toasts")).not_to_contain_text("Блок кода убран")
    page.locator(".code-part:not(.gone) .code-drop").click()
    keys.type("!")
    page.locator("#toasts").get_by_role("button", name="Вернуть").click()
    assert pieces(page) == ["сверху!", ["код", "x = 1"], "снизу"]


def test_with_nothing_under_it_the_undo_brings_it_back_too(page, keys):  # noqa: F811
    keys.type("сверху")
    keys.press("Shift+Enter")
    open_block(keys, "x = 1")
    page.locator(".code-part .code-drop").click()
    assert pieces(page) == ["сверху"] and message(page) == "сверху"
    keys.press("Control+z")
    assert pieces(page) == ["сверху", ["код", "x = 1"], ""]
    keys.press("Control+Shift+z")
    assert pieces(page) == ["сверху"]


def test_backspace_under_a_block_goes_into_it_and_takes_an_empty_one_away(page, keys):  # noqa: F811
    open_block(keys, "x")
    keys.press("Escape")
    keys.press("Backspace")
    assert caret(page) == ["code", 1, 1, 1]
    keys.press("Backspace")
    keys.press("Escape")
    keys.press("Backspace")
    assert pieces(page) == [""]


def test_a_block_becomes_plain_words(page, keys):  # noqa: F811
    keys.type("a")
    keys.press("Shift+Enter")
    open_block(keys, "x = 1", "```python")
    keys.press("Escape")
    keys.type("b")
    page.locator(".code-part .code-lang").click()
    page.locator('#popover [data-action="code-plain"]').click()
    assert pieces(page) == ["a\n```python\nx = 1\n```\nb"]
    keys.press("Control+z")
    assert pieces(page) == ["a", ["python", "x = 1"], "b"]


# The undo ------------------------------------------------------------------------------------------------------------------
def test_the_undo_goes_back_through_everything_and_forward_again(page, keys):  # noqa: F811
    keys.type("сверху")
    keys.press("Shift+Enter")
    open_block(keys)
    keys.type("код")
    keys.press("Escape")
    keys.type("снизу")
    whole, states = pieces(page), []
    for _ in range(20):
        keys.press("Control+z")
        if not states or pieces(page) != states[-1]:
            states.append(pieces(page))
        if states[-1] == [""]:
            break
    assert ["сверху", ["код", "код"], ""] in states and ["сверху\n```"] in states and states[-1] == [""], states
    for _ in range(20):
        keys.press("Control+y")
    assert pieces(page) == whole


def test_what_was_taken_back_is_gone_once_something_else_is_written(page, keys):  # noqa: F811
    open_block(keys)
    keys.press("Control+z")
    keys.type("x")
    keys.press("Control+y")
    assert pieces(page) == ["```x"] and page.locator("#composer .code-part").count() == 0


# The message ----------------------------------------------------------------------------------------------------------------
def test_enter_in_the_code_never_sends_and_ctrl_enter_does(page, keys):  # noqa: F811
    keys.type("Почему падает?")
    keys.press("Shift+Enter")
    open_block(keys)
    keys.type("a()")
    keys.press("Enter")
    keys.type("b()")
    keys.press("Control+Enter")
    page.wait_for_function("window.__fixture.calls.some(({ method }) => method === 'send')")
    sent = page.evaluate("window.__fixture.calls.findLast(({ method }) => method === 'send').args.text")
    assert sent == "Почему падает?\n```\na()\nb()\n```"
    # The field is one again, and what is typed next goes into it.
    page.wait_for_function("document.querySelectorAll('#composer .code-part').length === 0")
    keys.type("дальше")
    assert pieces(page) == ["дальше"]


def test_enter_under_the_block_sends(page, keys):  # noqa: F811
    open_block(keys, "x = 1")
    keys.press("Escape")
    keys.type("что это?")
    keys.press("Enter")
    page.wait_for_function("window.__fixture.calls.some(({ method }) => method === 'send')")
    assert page.evaluate("window.__fixture.calls.findLast(({ method }) => method === 'send').args.text") == "```\nx = 1\n```\nчто это?"


def test_marks_inside_the_code_do_not_end_it(page, keys):  # noqa: F811
    open_block(keys, "# md\n```\ncode\n```")
    text = message(page)
    assert text == "\n````\n# md\n```\ncode\n```\n````\n" or text.startswith("\n````")
    page.evaluate("(text) => { const field = document.querySelector('#prompt'); field.value = ''; field.value = text; }", text)
    assert pieces(page)[1][1] == "# md\n```\ncode\n```" and message(page) == text


def test_an_empty_block_is_not_in_the_message(page, keys):  # noqa: F811
    open_block(keys)
    assert message(page) == ""
    expect(page.locator("#send-button")).to_be_disabled()
    keys.press("Control+Enter")
    assert not page.evaluate("window.__fixture.calls.some(({ method }) => method === 'send')")


@pytest.mark.parametrize("text", ["a\n```py\nx\n```\nb", "\n```\nx\n```\n", "a\n\n```js title=a.js\nx\n\n  y\n```\n\n\nb", "a\n~~~~\n```\n~~~~\nb\n```sql\nselect 1\n```\nc", "1. a\n   ```\n   x\n   ```\n2. b", "a\n```\nнет конца"])
def test_a_message_with_code_reads_as_it_was_written(page, text):  # noqa: F811
    assert page.evaluate("(text) => { const field = document.querySelector('#prompt'); field.value = text; return field.value; }", text) == text


def test_the_field_answers_for_all_of_its_pieces(page, keys):  # noqa: F811
    keys.type("ab")
    keys.press("Shift+Enter")
    open_block(keys, "xyz")
    keys.press("Escape")
    keys.type("cd")
    out = page.evaluate("""() => { const field = document.querySelector('#prompt'), all = [], at = () => [field.selectionStart, field.selectionEnd];
      all.push(field.value, at()); for (let n = 0; n <= field.value.length; n++) { field.setSelectionRange(n, n); all.push(at()[0]); }
      field.setSelectionRange(8, 10); all.push(document.activeElement.matches('.code-area')); field.setRangeText('Q', field.selectionStart, field.selectionEnd, 'end'); all.push(field.value, at()); return all; }""")
    assert out[0] == "ab\n```\nxyz\n```\ncd" and out[1] == [17, 17]
    # In the lines of the marks there is no place for the caret: it goes to what is next.
    assert out[2:-3] == [0, 1, 2, 7, 7, 7, 7, 7, 8, 9, 10, 15, 15, 15, 15, 15, 16, 17], out[2:-3]
    assert out[-3] is True and out[-2:] == ["ab\n```\nxQ\n```\ncd", [9, 9]]


# From outside ----------------------------------------------------------------------------------------------------------------
def test_dictated_and_quoted_words_never_break_a_block(page, keys):  # noqa: F811
    open_block(keys, "x = 1")
    keys.press("Escape")
    page.evaluate("""() => { const field = document.querySelector('#prompt'), before = field.value.slice(0, field.selectionStart), after = field.value.slice(field.selectionEnd);
      field.value = before + 'сказано' + after; field.setSelectionRange((before + 'сказано').length, (before + 'сказано').length); field.dispatchEvent(new Event('input', { bubbles: true })); }""")
    assert pieces(page) == ["", ["код", "x = 1"], "сказано"] and caret(page) == ["words", 2, 7, 7]


def test_a_quotation_goes_under_the_code_the_caret_is_in(page):  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    page.locator("#messages .markdown p").first.wait_for()
    page.locator("#prompt").click()
    open_block(page.keyboard, "x = 1")
    page.evaluate("""() => { const at = document.querySelector('#messages .markdown p'), range = document.createRange(); range.selectNodeContents(at); getSelection().removeAllRanges(); getSelection().addRange(range); }""")
    page.locator('[data-action="quote-ask"]').click()
    above, code, under = pieces(page)
    assert (above, code) == ("", ["код", "x = 1"]) and under.strip().startswith("> ") and caret(page)[:2] == ["words", 2]


def test_a_message_sent_before_comes_back_with_its_blocks(page, keys):  # noqa: F811
    chat(page, "первое", "второе\n```python\nx = 1\n```\nконец")
    page.locator("#prompt").click()
    keys.press("ArrowUp")
    assert pieces(page) == ["второе", ["python", "x = 1"], "конец"]
    keys.press("Control+Home")
    keys.press("Control+Home")
    keys.press("Control+Home")
    keys.press("ArrowUp")
    assert pieces(page) == ["первое"]
    keys.press("ArrowDown")
    assert pieces(page) == ["второе", ["python", "x = 1"], "конец"]


def test_ctrl_a_twice_is_the_whole_message(page, keys):  # noqa: F811
    keys.type("сверху")
    keys.press("Shift+Enter")
    open_block(keys, "x = 1")
    text = message(page)
    keys.press("Control+a")
    expect(page.locator("#composer .prompt-parts")).not_to_have_class(re.compile(r"\ball\b"))
    keys.press("Control+a")
    expect(page.locator("#composer .prompt-parts")).to_have_class(re.compile(r"\ball\b"))
    keys.press("Control+c")
    assert copied(page) == text.strip()
    keys.press("Delete")
    assert pieces(page) == [""]
    keys.press("Control+z")
    assert message(page) == text
    keys.press("Control+a")
    keys.press("Control+a")
    keys.press("Control+a")
    keys.type("новое")
    assert pieces(page) == ["новое"]


# Pasting -----------------------------------------------------------------------------------------------------------------------
CODE = "def pay(cart):\n    total = cart.total()\n    return total"


def paste(page, text, at="document.activeElement"):  # noqa: F811
    """As the browser does it: the page hears of the pasting, and then the words are there."""
    page.evaluate("""([text, at]) => { const area = eval(at), data = new DataTransfer(); data.setData('text/plain', text);
      if (area.dispatchEvent(new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true }))) {
        const hold = (event) => event.stopImmediatePropagation(); window.addEventListener('input', hold, true); // a real one tells once
        document.execCommand('insertText', false, text); window.removeEventListener('input', hold, true); area.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertFromPaste' })); } }""", [text, at])


def test_pasted_code_is_offered_a_block(page, keys):  # noqa: F811
    keys.type("Смотри:")
    keys.press("Shift+Enter")
    paste(page, CODE)
    offer = page.locator("#composer .code-offer")
    expect(offer).to_contain_text("Похоже на код: 3 строки")
    offer.get_by_role("button", name="Оформить блоком").click()
    assert pieces(page) == ["Смотри:", ["python", CODE], ""] and caret(page) == ["words", 2, 0, 0]
    expect(offer).to_be_hidden()
    keys.press("Control+z")
    assert pieces(page) == ["Смотри:\n" + CODE]


def test_the_offer_goes_when_it_is_not_wanted(page, keys):  # noqa: F811
    paste(page, CODE)
    offer = page.locator("#composer .code-offer")
    offer.get_by_role("button", name="Оставить так").click()
    expect(offer).to_be_hidden()
    assert pieces(page) == [CODE]
    paste(page, CODE)
    expect(offer).to_be_visible()
    keys.type(" ")
    expect(offer).to_be_hidden()
    page.evaluate("document.querySelector('#prompt').value = ''")
    paste(page, "Привет!\nКак дела?\nЧто нового?")
    expect(offer).to_be_hidden()


def test_pasted_markdown_becomes_as_many_blocks_as_it_has(page, keys):  # noqa: F811
    keys.type("до ")
    paste(page, "раз\n```python\nimport os\nx = 1\n```\nдва\n```js\nlet a = 1;\nlet b = 2;\n```\nтри")
    page.locator("#composer .code-offer").get_by_role("button", name="Оформить блоком").click()
    assert pieces(page) == ["до раз", ["python", "import os\nx = 1"], "два", ["javascript", "let a = 1;\nlet b = 2;"], "три"]


def test_code_pasted_with_its_own_marks_loses_them_in_a_block(page, keys):  # noqa: F811
    open_block(keys)
    paste(page, "```ts\nlet a = 1;\n```\n")
    assert pieces(page) == ["", ["typescript", "let a = 1;"], ""]
    page.evaluate("document.querySelector('#prompt').value = ''")
    keys.type("```")
    paste(page, CODE)  # right after the marks
    assert pieces(page) == ["", ["python", CODE], ""]


# Beside other things ------------------------------------------------------------------------------------------------------------
def test_a_list_numbers_itself_in_its_own_piece_only(page, keys):  # noqa: F811
    keys.type("1. раз")
    keys.press("Shift+Enter")
    keys.press("Shift+Enter")
    open_block(keys, "x")
    keys.press("Escape")
    keys.type("2. после")
    page.evaluate("document.querySelector('#prompt').setSelectionRange(6, 6)")
    keys.press("Shift+Enter")
    keys.type("ещё")
    assert pieces(page)[0].startswith("1. раз\n2. ещё") and pieces(page)[2] == "2. после"
    keys.press("ArrowDown")
    page.wait_for_timeout(50)
    page.locator(".code-part .code-area").click()
    keys.press("Control+a")
    keys.type("1. a")
    keys.press("Enter")
    assert pieces(page)[1][1] == "1. a\n"


def test_a_block_from_the_plus_menu_takes_what_is_chosen(page, keys):  # noqa: F811
    keys.insert_text("вот print(1) и всё")
    page.evaluate("document.querySelector('#prompt').setSelectionRange(4, 12)")
    page.locator('[data-action="add-menu"]').click()
    page.locator('#popover [data-action="code-block"]').click()
    assert pieces(page) == ["вот ", ["python", "print(1)"], " и всё"]
    page.evaluate("document.querySelector('#prompt').value = ''")
    page.locator('[data-action="add-menu"]').click()
    page.locator('#popover [data-action="code-block"]').click()
    assert pieces(page) == ["", ["код", ""], ""] and caret(page) == ["code", 1, 0, 0]
    keys.press("Backspace")
    assert pieces(page) == [""]


def test_markdown_colours_follow_every_piece_of_words(page):  # noqa: F811
    setting(page, composer_markdown=True)
    page.locator("#prompt").click()
    keys = page.keyboard
    keys.type("**жирно**")
    keys.press("Shift+Enter")
    open_block(keys, "x")
    keys.press("Escape")
    keys.type("**тоже**")
    page.wait_for_function("document.querySelectorAll('#composer .prompt-mirror .md-strong').length === 2")
    assert page.locator("#composer .prompt-mirror .md-strong").all_text_contents() == ["жирно", "тоже"]
    # The words themselves are seen once: what the mirror draws, not the field over it.
    assert page.evaluate("[...document.querySelectorAll('#composer .prompt-field > textarea')].map((area) => getComputedStyle(area).color)") == ["rgba(0, 0, 0, 0)"] * 2


def test_the_second_chat_and_a_changed_message_have_blocks_too(page):  # noqa: F811
    chat(page, "второе\n```python\nx = 1\n```\nконец")
    page.locator('[data-message="u1"]').hover()
    page.locator('[data-message="u1"] [data-action="message-edit"]').click()
    assert page.evaluate(PIECES, "#modal-root") == ["второе", ["python", "x = 1"], "конец"]
    assert message(page, "#message-edit-text") == "второе\n```python\nx = 1\n```\nконец"
    page.locator("#modal-root .code-area").click()
    page.keyboard.press("End")
    page.keyboard.type("0")
    page.locator('#modal-root [data-action="message-save"]').click()
    page.wait_for_function("window.__fixture.calls.some(({ method }) => method === 'message_edit')")
    assert page.evaluate("window.__fixture.calls.find(({ method }) => method === 'message_edit').args.text") == "второе\n```python\nx = 10\n```\nконец"


def test_a_subagent_is_written_to_in_blocks_too(page):  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    page.evaluate("""() => { const f = window.__fixture; f.settings.subagents_messages = true; f.send('settings', f.settings); f.session.status = 'running';
      f.session.subagents = { a1: { id: 'a1', name: 'Scout', status: 'running', messages: [] } }; f.emit(); }""")
    page.locator('[data-action="agent-tab"][data-id="a1"]').first.click()
    page.locator("[data-subagent-prompt]").first.click()
    open_block(page.keyboard, "npm test")
    assert page.evaluate(PIECES, ".subagent-compose") == ["", ["bash", "npm test"], ""]
    page.keyboard.press("Control+Enter")
    page.wait_for_function("window.__fixture.calls.some(({ method }) => method === 'subagent_send')")
    assert page.evaluate("window.__fixture.calls.findLast(({ method }) => method === 'subagent_send').args.text") == "```bash\nnpm test\n```"


# What was sent -------------------------------------------------------------------------------------------------------------------
def test_a_sent_message_shows_its_code_in_blocks(page):  # noqa: F811
    code = "\n".join(f"line_{n}()" for n in range(1, 31))
    chat(page, f"Вот:\n\n```js\n{code}\n```\n\nчто **не так**?", "просто **слова** и ```", "a\n```\nне закрыто")
    sent = page.locator('[data-message="u1"]')
    assert sent.locator(".message-words").all_text_contents() == ["Вот:", "что **не так**?"]
    expect(sent.locator(".code-lang")).to_have_text("javascript")
    expect(sent.locator(".code-count")).to_have_text("30 строк")
    assert sent.locator("code").text_content() == code
    more = sent.locator(".code-more")
    low = sent.locator(".code-row").bounding_box()["height"]
    expect(more).to_have_text("Развернуть: 30 строк")
    more.click()
    expect(more).to_have_text("Свернуть")
    assert sent.locator(".code-row").bounding_box()["height"] > low * 1.8
    sent.locator(".code-copy").click()
    assert copied(page) == code
    # Marks inside a line and marks that nothing closes are words.
    assert page.locator('[data-message="u2"] .message-text').text_content() == "просто **слова** и ```"
    assert page.locator('[data-message="u3"] .message-text').text_content() == "a\n```\nне закрыто"


# The app behind the page ------------------------------------------------------------------------------------------------------------
def test_the_app_keeps_the_words_of_a_draft_and_nothing_that_is_not_in_it(tmp_path):
    app, bridge = bridge_with_chat(tmp_path)[:2]
    text = "```\nnpm test\n```"
    for words, kept in (([text, "else", 5], {"words": [text]}), ([], {}), (None, {})):
        bridge.request(json.dumps({"id": "d", "method": "save_draft", "args": {"id": "new:", "text": text, "attachments": [], "words": words}}))
        app.processEvents()
        assert bridge.store.drafts()["new:"] == {"text": text, "attachments": [], **kept}


@pytest.mark.parametrize("text,name", [
    ("Почему падает?\n```python\nx = 1\n```\nпомоги", "Почему падает? помоги"), ("```python\ndef pay(cart):\n```", "def pay(cart):"), ("````md\n```\nx\n```\n````\nчто это", "что это"),
    ("a\n```\nне закрыто", "a ``` не закрыто"), ("fix the parser\nplease", "fix the parser please"), ("x" * 90, "x" * 75), ("", ""),
])
def test_a_chat_is_named_by_the_words_and_not_by_the_code(text, name):
    assert chat_titles.beginning(text) == name
