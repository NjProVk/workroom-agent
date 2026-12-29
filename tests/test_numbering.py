"""A list in the message goes on by itself: Shift+Enter after "1. milk" begins the next line with "2. ". One table for the
window (sim_gui/frontend/numbering.js) and for the console (sim_gui/console/numbering.py): both do the same."""
from __future__ import annotations

import pytest

from sim_gui.console.field import Field
from sim_gui.console.keys import Key
from test_frontend import page, preload  # noqa: F401

# What stands in the field, | is the cursor, and what stands there after a new line.
NEW_LINE = [
    ("1. молоко|", "1. молоко\n2. |"), ("1. молоко\n2. хлеб|", "1. молоко\n2. хлеб\n3. |"), ("Купи:\n9) чай|", "Купи:\n9) чай\n10) |"),
    ("  3. глубже|", "  3. глубже\n  4. |"), ("1.  два пробела|", "1.  два пробела\n2.  |"), ("99. много|", "99. много\n100. |"),
    # Without a space after the number, as many write.
    ("1.молоко|", "1.молоко\n2.|"), ("1)молоко|", "1)молоко\n2)|"), ("1.«Кобзарь»|", "1.«Кобзарь»\n2.|"),
    # The digits stay those of the language, and Chinese has a sign of its own.
    ("٣. حليب|", "٣. حليب\n٤. |"), ("۹. دودھ|", "۹. دودھ\n۱۰. |"), ("९. दूध|", "९. दूध\n१०. |"), ("৯. দুধ|", "৯. দুধ\n১০. |"), ("1、牛奶|", "1、牛奶\n2、|"),
    ("- молоко|", "- молоко\n- |"), ("* молоко|", "* молоко\n* |"), ("• молоко|", "• молоко\n• |"), ("- [x] молоко|", "- [x] молоко\n- [ ] |"),
    ("1. молоко\n   - жирное|", "1. молоко\n   - жирное\n   - |"),
    # In the middle of a list the numbers below move on, as far as they go one after another.
    ("1. a|\n2. b\n3. c", "1. a\n2. |\n3. b\n4. c"), ("1. моло|ко\n2. хлеб", "1. моло\n2. |ко\n3. хлеб"), ("1. |a\n2. b", "1. \n2. |a\n3. b"),
    ("1. a|\n   - x\n\n2. b\nслова\n3. c\n5. e", "1. a\n2. |\n   - x\n\n3. b\nслова\n4. c\n5. e"), ("1. a|\n\nДругое:\n1. x\n2. y", "1. a\n2. |\n\nДругое:\n1. x\n2. y"),
    ("- a|\n1. b", "- a\n- |\n1. b"), ("  1. a|\n2. b", "  1. a\n  2. |\n2. b"), ("1. a|\n2) b", "1. a\n2. |\n2) b"),
    # An item with nothing in it: the list is over, and what stands below goes on from what is left. The first one is no end yet.
    ("1. a\n2. |", "1. a\n|"), ("1. a\n2. |\n3. b\n4. c", "1. a\n|\n2. b\n3. c"), ("- a\n- |", "- a\n|"), ("1. a\n   - |", "1. a\n|"), ("1.a\n2.|", "1.a\n|"),
    ("1. |", "1. \n2. |"), ("1.|", "1.\n2.|"), ("Итого\n\n- |", "Итого\n\n- \n- |"),
    # No list.
    ("молоко|", "молоко\n|"), ("12.5 кг|", "12.5 кг\n|"), ("29.12 выпуск|", "29.12 выпуск\n|"), ("192.168.0.1 сервер|", "192.168.0.1 сервер\n|"),
    ("2026. Начало|", "2026. Начало\n|"), ("1... 2... пуск|", "1... 2... пуск\n|"), ("-5 градусов|", "-5 градусов\n|"), ("--- |", "--- \n|"), ("**важно** и|", "**важно** и\n|"),
    ("|1. a", "\n|1. a"), ("1|. a", "1\n|. a"), ("", "\n|"),
    # In a block of code a dash is code.
    ("```yaml\n- a|", "```yaml\n- a\n|"), ("```\nx\n```\n- a|", "```\nx\n```\n- a\n- |"),
]


