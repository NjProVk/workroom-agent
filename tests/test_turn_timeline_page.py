"""The "Turn timeline" tab: what took the time said first, every second counted once, nothing drawn too thin to be read."""
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import builtin, page, preload  # noqa: F401,E402 (fixture)

START = "const now = Date.now() / 1000;"
# A usual turn: 95 seconds, one permission asked for inside a command, a subagent beside it.
USUAL = START + """ const t = now - 120, s = (lane, kind, a, b, label = '', more = {}) => ({ lane, kind, start: t + a, end: b === null ? null : t + b, label, ...more });
  const usual = { id: 'usual', started: t, ended: t + 95, title: 'Fix the parser', spans: [
    s('model', 'prompt', 0.2, 6, '', { cached: 41000, fresh: 1200, cause: '' }), s('model', 'think', 6, 30), s('model', 'write', 30, 33),
    s('tools', 'tool', 33, 70, 'run_command'), s('you', 'approval', 33, 40, 'Run the tests?'), s('agent:w1', 'run', 40, 80, 'Reviewer'),
    s('agent:w1', 'prompt', 41, 50), s('agent:w1', 'write', 50, 79), s('model', 'write', 80, 95)] };"""


def shown(page, script, language="ru"):  # noqa: F811
    """The tab with these turns in it. script ends with the list of them."""
    if not page.locator('[data-tab-key="ext:turn-timeline"]').count():
        preload(page, [builtin("turn-timeline")])
        page.evaluate("(language) => { const f = window.__fixture; f.settings.language = language; f.send('settings', f.settings); }", language)
        page.locator('[data-action="session"][data-id="fixture-session"]').click()
        expect(page.locator('#session-topline')).to_be_visible()
    page.evaluate("() => { " + script.rsplit("RETURN", 1)[0] + " window.__fixture.session.timeline = " + script.rsplit("RETURN", 1)[1] + "; window.__fixture.emit(); }")
    page.locator('[data-tab-key="ext:turn-timeline"] [data-action="extension-tab"]').click()
    frame = page.frame_locator('#extension-tab-content .ext-block[data-extension="turn-timeline"] iframe')
    expect(frame.locator('.answer strong')).to_be_visible()
    return frame


def widths(frame):
    """What is drawn on the strips, by its width."""
    return frame.locator('.lanes').evaluate("(box) => [...box.querySelectorAll('.bar, .heap')].map((one) => one.getBoundingClientRect().width)")


def test_what_took_the_time_is_said_first(page):  # noqa: F811
    frame = shown(page, USUAL + " RETURN [usual]")
    expect(frame.locator('h1')).to_have_text('Fix the parser')
    expect(frame.locator('.answer strong')).to_have_text('1 мин 35 с')
    # The command took 37 seconds, seven of them it waited for the user.
    expect(frame.locator('.answer p')).to_contain_text('Дольше всего работали инструменты: 30 с. Самый долгий шаг: run_command, 30 с.')
    # Every second once, whatever went on beside it: the shares make a hundred.
    legend = frame.locator('.legend li').evaluate_all("(rows) => rows.map((row) => [row.querySelector('.legend-name').textContent, row.querySelector('b').textContent, parseInt(row.querySelector('small').textContent.replace('<', ''))])")
    assert [row[:2] for row in legend] == [['Чтение промпта', '5,8 с'], ['Размышление', '24 с'], ['Генерация', '18 с'], ['Инструменты', '30 с'], ['Субагенты', '10 с'], ['Ожидание тебя', '7 с']]
    assert sum(row[2] for row in legend) == 100
    expect(frame.locator('.lane .name b')).to_have_text(['Агент', 'Reviewer'])
    expect(frame.locator('.cache-line')).to_contain_text('из кэша: 41K')
    expect(frame.locator('.cache-line')).to_contain_text('прочитано заново: 1,2K')
    # A step of the list is shown on the strip, with what is known of it; the keyboard goes on from there.
    frame.locator('.row', has_text='Размышление').first.click()
    expect(frame.locator('.step')).to_contain_text('начало 0:06')
    expect(frame.locator('.chosen')).to_have_count(1)
    frame.locator('.plot').focus()
    page.keyboard.press('ArrowRight')
    expect(frame.locator('.step b')).to_have_text('Генерация')
    page.keyboard.press('ArrowDown')
    expect(frame.locator('.step')).to_contain_text('Reviewer')
    page.keyboard.press('Escape')
    expect(frame.locator('.chosen')).to_have_count(0)


OLD = START + """ const t = now - 2000, spans = [];
  for (let n = 0; n < 120; n++) { const a = t + 400 + n * 5;  // each request was written down twice, once as if reading had taken all of it
    spans.push({ lane: 'model', kind: 'prompt', start: a, end: a + 3.5, label: '', cause: 'history' }, { lane: 'model', kind: 'prompt', start: a, end: a + 1, label: '', cached: 1000, fresh: 10 },
      { lane: 'model', kind: 'think', start: a + 1, end: a + 2.5, label: '' }, { lane: 'model', kind: 'write', start: a + 2.5, end: a + 3.5, label: '' }, { lane: 'tools', kind: 'tool', start: a + 3.5, end: a + 5, label: 'grep' }); }
  const old = { id: 'old', started: t, ended: t + 1000, title: 'A long one', spans };"""


