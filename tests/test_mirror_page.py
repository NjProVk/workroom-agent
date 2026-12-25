"""The page read from right to left (Arabic, Urdu): what turns round, what stays, and the scripts that place things."""
import json
from pathlib import Path
import re

import pytest
from PySide6.QtGui import QImage

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from sim_gui import i18n  # noqa: E402
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402


@pytest.fixture
def arabic(page):  # noqa: F811
    setting(page, language="ar")
    return page


def test_the_page_turns_round_with_its_language(page):  # noqa: F811
    for code in sorted(i18n.names()):
        setting(page, language=code)
        assert page.evaluate("[document.documentElement.lang, document.documentElement.dir]") == [code, i18n.direction(code)]


# The letters of an element from left to right, as they stand on the screen (one line of them).
AS_SEEN = """(node) => { const found = [], walk = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) for (let at = 0; at < walk.currentNode.length; at++) { const range = document.createRange(); range.setStart(walk.currentNode, at); range.setEnd(walk.currentNode, at + 1);
    const box = range.getBoundingClientRect(); if (box.width) found.push([box.left, walk.currentNode.data[at]]); }
  return found.sort((a, b) => a[0] - b[0]).map((one) => one[1]).join("").trim(); }"""


def seen(place):
    return place.evaluate(AS_SEEN)


def answer(page, text):  # noqa: F811
    page.evaluate("""(text) => { const s = window.__fixture.session; s.messages.push({ id: 'said', role: 'assistant', complete: true, created: s.updated, blocks: [{ type: 'content', text }] });
      window.__fixture.emit(); }""", text)
    page.locator('[data-action="session"]').first.click()
    return page.locator('.message[data-message="said"] .markdown')


def test_only_the_icons_that_point_along_the_line_are_turned(page):  # noqa: F811
    look = """(names) => names.map((name) => { const box = document.createElement('div'); box.innerHTML = Icons.icon(name); document.body.append(box);
      const said = getComputedStyle(box.firstElementChild).scale; box.remove(); return said; })"""
    along = ["arrow-left", "arrow-right", "arrow-up-right", "chevron-right", "import", "export", "list"]
    still = ["clock", "check", "chevron-down", "arrow-up", "refresh", "restore", "search", "code", "terminal", "settings"]
    assert set(page.evaluate(look, along + still)) == {"none"}
    setting(page, language="ur")
    assert set(page.evaluate(look, along)) == {"-1 1"} and set(page.evaluate(look, still)) == {"none"}
    # Where they are changed (Settings -> Icons) each is seen as it is drawn, over its own name.
    page.locator('.sidebar [data-action="settings"]').click()
    page.locator('#settings-nav-tabs [data-tab="icons"]').click()
    cell = page.locator(".icon-cell", has=page.locator("code", has_text=re.compile("^arrow-right$")))
    assert cell.locator(".icon-preview svg").evaluate("(node) => getComputedStyle(node).scale") == "none"


def test_code_is_read_from_left_to_right(arabic):
    said = answer(arabic, 'انظر `src/a (1)/` ثم:\n\n```python\nprint("a", "b")\n```')
    assert seen(said.locator("pre code")) == 'print("a", "b")'
    assert seen(said.locator("p code")) == "src/a (1)/"
    # A block of code is a whole of its own: its text at its left edge, its Copy button at the right one.
    block, text, copy = (said.locator(what).bounding_box() for what in (".code-copy-wrap", "pre code", ".code-copy"))
    assert text["x"] - block["x"] < 30 and block["x"] + block["width"] - copy["x"] - copy["width"] < 12


def test_a_list_stands_by_its_own_words(page):  # noqa: F811
    ours, theirs = "- найди файл\n- открой его", "- ابحث عن الملف\n- افتحه"
    for language in ("ar", "en"):
        setting(page, language=language)
        page.evaluate("() => { const s = window.__fixture.session; s.messages = s.messages.filter((one) => one.id !== 'said'); }")
        said = answer(page, f"{ours}\n\nثم\n\n{theirs}\n\n> цитата\n\n> اقتباس")
        expect(said.locator("ul, blockquote")).to_have_count(4)
        assert said.locator("ul, blockquote").evaluate_all("(nodes) => nodes.map((node) => getComputedStyle(node).direction)") == ["ltr", "rtl", "ltr", "rtl"], language


def test_an_empty_field_waits_where_its_language_begins(page):  # noqa: F811
    prompt = page.locator("#prompt")
    way = "node => getComputedStyle(node).direction"
    for language, empty in (("ar", "rtl"), ("en", "ltr")):
        setting(page, language=language)
        prompt.fill("")
        assert prompt.evaluate(way) == empty, language
        for text, direction in (("hello", "ltr"), ("مرحبا", "rtl")):
            prompt.fill(text)
            assert prompt.evaluate(way) == direction, (language, text)


def test_keys_and_signed_numbers_are_not_turned_inside_out(arabic):
    assert seen(arabic.locator('.sidebar-link[data-action="settings"] kbd')) == "Ctrl+,"
    arabic.locator('[data-action="session"]').first.click()
    counts = arabic.locator("#change-card").locator(".added, .removed")
    expect(counts).to_have_count(4)
    assert [seen(one) for one in counts.all()] == ["+42", "−6", "+820", "−112"]


def test_what_goes_from_one_to_another_goes_along_the_line(page):  # noqa: F811
    assert page.evaluate("[Way.along('12:30', '12:45'), Way.ltr('6 / 10'), Way.dots('a', null, 'b'), Way.dots('a'), Way.rtl()]") == ["12:30 → 12:45", "6 / 10", "a · b", "a", False]
    setting(page, language="ar")
    page.evaluate("() => { document.body.insertAdjacentHTML('beforeend', '<p id=\"tried\"></p>'); document.getElementById('tried').textContent = Way.along('12:30', 'a (1)', '7'); }")
    assert seen(page.locator("#tried")).replace("\u2068", "").replace("\u2069", "") == "7 ← a (1) ← 12:30"
    page.evaluate("() => { document.getElementById('tried').textContent = Way.dots('.config', '', 'اليوم', '3 (1)'); }")
    assert "".join(one for one in seen(page.locator("#tried")) if one not in "\u200f\u2068\u2069") == "3 (1) · مويلا · .config"
    page.evaluate("() => { document.getElementById('tried').textContent = Way.dots(Way.along('Morph', 'Relace'), 'FP8'); }")
    assert "".join(one for one in seen(page.locator("#tried")) if one not in "\u200f\u2068\u2069") == "FP8 · Relace ← Morph"
    page.evaluate("() => { document.getElementById('tried').textContent = Way.dots('', 'Ctrl+,') + Way.dots(); }")
    assert "".join(one for one in seen(page.locator("#tried")) if one not in "\u200f\u2068\u2069") == "Ctrl+,"


