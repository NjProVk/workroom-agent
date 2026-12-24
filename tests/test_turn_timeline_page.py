"""The "Turn timeline" tab: what took the time said first, every second counted once, nothing drawn too thin to be read."""
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import builtin, page, preload  # noqa: F401,E402 (fixture)

START = "const now = window.__started ??= Date.now() / 1000;"  # a turn keeps its times when the page gets it again
# A usual turn: 95 seconds, one permission asked for inside a command, a subagent beside it.
USUAL = START + """ const t = now - 120, s = (lane, kind, a, b, label = '', more = {}) => ({ lane, kind, start: t + a, end: b === null ? null : t + b, label, ...more });
  const usual = { id: 'usual', started: t, ended: t + 95, title: 'Fix the parser', spans: [
    s('model', 'prompt', 0.2, 6, '', { cached: 41000, fresh: 1200, cause: '' }), s('model', 'think', 6, 30), s('model', 'write', 30, 33),
    s('tools', 'tool', 33, 70, 'run_command'), s('you', 'approval', 33, 40, 'Run the tests?'), s('agent:w1', 'run', 40, 80, 'Reviewer'),
    s('agent:w1', 'prompt', 41, 50), s('agent:w1', 'write', 50, 79), s('model', 'write', 80, 95)] };"""


def shown(page, script, language="ru", view="steps"):  # noqa: F811
    """The tab with these turns in it. script ends with the list of them."""
    if not page.locator('[data-tab-key="ext:turn-timeline"]').count():
        preload(page, [builtin("turn-timeline", view)])
        page.evaluate("(language) => { const f = window.__fixture; f.settings.language = language; f.send('settings', f.settings); }", language)
        page.locator('[data-action="session"][data-id="fixture-session"]').click()
        expect(page.locator('#session-topline')).to_be_visible()
    page.evaluate("() => { " + script.rsplit("RETURN", 1)[0] + " window.__fixture.session.timeline = " + script.rsplit("RETURN", 1)[1] + "; window.__fixture.emit(); }")
    page.locator('[data-tab-key="ext:turn-timeline"] [data-action="extension-tab"]').click()
    frame = page.frame_locator('#extension-tab-content .ext-block[data-extension="turn-timeline"] iframe')
    expect(frame.locator('.tl-total' if view == "steps" else '.answer strong')).to_be_visible()
    return frame


def legend(frame):
    return frame.locator('.tl-kind').evaluate_all("(rows) => rows.map((row) => [row.querySelector('span').textContent, row.querySelector('b').textContent, parseInt(row.querySelector('em').textContent.replace('<', ''))])")


def test_what_took_the_time_is_said_first_and_every_second_once(page):  # noqa: F811
    frame = shown(page, USUAL + " RETURN [usual]")
    expect(frame.locator('.tl-title')).to_have_text('Fix the parser')
    expect(frame.locator('.tl-total')).to_have_text('1 мин 35 с')
    expect(frame.locator('.tl-verdict p')).to_contain_text('Дольше всего работала модель: 48 с (50%).')
    expect(frame.locator('.tl-verdict p')).to_contain_text('Самый долгий шаг: Reviewer, 40 с.')
    # The command and the subagent went on side by side: the turn waited for the one that ended last.
    rows = legend(frame)
    assert [row[:2] for row in rows] == [['Субагенты', '40 с'], ['Размышление', '24 с'], ['Генерация', '18 с'], ['Ожидание тебя', '7 с'], ['Чтение промпта', '5,8 с']]
    assert sum(row[2] for row in rows) == 100
    expect(frame.locator('.tl-list .tl-name b')).to_have_text(['Модель', 'run_command', 'Ждали разрешения', 'Reviewer', 'Модель'])
    for line in ('97% из кэша: 41K', 'Прочитано заново: 1,2K', 'Запросов к модели: 1', 'Кэш не терялся'):
        expect(frame.locator('.tl-cache')).to_contain_text(line)
    # A subagent is a line that opens: told the same way, with the way back over it. All of it by keyboard too.
    frame.locator('.tl-list .tl-row').first.focus()
    for _ in range(3):
        page.keyboard.press('ArrowDown')
    expect(frame.locator('.tl-row:focus')).to_contain_text('Reviewer')
    page.keyboard.press('Enter')
    expect(frame.locator('.tl-crumbs')).to_have_text('Весь ход›Reviewer')
    expect(frame.locator('.tl-list .tl-name b')).to_have_text(['Чтение промпта', 'Генерация'])
    page.keyboard.press('Escape')
    expect(frame.locator('.tl-list .tl-row')).to_have_count(5)
    frame.locator('[data-order="long"]').click()
    expect(frame.locator('.tl-list .tl-name b').first).to_have_text('Reviewer')


