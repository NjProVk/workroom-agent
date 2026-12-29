"""What the author found on screen on 2026-12-11: the MCP page's forms (labels on their inputs, a
form titled "Add" while it edited, no way to close it, identical "Restore" buttons), OpenRouter
without a choice of company, the context list's scrollbar over its numbers, and subagents that say
nothing of their speed or of whether their model still writes."""
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import builtin, page, preload  # noqa: F401,E402 (fixture)
from test_frontend import ROOT  # noqa: E402


def calls(page, method):  # noqa: F811
    return page.evaluate("(method) => window.__fixture.calls.filter((c) => c.method === method).map((c) => c.args)", method)


def open_tab(page, tab):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator(f'[data-action="settings-tab"][data-tab="{tab}"]').click()


def test_the_mcp_form_looks_like_every_other_settings_form(page):  # noqa: F811
    open_tab(page, "mcp")
    page.locator('#mcp-config-editor > summary').click()
    # Each label stands above its input, apart from it, in the size of the other settings' labels.
    for field in ("mcp-name", "mcp-transport", "mcp-command", "mcp-arguments"):
        label = page.locator(f'label[for="{field}"]')
        expect(label).to_be_visible()
        assert label.evaluate("node => getComputedStyle(node).fontSize") == "11px"
        box, target = label.bounding_box(), page.locator(f'#{field}').bounding_box()
        assert target["y"] - (box["y"] + box["height"]) >= 4, field
    # Save and Cancel stand in a row, apart from each other and from the frame's bottom edge.
    save, cancel = page.locator('[data-action="mcp-save"]').bounding_box(), page.locator('[data-action="mcp-cancel"]').bounding_box()
    frame = page.locator('#mcp-config-editor').bounding_box()
    assert abs(save["y"] - cancel["y"]) < 2 and cancel["x"] - (save["x"] + save["width"]) >= 6
    assert frame["y"] + frame["height"] - (save["y"] + save["height"]) >= 8


def test_a_server_being_edited_is_named_and_the_form_closes(page):  # noqa: F811
    open_tab(page, "mcp")
    summary = page.locator('#mcp-config-editor > summary')
    expect(summary).to_have_text('Добавить сервер')
    page.locator('[data-action="mcp-edit"][data-name="browser"]').click()
    expect(summary).to_have_text('Изменить сервер «browser»')
    expect(page.locator('#mcp-name')).to_have_value('browser')
    # Cancel closes it and empties it: the next time it adds a server.
    page.locator('[data-action="mcp-cancel"]').click()
    assert page.locator('#mcp-config-editor').evaluate("node => !node.open")
    expect(summary).to_have_text('Добавить сервер')
    expect(page.locator('#mcp-name')).to_have_value('')
    # The pencil again closes what it opened.
    edit = page.locator('header [data-action="mcp-edit"][data-name="filesystem"]')
    edit.click()
    expect(summary).to_have_text('Изменить сервер «filesystem»')
    edit.click()
    assert page.locator('#mcp-config-editor').evaluate("node => !node.open")
    # Settings closed while a server is being edited: opened again, the form adds a server. (Esc
    # closes the open form first, then the window.)
    edit.click()
    expect(summary).to_have_text('Изменить сервер «filesystem»')
    page.locator('.settings-modal [data-action="close-modal"]').first.click()
    page.wait_for_function("!document.querySelector('.settings-modal')")
    open_tab(page, "mcp")
    expect(page.locator('#mcp-config-editor > summary')).to_have_text('Добавить сервер')


def test_each_hidden_server_is_named_with_its_own_button(page):  # noqa: F811
    page.evaluate("""() => { const catalog = window.__fixture.catalog;
      window.__fixture.catalog = () => ({ ...catalog(), removed_mcp: ['md-checker', 'old-search'] }); }""")
    open_tab(page, "mcp")
    rows = page.locator('#settings-main .rule-row:has([data-action="mcp-restore"])')
    expect(rows).to_have_count(2)
    expect(rows.nth(0)).to_contain_text('md-checker')
    expect(rows.nth(1)).to_contain_text('old-search')
    expect(page.locator('#settings-main h4', has_text='Скрытые серверы')).to_be_visible()
    rows.nth(1).locator('[data-action="mcp-restore"]').click()
    page.wait_for_function("window.__fixture.calls.some((c) => c.method === 'mcp_config' && c.args.action === 'restore')")
    assert [row["name"] for row in calls(page, "mcp_config") if row["action"] == "restore"] == ["old-search"]


def test_openrouter_shows_who_serves_the_model_and_the_choice_is_saved(page):  # noqa: F811
    open_tab(page, "provider")
    # A local server: nothing about OpenRouter.
    expect(page.locator('#openrouter-routing')).to_have_count(0)
    host = page.locator('[data-setting="ollama_host"]')
    host.fill("https://openrouter.ai/api/v1")
    host.press("Tab")
    expect(page.locator('#openrouter-routing')).to_have_text('OpenRouter: кто обслуживает модель')
    model = page.locator('[data-setting="model"]')
    model.fill("meta-llama/llama-4-scout:free")
    model.press("Tab")
    # The companies are there by themselves.
    expect(page.locator('[data-or-tag]')).to_have_count(2)
    assert calls(page, "openrouter_endpoints")[-1] == {"model": "meta-llama/llama-4-scout:free"}
    expect(page.locator('[data-pp-row="meta"]')).to_contain_text('Meta')
    expect(page.locator('[data-pp-row="meta"]')).to_contain_text('бесплатно')
    expect(page.locator('[data-pp-row="meta"]')).to_contain_text('186')
    # Chosen in this order: Meta first, then Google Vertex, then one typed in.
    page.locator('[data-pp-row="meta"]').click()
    page.locator('[data-pp-row="google-vertex"] label').click()
    expect(page.locator('[data-pp-row="meta"] .pp-pick')).to_have_text('1')
    expect(page.locator('[data-pp-row="google-vertex"] .pp-pick')).to_have_text('2')
    search = page.locator('[data-pp-search]')
    search.fill("bad tag!")
    search.press("Enter")
    expect(page.locator('.field-wrong')).to_contain_text('латинские буквы')
    search.fill("Groq")
    page.locator('[data-pp-add="groq"]').click()
    expect(page.locator('[data-pp-chip]')).to_have_count(3)
    expect(page.locator('[data-pp-chip="groq"]')).to_contain_text('3')
    page.locator('[data-setting="openrouter_sort"]').select_option("throughput")
    page.locator('.pp-order [data-pp-fallbacks="off"]').check()
    page.locator('[data-action="save-settings"]').click()
    page.wait_for_function("window.__fixture.calls.some((c) => c.method === 'save_settings' && c.args.openrouter_order)")
    saved = [row for row in calls(page, "save_settings") if "openrouter_order" in row][-1]
    assert (saved["openrouter_order"], saved["openrouter_sort"], saved["openrouter_fallbacks"]) == (["meta", "google-vertex", "groq"], "throughput", False)