def test_the_buttons_of_the_panels_turn_with_the_language(page):  # noqa: F811
    """The sidebar is on the right in Arabic: the pictures of its button and of the project panel's change places at once."""
    icons = "() => ['toggle-sidebar', 'toggle-details'].map((action) => document.querySelector(`.app-shell [data-action=\"${action}\"][data-icon]`).dataset.icon)"
    assert page.evaluate(icons) == ["panel-left", "panel-right"]
    setting(page, language="ar")
    assert page.evaluate(icons) == ["panel-right", "panel-left"]
    setting(page, language="ar", sidebar_side="end")
    assert page.evaluate(icons) == ["panel-left", "panel-right"]
    setting(page, language="de", sidebar_side="start")
    assert page.evaluate(icons) == ["panel-left", "panel-right"]
    # The same picture stands by the command in the palette.
    line = "() => [...document.querySelectorAll('.palette-row')].find((row) => /Ctrl\\+B/.test(row.textContent)).querySelector('path').getAttribute('d')"
    for values, side in (({"language": "de"}, "M9 4v16"), ({"language": "ar"}, "M15 4v16"), ({"language": "ar", "sidebar_side": "end"}, "M9 4v16")):
        setting(page, **values)
        page.keyboard.press("Control+Shift+P")
        expect(page.locator(".palette-row").first).to_be_visible()
        assert page.evaluate(line) == side, values
        page.keyboard.press("Escape")
        expect(page.locator(".modal")).to_have_count(0)


def test_an_arabic_line_may_begin_with_a_latin_name(page):  # noqa: F811
    """GitHub at its head does not make the whole line English: it goes by most of its letters."""
    line = "GitHub Actions يشغّل الاختبارات."
    said = answer(page, f"{line}\n\n- {line}\n- npm test.\n\n| أ | ب |\n|---|---|\n| {line} | +42 |\n\n## {line}\n\nThe word سلام means peace.")
    for place in (said.locator("p").first, said.locator("li").first, said.locator("td").first, said.locator("h2")):
        shown = seen(place)
        assert shown.startswith(".") and shown.endswith("GitHub Actions"), shown
    assert [seen(said.locator(what)) for what in ("li >> nth=1", "td >> nth=1")] == ["npm test.", "+42"]
    assert seen(said.locator("p").last).startswith("The word") and seen(said.locator("p").last).endswith("means peace.")


def test_the_canvas_of_a_scheme_is_not_turned(page):  # noqa: F811
    """Where the blocks lie is the person's own: only the panels around the canvas turn, and the words in the blocks."""
    drawn = """() => { const canvas = document.getElementById('scheme-canvas').getBoundingClientRect(), round = Math.round;
      return [...document.querySelectorAll('.scheme-block')].map((block) => { const box = block.getBoundingClientRect(), middle = (part) => { const port = block.querySelector('.scheme-port.' + part)?.getBoundingClientRect(); return port ? round(port.x + port.width / 2 - box.x) : null; };
        return [block.style.left, block.style.top, middle('in'), middle('out')]; }).concat([...document.querySelectorAll('#scheme-links path.line')].map((line) => [line.getAttribute('d'), round(line.getBoundingClientRect().width)])); }"""
    found = {}
    for language in ("en", "ar"):
        setting(page, language=language)
        page.locator('.sidebar [data-action="schemes-open"]').first.click()
        page.wait_for_selector("#scheme-links path.line", state="attached")
        found[language] = page.evaluate(drawn)
        assert page.locator("#scheme-links").evaluate("(node) => Math.round(node.getBoundingClientRect().x - document.getElementById('scheme-stage').getBoundingClientRect().x)") == 0
        page.locator('#schemes-dialog [data-action="modal-close"], .schemes-head [data-action*="close"]').first.click()
    assert found["ar"] == found["en"] and any(row[2] is not None and row[2] < 5 for row in found["en"][:4])
    assert page.locator(".scheme-block").count() == 0


def test_a_text_keeps_a_name_with_its_signs_together(page):  # noqa: F811
    """".env" in an Arabic sentence is not "env.", and what is put in the place of {name} is a piece of its own."""
    setting(page, language="ar")
    page.evaluate("() => document.body.insertAdjacentHTML('beforeend', '<p id=\"tried\" style=\"white-space: nowrap\"></p>')")
    said = lambda text, **values: page.evaluate("""([text, values]) => { let line = Way.text(text); for (const [name, value] of Object.entries(values)) line = line.replace(`{${name}}`, value);
      document.getElementById('tried').textContent = line; }""", [text, values]) or "".join(one for one in seen(page.locator("#tried")) if one not in "\u2066\u2067\u2068\u2069")
    for text, values, whole in (("الملف .env مغلق.", {}, ".env"), ("استخدم /skip للتخطي.", {}, "/skip"), ("المجلد config/ مفتوح", {}, "config/"), ("بجوار login= وما شابه", {}, "login="),
                                ("الاختصار Ctrl+` يفتحها.", {}, "Ctrl+`"), ("اضغط Alt+↑ للسابق", {}, "Alt+↑"), ("النمط *.pem هنا", {}, "*.pem"), ("النمط mcp__.*. الفراغ", {}, "mcp__.*"), ("بنسبة 30% فقط", {}, "30%"), ("من -100 فأكثر", {}, "-100"),
                                ("اختفت أسطر من {file}.", {"file": ".aiignore"}, ".aiignore"), ("بقي ≈{count} رمز", {"count": "1,200"}, "≈1,200"), ("العنوان https:// أولًا", {}, "https://"), ('مثل {"typical_p": 0.9} هنا', {}, '{"typical_p": 0.9}'),
                                ("الصق السطر 123456789:ABC… هنا", {}, "123456789:ABC"), ("خادم خاص (…/inference). متوافق", {}, "…/inference"), ("مثل edit_file(src/**).", {}, "edit_file(src/**)"),
                                ("أو run_command(git status*) هنا", {}, "run_command(git status*)"), ("القالب agentsim-<chat> هنا", {}, "agentsim-<chat>"),
                                ("صوت 16 kHz هنا", {}, "16 kHz"), ("حتى 250 MB.", {}, "250 MB")):
        assert whole in said(text, **values), text
    assert "رقن+Ctrl" in said("تحديد (Ctrl+نقر)")  # a key and an Arabic word after it are one, read from right to left
    assert page.evaluate("['سطر عادي مع كلمة Python هنا.', 'اضغط <br> هنا', 'النص {{title}} هنا', 'لا شيء.'].map(Way.text)") == ["سطر عادي مع كلمة Python هنا.", "اضغط <br> هنا", "النص {{title}} هنا", "لا شيء."]
    setting(page, language="en")
    assert page.evaluate("Way.text('Lines of {file} and .env')") == "Lines of {file} and .env"


def test_the_apps_mark_on_a_message_does_not_turn_its_words(arabic):
    arabic.evaluate("""() => { const s = window.__fixture.session; s.messages.push({ id: 'goal', role: 'user', goal: true, text: '/goal ship it.', attachments: [], at: s.updated }); window.__fixture.emit(); }""")
    arabic.locator('[data-action="session"]').first.click()
    said = arabic.locator('.message[data-message="goal"] .message-text')
    expect(said.locator(".goal-label")).to_be_visible()
    assert "/goal ship it." in seen(said)


def test_the_wheel_goes_along_the_tabs_the_way_they_are_read(arabic):
    arabic.evaluate("""() => { const s = window.__fixture.session; s.subagents = {}; for (let n = 0; n < 14; n++) s.subagents['w' + n] = { id: 'w' + n, name: 'Worker ' + n, status: 'completed', messages: [] }; window.__fixture.emit(); }""")
    arabic.locator('[data-action="session"]').first.click()
    strip = arabic.locator("#agent-tabs")
    strip.locator(".surface-tab").nth(8).wait_for(state="attached")
    assert strip.evaluate("node => [node.scrollWidth > node.clientWidth + 200, node.scrollLeft]") == [True, 0]
    strip.hover()
    arabic.mouse.wheel(0, 300)
    arabic.wait_for_function("document.querySelector('#agent-tabs').scrollLeft < -100")
    arabic.mouse.wheel(0, -900)
    arabic.wait_for_function("document.querySelector('#agent-tabs').scrollLeft > -2")