OLD = START + """ const t = now - 2000, spans = [];
  for (let n = 0; n < 120; n++) { const a = t + 400 + n * 5;  // each request was written down twice, once as if reading had taken all of it
    spans.push({ lane: 'model', kind: 'prompt', start: a, end: a + 3.5, label: '', cause: 'history' }, { lane: 'model', kind: 'prompt', start: a, end: a + 1, label: '', cached: 1000, fresh: 10 },
      { lane: 'model', kind: 'think', start: a + 1, end: a + 2.5, label: '' }, { lane: 'model', kind: 'write', start: a + 2.5, end: a + 3.5, label: '' }, { lane: 'tools', kind: 'tool', start: a + 3.5, end: a + 5, label: 'grep' }); }
  const old = { id: 'old', started: t, ended: t + 1000, title: 'A long one', spans };"""


def test_a_long_turn_of_an_earlier_version_is_read_right_and_never_a_bar_code(page):  # noqa: F811
    frame = shown(page, OLD + " RETURN [old]")
    expect(frame.locator('.tl-verdict p')).to_contain_text('Первые 6 мин 40 с не записаны')
    expect(frame.locator('.tl-list .tl-row').first).to_contain_text('Не записано')
    for line in ('Запросов к модели: 120', 'В записанной части кэш не терялся'):
        expect(frame.locator('.tl-cache')).to_contain_text(line)
    assert {row[0]: row[1] for row in legend(frame)} == {'Не записано': '6 мин 40 с', 'Размышление': '3 мин', 'Инструменты': '3 мин', 'Чтение промпта': '2 мин', 'Генерация': '2 мин'}
    # Four hundred and eighty steps of a second or so are a screen of lines, whatever is opened, down to the steps themselves.
    group = frame.locator('.tl-list .opens')
    expect(group.first).to_contain_text('grep ×')
    depth = 0
    while group.count():
        assert frame.locator('.tl-list .tl-row').count() <= 14
        group.first.click()
        depth += 1
        expect(frame.locator('.tl-crumbs button')).to_have_count(depth)
        assert depth < 6
    expect(frame.locator('.tl-list .tl-name b.code').first).to_have_text('grep')
    frame.locator('.tl-crumbs button').first.click()
    expect(frame.locator('.tl-crumbs')).to_have_count(0)