def test_openrouter_chosen_by_name_shows_the_section_too(page):  # noqa: F811
    open_tab(page, "provider")
    page.locator('[data-setting="api_provider"]').select_option("openrouter")
    expect(page.locator('#openrouter-routing')).to_be_visible()
    # No model yet: the list cannot be asked for, and the page says why.
    page.locator('[data-setting="model"]').fill("")
    page.locator('[data-setting="model"]').press("Tab")
    page.locator('[data-setting="api_provider"]').select_option("auto")
    page.locator('[data-setting="api_provider"]').select_option("openrouter")
    expect(page.locator('.provider-picker .pp-waits')).to_contain_text('Когда выберешь модель')
    expect(page.locator('[data-pp-reload]')).to_be_disabled()


def test_a_frames_scrollbar_is_the_apps_slim_one_and_leaves_the_numbers_free():
    # A block runs in a frame of its own document: it gets the app's scrollbar rules itself.
    page_source = (ROOT / "sim_gui" / "frontend" / "extension.html").read_text(encoding="utf-8")
    assert "::-webkit-scrollbar { width: 6px; height: 6px; }" in page_source
    css = (ROOT / "sim_gui" / "builtin_extensions" / "context-breakdown" / "block.css").read_text(encoding="utf-8")
    block = css[css.index(".ctx-list {"):css.index("}", css.index(".ctx-list {"))]
    assert "scrollbar-gutter: stable" in block and "padding-inline: 18px 6px" in block


def test_the_context_list_keeps_its_numbers_clear_of_the_scrollbar(page):  # noqa: F811
    from test_frontend import BREAKDOWN, open_statistics, unfold
    preload(page, [builtin("context-breakdown")])
    many = {**BREAKDOWN, "tools": {**BREAKDOWN.get("tools", {}),
                                    "system_tools": [{"name": f"tool_{index}", "tokens": 1400 - index} for index in range(40)]}}
    open_statistics(page, many)
    frame = page.frame_locator('.ext-block[data-extension="context-breakdown"] iframe')
    unfold(frame, "system_tools")
    listed = frame.locator('.ctx-list').first
    expect(listed).to_contain_text('tool_0')
    sizes = listed.evaluate("""node => ({ client: node.clientWidth, offset: node.offsetWidth, scroll: node.scrollHeight,
      height: node.clientHeight, right: [...node.querySelectorAll('div > :last-child')].map((cell) => cell.getBoundingClientRect().right),
      edge: node.getBoundingClientRect().left + node.clientWidth })""")
    assert sizes["scroll"] > sizes["height"]  # it scrolls
    assert sizes["offset"] - sizes["client"] <= 6  # a slim scrollbar, not the browser's wide one
    assert max(sizes["right"]) <= sizes["edge"]  # no number under it