def test_a_tab_is_dropped_where_it_is_seen(arabic):
    """The first tab is the rightmost one: dropped on the right end of it, another one stands before it."""
    from test_console_stats_page import change, console_event, open_chat
    open_chat(arabic)
    console_event(arabic, kind="agent")
    change(arabic, """(s) => { s.changes = { count: 1, files: [{ path: 'README.md', status: 'M' }] }; }""")
    arabic.evaluate("() => { const b = document.createElement('button'); b.dataset.action = 'changes-tab-open'; document.body.append(b); b.click(); b.remove(); }")
    tabs = arabic.locator("#tabs-left .surface-tab")
    expect(tabs).to_have_count(2)
    keys = lambda: tabs.evaluate_all("(nodes) => nodes.map((tab) => tab.dataset.tabKey)")  # noqa: E731
    (first, second), box = keys(), tabs.first.bounding_box()
    assert box["x"] > tabs.last.bounding_box()["x"]
    tabs.last.drag_to(tabs.first, target_position={"x": box["width"] - 4, "y": 8})
    assert keys() == [second, first]
    tabs.last.drag_to(tabs.first, target_position={"x": 4, "y": 8})
    assert keys() == [second, first]  # on its left end: after it, where it stood


def test_a_list_opens_under_its_button_on_the_side_the_page_begins(arabic):
    arabic.evaluate("""() => { document.body.insertAdjacentHTML('beforeend', '<div id="tried" style="position: fixed; top: 60px; left: 400px; width: 60px"><select><option>أ</option><option>ب</option></select></div>'); InlineSelect.attach(document.querySelector('#tried select')); }""")
    button = arabic.locator("#tried .inline-select-trigger")
    button.click()
    menu, own = arabic.locator(".inline-select-menu").bounding_box(), button.bounding_box()
    assert menu["width"] > own["width"] and abs(menu["x"] + menu["width"] - own["x"] - own["width"]) < 1.5


def test_colours_in_the_message_box_lie_over_its_letters(monkeypatch):
    """A box read from right to left has its scrollbar on the left: what is drawn over it moves by the bar's width.
    The bars are real here; the other tests' browser hides them."""
    import test_frontend
    launch = test_frontend.launch
    monkeypatch.setattr(test_frontend, "launch", lambda pw, **options: launch(pw, ignore_default_args=["--hide-scrollbars"], **options))
    with playwright.sync_playwright() as pw:
        browser, page = test_frontend.open_page(pw)
        setting(page, language="ar", composer_markdown=True)
        page.locator("#prompt").fill("\n".join(f"- سطر **مهم** رقم {n}" for n in range(40)))
        page.wait_for_function("document.querySelector('.prompt-field.md-live')")
        page.wait_for_timeout(200)
        box = page.evaluate("""() => { const box = document.getElementById('prompt'), over = document.querySelector('.prompt-mirror'), at = box.getBoundingClientRect(), its = over.getBoundingClientRect();
          return { way: getComputedStyle(box).direction, bar: box.offsetWidth - box.clientWidth, begins: at.left + box.clientLeft - its.left, wide: box.clientWidth - its.width }; }""")
        browser.close()
    assert box["way"] == "rtl" and box["bar"] >= 4 and abs(box["begins"]) < 0.6 and abs(box["wide"]) < 0.6, box


def test_a_long_name_loses_its_end_and_a_short_one_stands_where_the_page_begins(page):  # noqa: F811
    """A chat named in English in the Arabic interface, one named in Arabic in the English one."""
    latin, arabic = "Add a search to the whole project and check what it finds (2).", "إضافة البحث إلى المشروع كله والتحقق مما يعثر عليه في كل ملف."
    page.evaluate("""([latin, arabic]) => { const f = window.__fixture, s = f.session; s.title = latin; f.emit();
      for (const [id, title] of [['o1', arabic], ['o2', '.env (1).']]) { const one = { id, title, project: 'F:/work/.config', status: 'idle', created: s.created, updated: s.updated, options: {}, stats: {}, subagents: {}, messages: [] }; f.sessions.push(one); f.send('session_summary', one); } }""", [latin, arabic])
    # Which letters of a name are seen: the first of its text at the edge its words begin from.
    look = """(node) => { const box = node.getBoundingClientRect(), text = [...node.childNodes].find((one) => one.nodeType === 3), at = (index) => { const range = document.createRange(); range.setStart(text, index); range.setEnd(text, index + 1); return range.getBoundingClientRect(); };
      const first = at(0), last = at(text.length - 1); return { cut: node.scrollWidth > node.clientWidth + 1, first: [Math.round(first.left - box.left), Math.round(box.right - first.right)], last: [Math.round(last.left - box.left), Math.round(box.right - last.right)] }; }"""
    for language in ("ar", "en"):
        setting(page, language=language)
        row = lambda title: page.locator(".session-row strong", has_text=title).evaluate(look)  # noqa: E731
        long, other, short = row(latin), row(arabic), row(".env (1).")
        assert long["cut"] and long["first"][0] <= 1 and long["last"][1] < 0, (language, long)
        assert other["cut"] and other["first"][1] <= 1 and other["last"][0] < 0, (language, other)
        # Not cut: the dot stands before "env", and the whole on the side the page begins.
        assert not short["cut"] and short["first"][0] < short["last"][0], (language, short)
        assert (short["last"][1] if language == "ar" else short["first"][0]) <= 1, (language, short)


def test_a_line_of_the_interface_that_begins_with_a_latin_word_is_still_arabic(page):  # noqa: F811
    setting(page, language="ar")
    page.evaluate("() => { document.body.insertAdjacentHTML('beforeend', '<p id=\"tried\" style=\"unicode-bidi: plaintext; white-space: nowrap\"></p>'); document.getElementById('tried').textContent = Way.text('Python للوكيل'); }")
    assert seen(page.locator("#tried")).endswith("Python")
    assert page.evaluate("Way.text('Python 3.13')") == "Python 3.13"


def test_what_a_card_shows_keeps_its_signs(arabic):
    arabic.evaluate("""() => { const s = window.__fixture.session; s.status = 'waiting'; s.question = { id: 'q1', kind: 'text', message: 'Run this (twice)?', options: ['.env (all).', 'npm test.'] }; window.__fixture.emit(); }""")
    arabic.locator('[data-action="session"]').first.click()
    card = arabic.locator("#question")
    expect(card).to_be_visible()
    assert seen(card.locator(".question-body").first).startswith("Run this (twice)?")
    assert [seen(one) for one in card.locator(".question-option span").all()] == [".env (all).", "npm test."]