def test_a_long_wait_and_a_refusal_are_named(page):  # noqa: F811
    frame = shown(page, START + """ const t = now - 9000, s = (lane, kind, a, b, label = '') => ({ lane, kind, start: t + a, end: t + b, label });
      const waits = { id: 'waits', started: t, ended: t + 6060, title: 'Release it', spans: [s('model', 'prompt', 0, 4), s('model', 'write', 4, 20), s('tools', 'tool', 20, 6030, 'run_command'),
        s('you', 'approval', 20, 6020, 'run_command'), s('model', 'prompt', 6030, 6035), s('model', 'write', 6035, 6060)] };
      const refused = { id: 'refused', started: t + 7000, ended: t + 7060, title: 'Update it', spans: [s('model', 'retry', 7000, 7000.5, '429'), { ...s('model', 'retry', 7000.6, 7005, '429'), pause: true }, s('model', 'retry', 7005, 7005.4, '429'),
        { ...s('model', 'retry', 7005.5, 7045, '429'), pause: true }, s('model', 'prompt', 7045, 7050), s('model', 'write', 7050, 7060)] }; RETURN [waits, refused]""")
    expect(frame.locator('.tl-verdict p')).to_contain_text('Дольше всего ждали сервер: 45 с (75%).')
    expect(frame.locator('.tl-list .tl-row').first).to_contain_text('Сервер отказал (429), пауза')
    expect(frame.locator('.tl-list .tl-row').first).to_contain_text('попыток: 2')  # a refusal and the pause after it are one try
    frame.locator('.tl-turn', has_text='Release it').click()
    expect(frame.locator('.tl-verdict p')).to_contain_text('Дольше всего агент ждал тебя: 1 ч 40 мин (99%).')
    expect(frame.locator('.tl-verdict p')).to_contain_text('Без этого ход занял бы 1 мин.')


def test_a_turn_that_runs_moves_on_and_nothing_else_does(page):  # noqa: F811
    live = USUAL + """ const live = (extra) => ({ ...usual, id: 'live', title: 'Going on', started: t + 1, ended: null, spans: [...usual.spans, s('tools', 'tool', 96, null, 'web_fetch'), ...extra] });"""
    frame = shown(page, live + " RETURN [usual, live([])]")
    expect(frame.locator('.tl-live')).to_have_text('Идёт')
    expect(frame.locator('.tl-verdict p')).to_contain_text('Сейчас: web_fetch, ')
    frame.locator('.tl-list .tl-row').first.focus()
    page.keyboard.press('ArrowDown')
    chosen = frame.locator('.tl-row:focus')
    expect(chosen).to_contain_text('run_command')
    page.wait_for_timeout(1300)
    page.evaluate("() => { " + live + " window.__fixture.session.timeline = [usual, live([s('tools', 'tool', 97, null, 'grep')])]; window.__fixture.emit(); }")
    expect(frame.locator('.tl-verdict p')).to_contain_text('Сейчас: grep')
    expect(chosen).to_contain_text('run_command')
    # Behind another tab it draws nothing; shown again, it is up to date.
    page.locator('#code-tab').click()
    page.wait_for_timeout(300)
    inner = next(one for one in page.frames if one.url.endswith('extension.html'))
    told = "document.querySelector('.tl-total').textContent"
    before = inner.evaluate(told)
    page.wait_for_timeout(2200)
    assert inner.evaluate(told) == before
    page.locator('[data-tab-key="ext:turn-timeline"] [data-action="extension-tab"]').click()
    expect(frame.locator('.tl-total')).not_to_have_text(before)


@pytest.mark.parametrize("language, width, size", [("ar", 1500, 15), ("en", 620, 21)])
def test_it_fits_a_narrow_window_and_large_letters(page, language, width, size):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 900})
    frame = shown(page, USUAL + OLD.replace(START, "").replace("const t =", "const t0 =").replace("t + 400", "t0 + 400").replace("started: t, ended: t + 1000", "started: t0, ended: t0 + 1000") + " RETURN [old, usual]", language)
    page.evaluate("(size) => { const f = window.__fixture; f.settings.font_size = size; f.send('settings', f.settings); }", size)
    page.wait_for_timeout(400)
    inner = next(one for one in page.frames if one.url.endswith('extension.html'))
    assert inner.evaluate("[document.documentElement.dir, document.documentElement.scrollWidth <= document.documentElement.clientWidth]") == ["rtl" if language == "ar" else "ltr", True]
    if language == "en":
        expect(frame.locator('.tl-verdict p')).to_contain_text('The longest part went to the model: 48 s (50%).')
        frame.locator('.tl-turns-toggle').click()  # in a narrow window the turns open from a button
        frame.locator('.tl-turn', has_text='A long one').click()
        expect(frame.locator('.tl-title')).to_have_text('A long one')


