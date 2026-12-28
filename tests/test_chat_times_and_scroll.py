"""The chat's scrolling in the reader's hand, long tool lists folded from anywhere in them, the time of
each call and answer, and a subagent's task that stays where it was scrolled to."""
import re
import time

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import AT_END, MORE_TEXT, page  # noqa: F401,E402 (fixture)

TOP = "() => document.querySelector('#conversation-scroll').scrollTop"


def running_chat(page, tools=40, result="line\\n"):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("""([tools, result]) => {
      const session = window.__fixture.session, message = session.messages.at(-1);
      session.status = 'running';
      message.complete = false;
      message.blocks = [{type: 'content', text: 'Text. '.repeat(1200)}, ...Array.from({length: tools}, (_, i) => ({type: 'tool', name: 'read_file',
        args: {path: 'f' + i}, state: 'done', result: result.repeat(60), started: 1765900000 + i * 3, ended: 1765900002 + i * 3}))];
      window.__fixture.emit();
    }""", [tools, result])
    page.wait_for_function(AT_END)


def grow(page, times=3):  # noqa: F811
    for _ in range(times):
        page.evaluate(MORE_TEXT)
        page.wait_for_timeout(120)


def test_the_middle_button_scrolls_up_and_the_chat_stays_there(page):  # noqa: F811
    running_chat(page)
    page.mouse.move(700, 300)
    page.mouse.down(button="middle")
    # The browser's own scrolling after the press: small steps, at first within the end's reach.
    for _ in range(4):
        page.evaluate("() => { document.querySelector('#conversation-scroll').scrollTop -= 6; }")
        page.wait_for_timeout(30)
    top = page.evaluate(TOP)
    grow(page)
    assert abs(page.evaluate(TOP) - top) < 2
    page.mouse.up(button="middle")


def test_a_small_turn_of_the_wheel_is_enough_to_leave_the_end(page):  # noqa: F811
    running_chat(page)
    page.mouse.move(700, 300)
    page.mouse.wheel(0, -25)
    page.wait_for_timeout(300)
    top = page.evaluate(TOP)
    grow(page)
    assert abs(page.evaluate(TOP) - top) < 2
    page.mouse.wheel(0, 100000)
    page.wait_for_function(AT_END)
    grow(page, 2)
    page.wait_for_function(AT_END)


def test_the_wheel_over_a_list_of_its_own_does_not_stop_the_chat(page):  # noqa: F811
    running_chat(page)
    page.evaluate("""() => { const box = document.createElement('div'); box.id = 'inner';
      box.style.cssText = 'height:120px;overflow:auto;position:fixed;top:200px;left:600px;width:200px;z-index:50;overscroll-behavior:contain';
      box.innerHTML = '<div style="height:2000px"></div>'; document.querySelector('#conversation-scroll').append(box); box.scrollTop = 900; }""")
    page.mouse.move(700, 260)
    page.mouse.wheel(0, -200)
    page.wait_for_timeout(400)
    grow(page)
    page.wait_for_function(AT_END)


def test_a_long_list_of_tools_folds_from_anywhere_in_it(page):  # noqa: F811
    running_chat(page, tools=80)
    summary = page.locator('.tool-sequence > summary').last
    summary.click()
    page.mouse.move(700, 300)
    page.mouse.wheel(0, 700)
    page.wait_for_timeout(300)
    # Reading on in what was opened is not the end of the chat: the agent's next words leave it where it is.
    read = page.evaluate(TOP)
    page.evaluate("window.__fixture.session.messages.at(-1).blocks.push({type: 'content', text: 'Ещё строка.'}); window.__fixture.emit()")
    page.wait_for_timeout(200)
    assert page.evaluate(TOP) == read
    # In the middle of the list its row is just under the top of the view (8 px), and can be pressed there.
    view, row = page.locator('#conversation-scroll').bounding_box(), summary.bounding_box()
    assert abs(row["y"] - view["y"] - 8) < 3
    page.mouse.click(row["x"] + 60, row["y"] + 20)
    expect(page.locator('.tool-sequence').last).not_to_have_attribute("open", "")
    row = summary.bounding_box()
    assert view["y"] - 3 <= row["y"] < view["y"] + view["height"]