def field_with(words):
    field, at = Field(), words.find("|")
    field.text, field.at = words.replace("|", ""), max(at, 0)
    return field


def seen(field):
    return field.text[:field.at] + "|" + field.text[field.at:]


@pytest.mark.parametrize("before, after", NEW_LINE)
@pytest.mark.parametrize("key", ["shift-enter", "alt-enter"])
def test_the_console_goes_on_with_a_list(before, after, key):
    field = field_with(before)
    assert field.press(Key(key), 60) == "typed" and seen(field) == after
    field.press(Key("undo"), 60)
    assert field.text == before.replace("|", "")


def test_the_console_where_shift_enter_is_only_enter():
    field = field_with("1. молоко\\|")
    assert field.press(Key("enter"), 60) == "typed" and seen(field) == "1. молоко\n2. |"


def test_a_backspace_takes_whole_the_mark_that_came_by_itself():
    field = field_with("1. a|\n2. b")
    field.press(Key("shift-enter"), 60)
    field.press(Key("backspace"), 60)
    assert seen(field) == "1. a\n|\n2. b"
    field.press(Key("backspace"), 60)
    assert seen(field) == "1. a|\n2. b"
    field = field_with("1. a\n2. |")  # written by hand: a sign at a time
    field.press(Key("backspace"), 60)
    assert seen(field) == "1. a\n2.|"
    field = field_with("1. a|")
    for key in (Key("shift-enter"), Key("text", "x"), Key("backspace"), Key("backspace")):
        field.press(key, 60)
    assert seen(field) == "1. a\n|"


SEEN = "(field) => field.value.slice(0, field.selectionStart) + '|' + field.value.slice(field.selectionEnd)"
SET = """(field, words) => { const at = words.indexOf('|'); field.focus(); field.select(); document.execCommand(words.replace('|', '') ? 'insertText' : 'delete', false, words.replace('|', ''));
  field.setSelectionRange(Math.max(at, 0), Math.max(at, 0)); }"""


def test_the_window_goes_on_with_a_list(page):  # noqa: F811
    prompt, wrong = page.locator("#prompt"), []
    for before, after in NEW_LINE:
        prompt.evaluate(SET, before)
        page.keyboard.press("Shift+Enter")
        if (now := prompt.evaluate(SEEN)) != after:
            wrong.append((before, now, after))
        page.keyboard.press("Control+z")
        if (now := prompt.evaluate(SEEN)) != (before or "|"):
            wrong.append((before, "after an undo", now))
        page.keyboard.press("Control+y")
        if (now := prompt.evaluate(SEEN)) != after:
            wrong.append((before, "after a redo", now))
    assert not wrong, "\n".join(map(str, wrong))


def test_the_window_takes_back_what_was_done_one_after_another(page):  # noqa: F811
    prompt, seen = page.locator("#prompt"), []
    prompt.evaluate(SET, "1. a|\n2. b\n3. c")
    said = ["1. a|\n2. b\n3. c", "1. a\n2. |\n3. b\n4. c", "1. a\n|\n2. b\n3. c", "1. a\n\n|\n2. b\n3. c"]
    for _ in said[1:]:
        page.keyboard.press("Shift+Enter")
        seen.append(prompt.evaluate(SEEN))
    assert seen == said[1:]
    for key, order in (("Control+z", said[-2::-1]), ("Control+y", said[1:]), ("Control+z", said[-2::-1])):
        seen = []
        for _ in order:
            page.keyboard.press(key)
            seen.append(prompt.evaluate(SEEN))
        assert seen == order, key