LOSSES = START + """ const t = now - 400, call = (n, more, lane = 'model') => [{ lane, kind: 'prompt', start: t + n * 20, end: t + n * 20 + 5, label: '', ...more }, { lane, kind: 'write', start: t + n * 20 + 5, end: t + n * 20 + 19, label: '' }];
  const losses = { id: 'losses', started: t, ended: t + 140, title: 'Where the cache went', spans: [{ lane: 'model', kind: 'prompt', start: t, end: t, label: '', cached: 0, fresh: 10, cause: 'first' }, ...call(0.1, { cached: 0, fresh: 30000, cause: 'first' }), ...call(1, { cached: 29500, fresh: 9000, cause: '' }),  // a long new answer of a tool is no loss
    ...call(2, { cached: 0, fresh: 40000, cause: '' }), ...call(3, { cached: 39000, fresh: 1500, cause: 'history' }), ...call(4, { cached: 8000, fresh: 33500, cause: 'system' }), ...call(5, { cached: 41000, fresh: 900, cause: '' }),
    ...call(5.5, { cached: 100, fresh: 12000, cause: 'first' }, 'agent:w1')] };"""


@pytest.mark.parametrize("view, panel, line", [("steps", ".tl-cache", ".tl-cache li"), ("lanes", ".panel:has(.verdict)", ".row.lost")])
def test_a_lost_cache_is_told_the_same_in_both_views(page, view, panel, line):  # noqa: F811
    """Lost is what the server had a call before and read again: twice here, once with nothing changed in the prompt."""
    frame = shown(page, LOSSES + " RETURN [losses]", view=view)
    expect(frame.locator(panel)).to_contain_text('Потерь кэша: 2')
    told = frame.locator(line).all_inner_texts()
    assert any('Сервер потерял кэш' in row and '38,5K токенов' in row for row in told), told
    assert any('Изменился системный промпт' in row and '32,5K токенов' in row for row in told), told
    # Nor does a request that took no time go missing in one of them.
    expect(frame.locator('.tl-facts' if view == "steps" else '.panel tbody tr').first).to_contain_text('Запросов к модели: 7' if view == "steps" else 'Агент7')


FOLDED = START + """ const t = now - 4000, s = (lane, kind, a, b, more = {}) => ({ lane, kind, start: t + a, end: t + b, label: '', ...more });
  const pack = (a, more) => s('model', 'steps', a, a + 900, { sums: { prompt: 300, write: 500 }, steps: 80, calls: 40, cached: 900000, fresh: 50000, failed: 0, ...more });
  const folded = { id: 'folded', started: t, ended: t + 2000, title: 'A long way', spans: [pack(0, { losses: 2, again: 61000, causes: { '': 40000, system: 21000 } }), pack(900, { losses: 0, again: 0, causes: {} }),
    s('model', 'prompt', 1800, 1810, { cached: 60000, fresh: 300, cause: '', again: 0 }), s('model', 'write', 1810, 2000)] };
  const before = { id: 'before', started: t + 2100, ended: t + 4000, title: 'Kept before', spans: [pack(2100, {}), s('model', 'prompt', 3000, 3010, { cached: 900, fresh: 30000, cause: '' }), s('model', 'write', 3010, 4000)] };"""


@pytest.mark.parametrize("view, panel, line", [("steps", ".tl-cache", ".tl-cache li"), ("lanes", ".panel:has(.verdict)", ".row.lost")])
def test_losses_folded_with_their_steps_are_told_and_unknown_ones_not_denied(page, view, panel, line):  # noqa: F811
    frame = shown(page, FOLDED + " RETURN [folded]", view=view)
    expect(frame.locator(panel)).to_contain_text('Потерь кэша: 2')
    expect(frame.locator(line)).to_have_count(1)
    for text in ('Сервер потерял кэш', 'Изменился системный промпт', '61K токенов'):
        expect(frame.locator(line)).to_contain_text(text)
    # Folded by an earlier version, a loss may be among them; and a long first message is not taken for one.
    shown(page, FOLDED + " RETURN [before]", view=view)
    expect(frame.locator(panel)).to_contain_text('В записанной части кэш не терялся')


