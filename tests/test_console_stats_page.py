"""The page: the chat's console tab, "Ask about this", file paths as links, keys between messages
and tabs, the tabs' dragged order, the statistics page, voice input and the server-cache settings."""
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402


def open_chat(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    # Loaded: what the test sends next is for the open chat, not for the one before it.
    expect(page.locator('#session-topline')).to_be_visible()


def change(page, script, *values):  # noqa: F811
    page.evaluate("(values) => { const s = window.__fixture.session; (" + script + ")(s, ...values); window.__fixture.emit(); }", list(values))


def last_call(page, method):  # noqa: F811
    return page.evaluate("(method) => window.__fixture.calls.filter((c) => c.method === method).at(-1)?.args", method)


def wait_call(page, method, check=lambda args: True):  # noqa: F811
    """The page's latest call of method once it is made (clicks are handled after awaits)."""
    for _ in range(50):
        args = last_call(page, method)
        if args is not None and check(args):
            return args
        page.wait_for_timeout(100)
    raise AssertionError(f"{method} was not called")


def send(page, kind, payload):  # noqa: F811
    page.evaluate("([kind, payload]) => window.__fixture.send(kind, payload)", [kind, payload])


def console_event(page, **payload):  # noqa: F811
    send(page, "terminal", {"chat": "fixture-session", **payload})


# -- The console --------------------------------------------------------------------------------------
def test_the_console_runs_commands_and_marks_the_agents(page):  # noqa: F811
    open_chat(page)
    page.locator('#terminal-open').click()
    tab = page.locator('.surface-tab.terminal-tab')
    expect(tab).to_have_class(re.compile(r"\bactive\b"))
    term = page.locator('#terminal-tab-content .term')
    expect(term).to_be_visible()
    expect(term.locator('.term-cwd')).to_have_text('F:/work/atlas')
    expect(term.locator('.term-empty')).to_contain_text('Enter')
    expect(page.locator('#messages')).to_be_hidden()
    line = term.locator('#term-line')
    line.fill('git status')
    line.press('Enter')
    assert wait_call(page, "terminal_run") == {"id": "fixture-session", "command": "git status", "input": False}
    console_event(page, kind="queued", entry={"id": "c1", "source": "user", "command": "git status", "output": "",
                                              "exit": None, "started": None, "ended": None, "cwd": "F:/work/atlas"})
    console_event(page, kind="start", id="c1", cwd="F:/work/atlas")
    console_event(page, kind="output", id="c1", text="On branch main\n")
    entry = term.locator('.term-entry[data-id="c1"]')
    expect(entry.locator('.term-prompt')).to_have_text('PS F:/work/atlas>')
    expect(entry.locator('.term-text')).to_have_text('On branch main\n')
    expect(entry).to_have_class(re.compile(r"\brunning\b"))
    expect(term.locator('[data-action="terminal-stop"]')).to_be_visible()
    # While a command runs, a line goes to it as its input.
    line.fill('y')
    line.press('Enter')
    assert wait_call(page, "terminal_run", lambda args: args["command"] == "y")["input"] is True
    console_event(page, kind="end", id="c1", exit=1, cwd="F:/work/atlas/src")
    expect(entry.locator('.term-exit')).to_have_text('код выхода 1')
    expect(entry).to_have_class(re.compile(r"\bfailed\b"))
    expect(term.locator('.term-cwd')).to_have_text('F:/work/atlas/src')
    expect(term.locator('[data-action="terminal-stop"]')).to_be_hidden()
    # The agent's own command is marked as its.
    console_event(page, kind="queued", entry={"id": "c2", "source": "agent", "command": "pytest -q", "output": "",
                                              "exit": None, "started": None, "ended": None, "cwd": "F:/work/atlas/src"})
    expect(term.locator('.term-entry.agent[data-id="c2"] .term-who')).to_have_text('агент')
    # Up brings the last command back.
    line.press('ArrowUp')
    expect(line).to_have_value('git status')
    term.locator('[data-action="terminal-clear"]').click()
    assert wait_call(page, "terminal_clear") == {"id": "fixture-session"}
    # Back to the chat, and the tab closes with its cross.
    page.locator('#code-tab').click()
    expect(page.locator('#messages')).to_be_visible()
    tab.locator('[data-action="terminal-tab-close"]').click()
    expect(page.locator('.surface-tab.terminal-tab')).to_have_count(0)


def test_a_new_chat_has_its_console_before_the_first_message(page):  # noqa: F811
    draft = "new:F:/work/atlas"
    expect(page.locator('#session-topline')).to_be_hidden()  # a new chat: no chat made yet
    page.locator('#terminal-open').click()
    term = page.locator('#terminal-tab-content .term')
    expect(term).to_be_visible()
    assert wait_call(page, "terminal_open") == {"id": draft}
    line = term.locator('#term-line')
    line.fill('dir')
    line.press('Enter')
    assert wait_call(page, "terminal_run")["id"] == draft
    send(page, "terminal", {"chat": draft, "kind": "queued", "entry": {"id": "d1", "source": "user", "command": "dir",
                                                                      "output": "", "exit": None, "started": None,
                                                                      "ended": None, "cwd": "F:/work/atlas"}})
    expect(term.locator('.term-entry[data-id="d1"]')).to_have_count(1)
    # The first message makes the chat; the console goes with it, and what ran there with the message.
    page.keyboard.press('Control+Backquote')
    expect(page.locator('#prompt')).to_be_visible()
    page.locator('#prompt').fill('Что в папке?')
    page.locator('#prompt').press('Enter')
    assert wait_call(page, "send")["terminal_draft"] == draft
    expect(page.locator('#session-topline')).to_be_visible()  # the chat is made and open
    send(page, "terminal", {"chat": "fixture-session", "kind": "adopted", "from": draft})
    send(page, "terminal", {"chat": draft, "kind": "output", "id": "d1", "text": "late.txt\n"})  # sent before the handover
    console_event(page, kind="output", id="d1", text="file.txt\n")
    console_event(page, kind="end", id="d1", exit=0, cwd="F:/work/atlas")
    page.keyboard.press('Control+Backquote')
    entry = page.locator('#terminal-tab-content .term-entry[data-id="d1"]')
    expect(entry.locator('.term-text')).to_have_text('late.txt\nfile.txt\n')
    expect(page.locator('#term-line')).to_be_focused()
    # The chat's own console now: no second one was opened for it.
    assert len([call for call in page.evaluate("window.__fixture.calls") if call["method"] == "terminal_open"]) == 1


def test_every_new_chat_has_a_console_that_answers(page):  # noqa: F811
    """Only the first one did. The next new chat's console goes by the same name ("new:" and its folder), and what it said went on
    to the chat that had taken the first one over: the commands ran, and nothing was seen of them."""
    draft = "new:F:/work/atlas"
    said = lambda name, words: [send(page, "terminal", {"chat": draft, **event}) for event in (  # noqa: E731
        {"kind": "queued", "entry": {"id": name, "source": "user", "command": words, "output": "", "exit": None, "started": None, "ended": None, "cwd": "F:/work/atlas"}},
        {"kind": "output", "id": name, "text": words + " said\n"}, {"kind": "end", "id": name, "exit": 0, "cwd": "F:/work/atlas"})]
    entries = page.locator('#terminal-tab-content .term-entry')
    page.locator('#terminal-open').click()
    expect(page.locator('#term-line')).to_be_focused()
    said("d1", "one")
    expect(entries).to_have_count(1)
    page.locator('#code-tab').click()
    page.locator('#prompt').fill('Look')
    page.locator('#prompt').press('Enter')
    expect(page.locator('#session-topline')).to_be_visible()
    send(page, "terminal", {"chat": "fixture-session", "kind": "adopted", "from": draft})
    # The next new chat in the same folder: a console of its own, empty, and it answers.
    page.locator('[data-action="new"]').first.click()
    page.locator('#terminal-open').click()
    expect(page.locator('#terminal-tab-content .term-empty')).to_be_visible()
    said("d2", "two")
    expect(entries).to_have_count(1)
    expect(entries.locator('.term-text')).to_have_text('two said\n')
    # And the first chat has its own alone.
    open_chat(page)
    page.locator('#terminal-open').click()
    expect(entries.locator('.term-text')).to_have_text('one said\n')


def test_a_message_taken_back_gives_the_console_back(page):  # noqa: F811
    draft = "new:F:/work/atlas"
    page.locator('#terminal-open').click()
    expect(page.locator('#term-line')).to_be_focused()
    queued = {"id": "d1", "source": "user", "command": "dir", "output": "a.txt\n", "exit": 0, "started": 1, "ended": 2, "cwd": "F:/work/atlas"}
    send(page, "terminal", {"chat": draft, "kind": "queued", "entry": queued})
    send(page, "terminal", {"chat": "fixture-session", "kind": "adopted", "from": draft})
    send(page, "terminal", {"chat": draft, "kind": "adopted", "from": "fixture-session"})
    send(page, "terminal", {"chat": draft, "kind": "queued", "entry": {**queued, "id": "d2"}})
    expect(page.locator('#terminal-tab-content .term-entry')).to_have_count(2)
    page.locator('#term-line').fill('dir')
    page.locator('#term-line').press('Enter')
    assert wait_call(page, "terminal_run")["id"] == draft  # not the chat that is gone


def test_the_agent_working_in_the_console_brings_its_tab_up(page):  # noqa: F811
    open_chat(page)
    expect(page.locator('.surface-tab.terminal-tab')).to_have_count(0)
    console_event(page, kind="agent")
    tab = page.locator('.surface-tab.terminal-tab')
    expect(tab).to_have_count(1)
    # It does not take the user away from the chat.
    expect(tab).not_to_have_class(re.compile(r"\bactive\b"))
    expect(page.locator('#messages')).to_be_visible()
    setting(page, terminal_enabled=False)
    expect(page.locator('.surface-tab.terminal-tab')).to_have_count(0)
    expect(page.locator('#terminal-open')).to_be_hidden()


def test_the_console_settings_page(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="console"]').click()
    main = page.locator('#settings-main')
    expect(main).to_contain_text('своя консоль')
    for name in ("terminal_enabled", "terminal_agent", "terminal_share"):
        expect(main.locator(f'[data-setting="{name}"]')).to_have_count(1)
    expect(main.locator('[data-setting="terminal_timeout"]')).to_have_value('600')


# -- Quoting, paths, keys --------------------------------------------------------------------------------
def test_selected_text_is_asked_about_as_a_quote(page):  # noqa: F811
    open_chat(page)
    expect(page.locator('#messages .message.assistant p', has_text='Готово').first).to_be_visible()
    page.evaluate("""() => {
      const node = [...document.querySelectorAll('#messages .message.assistant p')].find((p) => p.textContent.includes('Готово'));
      const range = document.createRange();
      range.selectNodeContents(node);
      getSelection().removeAllRanges();
      getSelection().addRange(range);
    }""")
    button = page.locator('.quote-ask')
    expect(button).to_be_visible()
    expect(button).to_contain_text('Спросить об этом')
    page.locator('#prompt').evaluate("(node) => { node.value = 'Вопрос:'; node.setSelectionRange(7, 7); }")
    button.click()
    value = page.locator('#prompt').input_value()
    assert value.startswith("Вопрос:\n\n> Готово. Добавил поиск") and value.endswith("\n\n")
    expect(button).to_be_hidden()
    setting(page, quote_selection=False)
    expect(page.locator('#messages .message.assistant p').first).to_be_visible()
    page.evaluate("""() => {
      const node = document.querySelector('#messages .message.assistant p');
      const range = document.createRange(); range.selectNodeContents(node);
      getSelection().removeAllRanges(); getSelection().addRange(range);
    }""")
    page.wait_for_timeout(300)
    expect(page.locator('.quote-ask')).to_be_hidden()


def test_a_scheme_blocks_handoff_shows_as_what_it_passed_on(page):  # noqa: F811
    # The block's chat shows what it handed on, not the JSON the app reads.
    open_chat(page)
    change(page, """(s) => { s.messages.push({ id: 'handoff', role: 'assistant', complete: true, blocks: [{ type: 'content',
      text: 'Fixed the date parsing.\\n<handoff>{"confident": true, "output": "parse_date() reads ISO dates now."}</handoff>' }] },
      { id: 'back', role: 'assistant', complete: true, blocks: [{ type: 'content',
      text: 'Not yet.\\n<handoff>{"done": false, "back_to": "Coder", "feedback": "Add a test."}</handoff>' }] }); }""")
    handed = page.locator('.message[data-message="handoff"]')
    expect(handed.locator("blockquote")).to_have_text("↪ parse_date() reads ISO dates now.")
    expect(handed).not_to_contain_text('"confident"')
    expect(page.locator('.message[data-message="back"] blockquote')).to_have_text("↩ Coder: Add a test.")


def test_file_paths_in_answers_open_the_file_or_its_changes(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { s.changes = { count: 0, files: [] }; s.messages.push({ id: 'paths', role: 'assistant', complete: true, blocks: [{ type: 'content',
      text: 'Смотри `src/search.py:2`, `README.md`, ссылку [конфиг](config/app.toml) и `console.log` с `os.path`.' }] }); }""")
    answer = page.locator('.message[data-message="paths"]')
    links = answer.locator('.path-link')
    expect(links).to_have_count(3)
    expect(answer.locator('code', has_text='console.log')).not_to_have_class(re.compile(r"path-link"))
    answer.locator('code.path-link', has_text='src/search.py:2').click()
    assert wait_call(page, "read_file")["path"] == "src/search.py"
    expect(page.locator('#details-content .code-line').nth(1)).to_have_class(re.compile(r"line-flash"))
    # A relative link opens the file too, and never takes the window away.
    answer.locator('a.path-link').click()
    assert wait_call(page, "read_file", lambda args: args["path"] != "src/search.py")["path"] == "config/app.toml"
    assert page.evaluate("location.protocol") == "file:"
    # A file this chat changed opens in the changes tab.
    change(page, """(s) => { s.changes = { count: 1, added: 2, removed: 1, files: [{ path: 'README.md', status: 'M', added: 2, removed: 1 }] }; }""")
    answer.locator('code.path-link', has_text='README.md').click()
    expect(page.locator('.surface-tab.changes-tab')).to_have_class(re.compile(r"\bactive\b"))
    setting(page, clickable_paths=False)
    page.locator('#code-tab').click()
    expect(page.locator('.message[data-message="paths"] .path-link')).to_have_count(0)


def test_a_file_in_an_answer_has_a_menu_of_its_own(page):  # noqa: F811
    """A right click on a file an answer names: open it, show it in the system's file manager, or copy
    its path; not the message's menu."""
    open_chat(page)
    change(page, """(s) => { s.changes = { count: 0, files: [] }; s.messages.push({ id: 'paths', role: 'assistant', complete: true, blocks: [{ type: 'content',
      text: 'Отчёты: `docs/REPORT_n3.md:4`.' }] }); }""")
    link = page.locator('.message[data-message="paths"] code.path-link')
    link.click(button="right")
    menu = page.locator('#popover')
    expect(menu.locator('.menu-item')).to_have_text(["Открыть файл", "Открыть в проводнике", "Копировать путь"])
    expect(menu).not_to_contain_text("Новый чат отсюда")
    menu.locator('[data-action="reveal-path"]').click()
    assert wait_call(page, "reveal_path") == {"id": "fixture-session", "path": "docs/REPORT_n3.md"}
    expect(menu).to_be_hidden()
    link.click(button="right")
    menu.locator('[data-action="copy-path"]').click()
    assert wait_call(page, "copy")["text"] == "docs/REPORT_n3.md"
    link.click(button="right")
    menu.locator('[data-action="open-path"]').click()
    assert wait_call(page, "read_file")["path"] == "docs/REPORT_n3.md"


def test_keys_move_between_messages_and_tabs(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { for (let i = 0; i < 8; i++) s.messages.push(
      { id: 'u' + i, role: 'user', text: 'Вопрос ' + i + '\\n'.repeat(6) + 'конец', attachments: [] },
      { id: 'a' + i, role: 'assistant', complete: true, blocks: [{ type: 'content', text: 'Ответ ' + i + '\\n\\n' + 'строка\\n\\n'.repeat(8) }] }); }""")
    page.locator('#conversation-scroll').evaluate("(node) => { node.scrollTop = 0; }")
    page.locator('#conversation-scroll').click(position={"x": 30, "y": 30})
    page.keyboard.press('Alt+ArrowDown')
    expect(page.locator('#messages .message.nav-flash')).to_have_count(1)
    # Ctrl+Tab goes to the next tab above the chat, and back.
    console_event(page, kind="agent")
    page.keyboard.press('Control+Tab')
    expect(page.locator('.surface-tab.terminal-tab')).to_have_class(re.compile(r"\bactive\b"))
    page.keyboard.press('Control+Shift+Tab')
    expect(page.locator('#code-tab')).to_have_class(re.compile(r"\bactive\b"))
    setting(page, chat_shortcuts=False)
    page.locator('#conversation-scroll').click(position={"x": 30, "y": 30})
    page.keyboard.press('Control+Tab')
    expect(page.locator('#code-tab')).to_have_class(re.compile(r"\bactive\b"))


def test_tabs_keep_the_order_they_were_dragged_to(page):  # noqa: F811
    open_chat(page)
    console_event(page, kind="agent")
    change(page, """(s) => { s.changes = { count: 1, files: [{ path: 'README.md', status: 'M' }] }; }""")
    # The changes tab, as the side panel's "open in a tab" opens it.
    # Opened once the chat's changes have arrived; a slow page gets the click again.
    for _ in range(50):
        page.evaluate("""() => { const b = document.createElement('button'); b.dataset.action = 'changes-tab-open';
          document.body.append(b); b.click(); b.remove(); }""")
        if page.locator('#tabs-left .surface-tab[data-tab-key="changes"]').count():
            break
        page.wait_for_timeout(100)
    keys = lambda: page.evaluate("() => [...document.querySelectorAll('#tabs-left .surface-tab')].map((tab) => tab.dataset.tabKey)")  # noqa: E731
    expect(page.locator('#tabs-left .surface-tab')).to_have_count(2)
    assert keys() == ["changes", "terminal"]
    assert page.locator('#tabs-left .surface-tab').first.get_attribute("draggable") == "true"
    page.locator('#tabs-left .surface-tab[data-tab-key="terminal"]').drag_to(
        page.locator('#tabs-left .surface-tab[data-tab-key="changes"]'), target_position={"x": 4, "y": 8})
    saved = None
    for _ in range(50):  # polled here: the page's policy refuses a polled predicate
        saved = last_call(page, "save_settings")
        if saved and saved.get("tab_order"):
            break
        page.wait_for_timeout(100)
    assert saved["tab_order"][:2] == ["terminal", "changes"]
    assert keys() == ["terminal", "changes"]
    setting(page, tab_drag=False, tab_order=["changes", "terminal"])
    assert keys() == ["changes", "terminal"]
    assert page.locator('#tabs-left .surface-tab').first.get_attribute("draggable") == "false"


# -- Statistics -------------------------------------------------------------------------------------------
STATS = {
    "days": 30, "from": "2026-10-28", "to": "2026-11-26",
    "total": {"chats": 2, "turns": 5, "read": 182000, "written": 9100, "seconds": 640.0, "calls": 14,
              "cached": 150000, "fresh": 32000, "lost": 12000},
    "by_day": [{"day": f"2026-11-{day:02d}", "turns": 1 if day % 3 == 0 else 0, "read": 6000 * (day % 3 == 0),
                "written": 300 * (day % 3 == 0), "seconds": 40.0 * (day % 3 == 0), "cached": 5000 * (day % 3 == 0),
                "fresh": 1000 * (day % 3 == 0)} for day in range(1, 31)],
    "by_model": [{"model": "local-coder", "turns": 4, "read": 170000, "written": 8000, "seconds": 600.0, "cached": 140000,
                  "fresh": 30000, "speed": 13.3}],
    "longest": [{"chat": "fixture-session", "title": "Добавить поиск по проекту", "message": "fixture-assistant",
                 "at": "2026-11-20T10:00:00+00:00", "seconds": 310.0, "read": 90000, "written": 4000,
                 "model": "local-coder", "calls": 6}],
    "chats": [{"id": "fixture-session", "title": "Добавить поиск по проекту", "turns": 4, "read": 170000,
               "written": 8000, "seconds": 600.0}],
}


def test_the_statistics_page_shows_every_chat(page):  # noqa: F811
    page.evaluate("(stats) => { window.__fixture.stats = stats; }", STATS)
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="statistics"]').click()
    root = page.locator('#stats-root')
    expect(root.locator('.stats-tile')).to_have_count(5)
    expect(root.locator('.stats-tile').nth(0)).to_contain_text('5')
    expect(root.locator('.stats-tile').nth(1)).to_contain_text('182K')
    expect(root.locator('.stats-tile').nth(4)).to_contain_text('82%')
    expect(root.locator('.stats-chart .stats-bar')).to_have_count(30)
    expect(root.locator('.stats-table')).to_contain_text('local-coder')
    root.locator('[data-action="stats-metric"][data-metric="seconds"]').click()
    expect(root.locator('[data-action="stats-metric"][data-metric="seconds"]')).to_have_class(re.compile(r"\bactive\b"))
    root.locator('[data-action="stats-days"][data-days="7"]').click()
    assert wait_call(page, "chat_stats", lambda args: args == {"days": 7}) == {"days": 7}
    root.locator('.stats-turn').first.click()
    expect(page.locator('#settings-main')).to_have_count(0)
    expect(page.locator('#session-title')).to_have_text('Добавить поиск по проекту')


def test_the_statistics_page_can_be_switched_off(page):  # noqa: F811
    setting(page, stats_page=False)
    page.locator('[data-action="settings"]').click()
    expect(page.locator('[data-action="settings-tab"][data-tab="statistics"]')).to_have_count(0)


# -- Voice input ---------------------------------------------------------------------------------------------
def test_voice_input_shows_its_button_and_makes_a_16k_recording(page):  # noqa: F811
    open_chat(page)
    expect(page.locator('#voice-button')).to_be_hidden()
    setting(page, voice_enabled=True)
    expect(page.locator('#voice-button')).to_be_visible()
    # No server yet: the button says where to set it.
    page.locator('#voice-button').click()
    expect(page.locator('.toast').last).to_contain_text('Настройках → Голос')
    header = page.evaluate("""() => {
      const samples = VoiceInput.resample([new Float32Array(48000).fill(0.5)], 48000);
      const bytes = VoiceInput.wav(samples, 16000);
      const view = new DataView(bytes.buffer);
      return { length: samples.length, riff: String.fromCharCode(...bytes.slice(0, 4)), rate: view.getUint32(24, true),
               bits: view.getUint16(34, true), first: view.getInt16(44, true), size: bytes.length };
    }""")
    assert header == {"length": 16000, "riff": "RIFF", "rate": 16000, "bits": 16, "first": 16383, "size": 44 + 32000}


def test_the_voice_settings_page(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="voice"]').click()
    main = page.locator('#settings-main')
    expect(main).to_contain_text('whisper.cpp')
    for name in ("voice_enabled", "voice_url", "voice_language", "voice_auto_send"):
        expect(main.locator(f'[data-setting="{name}"]')).to_have_count(1)


# -- The server's cache --------------------------------------------------------------------------------------
def test_the_server_cache_switches_are_in_settings(page):  # noqa: F811
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    main = page.locator('#settings-main')
    expect(main).to_contain_text('Кэш сервера')
    for name in ("planning_shared_prefix", "stable_tool_list", "mode_in_system_prompt", "notebook_titles_in_prompt"):
        expect(main.locator(f'[data-setting="{name}"]')).to_have_count(1)
    page.locator('[data-action="settings-tab"][data-tab="provider"]').click()
    expect(main.locator('[data-setting="slot_save"]')).to_have_count(1)
    expect(main.locator('[data-setting="slot_save_min_tokens"]')).to_have_value('8000')


def test_a_chat_cache_loaded_back_shows_on_the_answer(page):  # noqa: F811
    open_chat(page)
    change(page, """(s) => { s.messages[1].usage = { read: 42000, written: 800, calls: 2, exact: true,
      cache: { calls: 2, cached: 41000, fresh_first: 1200, fresh: 3400, lost: 0, worst: 1200, cause: '',
               rows: [{ cached: 41000, fresh: 1200, lost: 0, prompt: 42200, cause: '', restored: 40990 }] } }; }""")
    chip = page.locator('.message.assistant .cache-chip').first
    assert "загружен с диска сервера: 40 990" in chip.get_attribute("title").replace("\u00a0", " ")


def test_a_bar_shows_its_day_and_a_click_counts_that_day_alone(page):  # noqa: F811
    page.evaluate("(stats) => { window.__fixture.stats = stats; }", STATS)
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="statistics"]').click()
    root = page.locator('#stats-root')
    bar = root.locator('.stats-chart .stats-bar').nth(2)  # 3 November: one turn
    bar.hover()
    tip = root.locator('.stats-tip')
    expect(tip).to_be_visible()
    expect(tip.locator('span')).to_have_count(5)  # read, written, turns, time, cache
    # The click asks for that day; the app answers with the day it counted.
    page.evaluate("(stats) => { window.__fixture.stats = {...stats, day: '2026-11-03'}; }", STATS)
    bar.click()
    assert wait_call(page, "chat_stats", lambda args: args.get("day") == "2026-11-03")["day"] == "2026-11-03"
    expect(root.locator('.stats-picked')).to_be_visible()
    expect(root.locator('.stats-chart .stats-bar.picked')).to_have_count(1)
    # "All days" goes back to the whole period.
    page.evaluate("(stats) => { window.__fixture.stats = stats; }", STATS)
    root.locator('.stats-picked [data-action="stats-day"]').click()
    expect(root.locator('.stats-picked')).to_have_count(0)


def test_deep_research_is_switched_in_the_mode_menu(page):  # noqa: F811
    setting(page, mode="agent", deep_research=False)
    page.locator('#mode-button').click()
    switch = page.locator('#popover [data-action="toggle-research"]')
    expect(switch).to_have_attribute('aria-checked', 'false')
    switch.click()
    # The menu stays open, its switch flipped; the button counts research as a change.
    expect(page.locator('#popover [data-action="toggle-research"]')).to_have_attribute('aria-checked', 'true')
    # The chat's own choice (test_chat_mode_page.py): Settings keep what a new chat starts with.
    assert not page.evaluate("window.__fixture.calls.some((c) => c.method === 'save_settings' && 'deep_research' in c.args)")
    expect(page.locator('#mode-button .mode-count')).to_have_text('1')
    expect(page.locator('#mode-button')).to_have_attribute('title', re.compile('Исследование'))


def test_the_statistics_page_shows_what_openrouter_charged(page):  # noqa: F811
    import copy
    priced = copy.deepcopy(STATS)
    priced["total"].update(cost=0.4213, priced=3)
    for index, day in enumerate(priced["by_day"]):
        day["cost"] = 0.1 if index == len(priced["by_day"]) - 1 else 0
    for row in priced["by_model"]:
        row["cost"] = 0.4213
    page.evaluate("(stats) => { window.__fixture.stats = stats; }", priced)
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="statistics"]').click()
    root = page.locator('#stats-root')
    expect(root.locator('.stats-tile')).to_have_count(6)
    expect(root.locator('.stats-tile').last).to_contain_text('Стоимость')
    expect(root.locator('.stats-tile').last).to_contain_text('0,421')
    expect(root.locator('.stats-tile').last).to_contain_text('по 3 ответам с ценой OpenRouter')
    expect(root.locator('.stats-table [data-cost]').first).to_contain_text('0,421')
    root.locator('[data-action="stats-metric"][data-metric="cost"]').click()
    expect(root.locator('[data-action="stats-metric"][data-metric="cost"]')).to_have_class(re.compile(r"\bactive\b"))
    assert page.evaluate("window.uiErrors") == []