def test_the_window_takes_the_mark_away_at_one_press(page):  # noqa: F811
    prompt = page.locator("#prompt")
    prompt.evaluate(SET, "1. a|\n2. b")
    page.keyboard.press("Shift+Enter")
    page.keyboard.press("Backspace")
    assert prompt.evaluate(SEEN) == "1. a\n|\n2. b"
    page.keyboard.press("Backspace")
    assert prompt.evaluate(SEEN) == "1. a|\n2. b"
    prompt.evaluate(SET, "1. a\n2. |")
    page.keyboard.press("Backspace")
    assert prompt.evaluate(SEEN) == "1. a\n2.|"
    prompt.evaluate(SET, "1. a|")
    for key in ("Shift+Enter", "x", "Backspace", "Backspace"):
        page.keyboard.press(key)
    assert prompt.evaluate(SEEN) == "1. a\n|"
    # The words that were chosen are replaced, as by any new line.
    prompt.evaluate(SET, "1. молоко и хлеб|")
    prompt.evaluate("(field) => field.setSelectionRange(9, 12)")
    page.keyboard.press("Shift+Enter")
    assert prompt.evaluate(SEEN) == "1. молоко\n2. |хлеб"
    # What the field keeps knows of it: the draft of the chat, its height.
    prompt.evaluate(SET, "|")
    low = prompt.bounding_box()["height"]
    page.keyboard.type("1. a")
    for word in ("b", "c", "d", "e", "f"):
        page.keyboard.press("Shift+Enter")
        page.keyboard.type(word)
    assert prompt.input_value() == "1. a\n2. b\n3. c\n4. d\n5. e\n6. f" and prompt.bounding_box()["height"] > low


def test_a_long_message_shows_the_new_item(page):  # noqa: F811
    prompt = page.locator("#prompt")
    prompt.evaluate(SET, "\n".join(f"{n}. строка" for n in range(1, 61)) + "|")
    prompt.evaluate("(field) => { field.scrollTop = field.scrollHeight; }")
    page.keyboard.press("Shift+Enter")
    assert prompt.input_value().endswith("\n61. ")
    left = "(field) => field.scrollHeight - field.clientHeight - field.scrollTop"
    page.wait_for_timeout(150)
    assert prompt.evaluate(left) < 30, "the new line is out of sight"
    # In the middle the field stays where it is, though the numbers change down to its end; and for the page it is one change, not forty.
    page.evaluate("() => { window.__heard = 0; document.addEventListener('input', () => { window.__heard += 1; }); }")
    prompt.evaluate("(field) => { const at = field.value.indexOf('\\n20.'); field.setSelectionRange(at, at); field.scrollTop = 330; }")
    page.keyboard.press("Shift+Enter")
    page.wait_for_timeout(150)
    assert "19. строка\n20. \n21. строка" in prompt.input_value() and prompt.input_value().endswith("\n62. ")
    assert prompt.evaluate("(field) => field.scrollTop") == 330 and page.evaluate("window.__heard") == 1
    page.keyboard.press("Control+z")
    page.wait_for_timeout(150)
    assert "19. строка\n20. строка" in prompt.input_value() and page.evaluate("window.__heard") == 2


def test_every_field_with_words_has_it_and_the_terminal_has_not(page):  # noqa: F811
    out = page.evaluate("""() => { const made = {}; for (const [id, more] of [['memory-text', ''], ['term-line', ''], ['short', 'maxlength="12"']]) {
        const field = document.createElement('textarea'); field.id = id; if (more) field.maxLength = 12; field.className = 'probe'; document.body.append(field); made[id] = 1; } return Object.keys(made); }""")
    seen = {}
    for name in out:
        field = page.locator(f"textarea.probe#{name}")
        field.evaluate("(node) => { node.style.cssText = 'position:fixed;inset:20px auto auto 20px;z-index:99999;width:300px;height:80px'; node.focus(); }")
        page.keyboard.type("1. молоко")
        page.keyboard.press("Enter")
        seen[name] = field.input_value()
        field.evaluate("(node) => node.remove()")
    assert seen == {"memory-text": "1. молоко\n2. ", "term-line": "1. молоко\n", "short": "1. молоко\n"}