@pytest.mark.parametrize("view, panel, line", [("steps", ".tl-cache", ".tl-cache li"), ("lanes", ".panel:has(.verdict)", ".row.lost")])
def test_a_long_message_is_no_loss_and_a_subagents_loss_is_one(page, view, panel, line):  # noqa: F811
    turns = START + """ const t = now - 400, s = (lane, kind, a, b, more = {}) => ({ lane, kind, start: t + a, end: t + b, label: '', ...more });
      const pasted = { id: 'pasted', started: t, ended: t + 60, title: 'A document', spans: [s('model', 'prompt', 0, 30, { cached: 1100, fresh: 30000, cause: '' }), s('model', 'write', 30, 60)] };
      const helped = { id: 'helped', started: t + 100, ended: t + 200, title: 'With help', spans: [s('model', 'prompt', 100, 110, { cached: 40000, fresh: 300, cause: '', again: 0 }), s('model', 'write', 110, 120), { ...s('agent:w1', 'run', 120, 180), label: 'Reviewer' },
        s('agent:w1', 'prompt', 120, 140, { cached: 0, fresh: 25000, cause: '', again: 24000 }), s('agent:w1', 'write', 140, 180), s('model', 'prompt', 180, 185, { cached: 40300, fresh: 900, cause: '', again: 0 }), s('model', 'write', 185, 200)] };"""
    frame = shown(page, turns + " RETURN [pasted]", view=view)
    expect(frame.locator(panel)).to_contain_text('Кэш не терялся')
    shown(page, turns + " RETURN [helped]", view=view)
    expect(frame.locator(panel)).to_contain_text('Потерь кэша: 1')
    for text in ('Сервер потерял кэш', 'Reviewer', '24K токенов'):
        expect(frame.locator(line)).to_contain_text(text)


def test_a_stretch_where_nothing_ran_can_be_left(page):  # noqa: F811
    frame = shown(page, START + """ const t = now - 100, s = (lane, kind, a, b, label = '') => ({ lane, kind, start: t + a, end: t + b, label });
      const gap = { id: 'gap', started: t, ended: t + 60, title: 'With a gap', spans: [s('model', 'prompt', 0, 5), s('model', 'write', 5, 10), s('tools', 'tool', 45, 55, 'grep'), s('model', 'write', 55, 60)] }; RETURN [gap]""")
    rows = frame.locator('.tl-list .tl-row')
    expect(rows).to_have_count(4)

    def drag():
        plot = rows.first.locator('.tl-plot').bounding_box()
        page.mouse.move(plot["x"] + plot["width"] * .3, plot["y"] + 5)
        page.mouse.down()
        page.mouse.move(plot["x"] + plot["width"] * .55, plot["y"] + 5, steps=4)
        page.mouse.up()
        expect(frame.locator('.tl-crumbs button')).to_have_count(1)
        expect(frame.locator('[data-do="zoom"]')).to_have_count(2)
    drag()
    page.keyboard.press('Escape')
    expect(rows).to_have_count(4)
    drag()
    frame.locator('.tl-crumbs button').click()
    expect(rows).to_have_count(4)