def test_code_and_a_list_inside_a_list_begin_at_their_own_side(arabic):
    said = answer(arabic, "- افتح الملف:\n\n  ```\n  npm run (1)\n  ```\n\n- الخطوات:\n  - first step.\n  - second step.\n\n1. شغّل `npm test`.")
    code, block = said.locator("pre code").bounding_box(), said.locator(".code-copy-wrap").bounding_box()
    text = said.locator("pre code").evaluate("(node) => { const range = document.createRange(); range.selectNodeContents(node); return range.getBoundingClientRect().left; }")
    assert text - block["x"] < 30, (code, block, text)
    inner = said.locator("ul ul")
    assert inner.evaluate("(node) => getComputedStyle(node).direction") == "ltr" and seen(inner.locator("li").first) == "first step."
    at = inner.locator("li").first.evaluate("(node) => { const range = document.createRange(); range.selectNodeContents(node); return range.getBoundingClientRect().left - node.getBoundingClientRect().left; }")
    assert at < 4, at


TURN = """(s) => { const t0 = Date.now() / 1000 - 120; s.timeline = [{ id: 'turn-1', started: t0, ended: t0 + 95, title: 'Fix the parser (2).', spans: [
        { lane: 'model', kind: 'prompt', start: t0, end: t0 + 30, label: '', cached: 41000, fresh: 1200, cause: '' },
        { lane: 'tools', kind: 'tool', start: t0 + 33, end: t0 + 70, label: 'run_command' }, { lane: 'model', kind: 'write', start: t0 + 70, end: t0 + 95, label: '' }] }]; }"""
VIEWS = {"steps": {"plot": ".tl-list .tl-plot", "name": ".tl-list .tl-name", "bar": ".tl-solid.k-{}", "kinds": ("prompt", "tool", "write"), "tick": ".tl-tick", "title": ".tl-title"},
         "lanes": {"plot": ".lane .track", "name": ".lane .name", "bar": ".bar.r-{}", "kinds": ("read", "tool", "write"), "tick": ".tick", "title": "h1"}}


@pytest.mark.parametrize("view", VIEWS)
def test_a_block_in_a_frame_is_read_as_the_page_is(page, view):  # noqa: F811
    """An extension's frame is a page of its own: it is told the direction, and the app's own timeline runs from right to left there."""
    from test_console_stats_page import change, open_chat
    from test_frontend import builtin, preload
    parts = VIEWS[view]
    preload(page, [builtin("turn-timeline", view)], settings={"language": "ar"})
    open_chat(page)
    change(page, TURN)
    page.locator('[data-tab-key="ext:turn-timeline"] [data-action="extension-tab"]').click()
    frame = page.frame_locator('#extension-tab-content .ext-block[data-extension="turn-timeline"] iframe')
    expect(frame.locator(parts["title"])).to_be_visible()
    assert frame.locator("html").evaluate("(node) => [node.dir, getComputedStyle(document.body).direction, Workroom.direction]") == ["rtl", "rtl", "rtl"]
    box = lambda what: (lambda at: (round(at["x"]), round(at["x"] + at["width"])))(frame.locator(what).first.bounding_box())  # noqa: E731
    bar = lambda number: box(parts["bar"].format(parts["kinds"][number]))  # noqa: E731
    plot, names, prompt, tool, write = box(parts["plot"]), box(parts["name"]), bar(0), bar(1), bar(2)
    assert names[0] >= plot[1] - 1  # the names on the right of it
    assert abs(prompt[1] - plot[1]) <= 2 and prompt[0] >= tool[1] - 1 and abs(tool[0] - write[1]) <= 3 and abs(write[0] - plot[0]) <= 3
    ticks = [round(one.bounding_box()["x"]) for one in frame.locator(parts["tick"]).all()]
    assert ticks == sorted(ticks, reverse=True) and len(ticks) > 2
    middle, y = (tool[0] + tool[1]) / 2, frame.locator(parts["bar"].format("tool")).first.bounding_box()["y"] + 6
    if view == "lanes":
        # Ctrl and the wheel: what is under the pointer stays under it.
        share = lambda at: (at[1] - middle) / (at[1] - at[0])  # noqa: E731
        before = share(tool)
        page.mouse.move(middle, y)
        page.keyboard.down("Control")
        page.mouse.wheel(0, -100)
        page.keyboard.up("Control")
        page.wait_for_timeout(300)
        after = bar(1)
        assert after[1] - after[0] > (tool[1] - tool[0]) * 1.2 and abs(share(after) - before) < 0.03
    # A stretch drawn over with the pointer is the one that is shown: the command, from 33 s to 70 s.
    tool = bar(1)
    page.mouse.move(tool[1] - 1, y)
    page.mouse.down()
    page.mouse.move(tool[0] + 1, y, steps=4)
    page.mouse.up()
    page.wait_for_timeout(300)
    seen_now, plot = bar(1), box(parts["plot"])
    assert abs(seen_now[1] - plot[1]) <= 6 and abs(seen_now[0] - plot[0]) <= 6, (seen_now, plot)
    setting(page, language="de")
    expect(frame.locator("html")).to_have_attribute("dir", "ltr")


def test_the_context_block_tells_its_figures_in_order(page):  # noqa: F811
    from test_frontend import builtin, open_statistics, preload
    preload(page, [builtin("context-breakdown")], settings={"language": "ur"})
    open_statistics(page)
    frame = page.frame_locator('.ext-block[data-extension="context-breakdown"] iframe')
    amount = frame.locator(".ctx-amount")
    expect(amount).to_be_visible()
    shown = frame.locator("body").evaluate(f"() => ({AS_SEEN})(document.querySelector('.ctx-amount'))")
    assert shown == amount.text_content().strip("\u2066\u2069 ") and " / " in shown, shown


def test_an_exported_chat_is_read_as_the_interface_was(page):  # noqa: F811
    from sim_gui.services import export
    from test_trash_search_notify import LABELS
    chat = {"title": "Search (2).", "project": "F:/work/.config/", "options": {"model": "local-coder"}, "messages": [
        {"id": "1", "role": "user", "text": "أضف بحثًا (الآن).\nThen run it (twice)."},
        {"id": "2", "role": "assistant", "elapsed": 5, "usage": {"read": 3000, "written": 100}, "blocks": [
            {"type": "content", "text": "GitHub يشغّل الاختبارات.\n\n- الأول.\n- `x.py` الثاني.\n\n- first (1).\n\n```\nnpm run (1)\n```\n\n| أ | ب |\n|---|---|\n| .env | +42 |"},
            {"type": "tool", "name": "run_command", "state": "done", "args": {"cmd": "ls (1)"}, "result": "done (1)."}]}]}
    directions = {}
    for language in ("ar", "en"):
        page.set_content(export.to_html(chat, LABELS, language))
        page.wait_for_selector(".md.rendered pre")
        page.locator("details").evaluate_all("(nodes) => nodes.forEach((node) => { node.open = true; })")
        directions[language] = page.evaluate("() => ['html', 'ul', 'pre', 'table'].map((what) => getComputedStyle(document.querySelector(what)).direction)")
        assert seen(page.locator("h1")) == "Search (2)." and seen(page.locator(".md p").first).endswith("GitHub")
        assert seen(page.locator(".md pre code")) == "npm run (1)" and seen(page.locator(".md td").first) == ".env" and "3000 → 100 tok" in seen(page.locator(".who span").first)
        assert page.locator("html").get_attribute("lang") == language
    assert directions == {"ar": ["rtl", "rtl", "ltr", "rtl"], "en": ["ltr", "rtl", "ltr", "rtl"]}