def test_a_working_subagent_says_how_fast_it_writes_or_that_it_waits(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    expect(page.locator('#session-topline')).to_be_visible()
    page.evaluate("""() => { const s = window.__fixture.session; s.status = 'running';
      s.subagents = { w1: { id: 'w1', name: 'Проверка', agent: 'verification', status: 'running', task: 'Проверить вход',
        stats: { context_used: 21000, ctx_limit: 131072, model_calls: 3, tool_calls: 5, speed: 96.4,
                 live: 'writing', live_tokens: 4180, live_speed: 88.2 },
        messages: [{ id: 'a1', role: 'assistant', complete: false, blocks: [{ type: 'content', text: 'Пишу отчёт.' }] }] } };
      window.__fixture.emit(); }""")
    page.locator('#agent-tabs [data-action="agent-tab"]').click()
    header = page.locator('#agent-tab-content .subagent-header')
    expect(header).to_contain_text('Скорость: 96 ток/с')
    live = header.locator('[data-subagent-live]')
    expect(live).to_have_text('Пишет · ≈4 180 ток. · 88 ток/с')
    page.evaluate("""() => { const a = window.__fixture.session.subagents.w1;
      a.stats = { ...a.stats, live: 'waiting', live_tokens: 0, live_speed: 0 }; window.__fixture.emit(); }""")
    expect(live).to_contain_text('Ждёт первый токен')
    # The seconds go on between the engine's reports.
    expect(live).to_have_text(re.compile(r"^Ждёт первый токен · [2-9] с$"), timeout=8000)
    # Finished: nothing live is shown.
    page.evaluate("""() => { const a = window.__fixture.session.subagents.w1; a.status = 'completed';
      a.stats = { ...a.stats, live: '' }; window.__fixture.emit(); }""")
    expect(live).to_be_hidden()


# The review on screen that followed (2026-12-11): fixes found by looking at every page.

def open_chat(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    expect(page.locator('#session-topline')).to_be_visible()


def change(page, script):  # noqa: F811
    page.evaluate("() => { const s = window.__fixture.session; (" + script + ")(s); window.__fixture.emit(); }")


APPROVAL = """(s) => { s.status = 'waiting'; s.question = { id: 'q-cmd', kind: 'tool_confirm', message: 'run_command',
  view: { title: 'Разрешение инструмента', rows: [['Инструмент', 'run_command'],
    ['$', 'Remove-Item -Recurse -Force F:/work/atlas/build/very/long/path/that/keeps/going && python -m pytest -q --maxfail=1']],
    notes: [], options: { y: 'выполнить один раз', n: 'отказать' } },
  call: { name: 'run_command', args: { cmd_command: 'rm -rf build' } } }; }"""


def test_a_small_window_shows_what_is_approved_above_the_buttons(page):  # noqa: F811
    page.set_viewport_size({"width": 1000, "height": 620})
    open_chat(page)
    change(page, APPROVAL)
    command = page.locator('#question .question-command')
    actions = page.locator('#question > .question-actions')
    expect(command).to_be_visible()
    # The command is in sight, not under the buttons; the buttons stay in one row.
    assert command.bounding_box()["y"] + 18 <= actions.bounding_box()["y"]
    assert actions.evaluate("node => getComputedStyle(node).flexWrap") == "nowrap"
    # The message box keeps to a line or two while the card waits.
    assert page.locator('#prompt').bounding_box()["height"] <= 70


def test_a_long_line_of_a_hunk_can_be_scrolled_to(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { s.status = 'waiting'; s.question = { id: 'q-h', kind: 'hunks', message: 'Review',
      hunks: { path: 'src/a.py', tool: 'write_file', new_file: false, items: [
        { header: '@@ -1,2 +1,2 @@', lines: ['-old = 1', '+new = 1  # ' + 'x'.repeat(260)], added: 1, removed: 1, cut: 0 }] } }; }""")
    diff = page.locator('#question .hunk-diff').first
    expect(diff).to_be_visible()
    sizes = diff.evaluate("node => ({ scroll: node.scrollWidth, client: node.clientWidth, box: node.getBoundingClientRect().width, "
                          "frame: node.closest('.hunk').getBoundingClientRect().width })")
    assert sizes["scroll"] > sizes["client"] and sizes["box"] <= sizes["frame"] + 1


def test_background_commands_stay_inside_their_window(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { const now = Date.now() / 1000; s.background_running = 1; s.background_tasks = [
      { id: 'a', label: 'npm run build', status: 'running', started: now - 60, exit_code: null, output: '' },
      { id: 'b', label: 'pytest -q tests/test_frontend.py -k "' + 'very long selection expression '.repeat(6) + '"', status: 'completed',
        started: now - 300, ended: now - 200, exit_code: 0, output: '' }]; }""")
    page.locator('[data-action="background-tasks"]').first.click()
    window = page.locator('.background-modal').bounding_box()
    for button in page.locator('.background-modal .background-row .btn').all():
        box = button.bounding_box()
        assert box["x"] + box["width"] <= window["x"] + window["width"] + 1


def test_a_failed_call_is_not_shown_as_done_in_its_group(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { s.messages.push({ id: 'g1', role: 'assistant', complete: true, blocks: [
      { type: 'tool', id: 't1', name: 'read_file', state: 'done', args: { path: 'a' }, result: 'ok' },
      { type: 'tool', id: 't2', name: 'run_command', state: 'error', args: { cmd_command: 'x' }, result: 'Error: boom' },
      { type: 'content', text: 'Готово.' }] }); }""")
    # One call of two failed: not a failed group, but how many is said (folded and opened).
    message = page.locator('.message').last
    expect(message.locator('.work-summary .sequence-partial.failed')).to_have_text('1')
    expect(message.locator('.work-summary .sequence-failed')).to_have_count(0)
    message.locator('.work-summary').click()
    status = message.locator('.sequence-status')
    expect(status.locator('.sequence-partial.failed')).to_have_attribute('title', 'Не удалось: 1 из 2')
    expect(status.locator('.sequence-partial.ok')).to_have_attribute('title', 'Прошли: 1 из 2')
    expect(status.locator('.sequence-partial.ok')).to_have_text('1')
    expect(status.locator('.sequence-failed')).to_have_count(0)
    # Every call failed: the warning alone.
    change(page, """(s) => { s.messages.push({ id: 'g2', role: 'assistant', complete: true, blocks: [
      { type: 'tool', id: 't3', name: 'run_command', state: 'error', args: { cmd_command: 'x' }, result: 'Error: boom' },
      { type: 'content', text: 'Не вышло.' }] }); }""")
    last = page.locator('.message').last
    expect(last).to_contain_text('Не вышло.')
    last.locator('.work-summary').click()
    expect(last.locator('.sequence-status .sequence-failed')).to_have_count(1)


def test_long_words_stay_inside_an_error_box(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { s.messages.push({ id: 'e1', role: 'assistant', complete: true, blocks: [
      { type: 'error', text: 'Request failed: https://example.invalid/' + 'a'.repeat(300) }] }); }""")
    box = page.locator('.error-block').last
    expect(box).to_be_visible()
    assert box.evaluate("node => node.scrollWidth <= node.clientWidth + 1")


def test_two_subagents_of_one_name_have_their_own_tabs_and_a_failed_one_shows(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { s.subagents = {
      a: { id: 'a', name: 'Ревьюер', status: 'completed', task: 'одно', messages: [] },
      b: { id: 'b', name: 'Ревьюер', status: 'error', task: 'другое', messages: [] } }; }""")
    tabs = page.locator('.surface-tab.agent-tab:has([data-action="agent-tab"])')
    expect(tabs).to_have_count(2)
    keys = [tab.get_attribute("data-tab-key") for tab in tabs.all()]
    assert len(set(keys)) == 2 and "agent:Ревьюер" in keys
    expect(page.locator('.surface-tab.agent-failed')).to_have_count(1)


def test_scrollbars_have_the_apps_style_and_the_outline_leaves_the_scrollbar_free(page):  # noqa: F811
    open_chat(page)
    assert page.locator('#agent-tabs').evaluate("node => getComputedStyle(node).scrollbarWidth") == "auto"
    page.locator('[data-action="settings"]').click()
    assert page.locator('.settings-nav').first.evaluate("node => getComputedStyle(node).scrollbarWidth") == "auto"
    css = (ROOT / "sim_gui" / "frontend" / "styles.css").read_text(encoding="utf-8")
    outline = css[css.index(".chat-outline {"):css.index("}", css.index(".chat-outline {"))]
    assert "inset-inline-end: 9px" in outline


def test_a_chat_beside_says_it_waits_and_a_subagent_beside_has_its_buttons(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { s.status = 'running'; s.subagents = { w1: { id: 'w1', name: 'Проверка', agent: 'verification', status: 'running',
      task: 'Проверить вход', stats: { context_used: 1000, ctx_limit: 131072, model_calls: 1, tool_calls: 0 }, messages: [] } }; }""")
    page.locator('#agent-tabs [data-action="agent-tab"]').click(button="right")
    page.locator('[data-action="split-agent"]').click()
    info = page.locator('#split-pane .split-info')
    expect(info).to_contain_text('Вызовы модели')
    expect(info.locator('[data-action="cancel-subagent"]')).to_be_visible()
    page.locator('#split-pane [data-action="split-close"]').click()
    # Another chat beside, waiting for an answer: the pane says so and sends the user to it.
    page.evaluate("""() => { const f = window.__fixture;
      f.sessions.push({ id: 'docs', title: 'Документация', project: 'F:/work/atlas', status: 'waiting', created: new Date().toISOString(),
        updated: new Date().toISOString(), messages: [{ id: 'd1', role: 'user', text: 'Write the docs', attachments: [] }],
        question: { id: 'qd', kind: 'confirm', message: 'Записать README.md?', view: { title: 'Запись файла' } },
        options: {}, stats: {}, subagents: {} });
      f.send('session_summary', f.sessions.at(-1)); }""")
    page.locator('.session-row[data-id="docs"]').click(button="right")
    page.locator('#popover [data-action="split-open"]').click()
    waiting = page.locator('#split-pane .split-waiting')
    expect(waiting).to_contain_text('Ждёт твоего ответа')
    expect(waiting).to_contain_text('Запись файла')
    expect(waiting.locator('[data-action="split-main"]')).to_be_visible()


def test_the_stop_tool_link_is_there_only_while_a_tool_works(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { s.status = 'running'; s.messages.push({ id: 'r1', role: 'assistant', complete: false,
      blocks: [{ type: 'content', text: 'Пишу ответ' }] }); }""")
    expect(page.locator('#run-status [data-action="stop-tool"]')).to_have_count(0)
    change(page, """(s) => { s.messages.at(-1).blocks.push({ type: 'tool', id: 't9', name: 'run_command', state: 'running', args: { cmd_command: 'sleep 9' } }); }""")
    expect(page.locator('#run-status [data-action="stop-tool"]')).to_have_count(1)
    # The press is heard at once, while the tool takes its time to end.
    page.locator('#run-status [data-action="stop-tool"]').click()
    expect(page.locator('#run-status [data-action="stop-tool"]')).to_be_disabled()
    assert page.evaluate("window.__fixture.calls.filter((one) => one.method === 'stop_tool').length") == 1
    expect(page.locator('#run-status [data-action="stop-tool"]')).to_be_enabled(timeout=5000)


def test_a_command_the_turn_stands_still_for_can_be_sent_to_the_background(page):  # noqa: F811
    open_chat(page)
    button = page.locator('#run-status [data-action="tool-background"]')
    change(page, """(s) => { s.status = 'running'; s.messages.push({ id: 'r1', role: 'assistant', complete: false,
      blocks: [{ type: 'tool', id: 't8', name: 'read_file', state: 'running', args: { path: 'a.py' } }] }); }""")
    expect(page.locator('#run-status [data-action="stop-tool"]')).to_have_count(1)
    expect(button).to_have_count(0)  # only a command goes on without the agent
    change(page, """(s) => { s.messages.at(-1).blocks = [{ type: 'tool', id: 't9', name: 'run_command', state: 'running', args: { cmd_command: 'npm test' } }]; }""")
    expect(button).to_have_text('В фон')
    button.click()
    assert page.evaluate("window.__fixture.calls.filter((call) => call.method === 'tool_background').length") == 1
    change(page, """(s) => { s.messages.at(-1).blocks[0].args.background = true; }""")
    expect(button).to_have_count(0)  # it is there already


def test_an_answer_cut_off_by_the_engine_says_so(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { s.messages.push({ id: 'cut1', role: 'assistant', complete: true, interrupted: true,
      blocks: [{ type: 'content', text: 'Начал отвечать' }] }); }""")
    expect(page.locator('.message').last.locator('.cut-off')).to_have_text('Оборвано')


def test_a_new_language_redraws_an_open_question(page):  # noqa: F811
    open_chat(page)
    change(page, APPROVAL)
    expect(page.locator('#question .question-actions')).to_contain_text('Разрешить')
    page.evaluate("() => { window.__fixture.settings.language = 'en'; window.__fixture.send('settings', window.__fixture.settings); }")
    expect(page.locator('#question .question-actions')).to_contain_text('Allow')


def test_esc_closes_the_open_form_first_and_an_empty_form_is_no_change(page):  # noqa: F811
    open_tab(page, "mcp")
    page.locator('#mcp-config-editor > summary').click()
    page.locator('#mcp-name').focus()
    page.keyboard.press("Escape")
    assert page.locator('#mcp-config-editor').evaluate("node => !node.open")
    expect(page.locator('.settings-modal')).to_be_visible()
    page.locator('[data-action="settings-tab"][data-tab="webhooks"]').click()
    page.locator('[data-action="webhook-add"]').click()
    expect(page.locator('.webhook-editor h4').first).to_have_text('Новый вебхук')
    # The app's own lists and switches in the form.
    expect(page.locator('.webhook-editor .inline-select').first).to_be_visible()
    expect(page.locator('.webhook-editor .channel-flag .switch').first).to_be_visible()
    page.keyboard.press("Escape")  # the form's field has no focus: the window asks nothing and closes
    page.wait_for_function("!document.querySelector('.settings-modal')")
    open_tab(page, "webhooks")
    expect(page.locator('[data-action="webhook-add"]')).to_be_visible()  # no half-made form left from before


def test_names_in_the_readers_language_and_the_mode_cards_choose(page):  # noqa: F811
    open_tab(page, "general")
    modes = page.locator('[data-setting="mode"] option')
    assert "Агент" in [option.inner_text() for option in modes.all()]
    page.locator('[data-action="settings-tab"][data-tab="provider"]').click()
    assert [option.inner_text() for option in page.locator('[data-setting="reasoning_effort"] option').all()] == ["Низкая", "Средняя", "Высокая"]
    expect(page.locator('label[for="setting-ollama_host"]')).to_contain_text('Адрес API')
    page.locator('[data-action="settings-tab"][data-tab="permissions"]').click()
    page.locator('[data-action="permission-card"][data-value="plan"]').click()
    expect(page.locator('[data-action="permission-card"][data-value="plan"]')).to_have_attribute("aria-checked", "true")
    expect(page.locator('[data-setting="permission_mode"]')).to_have_value("plan")


def test_the_page_list_is_one_tab_stop_and_enter_opens_a_found_setting(page):  # noqa: F811
    open_tab(page, "general")
    pages = page.locator('#settings-nav-tabs [data-action="settings-tab"]')
    assert [button.get_attribute("tabindex") for button in pages.all()].count("0") == 1
    page.locator('#settings-nav-tabs [data-tab="general"]').focus()
    page.keyboard.press("ArrowDown")
    assert page.evaluate("document.activeElement.dataset.tab") != "general"
    page.locator('#settings-search').fill("Размер текста")
    page.wait_for_selector('#settings-main .settings-hit')
    page.locator('#settings-search').press("Enter")
    expect(page.locator('#settings-search')).to_have_value("")


def test_the_changes_tab_tells_files_of_one_folder_apart(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { const files = [0, 1].map((i) => ({ path: 'src/very/long/path/to/some/deeply/nested/module_' + i + '/handler.py',
      status: 'M', added: 1, removed: 0 }));
      s.changes = { scope: 'session', count: 2, added: 2, removed: 0, chars_added: 20, chars_removed: 0, files }; }""")
    page.locator('[data-action="toggle-details"]').click()
    page.locator('[data-action="details-tab"][data-tab="changes"]').click()
    page.locator('#details-content [data-action="changes-tab-open"]').first.click()
    rows = page.locator('#changes-tab-content .changes-page-file')
    expect(rows).to_have_count(2)
    expect(rows.nth(0).locator('.filename b')).to_have_text('handler.py')
    # The folder's end, which tells them apart, is the part in sight (cut at its start).
    assert rows.nth(0).locator('.file-dir').evaluate("node => getComputedStyle(node).direction") == "rtl"
    expect(rows.nth(1).locator('.file-dir')).to_contain_text('module_1')


def test_prompt_cards_fit_a_small_settings_window(page):  # noqa: F811
    open_tab(page, "prompts")
    listed = page.locator('#settings-main .prompt-list').first
    expect(listed).to_be_visible()
    assert listed.evaluate("node => getComputedStyle(node).gridTemplateColumns.split(' ').length") == 1
    page.set_viewport_size({"width": 700, "height": 520})
    assert page.locator('#settings-main').evaluate("node => node.scrollWidth <= node.clientWidth + 1")


def test_the_companies_follow_the_model_id_as_it_is_typed(page):  # noqa: F811
    # No model yet, as after choosing OpenRouter for the first time.
    page.evaluate("() => { Object.assign(window.__fixture.settings, { model: '', api_provider: 'openrouter' }); "
                  "window.__fixture.send('settings', window.__fixture.settings); }")
    open_tab(page, "provider")
    needs = page.locator('.provider-picker .pp-waits')
    expect(needs).to_contain_text('Когда выберешь модель')
    # Typed, without leaving the field: asked once, for the whole ID, and the cursor stays in the field.
    page.locator('[data-setting="model"]').press_sequentially("meta/muse-ember-1.1:free")
    expect(page.locator('[data-or-tag]')).to_have_count(2)
    assert calls(page, "openrouter_endpoints") == [{"model": "meta/muse-ember-1.1:free"}]
    assert page.evaluate("document.activeElement.dataset.setting") == "model"
    page.locator('[data-pp-reload]').click()
    page.wait_for_function("window.__fixture.calls.filter((c) => c.method === 'openrouter_endpoints').length === 2")
    assert calls(page, "openrouter_endpoints")[-1] == {"model": "meta/muse-ember-1.1:free", "fresh": True}
    # Emptied again: it says why there is no list.
    page.locator('[data-setting="model"]').fill("")
    expect(needs).to_contain_text('Когда выберешь модель')


def test_a_request_waiting_for_the_providers_limit_says_when_it_tries_again(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { s.messages.push({ id: 'r1', role: 'assistant', complete: false, blocks: [
      { type: 'content', text: 'Начал' },
      { type: 'notice', key: 'modelRetryLimit', group: 'model-retry', detail: '429 · Provider returned error · Google',
        text: '429 · Provider returned error · Google', params: { wait: 10, attempt: 2, attempts: 4 } }] }); }""")
    expect(page.locator('.message').last.locator('.notice-block')).to_have_text(
        'Лимит запросов у провайдера (429): повтор через 10 с, попытка 2 из 4 — 429 · Provider returned error · Google')


def test_a_screenshot_whose_path_has_a_space_is_shown_as_an_image(page):  # noqa: F811
    open_chat(page)
    path = "C:\\\\Users\\\\me\\\\AppData\\\\Local\\\\AgentSim\\\\Agent Sim\\\\runtime\\\\a1\\\\screen_1.png"
    change(page, """(s) => { s.messages.push({ id: 'img1', role: 'assistant', complete: true, blocks: [
      { type: 'content', text: 'Готово:\\n\\n![reCAPTCHA пройдена](""" + path + """)\\n\\n`![код](C:\\\\a b\\\\c.png)`' }] }); }""")
    answer = page.locator('.message').last
    media = answer.locator('.chat-media')
    expect(media).to_have_count(1)
    assert media.get_attribute("data-src") == "C:\\Users\\me\\AppData\\Local\\AgentSim\\Agent Sim\\runtime\\a1\\screen_1.png"
    assert "![reCAPTCHA" not in answer.inner_text()
    expect(answer.locator('code')).to_have_text("![код](C:\\a b\\c.png)")  # code stays as written


def test_an_openrouter_chat_shows_what_it_cost_and_what_the_next_request_will(page):  # noqa: F811
    page.evaluate("""() => { window.__fixtureOpenRouter = [
      { tag: 'google-vertex', name: 'Google', quantization: 'fp8', prompt: 1.0, completion: 4.0, cache_read: 0.1, cache_write: null }]; }""")
    open_chat(page)
    change(page, """(s) => { s.stats = { ...(s.stats || {}), provider: 'openrouter', model: 'meta/muse-ember-1.1' };
      s.messages.push(
        { id: 'old1', role: 'assistant', complete: true, at: '2026-12-01T10:00:00Z', elapsed: 5, model: 'meta/muse-ember-1.1',
          usage: { read: 30000, written: 100, calls: 1, exact: true, cache: { calls: 1, cached: 0, fresh_first: 30000, fresh: 30000,
            rows: [{ cached: 0, fresh: 30000 }] } }, blocks: [{ type: 'content', text: 'Старый ответ' }] },
        { id: 'new1', role: 'assistant', complete: true, at: new Date().toISOString(), elapsed: 4, model: 'meta/muse-ember-1.1',
          usage: { read: 30200, written: 44, calls: 1, exact: true, cost: 0.0031, provider: 'Google', quantization: 'fp8' },
          blocks: [{ type: 'content', text: 'Привет!' }] }); }""")
    money = lambda usd: page.evaluate("(usd) => new Intl.NumberFormat('ru', { style: 'currency', currency: 'USD', maximumSignificantDigits: 3 }).format(usd)", usd)
    last, old = page.locator('.message').last, page.locator('.message').nth(-2)
    expect(last.locator('.message-time')).to_contain_text(money(0.0031))
    expect(last.locator('.provider-chip')).to_have_text('Google · FP8')
    # An answer from before prices were kept: worked out from its tokens, and marked so.
    expect(old.locator('.message-time')).to_contain_text('≈' + money(0.0304))
    if not page.locator('[data-action="details-tab"][data-tab="activity"]').is_visible():
        page.locator('[data-action="toggle-details"]').click()
    page.locator('[data-action="details-tab"][data-tab="activity"]').click()
    tiles = page.locator('#details-content .cost-tile')
    expect(tiles).to_have_count(2)
    expect(tiles.first).to_contain_text('Стоимость чата')
    expect(tiles.first).to_contain_text('≈' + money(0.0335))
    # The last answer is a minute old: the cache is still warm, and the cold price is said beside it.
    expect(tiles.last).to_contain_text('Следующий запрос')
    expect(tiles.last).to_contain_text('с кэшем; заново')
    assert page.evaluate("window.uiErrors") == []


def test_values_of_one_row_of_the_side_figures_stand_on_one_line(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { s.stats = { ...(s.stats || {}), provider: 'openrouter', model: 'muse-ember-1.1:free' }; }""")
    if not page.locator('[data-action="details-tab"][data-tab="activity"]').is_visible():
        page.locator('[data-action="toggle-details"]').click()
    page.locator('[data-action="details-tab"][data-tab="activity"]').click()
    tops = page.evaluate("""() => [...document.querySelectorAll('#details-content .stat-tile strong')]
      .map((node) => Math.round(node.getBoundingClientRect().top))""")
    assert len(tops) >= 8
    for left, right in zip(tops[0::2], tops[1::2]):
        assert left == right, tops


def test_prices_are_found_by_the_chats_full_model_id_not_its_short_name(page):  # noqa: F811
    page.evaluate("""() => { window.__fixtureOpenRouter = [
      { tag: 'google-vertex', name: 'Google', quantization: 'fp8', prompt: 0, completion: 0 }]; }""")
    open_chat(page)
    page.evaluate("() => { window.__fixture.settings.model = 'meta/muse-ember-1.1:free'; window.__fixture.send('settings', window.__fixture.settings); }")
    change(page, """(s) => { s.options = { ...(s.options || {}), model: 'meta/muse-ember-1.1:free' };
      s.stats = { ...(s.stats || {}), provider: 'openrouter', model: 'muse-ember-1.1:free' }; }""")
    if not page.locator('[data-action="details-tab"][data-tab="activity"]').is_visible():
        page.locator('[data-action="toggle-details"]').click()
    page.locator('[data-action="details-tab"][data-tab="activity"]').click()
    expect(page.locator('#details-content .cost-tile').last).to_contain_text('бесплатно')
    asked = page.evaluate("() => window.__fixture.calls.filter((c) => c.method === 'openrouter_endpoints').map((c) => c.args.model)")
    assert "meta/muse-ember-1.1:free" in asked and "muse-ember-1.1:free" not in asked


def test_proxies_have_a_page_of_their_own_and_the_login_never_comes_back(page):  # noqa: F811
    open_tab(page, "proxies")
    main = page.locator('#settings-main')
    expect(main).to_contain_text('логины от которых хранит приложение')
    page.locator('[data-action="proxy-add"]').click()
    expect(page.locator('#proxy-name')).to_have_value('proxy-1')  # a free name is there already
    page.locator('#proxy-paste').fill('socks5://buyer:s3cret@proxy.example.com:1080')
    page.locator('#proxy-name').fill('us-1')
    # The line went into the fields it is made of, and is not left in sight with its password.
    expect(page.locator('#proxy-paste')).to_have_value('')
    for part, value in (("host", "proxy.example.com"), ("port", "1080"), ("username", "buyer"), ("password", "s3cret"), ("kind", "socks5")):
        expect(page.locator(f'#proxy-{part}')).to_have_value(value)
    page.locator('#proxy-note').fill('США')
    page.locator('[data-proxy-use="browser"]').check()
    page.locator('[data-action="proxy-save"]').click()
    row = page.locator('[data-proxy-row]')
    expect(row).to_have_count(1)
    expect(row).to_contain_text('SOCKS5 · proxy.example.com:1080 · с логином')
    expect(row).to_contain_text('http://127.0.0.1:47920')
    expect(row.locator('.channel-badge')).to_have_text('Браузер')
    saved = calls(page, "proxy_save")[-1]
    assert saved["paste"] == "" and saved["password"] == "s3cret" and saved["proxy"]["defaults"] == ["browser"]
    # Editing: the password field is empty (the page never has it) and says so.
    page.locator('[data-action="proxy-edit"]').click()
    expect(page.locator('#proxy-password')).to_have_value('')
    assert "сохранён" in page.locator('#proxy-password').get_attribute("placeholder")
    page.keyboard.press("Escape")  # Esc closes the form first
    expect(page.locator('.proxy-editor')).to_have_count(0)
    page.locator('[data-action="proxy-check"]').click()
    expect(row).to_contain_text('Работает: сайты видят 203.0.113.7 (US)')
    # Its switch turns it off for a while (nothing uses it, no check), and back on at its address. It stays under the hand.
    places = lambda: [row.locator(one).bounding_box() for one in ('[data-proxy-switch]', '[data-action="proxy-edit"]', '[data-action="proxy-delete"]')]  # noqa: E731
    before = places()
    row.locator('[data-proxy-switch]').uncheck()
    expect(row).to_have_class(re.compile(r"\boff\b"))
    expect(row).to_contain_text('Выключен: агент, браузер и команды его не используют')
    expect(row.locator('[data-action="proxy-check"]')).to_have_count(0)
    assert calls(page, "proxy_switch")[-1]["on"] is False
    assert places() == before
    row.locator('[data-proxy-switch]').check()
    expect(row).to_contain_text('http://127.0.0.1:47920')
    expect(row).not_to_have_class(re.compile(r"\boff\b"))
    # A wrong name is said in the reader's language, and the form stays.
    page.locator('[data-action="proxy-add"]').click()
    page.locator('#proxy-name').fill('bad name')
    page.locator('[data-action="proxy-save"]').click()
    expect(page.locator('.field-wrong')).to_contain_text('латинские буквы')
    expect(page.locator('#proxy-name')).to_be_focused()
    page.locator('#proxy-name').fill('good-name')
    expect(page.locator('.field-wrong')).to_have_count(0)
    assert page.evaluate("window.uiErrors") == []


def test_the_theme_can_follow_the_system_with_a_theme_for_each_look(page):  # noqa: F811
    page.emulate_media(color_scheme="light")
    open_tab(page, "appearance")
    html = page.locator('html')
    expect(page.locator('[data-setting="theme"]')).to_be_visible()
    page.locator('#theme-follow-system').check()
    expect(page.locator('[data-setting="theme"]')).to_have_count(0)
    expect(page.locator('[data-setting="theme_light"]')).to_have_value('light')
    expect(page.locator('[data-setting="theme_dark"]')).to_have_value('dark')
    expect(html).to_have_attribute('data-theme', 'light')
    # The system turns dark while Settings is open (nothing saved yet): the theme picked for that look.
    page.emulate_media(color_scheme="dark")
    expect(html).to_have_attribute('data-theme', 'dark')
    page.locator('[data-setting="theme_dark"]').select_option('light')
    expect(html).to_have_attribute('data-theme', 'light')
    page.locator('[data-action="save-settings"]').click()
    saved = page.evaluate("window.__fixture.settings")
    assert (saved["theme"], saved["theme_light"], saved["theme_dark"]) == ("system", "light", "light")
    # Off again: the theme shown stays chosen.
    open_tab(page, "appearance")
    page.locator('[data-setting="theme_dark"]').select_option('dark')
    page.locator('#theme-follow-system').uncheck()
    expect(page.locator('[data-setting="theme"]')).to_have_value('dark')
    expect(html).to_have_attribute('data-theme', 'dark')
    assert page.evaluate("window.uiErrors") == []


def test_the_agents_suggestion_waits_in_the_box_and_tab_puts_it_in(page):  # noqa: F811
    open_chat(page)
    # While the answer streams, a mark being written is never seen.
    change(page, """(s) => { s.status = 'running'; s.messages.push({ id: 'sg1', role: 'assistant', complete: false,
      blocks: [{ type: 'content', text: 'Готово.\\n<sugg' }] }); }""")
    expect(page.locator('.message').last.locator('.markdown')).to_have_text('Готово.')
    change(page, """(s) => { s.messages.at(-1).blocks[0].text = 'Готово.\\n<suggest>Запусти те'; }""")
    expect(page.locator('.message').last.locator('.markdown')).to_have_text('Готово.')
    change(page, """(s) => { s.status = 'idle'; Object.assign(s.messages.at(-1), { complete: true, suggestion: 'Запусти тесты',
      blocks: [{ type: 'content', text: 'Готово.' }] }); }""")
    prompt = page.locator('#prompt')
    expect(prompt).to_have_attribute('placeholder', 'Запусти тесты')
    expect(page.locator('#composer-hint')).to_contain_text('Tab — вставить подсказку агента')
    prompt.focus()
    page.keyboard.press('Tab')
    expect(prompt).to_have_value('Запусти тесты')
    expect(prompt).to_be_focused()


def test_a_choice_is_a_card_whose_button_sends_and_it_goes_with_the_next_message(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { s.messages.push({ id: 'ch1', role: 'assistant', complete: true, blocks: [{ type: 'content', text: 'Есть два пути.' }],
      choices: { question: 'Как сделать отчёт?', options: ['Таблицей', 'Текстом'] } }); }""")
    card = page.locator('#answer-choices')
    expect(card).to_be_visible()
    expect(card).to_contain_text('Как сделать отчёт?')
    card.locator('[data-action="choice-pick"]').nth(1).click()
    sent = page.evaluate("() => window.__fixture.calls.filter((c) => c.method === 'send').map((c) => c.args.text)")
    assert sent[-1] == 'Текстом'
    # The user's message is in: the card is gone.
    change(page, """(s) => { s.messages.push({ id: 'u9', role: 'user', text: 'Текстом', blocks: [] }); }""")
    expect(card).to_be_hidden()


def test_the_chat_outline_draws_marks_only_beside_the_scrollbar(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { for (let i = 0; i < 8; i++) s.messages.push({ id: 'o' + i, role: i % 2 ? 'assistant' : 'user', complete: true,
      text: 'вопрос ' + i, blocks: i % 2 ? [{ type: 'content', text: 'ответ ' + i }] : [] }); }""")
    expect(page.locator('#chat-outline')).not_to_have_class(re.compile(r"\\bhidden\\b"))
    expect(page.locator('#chat-outline .outline-mark').first).to_be_attached()
    expect(page.locator('#chat-outline .outline-view')).to_have_count(0)  # no second scrollbar of its own


def test_the_context_block_keeps_its_figures_when_a_count_fails(page):  # noqa: F811
    import tempfile
    from pathlib import Path
    from sim_gui.services import extensions
    view = {"extensions": extensions.list_extensions(Path(tempfile.mkdtemp()), [], []), "examples": [], "folder": "x"}
    page.evaluate("(view) => sessionStorage.setItem('fixtureExtensions', JSON.stringify(view))", view)
    page.reload()
    open_chat(page)
    if not page.locator('[data-action="details-tab"][data-tab="activity"]').is_visible():
        page.locator('[data-action="toggle-details"]').click()
    page.locator('[data-action="details-tab"][data-tab="activity"]').click()
    change(page, """(s) => { s.context_breakdown = { limit: 100000, used: 30000, buffer: 0, free: 70000, method: 'server',
      parts: [{ key: 'messages', tokens: 20000 }, { key: 'system_tools', tokens: 10000 }] }; }""")
    block = page.frame_locator('iframe.ext-frame').first
    expect(block.locator('.ctx-row').first).to_be_visible()
    rows = block.locator('.ctx-row').count()
    # The next count fails: the figures stay, and the failure is said under them.
    change(page, """(s) => { s.context_breakdown = { error: 'count failed' }; }""")
    expect(block.locator('.ctx-error')).to_have_text('count failed')
    assert block.locator('.ctx-row').count() == rows
    page.evaluate("() => sessionStorage.removeItem('fixtureExtensions')")


def test_a_file_name_is_a_link_only_when_the_project_has_the_file(page):  # noqa: F811
    page.evaluate("() => { window.__fixtureMissingFiles = ['Begun.png', '8f455c2a.jpg']; }")
    open_chat(page)
    change(page, """(s) => { s.messages.push({ id: 'fl1', role: 'assistant', complete: true, blocks: [{ type: 'content',
      text: 'Сервер отдаёт имена (`8f455c2a.jpg`, `Begun.png`), а поиск лежит в `src/search.py`.' }] }); }""")
    answer = page.locator('.message').last
    expect(answer.locator('.path-link')).to_have_count(1)
    expect(answer.locator('.path-link')).to_have_text('src/search.py')
    expect(answer.locator('code', has_text='Begun.png')).not_to_have_class(re.compile(r"path-link"))
    page.wait_for_function("() => window.__fixture.calls.some((c) => c.method === 'paths_exist')")
    asked = page.evaluate("() => window.__fixture.calls.filter((c) => c.method === 'paths_exist').flatMap((c) => c.args.paths)")
    # Asked of the app; the file the chat changed needs no asking.
    assert {"Begun.png", "8f455c2a.jpg"} <= set(asked)
    page.evaluate("() => { window.__fixtureMissingFiles = []; }")