def test_an_agent_opened_while_it_worked_ends_with_its_own_work(page):  # noqa: F811
    live = START + """ const t = now - 100, s = (lane, kind, a, b, label = '') => ({ lane, kind, start: t + a, end: b === null ? null : t + b, label });
      const work = (end) => [s('model', 'prompt', 0, 5), s('model', 'write', 5, 10), s('tools', 'tool', 10, end, 'delegate_task'), s('agent:a', 'run', 10, end, 'Reviewer'), s('agent:a', 'prompt', 10, 20), s('agent:a', 'think', 20, end)];"""
    frame = shown(page, live + " RETURN [{ id: 'live', started: t, ended: null, title: 'Live', spans: work(null) }]")
    frame.locator('.tl-row.opens', has_text='Reviewer').click()
    expect(frame.locator('.tl-crumbs')).to_contain_text('Reviewer')
    shown(page, live + " RETURN [{ id: 'live', started: t, ended: t + 100, title: 'Live', spans: [...work(40), s('model', 'write', 40, 100)] }]")
    expect(frame.locator('.tl-crumbs')).to_contain_text('Reviewer')
    expect(frame.locator('.tl-kind b').first).to_have_text('20 с')
    assert legend(frame) == [['Размышление', '20 с', 67], ['Чтение промпта', '10 с', 33]]


LATE = START + """ const t = now - 400, s = (lane, kind, a, b, label = '', more = {}) => ({ lane, kind, start: t + a, end: b === null ? null : t + b, label, ...more });
  const asked = { id: 'asked', started: t, ended: t + 20, title: 'Check it', spans: [s('model', 'prompt', 0, 5), s('model', 'write', 5, 20), s('agent:w1', 'run', 6, 20, 'Reviewer'), s('agent:w1', 'prompt', 6, 20)],
    after: { 'agent:w1': { label: 'Reviewer', until: t + 60 } } };
  const quick = { id: 'quick', started: t + 30, ended: t + 40, title: 'What time is it', spans: [s('model', 'prompt', 30, 32), s('model', 'write', 32, 40), s('agent:w1', 'prompt', 55, 57), s('agent:w1', 'write', 57, 60)] };"""  # as an earlier version kept it


@pytest.mark.parametrize("view, title, tab", [("steps", ".tl-title", ".tl-turn"), ("lanes", "h1", ".turn")])
def test_a_subagent_that_worked_on_after_the_answer_breaks_nothing_and_is_told(page, view, title, tab):  # noqa: F811
    frame = shown(page, LATE + " RETURN [asked, quick]", view=view)
    expect(frame.locator(title)).to_have_text('What time is it')
    expect(frame.locator('main')).to_contain_text('После ответа ещё работали: Субагент w1 (20 с).')
    frame.locator(tab, has_text='Check it').click()
    expect(frame.locator('main')).to_contain_text('После ответа ещё работали: Reviewer (40 с).')
    expect(page.locator('.ext-error:visible')).to_have_count(0)


@pytest.mark.parametrize("view", ["steps", "lanes"])
def test_a_cache_lost_after_refusals_is_put_down_to_them(page, view):  # noqa: F811
    script = START + """ const t = now - 60, s = (kind, a, b, more = {}) => ({ lane: 'model', kind, start: t + a, end: t + b, label: '', ...more });
      const turn = (id, cloud, refused) => ({ id, started: t, ended: t + 50, title: id, cloud, spans: [s('prompt', 0, 2, { cached: 0, fresh: 40000, cause: 'first' }), s('write', 2, 5),
        ...(refused ? [s('retry', 6, 9, { label: '429' })] : []), s('prompt', 10, 14, { cached: 0, fresh: 41000, cause: '' }), s('write', 14, 50)] }); RETURN [%s]"""
    for turn, words in (("turn('refused', true, true)", "После отказов сервера"), ("turn('cloud', true, false)", "Облако не нашло кэш"), ("turn('own', false, false)", "Сервер потерял кэш: другой чат")):
        expect(shown(page, script % turn, view=view).locator("main")).to_contain_text(words)


@pytest.mark.parametrize("view", ["steps", "lanes"])
def test_the_wait_for_the_engine_is_told_beside_the_turns_own_time(page, view):  # noqa: F811
    """The answer in the chat counts from the sent message, so the two differed by the engine's start and nothing said why."""
    frame = shown(page, USUAL + " RETURN [{ ...usual, asked: t - 16 }]", view=view)
    expect(frame.locator('main')).to_contain_text('До хода прошло ещё 16 с: движок запускался и готовился.')
    shown(page, USUAL + " RETURN [{ ...usual, id: 'at-once', asked: t - 0.4 }]", view=view)
    expect(frame.locator('main')).to_contain_text('Fix the parser')
    expect(frame.locator('main')).not_to_contain_text('До хода прошло')