def test_a_drawing_goes_by_its_own_words(arabic):
    """A visual the agent draws in the chat: Arabic words in it turn it, an English one stays as it is."""
    for text, way in (("القائمة الرئيسية", "rtl"), ("The main menu", "ltr")):
        arabic.evaluate("() => { const s = window.__fixture.session; s.messages = s.messages.filter((one) => one.id !== 'said'); }")
        said = answer(arabic, f"```visual\n<div class=\"row\" style=\"display:flex\"><b>{text}</b><i>2</i></div>\n```")
        frame = said.frame_locator("iframe.code-render")
        expect(frame.locator(".row b")).to_have_text(text)
        assert frame.locator(".row").evaluate("(node) => getComputedStyle(node).direction") == way


LOOK = Path(__file__).with_name("mirror_look.js").read_text(encoding="utf-8")
# What the measuring takes for a fault and is none: a part of the text, and why.
FINE = {
    "source-mark": "a tick and a number after it: read from the right, the tick comes first",
}


@pytest.mark.parametrize("language", ["ar", "ur"])
def test_the_main_screens_read_from_right_to_left(page, language):  # noqa: F811
    """Every screen measured: the signs of numbers and names, where a long name is cut, arrows, and each box against the
    same page read from left to right."""
    from test_axe import HELPERS
    found = []

    def look(screen):
        page.wait_for_timeout(80)
        found.extend(f"[{screen}] {one}" for one in page.evaluate(LOOK) if not any(part in one for part in FINE))

    setting(page, language=language, show_message_tokens=True)
    page.evaluate("""() => { const f = window.__fixture, s = f.session; s.title = 'Add a search to the whole project, and check what it finds (2).'; s.project = 'F:/work/.config with a long name of its own';
      for (const [id, title] of [['o1', '.env (1).'], ['o2', 'إضافة البحث إلى المشروع كله والتحقق مما يعثر عليه في كل ملف.']]) { const one = { id, title, project: 'F:/work/atlas', status: 'idle', created: s.created, updated: s.updated, options: {}, stats: {}, subagents: {}, messages: [] }; f.sessions.push(one); f.send('session_summary', one); } }""")
    look("start")
    page.evaluate(HELPERS)
    page.locator('[data-action="session"][data-id="fixture-session"]').first.click()
    look("chat")
    page.locator('.topbar [data-action="toggle-details"]').click()
    for name in ("changes", "files", "activity", "subagents", "browser"):
        page.locator(f'.details-tabs [data-tab="{name}"]').click()
        look(f"panel: {name}")
    page.locator('.topbar [data-action="toggle-details"]').click()
    page.locator('.sidebar [data-action="settings"]').click()
    for name in page.eval_on_selector_all('[data-action="settings-tab"]', "(nodes) => nodes.map((node) => node.dataset.tab)"):
        page.locator(f'#settings-nav-tabs [data-tab="{name}"]').click()
        look(f"settings: {name}")
    page.keyboard.press("Escape")
    for name in ("schemes-open", "notebook", "bookmarks-open", "instructions"):
        page.locator(f'.sidebar [data-action="{name}"]').first.click()
        expect(page.locator(".modal")).to_be_visible()
        look(f"window: {name}")
        page.keyboard.press("Escape")
        expect(page.locator(".modal")).to_have_count(0)
    assert not found, "\n".join(found)


def test_the_measuring_sees_what_is_wrong(arabic):
    arabic.evaluate("""() => document.body.insertAdjacentHTML('beforeend', `<div id="planted" style="position: fixed; top: 0; right: 0; width: 300px; background: white">
      <p>الملف +42 هنا</p><p style="overflow: hidden; white-space: nowrap; width: 90px">Add a search to the project</p><p>من 12:30 → 12:45</p><b style="display: block; width: 50px; margin-left: 40px">ب</b>
      <p>شغّل git \u2066status*\u2069 هنا</p><p>Read a file.</p></div>`)""")
    found = [one for one in arabic.evaluate(LOOK) if "#planted" in one]
    assert {one.split(":")[0] for one in found} == {"signs", "cut", "arrow", "side"}
    assert all(any(part in one for one in found if one.startswith("signs")) for part in ("+42 |", "git \u2066status* |", "Read a file."))


def test_what_is_kept_or_sent_has_no_marks_in_it(page):  # noqa: F811
    """The marks that keep names in order are for the eye: a scheme that is saved and a ready prompt go on without them."""
    clean = lambda said: not any(one in said for one in "\u200f\u2066\u2067\u2068\u2069")  # noqa: E731
    setting(page, language="ur")
    page.locator('.sidebar [data-action="instructions"]').first.click()
    page.locator('[data-action="instructions-draft"]').click()
    said = page.locator("#prompt").input_value()
    assert said == page.evaluate("window.__fixtureTranslations.ur.instructionsPrompt") and clean(said)
    page.locator("#prompt").fill("")
    page.locator('.sidebar [data-action="schemes-open"]').first.click()
    page.locator(".scheme-block").first.click(button="right")
    page.locator('[data-action="scheme-menu-duplicate"]').click()  # "{name} (copy)" with the name put in
    page.locator('[data-action="scheme-save"]').click()
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'scheme_save')")
    sent = page.evaluate("JSON.stringify(window.__fixture.calls.find((call) => call.method === 'scheme_save').args)")
    assert sent.count('"start"') >= 4 and clean(sent), sent[:600]


def test_the_days_of_the_statistics_run_the_way_the_page_is_read(page):  # noqa: F811
    from test_console_stats_page import STATS
    page.evaluate("(stats) => { window.__fixture.stats = stats; }", STATS)
    places = """() => { const chart = document.querySelector('.stats-chart-box').getBoundingClientRect(), x = (node) => { const box = node.getBoundingClientRect(); return [Math.round(box.left - chart.left), Math.round(chart.right - box.right)]; };
      return { bars: [...document.querySelectorAll('.stats-chart .bar-hit')].map(x), ticks: [...document.querySelectorAll('.stats-chart .tick')].map(x), days: [...document.querySelectorAll('.stats-chart .labels text')].map(x) }; }"""
    found = {}
    for language in ("en", "ar"):
        setting(page, language=language)
        page.locator('.sidebar [data-action="settings"]').click()
        page.locator('#settings-nav-tabs [data-tab="statistics"]').click()
        expect(page.locator(".stats-chart .stats-bar")).to_have_count(30)
        found[language] = page.evaluate(places)
        # A model's name stands under the head of its column, at the side the page begins.
        gaps = page.locator(".stats-table").first.evaluate("""(table, right) => [...table.querySelectorAll('th:first-child, td:first-child')].map((cell) => { const range = document.createRange(); range.selectNodeContents(cell);
          const box = cell.getBoundingClientRect(), text = range.getBoundingClientRect(); return right ? box.right - text.right : text.left - box.left; })""", language == "ar")
        assert len(gaps) > 1 and all(gap < 12 for gap in gaps), (language, gaps)
        page.keyboard.press("Escape")
        expect(page.locator(".modal")).to_have_count(0)
    english, arabic = found["en"], found["ar"]
    # The same picture seen in a mirror: as far from the right as it was from the left.
    assert all(abs(one[0] - other[1]) <= 1 for one, other in zip(english["bars"], arabic["bars"])) and len(arabic["bars"]) == 30
    assert arabic["bars"][0][0] > arabic["bars"][-1][0]
    # The figures of the axis stand outside the bars, the days' under their bars.
    first = min(one[0] for one in english["bars"])
    assert all(one[0] >= 0 and one[1] >= 0 for one in arabic["ticks"]) and max(chart[1] for chart in arabic["ticks"]) < first
    assert len(arabic["days"]) == len(english["days"]) and arabic["days"][0][0] > arabic["days"][-1][0]