def test_each_call_says_when_it_was_made_and_ended(page):  # noqa: F811
    running_chat(page, tools=2)
    page.evaluate("""() => { const blocks = window.__fixture.session.messages.at(-1).blocks;
      blocks.push({type: 'tool', name: 'run_command', args: {command: 'x'}, state: 'running', result: '', started: Date.now() / 1000 - 75});
      window.__fixture.emit(); }""")
    page.locator('.tool-sequence > summary').last.click()
    first = page.locator('.tool-sequence .tool-block').first.locator('.tool-time')
    expect(first).to_have_text(re.compile(r"\d\d:\d\d:\d\d → \d\d:\d\d:\d\d · 2 с"))
    assert "Вызван" in first.get_attribute("title") and "закончен" in first.get_attribute("title")
    expect(page.locator('.tool-sequence .tool-block').last.locator('.tool-time')).to_have_text(
        re.compile(r"\d\d:\d\d:\d\d · 1 мин 1\d с"), timeout=3000)


def test_an_answer_says_when_it_was_finished_at_its_end(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("""() => { const message = window.__fixture.session.messages.at(-1), end = new Date();
      end.setHours(14, 17, 0, 0); message.complete = true; message.elapsed = 900;
      message.at = new Date(end - 900000).toISOString(); message.ended = end.toISOString(); window.__fixture.emit(); }""")
    answer = page.locator('.message.assistant').last
    expect(answer.locator('.answer-ended')).to_have_text("14:17")
    expect(answer.locator('.assistant-label .message-time')).to_contain_text("14:02 → 14:17")


def test_a_subagents_task_stays_where_it_was_scrolled_to(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("""() => { const s = window.__fixture.session; s.status = 'running';
      s.subagents = { a1: { id: 'a1', name: 'reader', agent: 'general-purpose', status: 'running', task: 'Line of the task\\n'.repeat(80),
        messages: [{ id: 'm1', role: 'assistant', complete: false, blocks: [{ type: 'content', text: 'Start' }] }], stats: { model_calls: 1, context_used: 100 } } };
      window.__fixture.emit(); }""")
    page.locator('[data-action="toggle-details"]').click()
    page.locator('[data-action="details-tab"][data-tab="subagents"]').click()
    task, stop = page.locator('#details-content .subagent-task'), page.locator('#details-content [data-action="cancel-subagent"]')
    expect(task).to_contain_text("Line of the task")
    task.evaluate("node => { node.scrollTop = 300; node.dataset.same = '1'; }")
    stop.evaluate("node => { node.dataset.same = '1'; }")
    page.evaluate("""() => { const a = window.__fixture.session.subagents.a1; a.stats = { model_calls: 2, context_used: 900, tool_calls: 3 };
      a.messages[0].blocks.push({ type: 'tool', name: 'read_file', args: {}, state: 'running', result: '' }); window.__fixture.emit(); }""")
    expect(page.locator('#details-content .subagent-figures')).to_contain_text("900")
    assert task.evaluate("node => [node.scrollTop, node.dataset.same]") == [300, "1"]
    page.evaluate("() => { const a = window.__fixture.session.subagents.a1; a.stats = { ...a.stats, context_used: 1200 }; window.__fixture.emit(); }")
    expect(page.locator('#details-content .subagent-figures')).to_contain_text(re.compile("1.?200"))
    assert page.locator('#details-content [data-action="cancel-subagent"]').count() == 1


def test_live_events_carry_their_times_and_imported_ones_do_not():
    from sim_gui.bridge import being_written, stamp, stamp_end
    from sim_gui.services.store import apply_event
    session = {"messages": [], "stats": {}, "status": "running"}

    def live(kind, payload=None):
        writing = being_written(session)
        apply_event(session, {"type": kind, "payload": payload})
        stamp_end(session, writing) if kind == "turn_finished" else stamp(session)

    before = time.time()
    live("tool_call", {"name": "a", "call_id": "1"})
    live("tool_call", {"name": "b", "call_id": "2"})
    live("tool_result", {"name": "a", "call_id": "1", "content": "ok"})
    first, second = session["messages"][0]["blocks"]
    assert before - 1 <= first["started"] <= first["ended"] and "ended" not in second
    live("turn_finished")
    answer = session["messages"][0]
    assert answer["complete"] and answer["ended"] >= answer["at"] and second["ended"] and second["state"] == "interrupted"
    ended = answer["ended"]
    stamp_end(session, being_written(session))  # a later event of a finished answer changes nothing
    assert answer["ended"] == ended
    old = {"messages": [{"id": "x", "role": "assistant", "at": "2026-01-01", "blocks": [{"type": "tool", "state": "done"}, {"type": "content", "text": ""}]}]}
    stamp(old)
    assert "started" not in old["messages"][0]["blocks"][0]


def test_typing_a_message_starts_the_chats_engine_once(page):  # noqa: F811
    warm = "() => window.__fixture.calls.filter((call) => call.method === 'warm').map((call) => call.args)"
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    expect(page.locator('#messages .message').first).to_be_visible()
    assert page.evaluate(warm) == []  # looking at a chat starts nothing
    page.locator('#prompt').press_sequentially("Fix it")
    page.wait_for_function(f"({warm})().length > 0")
    sent = page.evaluate(warm)
    assert len(sent) == 1 and sent[0]["id"] == "fixture-session" and sent[0]["permission_mode"]
    page.locator('#prompt').fill("")
    page.locator('[data-action="new"]').first.click()
    page.locator('#prompt').press_sequentially("New")
    page.wait_for_function(f"({warm})().length > 1")
    assert "id" not in page.evaluate(warm)[-1]


def test_the_engine_is_not_started_ahead_when_switched_off(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    switch = page.locator('#settings-main [data-setting="engine_ready"]')
    expect(switch).to_be_checked()  # on as it comes
    switch.uncheck()
    page.locator('[data-action="settings-save-close"], [data-action="save-settings"]').first.click()
    expect(page.locator('.modal')).to_have_count(0)  # saved, the window closes by itself
    assert page.evaluate("() => window.__fixture.calls.some((call) => call.method === 'save_settings')")
    page.locator('#prompt').fill("Fix it")
    page.wait_for_timeout(300)
    assert page.evaluate("() => window.__fixture.calls.filter((call) => call.method === 'warm').length") == 0


def test_the_providers_page_lists_the_models_of_the_server_typed(page):  # noqa: F811
    page.evaluate("""() => { Object.assign(window.__fixture.settings, { ollama_host: "https://openrouter.ai/api/v1", api_provider: "openrouter",
      has_api_key: true, model: "z-ai/glm" }); window.__fixture.emit(); }""")
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="provider"]').click()
    page.locator('[data-setting="api_provider"]').select_option("anthropic")
    expect(page.locator('[data-setting="ollama_host"]')).to_have_value("https://api.anthropic.com/v1")
    expect(page.locator('[data-setting="model"]')).to_have_value("claude-opus-5-5")
    page.locator('[data-model-show]').click()
    page.wait_for_function("() => window.__fixture.calls.some((call) => call.method === 'setup_check' && call.args.url === 'https://api.anthropic.com/v1')")
    page.locator('[data-setting="api_provider"]').select_option("openai")
    expect(page.locator('[data-setting="ollama_host"]')).to_have_value("https://api.openai.com/v1")
    # An address of the user's own stays when only the kind of server is chosen.
    page.locator('[data-setting="ollama_host"]').fill("http://192.168.1.5:8000/v1")
    page.locator('[data-setting="api_provider"]').select_option("llamacpp")
    expect(page.locator('[data-setting="ollama_host"]')).to_have_value("http://192.168.1.5:8000/v1")


def test_back_at_the_server_in_use_its_own_model_is_in_the_field_again(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="provider"]').click()
    host, model = (page.locator(f'[data-setting="{name}"]') for name in ("ollama_host", "model"))
    own, named = "http://127.0.0.1:8080/v1", "my-own-model"
    host.fill(own)
    model.fill(named)
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator('.modal')).to_have_count(0)  # saved, the window closes by itself
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="provider"]').click()
    page.locator('[data-setting="api_provider"]').select_option("anthropic")
    expect(model).to_have_value("claude-opus-5-5")
    page.locator('[data-setting="api_provider"]').select_option("llamacpp")
    expect(host).to_have_value(own)
    expect(model).to_have_value(named)