@pytest.mark.parametrize("view, title, tab", [("steps", ".tl-title", ".tl-turn"), ("lanes", "h1", ".turn")])
def test_a_record_that_makes_no_sense_costs_its_own_turn_only(page, view, title, tab):  # noqa: F811
    """Whatever is in one turn, the others open and the page stays."""
    bad = USUAL + """ const odd = (id, spans, more = {}) => ({ id, started: t + 100, ended: t + 110, title: 'Odd ' + id, spans, ...more });
      const all = [odd('a', [null, 7, { lane: 'model', kind: 'prompt', start: 'soon', end: 3 }]), odd('b', [{ kind: 'tool', start: t + 101, end: t + 103 }]), odd('c', [{ lane: 'agent:x', kind: 'steps', start: t + 101, end: t + 103, sums: 7, causes: 3, losses: 1 }]),
        odd('d', 'nothing'), odd('e', [s('model', 'prompt', 101, 104)], { after: { 'agent:x': null } }), odd('f', [s('model', 'prompt', 101, 104)], { ended: t - 50 })];"""
    frame = shown(page, bad + " RETURN [usual, ...all]", view=view)
    for name in "abcdef":
        frame.locator(tab, has_text='Odd ' + name).click()
        expect(frame.locator(title)).to_have_text('Odd ' + name)
    frame.locator(tab, has_text='Fix the parser').click()
    expect(frame.locator('.tl-total' if view == "steps" else '.answer strong')).to_have_text('1 мин 35 с')
    expect(page.locator('.ext-error:visible')).to_have_count(0)


@pytest.mark.parametrize("view", ["steps", "lanes"])
def test_what_goes_on_now_is_said_as_it_is(page, view):  # noqa: F811
    now = START + """ const t = now - 60, s = (lane, kind, a, b, label = '') => ({ lane, kind, start: t + a, end: b === null ? null : t + b, label });
      const thinks = { id: 'thinks', started: t, ended: null, title: 'It thinks', spans: [s('model', 'prompt', 0, 5), s('model', 'think', 5, null)] };
      const waits = { id: 'waits', started: t, ended: null, title: 'It waits', spans: [s('model', 'prompt', 0, 5), s('model', 'write', 5, 10), s('tools', 'tool', 10, null, 'run_command'), s('you', 'approval', 10, null, 'run_command')] };"""
    frame = shown(page, now + " RETURN [thinks]", view=view)
    expect(frame.locator('main')).to_contain_text('Сейчас: Размышление')
    expect(frame.locator('main')).to_contain_text('Дольше всего модель размышляла')
    expect(frame.locator('main')).not_to_contain_text('Между шагами')
    shown(page, now + " RETURN [waits]", view=view)
    expect(frame.locator('main')).to_contain_text('Сейчас: Ожидание тебя')
    expect(frame.locator('main')).to_contain_text('Дольше всего агент ждал тебя')


@pytest.mark.parametrize("view", ["steps", "lanes"])
def test_the_words_follow_the_language(page, view):  # noqa: F811
    frame = shown(page, USUAL + " RETURN [usual]", view=view)
    page.evaluate("() => { const f = window.__fixture; f.settings.language = 'en'; f.send('settings', f.settings); }")
    expect(frame.locator('h1')).to_have_text('Fix the parser')
    expect(frame.locator('html')).to_have_attribute('lang', 'en')
    page.wait_for_timeout(300)
    left = frame.locator('body').evaluate("""(body) => [body.innerText, ...[...body.querySelectorAll('*')].flatMap((one) => [...one.attributes].filter(({ name }) => /^(aria-|title)/.test(name)).map(({ value }) => value))].filter((line) => /[а-яё]/i.test(line))""")
    assert left == []