def test_a_long_turn_of_an_earlier_version_is_read_right_and_never_a_bar_code(page):  # noqa: F811
    frame = shown(page, OLD + " RETURN [old]")
    expect(frame.locator('.head .note')).to_contain_text('Первые 6 мин 40 с не записаны')
    expect(frame.locator('.panel', has_text='Кэш сервера')).to_contain_text('Запросов к модели: 120')
    legend = dict(frame.locator('.legend li').evaluate_all("(rows) => rows.map((row) => [row.querySelector('.legend-name').textContent, row.querySelector('b').textContent])"))
    assert legend == {'Чтение промпта': '2 мин', 'Размышление': '3 мин', 'Генерация': '2 мин', 'Инструменты': '3 мин', 'Не записано': '6 мин 40 с'}
    # Four hundred and eighty steps of a second or so: heaped, and at every nearness wide enough to be told apart.
    seen = widths(frame)
    assert seen and len(seen) < 40 and min(seen) > 20
    heap = frame.locator('.heap').first
    for _ in range(6):
        if not heap.count():
            break
        heap.click(position={"x": heap.bounding_box()["width"] / 2, "y": 12})
        page.wait_for_timeout(120)
        seen = widths(frame)
        assert sum(seen) / len(seen) > 20, seen
    expect(frame.locator('.bar span', has_text='grep').first).to_be_visible()  # near enough, each step is a bar with its name
    expect(frame.locator('.slider')).to_be_visible()
    frame.locator('[data-key="all"]').click()
    expect(frame.locator('.slider')).to_be_hidden()


def test_a_long_wait_leaves_room_for_the_rest(page):  # noqa: F811
    frame = shown(page, START + """ const t = now - 7000, s = (lane, kind, a, b, label = '') => ({ lane, kind, start: t + a, end: t + b, label });
      const waits = { id: 'waits', started: t, ended: t + 6060, title: 'Release it', spans: [s('model', 'prompt', 0, 4), s('model', 'write', 4, 20), s('tools', 'tool', 20, 6030, 'run_command'),
        s('you', 'approval', 20, 6020, 'run_command'), s('model', 'prompt', 6030, 6035), s('model', 'write', 6035, 6060)] }; RETURN [waits]""")
    expect(frame.locator('.answer p')).to_contain_text('Дольше всего агент ждал тебя: 1 ч 40 мин. Без этого ход занял бы 1 мин.')
    expect(frame.locator('.folded.you')).to_contain_text('1 ч 40 мин')
    writing = frame.locator('.bar.r-write').first
    assert writing.bounding_box()["width"] > 60
    frame.locator('[data-key="fold"]').click()
    expect(frame.locator('.folded')).to_have_count(0)


def test_a_turn_that_runs_moves_on_and_nothing_else_does(page):  # noqa: F811
    live = USUAL + """ const live = (extra) => ({ ...usual, id: 'live', title: 'Going on', started: t + 1, ended: null, spans: [...usual.spans, s('tools', 'tool', 96, null, 'web_fetch'), ...extra] });"""
    frame = shown(page, live + " RETURN [usual, live([])]")
    expect(frame.locator('.when .live')).to_contain_text('Сейчас: web_fetch')
    frame.locator('.row', has_text='Размышление').first.click()
    chosen = frame.locator('.row[aria-current]')
    expect(chosen).to_be_focused()
    page.wait_for_timeout(1300)
    page.evaluate("() => { " + live + " window.__fixture.session.timeline = [usual, live([s('tools', 'tool', 97, null, 'grep')])]; window.__fixture.emit(); }")
    expect(frame.locator('.when .live')).to_contain_text('grep')
    expect(chosen).to_be_focused()
    expect(frame.locator('.chosen')).to_have_count(1)
    # Behind another tab it draws nothing; shown again, it is up to date.
    before = frame.locator('.answer strong').inner_text()
    page.locator('#code-tab').click()
    page.wait_for_timeout(1500)
    inner = next(one for one in page.frames if one.url.endswith('extension.html'))
    assert inner.evaluate("document.querySelector('.answer strong').textContent") == before
    page.locator('[data-tab-key="ext:turn-timeline"] [data-action="extension-tab"]').click()
    expect(frame.locator('.answer strong')).not_to_have_text(before)


@pytest.mark.parametrize("language, width, size", [("ar", 1500, 15), ("en", 620, 21)])
def test_it_fits_the_other_way_round_and_a_narrow_window(page, language, width, size):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 900})
    frame = shown(page, USUAL + OLD.replace(START, "").replace("const t =", "const t0 =").replace("t + 400", "t0 + 400").replace("started: t, ended: t + 1000", "started: t0, ended: t0 + 1000") + " RETURN [old, usual]", language)
    page.evaluate("(size) => { const f = window.__fixture; f.settings.font_size = size; f.send('settings', f.settings); }", size)
    page.wait_for_timeout(400)
    inner = next(one for one in page.frames if one.url.endswith('extension.html'))
    assert inner.evaluate("[document.documentElement.dir, document.documentElement.scrollWidth <= document.documentElement.clientWidth]") == ["rtl" if language == "ar" else "ltr", True]
    if language == "en":
        expect(frame.locator('.answer p')).to_contain_text('Most of the time went on tools: 30 s. The longest step: run_command, 30 s.')
        frame.locator('.turns-now').click()  # in a narrow window the turns open from a button
        frame.locator('.turn', has_text='A long one').click()
        expect(frame.locator('h1')).to_have_text('A long one')


def test_no_letter_of_it_is_too_small():
    from test_frontend import ROOT
    css = (ROOT / "sim_gui" / "builtin_extensions" / "turn-timeline" / "block.css").read_text(encoding="utf-8")
    assert min(float(size) for size in re.findall(r"font(?:-size)?: [^;]*?([\d.]+)px", css)) >= 11