def test_the_field_clicked_after_the_address_was_edited_has_the_focus(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="provider"]').click()
    focus = "() => document.activeElement.id"
    for address in ("http://127.0.0.1:9000/v1", "https://openrouter.ai/api/v1"):  # the second one shows more of the page
        page.locator('[data-setting="ollama_host"]').click()
        page.keyboard.press("Control+A")
        page.keyboard.type(address)
        box = page.locator('[data-setting="model"]').bounding_box()
        page.mouse.click(box["x"] + 60, box["y"] + 10)
        page.wait_for_timeout(150)
        assert page.evaluate(focus) == "setting-model"
        page.keyboard.type("-x")
        expect(page.locator('[data-setting="model"]')).to_have_value(re.compile("-x"))
        page.locator('[data-setting="ollama_host"]').click()
        page.keyboard.press("End")
        page.keyboard.type("/")
        page.keyboard.press("Tab")
        page.wait_for_timeout(150)
        assert page.evaluate(focus) == "setting-api_key"
    expect(page.locator('#openrouter-routing')).to_be_visible()


def test_one_tilde_is_not_a_strikethrough(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("""() => { const message = window.__fixture.session.messages.at(-1); message.complete = true;
      message.blocks = [{type: 'content', text: 'Займёт ~5 минут, потом ещё ~10 минут. ~/work и ~/home. ~~Старое~~ новое.'}]; window.__fixture.emit(); }""")
    answer = page.locator('.message.assistant .markdown').last
    expect(answer).to_contain_text("Займёт ~5 минут, потом ещё ~10 минут. ~/work и ~/home. Старое новое.")
    expect(answer.locator('del')).to_have_count(1)
    expect(answer.locator('del')).to_have_text("Старое")


def test_a_list_follows_its_end_from_the_start_of_the_page_and_stays_when_moved_up(page):  # noqa: F811
    # The page's clock begins at its opening: nobody has touched the list yet.
    ends, moved, on = page.evaluate("""async () => {
      const base = performance.now(), real = Performance.prototype.now;
      Performance.prototype.now = function () { return real.call(this) - base + 100; };
      const list = document.createElement('div');
      list.style.cssText = 'position:fixed;left:0;top:0;width:200px;height:100px;overflow:auto;z-index:9999';
      list.innerHTML = '<div style="height:1000px"></div>';
      document.body.append(list);
      const told = () => new Promise((done) => list.addEventListener('scroll', () => setTimeout(done), { once: true }));
      const tail = Tail.of(list);
      let event = told();
      tail.follow();
      await event;
      const ends = list.scrollTop;
      event = told();
      list.scrollTop -= 200;  // whatever moved it up, it was not the app
      await event;
      list.firstChild.style.height = '1500px';
      tail.follow();
      Performance.prototype.now = real;
      const moved = list.scrollTop;
      list.remove();
      return [ends, moved, tail.on];
    }""")
    assert (ends, moved, on) == (900, 700, False)


def test_what_is_typed_while_a_new_chat_opens_is_in_it(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.wait_for_function("() => document.querySelectorAll('#messages .message').length > 0")
    page.locator('#prompt').fill("For the old chat")
    page.evaluate("""async () => { document.querySelector('[data-action="new"]').click();
      // The new chat is being opened: the app is asked for its folder and has not answered yet.
      for (let i = 0; i < 1000 && !window.__fixture.calls.some((call) => call.method === 'use_folder'); i++) await null;
      const prompt = document.querySelector('#prompt'); prompt.value = 'Fix';
      prompt.dispatchEvent(new Event('input', { bubbles: true })); }""")
    page.wait_for_function("() => document.querySelectorAll('#messages .message').length === 0")
    expect(page.locator('#prompt')).to_have_value("Fix")
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    expect(page.locator('#prompt')).to_have_value("For the old chat")


def test_a_long_list_folds_from_a_row_a_little_below_the_top(page):  # noqa: F811
    """Its row stays in sight while the list goes by, not glued to the view's edge: what goes by
    above it is hidden under the band it leaves."""
    running_chat(page)
    page.wait_for_function("""() => {
      document.querySelectorAll('.work-group, .tool-sequence').forEach((node) => { node.open = true; });
      return document.querySelector('.tool-sequence[open]')?.getBoundingClientRect().height > 1000;
    }""", polling=200)
    gap = page.evaluate("""() => {
      const scroller = document.querySelector('.conversation-scroll'), list = document.querySelector('.tool-sequence[open]');
      scroller.scrollTop += list.getBoundingClientRect().top - scroller.getBoundingClientRect().top + 300;
      const row = list.querySelector(':scope > .sequence-summary');
      return [row.getBoundingClientRect().top - scroller.getBoundingClientRect().top, getComputedStyle(row, '::before').height];
    }""")
    assert abs(gap[0] - 8) <= 1 and gap[1] == "8px", gap


def test_a_subagent_says_what_its_calls_cost(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("""() => { const s = window.__fixture.session; s.status = 'running';
      s.subagents = { a1: { id: 'a1', name: 'reader', agent: 'general-purpose', status: 'running', task: 'Read',
        messages: [{ id: 'm1', role: 'assistant', complete: false, blocks: [{ type: 'content', text: 'Start' }] }],
        stats: { model_calls: 3, context_used: 100, total_tok: 5000, cost_usd: 0.0123 } } };
      window.__fixture.emit(); }""")
    page.locator('[data-action="toggle-details"]').click()
    page.locator('[data-action="details-tab"][data-tab="subagents"]').click()
    stats = page.locator('#details-content .subagent-stats')
    expect(stats).to_contain_text("Стоимость: 0,0123 $")
    # Nothing priced (a server that names no price): no figure at all.
    page.evaluate("() => { const a = window.__fixture.session.subagents.a1; a.stats = { ...a.stats, cost_usd: 0 }; window.__fixture.emit(); }")
    expect(stats).not_to_contain_text("Стоимость")


def test_a_row_that_stays_on_top_stands_apart_from_the_list_under_it(page):  # noqa: F811
    """While a list goes by under its row, the row has an outline and a shadow of its own; where the
    list starts it is an ordinary row again."""
    running_chat(page)
    page.wait_for_function("""() => {
      document.querySelectorAll('.work-group, .tool-sequence').forEach((node) => { node.open = true; });
      return document.querySelector('.tool-sequence[open]')?.getBoundingClientRect().height > 1000;
    }""", polling=200)
    scroll = """(by) => { const scroller = document.querySelector('.conversation-scroll'), list = document.querySelector('.tool-sequence[open]');
      scroller.scrollTop += list.getBoundingClientRect().top - scroller.getBoundingClientRect().top + by; }"""
    row = page.locator('.tool-sequence[open] > .sequence-summary').first
    page.evaluate(scroll, 300)
    expect(row).to_have_class(re.compile(r"\bstuck\b"))
    assert row.evaluate("node => getComputedStyle(node).boxShadow") != "none"
    page.evaluate(scroll, -40)
    expect(row).not_to_have_class(re.compile(r"\bstuck\b"))
    assert row.evaluate("node => getComputedStyle(node).boxShadow") == "none"


def test_a_subagents_row_that_stays_on_top_stands_apart_too(page):  # noqa: F811
    """The same in a subagent's own tab, whose list has a padding of its own above the rows: the
    row stays a little under the tab's edge, with the outline while its calls go by."""
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("""() => { const s = window.__fixture.session; s.status = 'running';
      const blocks = Array.from({length: 40}, (_, i) => ({type: 'tool', name: 'read_file', args: {path: 'f' + i}, state: 'done',
        result: 'line\\n'.repeat(60), started: 1765900000 + i * 3, ended: 1765900002 + i * 3}));
      s.subagents = { a1: { id: 'a1', name: 'reader', agent: 'general-purpose', status: 'running', task: 'Read',
        messages: [{ id: 'm1', role: 'assistant', complete: false, blocks: [{ type: 'content', text: 'Start' }, ...blocks] }] } };
      window.__fixture.emit(); }""")
    page.locator('#agent-tabs [data-action="agent-tab"]').click()
    page.wait_for_function("""() => {
      document.querySelectorAll('#agent-tab-content .tool-sequence').forEach((node) => { node.open = true; });
      return document.querySelector('#agent-tab-content .tool-sequence[open]')?.getBoundingClientRect().height > 1000;
    }""", polling=200)
    scroll = """(by) => { const scroller = document.querySelector('#agent-tab-content .subagent-messages'),
      list = scroller.querySelector('.tool-sequence[open]');
      scroller.scrollTop += list.getBoundingClientRect().top - scroller.getBoundingClientRect().top + by; }"""
    row = page.locator('#agent-tab-content .tool-sequence[open] > .sequence-summary').first
    page.evaluate(scroll, 300)
    expect(row).to_have_class(re.compile(r"\bstuck\b"))
    assert row.evaluate("node => getComputedStyle(node).boxShadow") != "none"
    page.evaluate(scroll, -40)
    expect(row).not_to_have_class(re.compile(r"\bstuck\b"))


def test_what_is_folded_away_does_not_hold_the_chat_at_its_old_height(page):  # noqa: F811
    """A long answer scrolls by itself. The browser kept it asleep when its call was folded, and the chat with it, as high as
    it was then: once the chat had been short for a moment, it went no further than that height, and the wheel threw it back.
    Seen on a screen at 150%, where the browser gives every list that scrolls a layer of its own."""
    page.context.new_cdp_session(page).send("Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1200, "deviceScaleFactor": 1.5, "mobile": False})
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("""() => { const session = window.__fixture.session, message = session.messages.at(-1);
      session.messages = session.messages.slice(-2); session.status = 'running'; message.complete = false;
      message.blocks = Array.from({length: 9}, (_, i) => ({type: 'tool', name: 'read_file', args: {path: 'f' + i}, state: 'done', result: 'line\\n'.repeat(60), call_id: 'c' + i}));
      window.__fixture.emit(); }""")
    page.wait_for_selector("#messages .tool-sequence")
    page.evaluate("() => { const group = document.querySelector('#messages .tool-sequence'); if (!group.open) group.querySelector('summary').click(); }")
    page.wait_for_function("() => document.querySelectorAll('#messages .tool-block').length === 9")
    # Which list the browser took was a matter of luck: several times over.
    told = page.evaluate("""async () => {
      const list = document.querySelector('#conversation-scroll'), calls = [...document.querySelectorAll('#messages .tool-block')], told = [];
      const wait = (ms) => new Promise((done) => setTimeout(done, ms)), room = () => list.scrollHeight - list.clientHeight;
      const press = async (...which) => { for (const one of which) { calls[one].querySelector('summary').click(); await wait(90); } };
      for (let n = 0; n < 6; n++) {
        const short = room();
        await press(n);
        const old = room();
        await press(n, n + 1, n + 2);
        list.scrollTo({ top: 0, behavior: 'instant' });
        list.scrollTo({ top: room(), behavior: 'smooth' });
        for (let spent = 0; spent < 1500 && room() - list.scrollTop > 1.5; spent += 50) await wait(50);
        told.push([short, old > 0, room() > old, room() - list.scrollTop < 2]);
        await press(n + 1, n + 2);
      }
      return told;
    }""")
    assert told == [[0, True, True, True]] * 6