def test_a_drag_the_browser_took_away_does_not_stop_the_picture(page):  # noqa: F811
    live = START + " const live = (title) => ({ id: 'live', started: now - 60, ended: null, title, spans: [{ lane: 'model', kind: 'prompt', start: now - 60, end: null, label: '' }] });"
    frame = shown(page, live + " RETURN [live('One')]")
    for number, end in enumerate(("pointercancel", "lostpointercapture", "pointermove")):
        frame.locator('.tl-list .tl-plot').first.evaluate("""(plot, end) => { const box = plot.getBoundingClientRect(), tell = (type, x, buttons) => plot.dispatchEvent(new PointerEvent(type, { bubbles: true, pointerType: 'pen', clientX: box.left + x, clientY: box.top + 4, buttons }));
          tell('pointerdown', 20, 1); tell('pointermove', 60, 1); tell(end, 60, 0); }""", end)
        page.evaluate("() => { " + live + f" window.__fixture.session.timeline = [live('Told {number}')]; window.__fixture.emit(); }}")
        expect(frame.locator('.tl-title')).to_have_text(f'Told {number}')
        expect(frame.locator('.tl-mark')).to_be_hidden()
        page.mouse.up()


@pytest.mark.parametrize("view, shares", [("steps", ".tl-legend"), ("lanes", ".legend")])
def test_a_subagent_at_work_since_a_turn_before_is_not_waited_for(page, view, shares):  # noqa: F811
    frame = shown(page, START + """ const t = now - 60, s = (lane, kind, a, b, label = '', more = {}) => ({ lane, kind, start: t + a, end: t + b, label, ...more });
      const quick = { id: 'quick', started: t, ended: t + 20, title: 'What time is it', spans: [s('agent:w1', 'run', 0, 20, 'Reviewer', { carried: true }), s('model', 'prompt', 0, 8), s('model', 'write', 8, 12)] }; RETURN [quick]""", view=view)
    expect(frame.locator('main')).to_contain_text('Reviewer')
    expect(frame.locator(shares)).to_contain_text('8 с')
    expect(frame.locator(shares)).not_to_contain_text('Субагенты')


def test_another_view_is_picked_in_settings_and_seen_at_once(page):  # noqa: F811
    frame = shown(page, USUAL + " RETURN [usual]")
    page.locator('[data-action="settings"]').first.click()
    page.locator('[data-action="settings-tab"][data-tab="extensions"]').click()
    views = page.locator('.ext-row', has_text='Хронология хода').get_by_role('radio')
    expect(views).to_have_count(2)
    expect(page.get_by_role('radio', name='Простой')).to_be_checked()
    page.get_by_role('radio', name='Подробный').check()
    page.evaluate("(view) => sessionStorage.setItem('fixtureExtensions', JSON.stringify(view))", {"extensions": [builtin("turn-timeline", "lanes")], "examples": [], "folder": "F:/x"})
    page.locator('#save-settings').click()
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'save_settings')")
    assert page.evaluate("window.__fixture.calls.filter((call) => call.method === 'save_settings').at(-1).args.extension_views") == {"turn-timeline": "lanes"}
    if page.locator('.settings-modal').count():
        page.keyboard.press('Escape')
    expect(frame.locator('.answer strong')).to_have_text('1 мин 35 с')
    expect(frame.locator('.lane .name b')).to_have_text(['Агент', 'Reviewer'])


def test_no_letter_of_it_is_too_small():
    from test_frontend import ROOT
    folder = ROOT / "sim_gui" / "builtin_extensions" / "turn-timeline"
    css = "".join(path.read_text(encoding="utf-8") for path in folder.glob("*.css"))
    assert min(float(size) for size in re.findall(r"font(?:-size)?: [^;]*?([\d.]+)px", css)) >= 11