def test_the_phone_page_keeps_code_and_names_in_order(page):  # noqa: F811
    css = (Path(__file__).resolve().parents[1] / "sim_gui" / "frontend" / "phone" / "phone.css").read_text(encoding="utf-8")
    page.set_content(f"""<html dir="rtl" lang="ar"><style>{css}</style><body><button class="row"><strong>.env (1).</strong><small>atlas · اليوم</small></button>
      <section class="answer"><div class="text"><p>Run it (twice).</p><pre>print("a", 1)</pre></div></section>
      <section class="ask"><div class="fact"><small>أمر</small><code>npm test (1)</code></div><pre class="plan">الخطوة (1).</pre></section>
      <section class="file"><div class="file-name"><strong>src/a (1)/</strong><small>+42 −6</small></div><div class="diff"><code class="plus">+def total(p):</code></div></section></body></html>""")
    assert [seen(page.locator(what)) for what in (".row strong", ".answer p", ".answer pre", ".fact code", ".file-name strong", ".file-name small", ".diff code")] == [
        ".env (1).", "Run it (twice).", 'print("a", 1)', "npm test (1)", "src/a (1)/", "+42 −6", "+def total(p):"]
    assert seen(page.locator(".plan")).startswith(".")  # a plan is words: these are Arabic
    box, line = page.locator(".diff").bounding_box(), page.locator(".diff code").bounding_box()
    assert line["x"] - box["x"] < 20


def test_every_text_of_both_languages_goes_through(page):  # noqa: F811
    """None is lost or broken by the marks: without them each is what the translator wrote."""
    for language in ("ar", "ur"):
        setting(page, language=language)
        changed = page.evaluate("""(language) => { const own = /[\\u200f\\u2066-\\u2069]/g, bare = (text) => text.replace(own, ''), found = [];
          const walk = (node) => { if (typeof node === 'string') { let out; try { out = Way.text(node); } catch (error) { found.push(`${error}: ${node}`); return; } if (bare(out) !== bare(node)) found.push(node); }
            else if (node && typeof node === 'object') Object.values(node).forEach(walk); }; walk(window.__fixtureTranslations[language]); return found; }""", language)
        assert not changed, (language, changed[:5])


def test_an_address_asked_for_is_read_from_left_to_right(arabic):
    """What an empty field asks for is not in the page's text: seen by where its ink lies."""
    from io import BytesIO
    Image = pytest.importorskip("PIL.Image")
    arabic.evaluate("""() => document.body.insertAdjacentHTML('beforeend', `<div style="position: fixed; top: 0; left: 0; z-index: 999; width: 320px; background: #fff">
      <input class="one" placeholder="WWWWWW......" style="width: 300px; border: 0; outline: 0; padding: 0; background: #fff"><input class="two" placeholder="اكتب الاسم" style="width: 300px; border: 0; padding: 0; background: #fff"></div>`)""")

    def ink(where):
        """How far the words are from either edge, and how much ink their first and their last quarter have."""
        picture = Image.open(BytesIO(arabic.locator(where).screenshot())).convert("L").point(lambda value: 255 if value < 200 else 0)
        left, _top, right, _bottom = picture.getbbox()
        dark = [sum(1 for y in range(picture.height) if picture.getpixel((x, y))) for x in range(left, right)]
        return left, picture.width - right, sum(dark[: len(dark) // 4]), sum(dark[-(len(dark) // 4):])
    left, right, first, last = ink("input.one")
    assert left < 8 < right and first > 2 * last, (left, right, first, last)  # the dots after the letters
    left, right, *_rest = ink("input.two")
    assert right < 8 < left, (left, right)


def test_an_arabic_line_in_an_english_list_stands_by_its_bullet(page):  # noqa: F811
    """And an Arabic cell in its column: read from right to left, but where the others stand."""
    said = answer(page, "- the first of them\n\n  and more of it, in words enough to make the whole list an English one\n\n- افتح الملف.\n\n  ثم أغلقه.\n\n| name | what |\n|---|---|\n| a | a long line of words in this column |\n| b | ملف (1). |")
    left = "(node) => { const range = document.createRange(); range.selectNodeContents(node); return Math.round(range.getBoundingClientRect().left - node.getBoundingClientRect().left); }"
    arabic_line = said.locator("li").nth(1).locator("p").first
    assert arabic_line.evaluate(left) <= 1 and seen(arabic_line).startswith(".")
    cell = said.locator("td").last
    assert cell.evaluate(left) <= 16 and seen(cell).startswith(".")


def test_what_the_app_says_from_behind_the_page_keeps_names_whole_too(arabic):
    """A card's title and notes, a notice in the chat and a toast come from Python as whole sentences."""
    arabic.evaluate("""() => { const s = window.__fixture.session; s.status = 'waiting'; s.question = { id: 'q1', kind: 'tool_confirm', message: 'x', call: { name: 'run_command', args: {} },
      view: { title: 'هل أقرأ .env؟', rows: [['الملف', '.env']], notes: ['المجلد config/ مغلق.'], args: 0, options: {} } };
      s.messages.at(-1).blocks.push({ type: 'notice', text: 'أُغلق /home/user/ الآن' }); window.__fixture.emit(); }""")
    arabic.locator('[data-action="session"]').first.click()
    clean = lambda where: "".join(one for one in seen(arabic.locator(where).last) if one not in "\u2066\u2067\u2068\u2069\u200f")  # noqa: E731
    expect(arabic.locator("#question")).to_be_visible()
    assert ".env" in clean("#question .question-header") and "config/" in clean("#question .question-body > p") and "/home/user/" in clean("#messages .notice-block")
    # One that has no translation yet is a piece of its own.
    arabic.evaluate("() => { const s = window.__fixture.session; s.question = { ...s.question, id: 'q2', view: { ...s.question.view, title: 'Put it in (twice)?' } }; window.__fixture.emit(); }")
    expect(arabic.locator("#question .question-header")).to_contain_text("Put it in")
    assert "Put it in (twice)?" in clean("#question .question-header")
    arabic.evaluate("window.__fixture.send('toast', 'تعذّر فتح .gitignore هنا')")
    expect(arabic.locator("#toasts .toast").last).to_be_visible()
    assert ".gitignore" in clean("#toasts .toast span")


def stands(field):
    """At which edge of its field the text is drawn, seen on the screen: what a field says of it is not where it lands."""
    picture = QImage.fromData(field.screenshot())
    wide, high = picture.width(), picture.height()
    paper = picture.pixelColor(wide // 2, 6).lightness()
    inked = [x for x in range(5, wide - 5) if any(abs(picture.pixelColor(x, y).lightness() - paper) > 40 for y in range(5, high - 5))]
    return "left" if inked[0] < wide - inked[-1] else "right"


def test_a_field_with_an_alignment_of_its_own_keeps_it(page):  # noqa: F811
    """What every field starts from gives way to what a screen says of its own: the values beside the sliders stand at the
    right in either direction, so that their last digits line up. The server's own, greyed in an empty field, do too."""
    for language, wide in (("en", "left"), ("ar", "right")):
        setting(page, language=language)
        page.locator('.sidebar [data-action="settings"]').click()
        page.locator('#settings-nav-tabs [data-tab="generation"]').click()
        page.locator("#settings-main details").evaluate_all("(nodes) => nodes.forEach((node) => { node.open = true; })")
        value = page.locator("#settings-main input.param-value").first
        assert value.input_value() == "" and value.get_attribute("placeholder")
        assert stands(value) == "right"
        value.evaluate("(node) => { node.disabled = false; node.value = '0.5'; }")
        assert stands(value) == "right"
        page.locator('#settings-nav-tabs [data-tab="console"]').click()
        assert stands(page.locator('#settings-main input[type="number"]').first) == wide
        page.keyboard.press("Escape")
        expect(page.locator(".modal")).to_have_count(0)


def test_a_formula_keeps_its_order(arabic):
    """"5 + 2x = 9" in an Arabic sentence was drawn as "2x = 9 + 5"."""
    arabic.evaluate("() => document.body.insertAdjacentHTML('beforeend', '<p id=\"tried\" dir=\"auto\" style=\"white-space: nowrap\"></p>')")
    clean = lambda: "".join(one for one in seen(arabic.locator("#tried")) if one not in "\u200f\u2066\u2067\u2068\u2069")
    # In the interface's own words.
    for text, whole in (("صيغة: 2x + 1", "2x + 1"), ("المطلوب هنا صيغة: 2x + 1", "2x + 1"), ("مثل 5 + 2x = 9 هنا", "5 + 2x = 9")):
        arabic.evaluate("(text) => { document.getElementById('tried').textContent = Way.text(text); }", text)
        assert whole in clean(), text
    # In words that somebody else has written: a model's, a book's.
    for text, *whole in (("حل المعادلة 5 + 2x = 9 ثم تحقق.", "5 + 2x = 9"), ("احسب 3 + 4 = ؟ أولًا", "3 + 4 ="), ("العدد -3 أصغر من 2", "-3"), ("الجذر √16 يساوي 4", "√16"), ("بسّط 2(x + 1) - 3.", "2(x + 1) - 3"),
                         ("إذا كان |x - 2| = 3 فما x؟", "|x - 2| = 3"), ("الدالة f(x) = x² - 4x + 3 هنا", "f(x) = x² - 4x + 3"), ("النهاية lim x→0 هنا", "lim x→0"), ("المجموع 5 cm + 3 cm = 8 cm.", "5 cm + 3 cm = 8 cm"),
                         ("إما 7 + x = 1، أو 4 - y = 2.", "7 + x = 1", "4 - y = 2"), ("القيمة 0.5 × 8 < 5", "0.5 × 8 < 5"),
                         ("بين +20 و-30 فرق", "+20", "-30")):
        arabic.evaluate("(text) => { document.getElementById('tried').innerHTML = Way.said(text); }", text)
        assert all(one in clean() for one in whole), text
        assert arabic.locator("#tried").text_content() == text  # what is copied is what was written
    # The first of two formulas is on the right, as the sentence is read; so are the numbers of a list.
    for text, order in (("إما 7 + x = 1، أو 4 - y = 2", ("4 - y = 2", "7 + x = 1")), ("الأعداد 1, 2, 3 فقط", ("3 ,2 ,1",)), ("بعد كوفيد-19 عدنا", ("19-ديفوك",))):
        arabic.evaluate("(text) => { document.getElementById('tried').innerHTML = Way.said(text); }", text)
        found = [clean().find(one) for one in order]
        assert -1 not in found and found == sorted(found), text
    assert arabic.evaluate("['سطر <img src=x onerror=1> هنا', 'سطر \"5 < 2x\" هنا', 'a < b & c', 'سطر بلا صيغة', 'I had 5 + 2 apples', ''].map(Way.said)") == [
        "سطر &lt;img src=x onerror=1&gt; هنا", 'سطر &quot;<bdi dir="ltr">5 &lt; 2x</bdi>&quot; هنا', "a &lt; b &amp; c", "سطر بلا صيغة", "I had 5 + 2 apples", ""]


@pytest.mark.parametrize("language", ["ar", "ur"])
def test_a_fact_that_begins_with_a_name_is_read_the_way_of_its_language(page, language):  # noqa: F811
    """A fact of a question goes by its first letter, and the engine's phrase for a model of the user's begins with its name."""
    words = json.loads((Path(__file__).parents[1] / "agent_sim/locales" / f"{language}.json").read_text(encoding="utf-8"))["lock.modelHere"]
    setting(page, language=language)
    page.evaluate("""(said) => { const s = window.__fixture.session; s.status = 'waiting'; s.question = { id: 'q1', kind: 'lock', message: 'x',
      view: { title: 'x', rows: [['x', said], ['x', 'C:/work/a (1).txt']], notes: [], options: {}, args: 0 } }; window.__fixture.emit(); }""", words.replace("{model}", "qwen3:30b"))
    page.locator('[data-action="session"]').first.click()
    facts = page.locator("#question .question-facts dd")
    expect(facts).to_have_count(2)
    model, path = (seen(one) for one in facts.all())
    assert model.strip("\u200f").endswith("qwen3:30b") and path == "C:/work/a (1).txt"


def test_a_command_of_several_words_stays_in_one_piece(arabic):
    """"pytest -q" in an Arabic sentence was "q pytest-", and "git status*" had its star before "git"."""
    arabic.evaluate("() => document.body.insertAdjacentHTML('beforeend', '<p id=\"tried\" style=\"white-space: nowrap\"></p>')")
    for text, whole in (("الاختبارات: pytest -q", "pytest -q"), ("مثلًا اسمح بـ git status* فيتوقف", "git status*"), ("شغّل main.py --server: بلا نافذة", "main.py --server"), ("مثل /compact keep the parser details.", "/compact keep the parser details"),
                        ("المجلد أولًا: C:\\site: make smoke*", "C:\\site: make smoke*"), ("عدة فتحات (-np 4). السياق", "-np 4"), ("القاعدة run_command(git push -f) هنا", "run_command(git push -f)"),
                        ('القرار: {"decision": "allow" | "deny", "updated_input": {...}} هنا', '{"decision": "allow" | "deny", "updated_input": {...}}')):
        arabic.evaluate("(text) => { document.getElementById('tried').textContent = Way.text(text); }", text)
        assert whole in "".join(one for one in seen(arabic.locator("#tried")) if one not in "\u200f\u2066\u2067\u2068\u2069"), text
    # Two of them with a stroke between are two: the first of them on the right.
    arabic.evaluate("() => { document.getElementById('tried').textContent = Way.text('المفاتيح Alt+↑ / Alt+↓ هنا'); }")
    assert "Alt+↓ / Alt+↑" in "".join(one for one in seen(arabic.locator("#tried")) if one not in "\u200f\u2066\u2067\u2068\u2069")


@pytest.mark.parametrize("language", ["ar", "ur"])
def test_the_words_on_what_hooks_get_read_as_the_language_does(page, language):  # noqa: F811
    """They stand in a block like code's, but are sentences: from right to left, the lines of JSON from left to right."""
    setting(page, language=language)
    page.locator('.sidebar [data-action="settings"]').click()
    page.locator('#settings-nav-tabs [data-tab="hooks"]').click()
    page.locator(".hook-help summary").click()
    block = page.locator(".hook-help pre")
    lines = block.evaluate("""(node) => { const text = node.firstChild, box = node.getBoundingClientRect(), found = []; let from = 0;
      for (const line of text.data.split("\\n")) { const at = (index) => { const range = document.createRange(); range.setStart(text, from + index); range.setEnd(text, from + index + 1); return range.getBoundingClientRect(); };
        const seen = [...line].map((one, index) => index).filter((index) => /[\\p{L}\\d]/u.test(line[index]));
        if (seen.length) { const all = document.createRange(); all.setStart(text, from); all.setEnd(text, from + line.length); const first = at(seen[0]);
          found.push({ line, json: /^\\W*\\{/.test(line) && !/[\\u0590-\\u08ff]/.test(line), first: [first.left - box.left, box.right - first.right], edge: box.right - all.getBoundingClientRect().right }); }
        from += line.length + 1; }
      return found; }""")
    assert len(lines) > 6 and any(one["json"] for one in lines)
    for one in lines:
        assert one["edge"] < 40 and (one["first"][0] < one["first"][1] if one["json"] else one["first"][1] < 60), one


@pytest.mark.parametrize("language", ["en", "ar", "ur"])
def test_a_side_is_called_what_it_is(page, language):  # noqa: F811
    """The menu of a tab says right where the tab goes to the right: in Arabic Code is there, and the edge is on the left."""
    from test_console_stats_page import change, open_chat
    setting(page, language=language)
    open_chat(page)
    change(page, """(s) => { s.changes = { count: 1, files: [{ path: 'README.md', status: 'M' }] }; }""")
    page.evaluate("() => { const b = document.createElement('button'); b.dataset.action = 'changes-tab-open'; document.body.append(b); b.click(); b.remove(); }")
    right, left = {"en": ("right", "left"), "ar": ("يمين", "يسار"), "ur": ("دائیں", "بائیں")}[language]
    tab, row = page.locator('.surface-tab[data-tab-key="changes"]'), page.locator(".surface-tabs").bounding_box()
    for side in ("right", "left"):
        tab.first.click(button="right")
        item = page.locator(f'#popover [data-action="tab-side"][data-side="{side}"]')
        said = item.text_content()
        item.click()
        expect(page.locator(f'#tabs-{side} .surface-tab[data-tab-key="changes"]')).to_be_visible()
        box, middle = tab.first.bounding_box(), row["x"] + row["width"] / 2
        goes, other = (right, left) if box["x"] > middle else (left, right)
        assert goes in said and other not in said, (side, said, box, row)
    # What stands where, in words: the files of the changes and the strip of a long chat.
    words = page.evaluate("(language) => window.__fixtureTranslations[language]", language)
    begins, ends = (left, right) if language == "en" else (right, left)
    assert begins in words["changesPickFile"] and begins in words["changesOpenInTabHelp"] and ends in words["showOutlineHelp"] and ends in words["splitViewHelp"]


def test_the_numbers_of_the_lines_stand_by_them(arabic):
    """A list of sites is read from left to right, so its numbers are on the left, as beside code."""
    arabic.locator('.sidebar [data-action="settings"]').click()
    arabic.locator('#settings-nav-tabs [data-tab="bounty"]').click()
    arabic.locator("#bounty-new").click()
    numbers, field = arabic.locator(".bounty-numbers").first.bounding_box(), arabic.locator("#bounty-targets").bounding_box()
    assert abs(numbers["x"] + numbers["width"] - field["x"]) < 2


@pytest.mark.parametrize("language, side", [("en", "left"), ("ar", "right")])
def test_a_port_stands_where_the_numbers_do(page, language, side):  # noqa: F811
    setting(page, language=language)
    page.locator('.sidebar [data-action="settings"]').click()
    page.locator('#settings-nav-tabs [data-tab="proxies"]').click()
    page.locator('[data-action="proxy-add"]').click()
    port = page.locator('#settings-main input[inputmode="numeric"]')
    assert port.input_value() == "" and stands(port) == side
    port.fill("1080")
    assert stands(port) == side


def test_what_a_model_answered_keeps_the_seconds_by_their_word(arabic):
    """The name, then the time: "0.4 s" was torn apart, its number drawn to the Latin name."""
    arabic.locator('.sidebar [data-action="settings"]').click()
    arabic.locator('#settings-nav-tabs [data-tab="external"]').click()
    arabic.locator('[data-action="ext-add"][data-preset="local"]').click()
    arabic.locator('[data-ext="host"]').fill("http://127.0.0.1:8080/v1")
    arabic.locator('[data-ext="model"]').fill("qwen3")
    arabic.locator('[data-action="ext-test"]').click()
    expect(arabic.locator(".ext-result.ok")).to_be_visible()
    said = "".join(one for one in seen(arabic.locator(".ext-result.ok")) if one not in "\u200f\u2066\u2067\u2068\u2069")
    assert "\u062b 0.4 \u00b7 qwen3" in said, said


def test_a_time_with_a_latin_pm_stays_whole(page):  # noqa: F811
    """Urdu writes "08:32 PM": from one time to another the PM of the first went to the second."""
    from test_console_stats_page import change, open_chat
    from test_frontend import builtin, preload
    clean = lambda place: "".join(one for one in seen(place) if one not in "\u200f\u2066\u2067\u2068\u2069")  # noqa: E731
    page.evaluate("() => { document.documentElement.dir = 'rtl'; document.body.insertAdjacentHTML('beforeend', '<p id=\"tried\" style=\"white-space: nowrap\"></p>'); }")
    for said, shown in (("08:32 PM", "08:32 PM"), ("23/12/26، 10:04 PM", "10:04 PM ،23/12/26"), ("08:47 م", "م 08:47")):
        page.evaluate("(said) => { document.getElementById('tried').textContent = Way.time(said); }", said)
        assert clean(page.locator("#tried")) == shown
    preload(page, [builtin("turn-timeline", "steps")], settings={"language": "ur", "show_message_time": True})
    page.evaluate("""() => { const s = window.__fixture.session; s.messages.push({ id: 'timed', role: 'assistant', complete: true, at: new Date(Date.now() - 86400000 * 3).toISOString(), ended: new Date(Date.now() - 86400000 * 3 + 600000).toISOString(), elapsed: 600, blocks: [{ type: 'content', text: 'ok' }] }); }""")
    open_chat(page)
    change(page, TURN)
    said = clean(page.locator('.message[data-message="timed"] .message-time'))
    assert len(re.findall(r"\d\d:\d\d [AP]M", said)) == 2, said
    page.locator('[data-tab-key="ext:turn-timeline"] [data-action="extension-tab"]').click()
    frame = page.frame_locator('#extension-tab-content .ext-block[data-extension="turn-timeline"] iframe')
    when = frame.locator("span", has_text=re.compile("[AP]M.*–.*[AP]M")).last
    expect(when).to_be_visible()
    shown = when.evaluate(AS_SEEN)
    assert len(re.findall(r"\d\d:\d\d [AP]M", shown)) == 2, shown
