"""Exercise the bundled UI in Chromium with a test-only RPC fixture."""
from pathlib import Path
import json
import os
import re

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import TimeoutError as PlaywrightTimeout, expect

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / ".test-artifacts" / "ui"
# The page draws on animation frames, and a busy CI runner may give it one seconds late: a check
# that holds waits no longer for this, and one that fails takes this long to say so.
expect.set_options(timeout=15_000)


def launch(pw, **options):
    """Google Chrome where it is installed (as on the developer's machine), else Playwright's own
    Chromium (`playwright install chromium`), as on a CI runner. Never on the graphics card: hundreds of
    browsers opened one after another wear on its driver, and on whatever else is drawn with it."""
    options["args"] = [*options.get("args", []), "--disable-gpu"]
    try:
        return pw.chromium.launch(channel="chrome", headless=True, **options)
    except playwright.Error:
        return pw.chromium.launch(headless=True, **options)


def open_page(pw, bypass_csp=True, address=None, before=""):
    browser = launch(pw, args=["--allow-file-access-from-files"])
    # The tests' own waits poll with eval, which the page's policy refuses (see
    # test_the_page_keeps_its_content_policy); the page's own code never needs it.
    context = browser.new_context(viewport={"width": 1440, "height": 940}, device_scale_factor=1, bypass_csp=bypass_csp)
    translations = {path.stem: json.loads(path.read_text(encoding="utf-8"))
                    for path in (ROOT / "sim_gui" / "frontend" / "locales").glob("*.json")}
    context.add_init_script("window.__fixtureTranslations = " + json.dumps(translations))
    from sim_gui.services.research import catalog
    context.add_init_script("window.__fixtureResearch = " + json.dumps(catalog()))
    context.add_init_script(path=Path(__file__).with_name("ui_fixture.js"))
    if before:
        context.add_init_script(before)
    page = context.new_page()
    # UI_SLOW=6: the page's processor six times slower, as on a busy CI runner, to find waits
    # that hold only on a fast machine.
    if os.environ.get("UI_SLOW"):
        context.new_cdp_session(page).send("Emulation.setCPUThrottlingRate", {"rate": float(os.environ["UI_SLOW"])})
    page.goto(address or (ROOT / "sim_gui" / "frontend" / "index.html").as_uri())
    page.wait_for_function("window.agentSimReady === true")
    return browser, page


@pytest.fixture
def page():
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        yield page
        assert page.evaluate("window.uiErrors") == []
        browser.close()


def test_the_page_keeps_its_content_policy():
    """The test pages lift the policy for their waits; the real page refuses eval and outside scripts."""
    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw, bypass_csp=False)
        try:
            # From the page's own timer: a call from the test itself is let through by the debugger.
            refused = page.evaluate("""() => new Promise((done) => setTimeout(() => {
              try { eval('1'); done('ran'); } catch (error) { done(error.name); } }, 0))""")
            assert refused == "EvalError"
            policy = page.locator('meta[http-equiv="Content-Security-Policy"]').get_attribute("content")
            assert "script-src 'self'" in policy and "unsafe-eval" not in policy
            assert page.evaluate("window.uiErrors") == []
        finally:
            browser.close()


def test_navigation_settings_theme_and_catalog(page):
    page.screenshot(path=str(ARTIFACTS / "home.png"))
    page.locator('[data-action="settings"]').click()
    expect(page.locator('#settings-main')).to_contain_text('Папка движка')
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    page.locator('[data-setting="theme"]').select_option("dark")
    assert page.locator('html').get_attribute('data-theme') == 'dark'
    page.screenshot(path=str(ARTIFACTS / "settings-dark.png"))
    page.locator('[data-action="settings-tab"][data-tab="mcp"]').click()
    page.locator('[data-mcp="browser"]').check()
    expect(page.locator('#mcp-selected')).to_have_text('1')
    page.locator('[data-action="settings-tab"][data-tab="skills"]').click()
    page.locator('#skill-search').fill('python')
    expect(page.locator('#skills-list')).to_contain_text('python-review')
    expect(page.locator('#skills-list')).not_to_contain_text('project-map')
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator('.modal')).to_have_count(0)
    assert page.evaluate('window.__fixture.settings.mcp_enabled') == ['browser']
    assert page.locator('html').get_attribute('data-theme') == 'dark'


def test_transcript_tools_files_and_diff(page):
    page.locator('[data-action="session"]').click()
    expect(page.locator('#messages')).to_contain_text('12 тестов прошли')
    page.locator('.work-summary').first.click()
    page.locator('.tool-sequence > summary').first.click()
    page.locator('.tool-block').first.locator('summary').click()
    expect(page.locator('.tool-block').first).to_have_attribute('open', '')
    page.locator('[data-action="toggle-details"]').click()
    expect(page.locator('#details-content')).to_contain_text('src/search.py')
    page.locator('[data-action="open-session-diff"]').first.click()
    expect(page.locator('.diff-add')).to_contain_text(['def search_project', 'query ='])
    page.screenshot(path=str(ARTIFACTS / "conversation.png"))
    page.locator('[data-action="details-tab"][data-tab="files"]').click()
    page.locator('[data-action="open-folder"]').click()
    page.locator('[data-action="open-file"]').click()
    expect(page.locator('.file-preview')).to_contain_text('<script>window.injection=true</script>')
    assert page.evaluate('window.injection') is None
    page.evaluate("window.__fixture.session.status='running';window.__fixture.emit()")
    page.wait_for_timeout(120)
    page.evaluate("window.__fixture.session.status='idle';window.__fixture.emit()")
    page.wait_for_timeout(120)
    expect(page.locator('.file-preview')).to_contain_text('def search_project')
    page.locator('[data-action="details-tab"][data-tab="activity"]').click()
    expect(page.locator('#details-content')).to_contain_text('6\xa0420')
    # A long diagnostics page scrolled to its end: "Back" is still at the top of the panel, in reach.
    page.locator('[data-action="diagnostics"]').click()
    back = page.locator('#details-content > .file-back')
    expect(back).to_be_visible()
    page.evaluate("""() => { const box = document.getElementById('details-content');
      box.querySelector('.diagnostics').textContent += '\\n[worker] …'.repeat(400); box.scrollTop = box.scrollHeight; }""")
    panel, button = page.locator('#details-content').bounding_box(), back.bounding_box()
    assert page.evaluate("document.getElementById('details-content').scrollTop") > 200
    assert abs(button["y"] - panel["y"]) < 2, (button, panel)
    back.click()
    expect(page.locator('#details-content')).to_contain_text('6\xa0420')


def test_send_escapes_model_html_and_model_picker(page):
    page.locator('#prompt').fill('Проверь этот проект')
    page.locator('#prompt').press('Enter')
    expect(page.locator('#messages')).to_contain_text('Ответ агента.')
    assert page.evaluate('window.injection') is None
    assert page.locator('.markdown a[href^="javascript:"]').count() == 0
    page.locator('[data-action="model-menu"]').click()
    page.locator('#model-search').fill('custom-model-id')
    page.locator('#model-search').press('Enter')
    expect(page.locator('#model-button')).to_contain_text('custom-model-id')
    page.locator('[data-action="permission-menu"]').click()
    page.locator('[data-action="set-permission"][data-value="plan"]').click()
    expect(page.locator('#permission-button')).to_contain_text('Только смотреть')


def test_questions_preserve_typed_answer_during_stream_and_search(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("window.__fixture.session.status='waiting'; window.__fixture.session.question={id:'question-1',kind:'text',message:'Как назвать функцию?'};window.__fixture.emit()")
    page.locator('#question-answer').fill('find_files')
    page.evaluate("window.__fixture.session.stats.in_tok=7000;window.__fixture.emit()")
    expect(page.locator('#question-answer')).to_have_value('find_files')
    page.locator('#question-answer').press('Enter')
    expect(page.locator('#question')).to_have_class('question hidden')
    page.keyboard.press('Control+k')
    page.locator('#session-search').fill('поиск')
    expect(page.locator('.search-result')).to_have_count(1)
    page.keyboard.press('Escape')
    expect(page.locator('.modal')).to_have_count(0)


def test_larger_text_and_narrow_layout_keep_composer_visible(page):
    page.set_viewport_size({"width": 1000, "height": 700})
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="accessibility"]').click()
    page.locator('[data-setting="font_size"]').fill('20')
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    page.locator('[data-setting="language"]').select_option('en')
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator('#prompt')).to_be_visible()
    expect(page.locator('#session-heading')).to_have_text('Workspaces')
    assert page.locator('#composer-area').bounding_box()['y'] + page.locator('#composer-area').bounding_box()['height'] <= 701
    page.locator('[data-action="toggle-details"]').click()
    expect(page.locator('#send-button')).to_be_in_viewport()


def test_stream_keeps_articles_and_expanded_sequences_alive(page):
    page.locator('[data-action="session"]').click()
    page.locator('.work-summary').first.click()
    page.locator('.tool-sequence > summary').first.click()
    page.locator('.tool-block > summary').first.click()
    page.evaluate("""() => {
      window.stableArticle=document.querySelector('.message.assistant');
      window.stableSequence=document.querySelector('.tool-sequence');
      window.stableTool=document.querySelector('.tool-block');
      window.__fixture.session.status='running';
      window.__fixture.session.messages.at(-1).complete=false;
    }""")
    page.evaluate("""async () => {
      for(let i=0;i<140;i++) {
        const message=window.__fixture.session.messages.at(-1);
        message.blocks.at(-1).text+=' streamed';
        window.__fixture.emit();
        await new Promise(requestAnimationFrame);
      }
    }""")
    assert page.evaluate("stableArticle===document.querySelector('.message.assistant')")
    assert page.evaluate("stableSequence===document.querySelector('.tool-sequence') && stableSequence.open")
    assert page.evaluate("stableTool===document.querySelector('.tool-block') && stableTool.open")
    page.evaluate("""window.__fixture.session.messages.at(-1).blocks.push(
      {type:'thinking',text:'Second sequence'},
      {type:'tool',name:'run_command',args:{cmd_command:'pytest'},state:'done',result:'Tests passed'},
      {type:'tool',name:'write_file',args:{path:'done.py'},state:'done',result:'Written'});
      window.__fixture.emit();""")
    expect(page.locator('.tool-sequence')).to_have_count(2)
    assert page.evaluate("stableSequence===document.querySelector('.tool-sequence') && stableSequence.open")
    page.screenshot(path=str(ARTIFACTS / 'stream-sequences.png'))


def test_large_results_are_paged_and_subagent_settings_are_available(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => {
      const block=window.__fixture.session.messages.at(-1).blocks[1];
      block.result='А'.repeat(35000);
      window.__fixture.emit();
    }""")
    page.locator('.work-summary').first.click()
    page.locator('.tool-sequence > summary').first.click()
    page.locator('.tool-block > summary').first.click()
    expect(page.locator('.tool-result').first).to_have_text('А' * 4000)
    expect(page.locator('.tool-more').first).to_contain_text('60,5 КБ')  # the interface's language and units
    page.locator('.tool-more').first.click()
    expect(page.locator('.tool-result').first).to_have_text('А' * 28000)
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="subagents"]').click()
    page.locator('[data-setting="subagents_enabled"]').check()
    page.locator('[data-setting="subagents_allow_mcp"]').check()
    page.locator('[data-setting="subagents_can_ask"]').check()
    # A subagent's conversation is compacted as it nears its model's context, unless switched off.
    expect(page.locator('[data-setting="subagents_compaction"]')).to_be_checked()
    page.locator('[data-setting="subagents_compaction"]').uncheck()
    page.locator('[data-action="save-settings"]').click()
    assert page.evaluate('window.__fixture.settings.subagents_enabled')
    assert page.evaluate('window.__fixture.settings.subagents_allow_mcp')
    assert page.evaluate('window.__fixture.settings.subagents_compaction') is False


def test_subagent_live_panel_and_session_change_summary(page):
    page.locator('[data-action="session"]').click()
    expect(page.locator('#change-card')).to_contain_text('Изменено файлов: 1')
    page.locator('[data-action="view-session-changes"]').click()
    expect(page.locator('#details-content')).to_contain_text('символы')
    page.evaluate("""window.__fixture.session.subagents={worker:{id:'worker',name:'Проверка',agent:'verification',status:'running',task:'Проверить поиск',messages:[{id:'worker-message',role:'assistant',complete:false,blocks:[{type:'content',text:'Читаю тесты.'}]}]}};window.__fixture.emit();""")
    # A new subagent gets a tab; it must not take over the side panel or the view.
    expect(page.locator('#agent-tabs [data-action="agent-tab"]')).to_contain_text('Проверка')
    expect(page.locator('#agent-tab-content')).to_be_hidden()
    expect(page.locator('#details-content')).not_to_contain_text('Читаю тесты.')
    expect(page.locator('#agent-tray')).to_be_hidden()
    page.locator('#agent-tabs [data-action="agent-tab"]').click()
    expect(page.locator('#agent-tab-content')).to_contain_text('Читаю тесты.')
    page.locator('#code-tab').click()
    expect(page.locator('#agent-tab-content')).to_be_hidden()
    page.locator('#agent-tabs [data-action="agent-tab"]').click()
    page.evaluate("window.__fixture.session.subagents.worker.messages[0].blocks[0].text+=' Тесты проходят.';window.__fixture.emit()")
    expect(page.locator('#agent-tab-content .subagent-messages')).to_contain_text('Тесты проходят.')
    page.screenshot(path=str(ARTIFACTS / 'subagents.png'))
    page.locator('#agent-tab-content [data-action="cancel-subagent"]').click()
    assert page.evaluate("window.__fixture.calls.some(call=>call.method==='subagent_cancel')")
    page.locator('#agent-tabs .agent-tab').hover()
    page.locator('#agent-tabs [data-action="agent-tab-close"]').click()
    expect(page.locator('#agent-tabs .agent-tab')).to_have_count(0)
    expect(page.locator('#agent-tab-content')).to_be_hidden()
    page.locator('#agent-tray [data-action="agent-tab"]').click()
    expect(page.locator('#agent-tabs .agent-tab')).to_have_count(1)
    page.locator('#code-tab').click()
    page.locator('[data-action="details-tab"][data-tab="subagents"]').click()
    expect(page.locator('#details-content .subagent-messages')).to_contain_text('Тесты проходят.')


def test_a_subagents_tab_bears_its_name_in_the_browser_panel(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => { window.__fixture.browserStarted = true;
      window.__fixture.session.subagents = {a1: {id: 'a1', name: 'Scout', status: 'running', messages: []}}; window.__fixture.emit();
      window.__fixture.browserTabs = [{id: 'tab', title: 'Test page', url: 'http://localhost/', agent: ''},
        {id: 'other', title: 'Prices', url: 'http://localhost/p', agent: 'a1'}]; }""")
    page.locator('[data-action="toggle-details"]').click()
    page.locator('[data-action="details-tab"][data-tab="browser"]').click()
    expect(page.locator('.browser-tabs option')).to_have_text(["Test page", "Scout · Prices"])
    page.locator('.browser-tabs').select_option("other", force=True)
    page.wait_for_function("window.__fixture.calls.some(call => call.method === 'browser' && call.args.action === 'tab' && call.args.args.id === 'other')")


def test_embedded_browser_uses_browser_rpc(page):
    page.locator('[data-action="session"]').click()
    page.locator('[data-action="toggle-details"]').click()
    page.locator('[data-action="details-tab"][data-tab="browser"]').click()
    page.locator('[data-browser="start"]').click()
    expect(page.locator('.browser-image')).to_be_visible()
    page.locator('.browser-url').fill('http://localhost/test')
    page.locator('.browser-url').press('Enter')
    page.wait_for_function("window.__fixture.calls.some(call=>call.method==='browser' && call.args.action==='navigate')")
    # Closing ends the agent's browser: the button asks for another press, in words, and a double click is one press.
    page.locator('[data-browser="close"]').dblclick()
    expect(page.locator('[data-browser="close"]')).to_have_text('Закрыть браузер')
    expect(page.locator('[data-browser="close"]')).to_have_attribute('title', re.compile('Нажми ещё раз'))
    page.wait_for_timeout(300)
    expect(page.locator('.browser-image')).to_be_visible()
    page.locator('[data-browser="close"]').click()
    expect(page.locator('.browser-image')).to_be_hidden()
    expect(page.locator('[data-browser="close"]')).to_be_disabled()
    expect(page.locator('.browser-tabs option')).to_have_count(0)
    expect(page.locator('.browser-url')).to_have_value('')
    page.wait_for_timeout(1200)
    expect(page.locator('.browser-image')).to_be_hidden()
    page.locator('[data-browser="start"]').click()
    expect(page.locator('.browser-image')).to_be_visible()


def test_a_browser_started_with_no_chat_open_opens_the_chat_made_for_it(page):
    page.locator('[data-action="new"]').first.click()
    page.locator("#prompt").fill("Look at the front page")
    page.locator('[data-action="toggle-details"]').click()
    page.locator('[data-action="details-tab"][data-tab="browser"]').click()
    page.locator('[data-browser="start"]').click()
    expect(page.locator(".browser-image")).to_be_visible()
    expect(page.locator(".session-row.active")).to_have_attribute("data-id", "fixture-session")
    # What was begun there goes on in it, and the next new chat begins empty.
    expect(page.locator("#prompt")).to_have_value("Look at the front page")
    page.locator('[data-action="new"]').first.click()
    expect(page.locator("#prompt")).to_have_value("")


def test_dropdown_keyboard_code_copy_and_docked_activity(page):
    page.locator('[data-action="settings"]').click()
    chooser = page.locator('#setting-mode + .inline-select-trigger')
    expect(chooser).to_be_visible()
    for _ in range(5):
        chooser.click()
        expect(page.get_by_role("listbox")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.get_by_role("listbox")).to_have_count(0)
    chooser.press("ArrowDown")
    page.get_by_role("option", name="Чат", exact=True).click()  # the mode by its name in the interface's language
    expect(page.locator('#setting-mode')).to_have_value("chat")
    page.locator('.modal-header [data-action="close-modal"]').click()
    # The mode was changed and not saved: closing asks first.
    page.locator('.settings-confirm [data-action="settings-discard"]').click()
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => {
      const session = window.__fixture.session;
      session.stats = {in_tok: 8000, ctx_limit: 32000, tps: 22, total_tok: 11000};
      session.messages.at(-1).blocks.push({type:"content",text:"\u0060\u0060\u0060py\\nprint(42)\\n\u0060\u0060\u0060"});
      session.messages.at(-1).interrupted = true;
      window.__fixture.emit();
    }""")
    page.locator('.code-copy-wrap').filter(has_text="print(42)").locator('[data-action="copy-code"]').click()
    assert page.evaluate("window.__fixture.calls.find(call => call.method === 'copy').args.text") == "print(42)\n"
    expect(page.locator('[data-action="continue-reply"]')).to_be_visible()
    page.locator('#context-meter button').click()
    page.locator('[data-action="pin-panel"]').click()
    pinned = page.locator('.pinned-panel[data-tab="activity"] .details-content')
    expect(page.locator('#pinned-right')).to_contain_text("22")
    expect(pinned).to_contain_text("11")
    expect(pinned).to_contain_text("25%")
    page.locator('.pinned-panel [data-action="pinned-side"]').click()
    expect(page.locator('#pinned-left')).to_contain_text("22")
    expect(page.locator('#pinned-right')).to_be_hidden()
    page.locator('[data-action="details-tab"][data-tab="files"]').click()
    expect(page.locator('#pinned-left')).to_contain_text("22")
    page.locator('[data-action="pin-panel"]').click()
    expect(page.locator('.pinned-panel')).to_have_count(2)
    page.locator('.pinned-panel[data-tab="files"] [data-action="unpin-panel"]').click()
    expect(page.locator('.pinned-panel')).to_have_count(1)
    page.locator('#messages .message.user').first.click(button="right")
    page.locator('#popover [data-action="message-edit"]').click()
    expect(page.locator('#message-edit-text')).to_be_visible()


def test_workspace_tree_holds_folders_and_chats(page):
    expect(page.locator('.workspace-hint')).to_contain_text('Новое пространство')
    page.locator('.workspace-hint').click()
    expect(page.locator('#workspace-name')).to_be_focused()
    page.locator('[data-action="workspace-add-folder"]').click()
    expect(page.locator('#workspace-name')).to_have_value('folder-1')
    page.locator('#workspace-name').fill('Клиентский проект')
    page.locator('[data-action="workspace-add-folder"]').click()
    expect(page.locator('.folder-row')).to_have_count(2)
    page.locator('[data-action="workspace-main-folder"]').click()
    expect(page.locator('.folder-row').first).to_contain_text('folder-2')
    page.locator('[data-action="workspace-save"]').click()
    row = page.locator('.workspace-row')
    expect(row).to_contain_text('Клиентский проект')
    expect(row).to_contain_text('2 папки')
    expect(row).to_have_class('workspace-row active')
    expect(page.locator('.workspace-empty')).to_be_visible()
    page.locator('.session-row').click(button='right')
    page.locator('#popover [data-action="session-move"]').click()
    expect(page.locator('.workspace-chats .session-row')).to_have_count(1)
    page.locator('.workspace-toggle').click()
    expect(page.locator('.workspace-chats')).to_have_count(0)
    page.locator('.workspace-toggle').click()
    page.locator('.workspace-row').hover()
    page.locator('[data-action="workspace-chat"]').first.click()
    expect(page.locator('#composer-project')).to_contain_text('folder-2')
    page.locator('#composer-project').click()
    page.locator('#popover [data-action="use-folder"]').nth(1).click()
    expect(page.locator('#composer-project')).to_contain_text('folder-1')
    page.locator('.workspace-row').click(button='right')
    page.locator('#popover [data-action="workspace-delete"]').click()
    page.locator('.settings-confirm [data-confirm="yes"]').click()
    expect(page.locator('.workspace-row')).to_have_count(0)


def test_import_dialog_lists_console_sessions(page):
    page.locator('[data-action="import"]').click()
    rows = page.locator('.import-row')
    expect(rows).to_have_count(2)
    expect(rows.first).to_contain_text('40 вызовов инструментов')
    expect(rows.nth(1)).to_contain_text('импортировано')
    page.locator('#import-search').fill('консоли')
    expect(rows).to_have_count(1)
    rows.first.click()
    expect(page.locator('.modal')).to_have_count(0)
    expect(page.locator('#session-title')).to_have_text('Импортировано')
    assert page.evaluate("window.__fixture.calls.find(call=>call.method==='import_cli').args.session") == 'a' * 32


def test_mcp_page_allows_tools_without_asking(page):
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="mcp"]').click()
    server = page.locator('.mcp-server').filter(has_text='browser')
    expect(server).to_contain_text('2 инструмента')
    expect(page.locator('.mcp-server').filter(has_text='filesystem')).to_contain_text('ImportError')
    server.locator('summary').click()
    page.locator('[data-rule-tool="browser_click"]').check()
    page.locator('[data-action="save-settings"]').click()
    assert page.evaluate('window.__fixture.settings.mcp_approvals') == [{"server": "browser", "tool": "browser_click", "args": None}]
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="mcp"]').click()
    page.locator('.mcp-server').filter(has_text='browser').locator('summary').click()
    expect(page.locator('[data-rule-tool="browser_click"]')).to_be_checked()
    page.locator('[data-rule-tool="*"]').check()
    # Allow-all keeps every row usable: clearing one makes just that tool ask.
    navigate = page.locator('[data-rule-tool="browser_navigate"]')
    expect(navigate).to_be_enabled()
    expect(navigate).to_be_checked()
    navigate.uncheck()
    expect(navigate).not_to_be_checked()
    page.locator('summary').filter(has_text='Вставить JSON').click()
    page.locator('#mcp-json').fill('{"mcpServers":{"x":{"command":"python"}}}')
    page.locator('[data-action="mcp-import"]').click()
    page.wait_for_function("window.__fixture.imported")
    page.locator('.modal-header [data-action="close-modal"]').click()


def test_allow_all_exception_is_saved(page):
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="mcp"]').click()
    page.locator('.mcp-server').filter(has_text='browser').locator('summary').click()
    page.locator('[data-rule-tool="*"]').check()
    page.locator('[data-rule-tool="browser_navigate"]').uncheck()
    page.locator('[data-action="save-settings"]').click()
    rules = page.evaluate('window.__fixture.settings.mcp_approvals')
    assert {"server": "browser", "tool": "*", "args": None} in rules
    assert {"server": "browser", "tool": "browser_navigate", "args": None, "ask": True} in rules
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="mcp"]').click()
    page.locator('.mcp-server').filter(has_text='browser').locator('summary').click()
    expect(page.locator('[data-rule-tool="browser_navigate"]')).not_to_be_checked()
    page.locator('.modal').screenshot(path=str(ARTIFACTS / "mcp-exceptions.png"))
    page.locator('[data-rule-tool="*"]').uncheck()
    page.locator('[data-action="save-settings"]').click()
    assert not any(rule.get("ask") for rule in page.evaluate('window.__fixture.settings.mcp_approvals'))


def test_tools_page_filters_and_toggles(page):
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="builtins"]').click()
    expect(page.locator('.tool-row')).to_have_count(3)
    expect(page.locator('#settings-main')).to_contain_text('Только чтение')
    page.locator('#tool-search').fill('write')
    expect(page.locator('.tool-row:visible')).to_have_count(2)
    page.locator('[data-builtin="write_file"]').uncheck()
    page.locator('[data-action="save-settings"]').click()
    assert page.evaluate('window.__fixture.settings.disabled_tools') == ['write_file']
    assert not page.evaluate("window.__fixture.calls.some(call=>call.method==='mcp_live')")


def test_permission_rules_are_editable(page):
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="permissions"]').click()
    page.locator('[data-action="rule-by-hand"]').click()
    field = page.locator('#rule-text')
    field.fill('неверно !')
    field.press('Enter')
    expect(page.locator('.field-wrong')).to_contain_text('run_command(git status*)')
    field.fill('run_command(git status*)')
    field.press('Enter')
    expect(page.locator('.rule-row')).to_contain_text('run_command(git status*)')
    page.locator('[data-action="save-settings"]').click()
    assert page.evaluate('window.__fixture.settings.permission_allow') == ['run_command(git status*)']


def test_question_offers_a_permanent_rule_for_mcp_calls(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => {
      const session = window.__fixture.session;
      session.status = 'waiting';
      session.question = {id:'q1',kind:'tool_confirm',message:'browser_click',mcp:{server:'browser',tool:'browser_click',args:{selector:'#a'}}};
      window.__fixture.emit();
    }""")
    page.locator('[data-action="allow-always"][data-scope="call"]').click()
    expect(page.locator('#question')).to_have_class('question hidden')
    call = page.evaluate("window.__fixture.calls.find(call=>call.method==='mcp_allow').args")
    assert call == {"server": "browser", "tool": "browser_click", "args": {"selector": "#a"}}
    assert page.evaluate("window.__fixture.calls.find(call=>call.method==='answer').args.value") == 'y'


def test_a_local_address_card_offers_to_allow_the_address_always(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => {
      const session = window.__fixture.session;
      session.status = 'waiting';
      session.question = {id: 'q-local', kind: 'tool_confirm', message: 'Allow a local address?', local_address: '192.168.1.20:8080',
        mcp: {server: 'network', tool: 'http_request', args: {url: 'http://192.168.1.20:8080/'}}};
      window.__fixture.emit();
    }""")
    # The address, not the whole tool: allowing http_request would not open it anyway.
    expect(page.locator('#question [data-action="allow-always"]')).to_have_count(0)
    page.locator('#question [data-action="allow-local-always"]').click()
    page.wait_for_function("window.__fixture.calls.some(call => call.method === 'answer')")
    assert page.evaluate("window.__fixture.calls.find(call => call.method === 'allow_local_address').args") == {"address": "192.168.1.20:8080"}
    # Allowed for this chat at once; Settings keeps it for the others.
    assert page.evaluate("window.__fixture.calls.find(call => call.method === 'answer').args.value") == "a"


def test_the_settings_say_where_the_key_is_kept(page):
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="provider"]').click()
    # Windows: DPAPI, a quiet line under the field.
    expect(page.locator('.key-storage-file')).to_have_count(0)
    expect(page.locator('#setting-api_key + small')).to_contain_text('в зашифрованном виде')
    page.locator('.settings-modal [data-action="close-modal"]').click()
    # No keyring on this computer: said plainly, with what to do about it.
    page.evaluate("window.__fixture.send('settings', {...window.__fixture.settings, key_storage: 'file'})")
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="provider"]').click()
    expect(page.locator('.key-storage-file')).to_contain_text('settings.json')
    expect(page.locator('.key-storage-file')).to_contain_text('GNOME Keyring')


def test_local_addresses_are_listed_in_the_permissions(page):
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="permissions"]').click()
    field = page.locator('[data-rule-input="web_allow_hosts"]')
    field.fill('http://192.168.1.20/')
    field.press('Enter')
    expect(page.locator('.field-wrong')).to_be_visible()
    for address in ('192.168.1.20:8080', 'NAS.local', '[::1]:9000', '10.0.0.0/8'):
        field.fill(address)
        field.press('Enter')
    page.locator('[data-action="save-settings"]').click()
    assert page.evaluate('window.__fixture.settings.web_allow_hosts') == ['192.168.1.20:8080', 'nas.local', '[::1]:9000', '10.0.0.0/8']


def test_streaming_markdown_only_rebuilds_the_open_tail(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => {
      const message = window.__fixture.session.messages.at(-1);
      message.complete = false;
      message.blocks = [{type:'content',text:'# Заголовок\\n\\nПервый абзац.\\n\\n```py\\nprint(1)\\n\\nprint(2)\\n```\\n\\nХвост'}];
      window.__fixture.session.status = 'running';
      window.__fixture.emit();
    }""")
    expect(page.locator('.markdown h1')).to_have_text('Заголовок')
    expect(page.locator('.markdown .code-copy-wrap')).to_have_count(1)
    page.evaluate("window.stableHeading=document.querySelector('.markdown h1');window.stableCode=document.querySelector('.markdown pre')")
    page.evaluate("""async () => {
      const block = window.__fixture.session.messages.at(-1).blocks[0];
      for (const piece of [' растёт', ' дальше', '\\n\\nНовый **абзац**']) {
        block.text += piece;
        window.__fixture.emit();
        await new Promise(resolve => setTimeout(resolve, 80));
      }
    }""")
    expect(page.locator('.markdown strong')).to_have_text('абзац')
    assert page.evaluate("stableHeading===document.querySelector('.markdown h1') && stableCode===document.querySelector('.markdown pre')")
    assert page.locator('.markdown pre code').inner_text().count('print') == 2
    page.evaluate("""() => {
      window.__fixture.session.messages.at(-1).complete = true;
      window.__fixture.session.status = 'idle';
      window.__fixture.emit();
    }""")
    expect(page.locator('.markdown p').last).to_contain_text('Новый')
    expect(page.locator('.markdown .code-copy-wrap')).to_have_count(1)
    boundary = page.evaluate("""() => [
      Transcript.stableBoundary('a\\n\\nb', 0),
      Transcript.stableBoundary('- x\\n\\n- y\\n', 0),
      Transcript.stableBoundary('```\\ncode\\n\\nmore\\n', 0),
      Transcript.stableBoundary('```\\ncode\\n```\\n\\nnext', 0),
    ]""")
    assert boundary == [3, 0, 0, 14]


def test_closed_sequences_build_rows_only_when_opened(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => {
      const message = window.__fixture.session.messages.at(-1);
      message.blocks = Array.from({length: 300}, (_, i) => ({type:'tool',name:'read_file',args:{path:'f'+i},state:'done',result:'ok'}));
      window.__fixture.emit();
    }""")
    expect(page.locator('.sequence-label')).to_contain_text('300 вызовов инструментов')
    assert page.locator('.tool-block').count() == 0
    page.locator('.tool-sequence > summary').click()
    expect(page.locator('.tool-block')).to_have_count(300)


def test_stream_deltas_apply_and_recover(page):
    page.locator('[data-action="session"]').click()
    expect(page.locator('#messages')).to_contain_text('12 тестов прошли')
    page.evaluate("""() => {
      const session = window.__fixture.session;
      const tail = session.messages.at(-1);
      const index = tail.blocks.length - 1;
      window.__fixture.send('session_delta', {
        id: session.id, status: 'running', stats: session.stats, question: null,
        message_count: session.messages.length, tail: {id: tail.id, role: 'assistant', complete: false},
        block_count: tail.blocks.length, blocks: [[index, {append: ' Добавлено дельтой.'}]],
      });
    }""")
    expect(page.locator('#messages')).to_contain_text('Добавлено дельтой.')
    calls = "window.__fixture.calls.filter(call=>call.method==='get_session').length"
    before = page.evaluate(calls)
    page.evaluate("""() => {
      const session = window.__fixture.session;
      window.__fixture.send('session_delta', {id: session.id, status: 'running', message_count: 99,
        tail: {id: 'lost', role: 'assistant', complete: false, blocks: []}, block_count: 0, blocks: []});
    }""")
    page.wait_for_function(calls + " > " + str(before))
    page.evaluate("window.__fixture.send('session_summary', {id: window.__fixture.session.id, title: 'Новый заголовок', status: 'idle'})")
    expect(page.locator('.session-row')).to_contain_text('Новый заголовок')


def test_user_messages_have_actions_and_can_be_resent(page):
    page.locator('[data-action="session"]').click()
    user = page.locator('.message.user').first
    user.hover()
    user.locator('[data-action="message-edit"]').click()
    expect(page.locator('#message-edit-text')).to_have_value('Добавь поиск по проекту и проверь результат.')
    page.locator('#message-edit-text').fill('Новый текст')
    page.locator('[data-action="message-resend"]').click()
    call = page.evaluate("window.__fixture.calls.find(call=>call.method==='message_edit').args")
    assert call["resend"] is True and call["text"] == 'Новый текст'


def test_right_click_gives_a_text_menu_in_fields(page):
    page.locator('#prompt').fill('начало ')
    page.locator('#prompt').click(button='right')
    page.locator('#popover [data-action="text-paste"]').click()
    expect(page.locator('#prompt')).to_have_value('начало из буфера')
    page.locator('#prompt').click(button='right')
    page.locator('#popover [data-action="text-select"]').click()
    page.locator('#prompt').click(button='right')
    page.locator('#popover [data-action="text-copy"]').click()
    assert page.evaluate("window.__fixture.calls.find(call=>call.method==='copy').args.text") == 'начало из буфера'


def test_identical_errors_do_not_stack(page):
    page.evaluate("""() => {
      window.__fixture.failModels = true;
      for (let i = 0; i < 12; i++) window.dispatchEvent(new PromiseRejectionEvent('unhandledrejection', {promise: Promise.resolve(), reason: new Error('Одна и та же ошибка')}));
      for (let i = 0; i < 6; i++) window.dispatchEvent(new PromiseRejectionEvent('unhandledrejection', {promise: Promise.resolve(), reason: new Error('Ошибка ' + i)}));
    }""")
    assert page.locator('.toast').count() == 3
    page.evaluate("window.uiErrors.length = 0")


def test_python_errors_are_translated(page):
    page.evaluate("""window.dispatchEvent(new PromiseRejectionEvent('unhandledrejection',
      {promise: Promise.resolve(), reason: new Error('Choose a project folder first')}))""")
    expect(page.locator('.toast.error')).to_have_text('Сначала выбери папку проекта')
    page.evaluate("window.uiErrors.length = 0")


def test_the_instructions_dialog(page):
    page.locator('[data-action="instructions"]').click()
    expect(page.locator('.instructions-file')).to_contain_text('будет создан')
    page.locator('#instructions-enabled').check()
    page.wait_for_function("window.__fixture.settings.project_instructions === true")
    page.locator('#instructions-text').fill('# Правила')
    page.locator('[data-action="instructions-save"]').click()
    assert page.evaluate("window.__fixture.instructions") == '# Правила'
    page.locator('[data-action="instructions"]').click()
    page.locator('[data-action="instructions-draft"]').click()
    expect(page.locator('#prompt')).to_have_value(page.evaluate("document.querySelector('#prompt').value"))
    assert 'AGENTS.md' in page.locator('#prompt').input_value()


def test_pause_shows_a_countdown_and_can_be_ended(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => {
      const session = window.__fixture.session;
      session.status = 'running';
      session.pause = {until: Date.now() / 1000 + 42, seconds: 42, reason: 'Сборка'};
      window.__fixture.emit();
    }""")
    expect(page.locator('#run-status')).to_contain_text('Сборка')
    expect(page.locator('.pause-clock')).to_contain_text('4')
    page.locator('[data-action="end-wait"]').click()
    assert page.evaluate("window.__fixture.calls.some(call=>call.method==='end_pause')")


def test_every_line_the_page_names_is_there():
    """A key with no line of its own is shown as it is: "devicesCopied" stood where "Copied" should have."""
    import re
    words = set(json.loads((ROOT / "sim_gui" / "frontend" / "locales" / "en.json").read_text(encoding="utf-8")))
    named = [r"""(?<![\w.$])(?:t|t\.plain|plural|words)\(\s*["'](\w+)["']\s*[,)]""", r"""(?<![\w.$])(?:t|t\.plain)\([^()"'`]*\?\s*["'](\w+)["']\s*:\s*["'](\w+)["']\s*\)""", r"""data-i18n[\w-]*=["'](\w+)["']"""]
    lost = []
    for path in [*(ROOT / "sim_gui" / "frontend").glob("*.js"), ROOT / "sim_gui" / "frontend" / "index.html"]:
        text = path.read_text(encoding="utf-8")
        lost += [f"{path.name}: {key}" for rule in named for found in re.finditer(rule, text) for key in found.groups() if key not in words]
    assert not lost, lost


def test_every_way_into_settings_leads_to_a_page():
    """Learning's "Connection settings" asked for a page called "connection": a window opened with that word and nothing else."""
    import re
    page = {path.name: path.read_text(encoding="utf-8") for path in (ROOT / "sim_gui" / "frontend").glob("*.js")}
    there = set(re.findall(r'\["(\w+)", "[\w-]+"\]', re.search(r"const SETTINGS_GROUPS = \[.*?\n  \];", page["app.js"], re.S)[0]))
    assert {"provider", "general", "about"} <= there and "connection" not in there
    asked = [(name, tab) for name, text in page.items() for rule in (r'\b(?:openSettings|settingsModal|showSettingsTab)\("(\w+)"', r'data-action="settings(?:-tab)?" data-tab="(\w+)"')
             for tab in re.findall(rule, text)]
    for path in (ROOT / "sim_gui").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        asked += [(path.name, tab) for rule in (r'"action": "settings", "tab": "(\w+)"', r'place = \{"tab": "(\w+)"') for tab in re.findall(rule, text)]
    assert len(asked) > 25 and not [row for row in asked if row[1] not in there]


def test_locale_files_have_the_same_keys_and_plural_forms():
    """Every language has every string of en.json, the same {placeholders}, the plural forms it
    needs and its own name (scripts/locales.py check says the same from the command line)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("locales_tool", ROOT / "scripts" / "locales.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    report = tool.check()
    assert {"en", "ru"} <= set(report) and len(report) >= 2
    assert {language: lines for language, lines in report.items() if lines} == {}
    ru = json.loads((ROOT / "sim_gui/frontend/locales/ru.json").read_text(encoding="utf-8"))
    for key, value in ru.items():
        if isinstance(value, dict) and key not in tool.MAPS:  # MAPS: English text -> translation, not plurals
            assert {"one", "few", "many", "other"} <= set(value), key


def test_finished_answer_folds_its_work_behind_one_row(page):
    page.locator('[data-action="session"]').click()
    answer = page.locator('#messages .message.assistant').last
    expect(answer).to_contain_text('12 тестов прошли')
    expect(answer.locator('.work-summary')).to_contain_text('Ход работы')
    # Closed: the steps are not even built until the reader asks for them.
    assert answer.locator('.tool-sequence').count() == 0
    page.screenshot(path=str(ARTIFACTS / "folded-answer.png"))
    answer.locator('.work-summary').click()
    expect(answer.locator('.work-body .tool-sequence')).to_have_count(1)
    # A running answer shows its steps as they happen.
    page.evaluate("""() => {
      const message = window.__fixture.session.messages.at(-1);
      message.complete = false;
      window.__fixture.session.status = 'running';
      window.__fixture.emit();
    }""")
    expect(answer.locator('.work-summary')).to_have_count(0)
    expect(answer.locator('.message-content > .tool-sequence')).to_have_count(1)
    # A note the app put after the final text (foreign words taken out) stays with the result: the
    # work still folds behind its row, the note under the answer.
    page.evaluate("""() => {
      const message = window.__fixture.session.messages.at(-1);
      message.complete = true;
      message.blocks.push({ type: 'notice', key: 'scriptFixed', detail: '接近', text: '' });
      window.__fixture.session.status = 'idle';
      window.__fixture.emit();
    }""")
    expect(answer.locator('.work-summary')).to_have_count(1)
    expect(answer.locator('.message-content > .tool-sequence')).to_have_count(0)
    expect(answer.locator('.message-content > .notice-block').last).to_contain_text('接近')


def test_activity_never_sticks_on_loading_and_work_time_counts(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => {
      const session = window.__fixture.session;
      session.status = 'running';
      session.stats = {...session.stats, total_elapsed: 10, turn_started: Date.now() / 1000 - 5};
      window.__fixture.emit();
    }""")
    page.locator('[data-action="show-activity"]').click()
    tile = page.locator('#details-content .stat-tile').first
    expect(tile).to_contain_text('Время работы')
    expect(tile).to_contain_text('15')
    # Waiting on a tool sends nothing, yet the clock moves on.
    page.wait_for_timeout(2100)
    expect(tile).to_contain_text('17')
    for _ in range(3):
        page.locator('[data-action="details-tab"][data-tab="files"]').click()
        page.locator('[data-action="details-tab"][data-tab="activity"]').click()
    expect(page.locator('#details-content')).not_to_contain_text('Загрузка')
    expect(page.locator('#details-content .stat-grid')).to_be_visible()
    page.screenshot(path=str(ARTIFACTS / "activity-panel.png"))


def test_change_card_can_be_closed_and_reopened(page):
    page.locator('[data-action="session"]').click()
    expect(page.locator('#change-card')).to_be_visible()
    page.locator('#change-card [data-action="toggle-change-card"]').click()
    expect(page.locator('#change-card')).to_be_hidden()
    expect(page.locator('#show-change-card')).to_be_visible()
    page.locator('#session-topline').screenshot(path=str(ARTIFACTS / "change-reopen.png"))
    page.locator('#show-change-card').click()
    expect(page.locator('#change-card')).to_be_visible()
    expect(page.locator('#show-change-card')).to_be_hidden()


def test_approval_card_shows_facts_not_console_keys(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => {
      const session = window.__fixture.session;
      session.status = 'waiting';
      session.question = {id: 'q1', kind: 'path_read_confirm', message: 'raw', view: {
        title: 'Внешний путь · чтение', rows: [['Путь', 'C:/x/logo.svg'], ['Инструмент', 'get_file_stats']],
        notes: ['Разрешение на чтение не разрешает запись.'],
        options: {y: 'Выполнить один раз', a: 'Разрешить инструменту get_file_stats чтение в любом месте'}}};
      window.__fixture.emit();
    }""")
    card = page.locator('#question')
    expect(card.locator('.question-header')).to_contain_text('Внешний путь · чтение')
    expect(card.locator('.question-facts')).to_contain_text('C:/x/logo.svg')
    expect(card).not_to_contain_text('raw')
    assert card.locator('[data-value="y"]').get_attribute('title') == 'Выполнить один раз'
    page.screenshot(path=str(ARTIFACTS / "approval-card.png"))


def test_a_double_click_answers_only_the_card_it_was_aimed_at(page):
    page.locator('[data-action="session"]').click()
    ask = """(id) => { const session = window.__fixture.session; session.status = 'waiting';
      session.question = {id, kind: 'tool_confirm', message: 'Run?', view: {title: 'Run ' + id, rows: [['$', 'echo ' + id]],
        notes: [], options: {}}}; window.__fixture.emit(); }"""
    answers = "() => window.__fixture.calls.filter((row) => row.method === 'answer').map((row) => row.args.question_id)"
    page.evaluate(ask, "q1")
    card = page.locator('#question')
    expect(card.locator('.question-header')).to_contain_text('Run q1')
    expect(card.locator('.question-command')).to_have_text('echo q1')  # the command line, kept as written
    card.locator('[data-value="y"]').click()
    page.wait_for_function(f"({answers})().length === 1")
    # The next card arrives under the pointer: the second click of the double click lands at once.
    page.evaluate(ask, "q2")
    expect(card.locator('.question-header')).to_contain_text('Run q2')
    box = card.locator('[data-value="y"]').bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.wait_for_timeout(200)
    assert page.evaluate(answers) == ["q1"]
    # A moment later it answers as usual.
    card.locator('[data-value="y"]').click()
    page.wait_for_function(f"({answers})().length === 2")
    assert page.evaluate(answers) == ["q1", "q2"]


AT_END = "(() => { const s = document.querySelector('#conversation-scroll'); return s.scrollHeight - s.scrollTop - s.clientHeight < 4; })()"
MORE_TEXT = r"""() => {
  const m = window.__fixture.session.messages.at(-1);
  m.blocks.push({type: 'content', text: 'Новый абзац ответа.\n\n'.repeat(25)});
  window.__fixture.emit();
}"""


def press(page, selector):
    """A click as a hand makes it. Playwright's own first moves the list to bring the node to the middle, which the chat takes
    for the reader going up. The chat follows what comes: pressed once the node has come to rest."""
    node, box = page.locator(selector).last, None
    for _ in range(100):
        before, box = box, node.bounding_box()
        if box and box == before:
            break
        page.wait_for_timeout(50)
    page.mouse.click(box["x"] + 40, box["y"] + box["height"] / 2)


def away(page):
    """The hand goes on to the next thing. Playwright brings that under the pointer at rest instead, and there a press that
    comes at once is not taken (aim.js)."""
    page.mouse.move(0, 0)


def test_chat_keeps_following_after_tools_are_opened(page):
    page.locator('[data-action="session"]').click()
    page.evaluate(r"""() => {
      const session = window.__fixture.session;
      session.status = 'running';
      const message = session.messages.at(-1);
      message.complete = false;
      message.blocks = Array.from({length: 40}, (_, i) => ({type: 'tool', name: 'read_file', args: {path: 'f' + i},
        state: 'done', result: 'строка\n'.repeat(60)}));
      window.__fixture.emit();
    }""")
    page.wait_for_function(AT_END)
    # Opening a group and a tool adds far more than a screen at once: down from the line that was pressed, which stays under
    # the hand. The next words of the agent go on from the end.
    for line in ('.tool-sequence > summary', '.tool-block > summary'):
        before = page.locator(line).last.bounding_box()["y"]
        press(page, line)
        page.wait_for_function("(line) => [...document.querySelectorAll(line)].at(-1).parentElement.open", arg=line)
        page.wait_for_timeout(250)
        assert abs(page.locator(line).last.bounding_box()["y"] - before) < 6 and not page.evaluate(AT_END)
        page.evaluate("window.__fixture.session.messages.at(-1).blocks.push({type: 'content', text: 'Ещё строка.'}); window.__fixture.emit()")
        page.wait_for_function(AT_END)
    press(page, '.tool-block > summary')  # closed again: the wheel is to turn the chat, not what the tool brought
    page.wait_for_function("!document.querySelector('.tool-block[open]')")
    page.evaluate(MORE_TEXT)
    page.wait_for_function(AT_END)
    # Scrolling up stops following; returning to the end resumes it.
    page.mouse.move(700, 400)
    page.mouse.wheel(0, -900)
    page.wait_for_timeout(250)
    page.evaluate(MORE_TEXT)
    page.wait_for_timeout(300)
    assert not page.evaluate(AT_END)
    page.mouse.wheel(0, 200000)
    page.wait_for_function(AT_END)
    page.evaluate(MORE_TEXT)
    page.wait_for_function(AT_END)


def test_svg_and_html_code_render_in_a_sandbox(page):
    page.locator('[data-action="session"]').click()
    page.evaluate(r"""() => {
      const message = window.__fixture.session.messages.at(-1);
      const svg ='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="90"><rect width="160" height="90" fill="#c96442">' +
        '<animate attributeName="width" values="20;160;20" dur="2s" repeatCount="indefinite"/></rect></svg>';
      const html = '<!doctype html><p id="x">static</p><p id="y"></p><script>document.getElementById("x").textContent = "from script";' +
        'document.getElementById("y").textContent = (() => { try { return parent.document.title ? "open" : "open"; } catch (e) { return "blocked"; } })();<' + '/script>';
      message.blocks.push({type: 'content', text: '```svg\n' + svg + '\n```\n\n```html\n' + html + '\n```'});
      window.__fixture.emit();
    }""")
    wraps = page.locator('.code-copy-wrap[data-preview]')
    expect(wraps).to_have_count(2)
    svg = wraps.nth(0)
    svg.locator('[data-action="preview-code"]').click()
    assert svg.locator('iframe.code-render').get_attribute('sandbox') == 'allow-scripts'
    expect(svg.locator('pre')).to_be_hidden()
    expect(page.frame_locator('.code-copy-wrap[data-preview="svg"] iframe').locator('rect')).to_have_count(1)
    html = wraps.nth(1)
    html.locator('[data-action="preview-code"]').click()
    frame = page.frame_locator('.code-copy-wrap[data-preview="html"] iframe')
    expect(frame.locator('#x')).to_have_text('from script')
    expect(frame.locator('#y')).to_have_text('blocked')
    page.wait_for_timeout(300)
    html.scroll_into_view_if_needed()
    page.screenshot(path=str(ARTIFACTS / "code-render.png"))
    svg.locator('[data-action="preview-code"]').click()
    expect(svg.locator('pre')).to_be_visible()
    expect(svg.locator('iframe')).to_have_count(0)


def test_the_mode_menu_holds_planning_research_and_the_prompt(page):
    """One Mode button beside the permission mode: its menu flips planning in place and stays open,
    opens the prompts with the way back, and the button's badge counts what is switched on there."""
    page.locator('[data-action="session"]').click()
    button = page.locator('#mode-button')
    expect(button).to_contain_text('Режим')
    expect(button.locator('.mode-count')).to_have_count(0)
    button.click()
    plan = page.locator('#popover .mode-menu [data-action="toggle-planning"]')
    expect(plan).to_have_attribute('aria-checked', 'true')
    expect(page.locator('#popover .mode-menu [data-action="toggle-research"]')).to_have_attribute('aria-checked', 'false')
    plan.click()
    expect(plan).to_have_attribute('aria-checked', 'false')
    # For this chat: Settings stay as they are for the others (test_chat_mode_page.py).
    assert page.evaluate("window.__fixture.calls.filter((c) => c.method === 'chat_mode').at(-1).args.mode") == {"planning_enabled": False}
    # A plan switched off is nothing "on": the button's tip says it, its number does not count it.
    expect(button.locator('.mode-count')).to_have_count(0)
    expect(button).to_have_attribute('title', re.compile('Без плана'))
    page.locator('#popover [data-action="prompt-menu"]').click()
    expect(page.locator('#popover .prompt-menu')).to_be_visible()
    page.locator('#popover .menu-back').click()
    expect(page.locator('#popover .mode-menu')).to_be_visible()
    # A second click on the button closes its menu, and the prompts opened from it too.
    button.click()
    expect(page.locator('#popover')).to_be_hidden()
    button.click()
    page.locator('#popover [data-action="prompt-menu"]').click()
    button.click()
    expect(page.locator('#popover')).to_be_hidden()
    permission = page.locator('#permission-button')
    permission.click()
    expect(page.locator('#popover')).to_be_visible()
    permission.click()
    expect(page.locator('#popover')).to_be_hidden()


def test_the_chat_column_grows_with_the_text_size(page):
    """A larger text keeps the same layout: the composer widens with it, so its controls stay on one
    line instead of pushing the model and the send button to a second one."""
    preload(page, settings={"font_size": 18, "deep_research": True, "active_system_prompt": "role-concise"})
    page.set_viewport_size({"width": 1700, "height": 900})
    page.locator(".session-row, [data-action='open-session']").first.click()
    assert abs(page.locator("#composer-area").bounding_box()["width"] - 850 * 18 / 15) < 2
    # Both buttons measured in one go: asked one after the other, the page may move between the two
    # (the chat is still settling after it opened), and the one line looks like two.
    apart = page.evaluate("""() => { const box = (id) => document.querySelector(id).getBoundingClientRect();
      const mode = box('#mode-button'), send = box('#send-button');
      return Math.abs(mode.y + mode.height / 2 - (send.y + send.height / 2)); }""")
    assert apart < 4  # one line


STRATA_SAMPLE = {
    "engine": {"model": "swift-1.5-iq3_xxs", "version": "0.1.59", "context": 493216, "kv": "int8", "drafting": "mtp", "images": True},
    "live": {"state": "reading", "queued": 0, "phase": "reading the prompt", "prompt_tokens": 130550, "prompt_read": 32768,
             "prompt_total": 130550, "generated": 0, "elapsed_s": 20.9, "tok_s": None, "tok_s_mean": None, "prefill_tok_s_mean": 1920.8},
    "requests": [{"time": 1.0, "decode_tok_s": 48.9, "prompt_ms": 63143.4, "hit_rate": 0.857, "output_tokens": 347}],
    "totals": {"requests": 1, "output_tokens": 347, "prompt_tokens": 130550, "drafts_offered": 326, "drafts_accepted": 211},
    "hardware": {"gpu_util": 100, "gpu_mem_used": 16777420800, "gpu_mem_total": 17171480576, "gpu_temp": 50, "gpu_power": 173.6,
                 "cpu": 44.8, "ram_used": 66166042624, "ram_total": 67801001984},
    "hardware_static": {"gpu_name": "NVIDIA GeForce RTX 4080 SUPER", "cpu_name": "AMD Ryzen 7 7800X3D 8-Core Processor"},
    "history": {"tok_s": [0, 20, 58.7, 42.4, 57.5], "gpu_util": [2, 99, 100]},
}


def test_strata_server_state_shows_in_activity_and_status(page):
    from sim_gui.services.server_metrics import summarize
    summary = summarize(STRATA_SAMPLE)
    assert summary["totals"]["draft_acceptance"] == 0.647 and summary["last"]["decode_tok_s"] == 48.9
    page.locator('[data-action="session"]').click()
    page.evaluate("""(metrics) => {
      window.__fixture.serverMetrics = metrics;
      window.__fixture.session.status = 'running';
      window.__fixture.emit();
    }""", summary)
    page.locator('[data-action="show-activity"]').click()
    panel = page.locator('#details-content .server-panel')
    expect(panel).to_contain_text('Сервер модели')
    expect(panel).to_contain_text('Читает промпт 25%')
    expect(panel).to_contain_text('32 768 / 130 550')
    expect(panel).to_contain_text('RTX 4080 SUPER')
    expect(page.locator('#run-status')).to_contain_text('Читает промпт 25%')
    page.screenshot(path=str(ARTIFACTS / "server-panel.png"))
    page.evaluate("window.__fixture.serverMetrics = null")
    page.wait_for_timeout(1800)
    expect(page.locator('#details-content .server-panel')).to_have_count(0)


def test_images_are_pasted_or_dropped_into_the_composer(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("""async () => {
      const canvas = document.createElement('canvas');
      canvas.width = 40; canvas.height = 30;
      canvas.getContext('2d').fillRect(0, 0, 40, 30);
      const blob = await new Promise((done) => canvas.toBlob(done, 'image/png'));
      window.__picture = new File([blob], 'shot.png', { type: 'image/png' });
      const paste = new DataTransfer();
      paste.items.add(window.__picture);
      document.querySelector('#prompt').dispatchEvent(new ClipboardEvent('paste', { clipboardData: paste, bubbles: true }));
    }""")
    expect(page.locator('#attachments .image-chip')).to_have_count(1)
    page.evaluate("""() => {
      const drop = new DataTransfer();
      drop.items.add(window.__picture);
      window.dispatchEvent(new DragEvent('drop', { dataTransfer: drop, bubbles: true, cancelable: true }));
    }""")
    expect(page.locator('#attachments .image-chip')).to_have_count(2)
    page.locator('#attachments [data-action="remove-image"]').first.click()
    expect(page.locator('#attachments .image-chip')).to_have_count(1)
    expect(page.locator('#send-button')).to_be_enabled()
    page.locator('#send-button').click()
    images = page.evaluate("window.__fixture.calls.findLast(call => call.method === 'send').args.images")
    assert len(images) == 1 and images[0]["data"].startswith("data:image/png;base64,") and images[0]["thumb"].startswith("data:image/jpeg")
    expect(page.locator('#attachments .image-chip')).to_have_count(0)


def paste_picture(page, name):
    page.evaluate("""async (name) => {
      const canvas = document.createElement('canvas');
      canvas.width = 20; canvas.height = 20;
      const blob = await new Promise((done) => canvas.toBlob(done, 'image/png'));
      const paste = new DataTransfer();
      paste.items.add(new File([blob], name, { type: 'image/png' }));
      document.querySelector('#prompt').dispatchEvent(new ClipboardEvent('paste', { clipboardData: paste, bubbles: true }));
    }""", name)


def test_a_pasted_picture_stays_with_its_chat(page):
    # A picture pasted into one chat went with the next message of whichever chat was opened next.
    chips = page.locator('#attachments .image-chip')
    page.locator('[data-action="session"]').click()
    paste_picture(page, 'private.png')
    expect(chips).to_have_count(1)
    page.locator('[data-action="new"]').first.click()
    expect(chips).to_have_count(0)
    page.locator('[data-action="session"]').first.click()
    expect(chips).to_have_count(1)
    # One pasted into a new chat waits there while another chat is open, and once it is sent the
    # next new chat starts without it.
    page.locator('[data-action="new"]').first.click()
    paste_picture(page, 'sent.png')
    page.locator('[data-action="session"]').first.click()
    page.locator('[data-action="new"]').first.click()
    expect(chips).to_have_count(1)
    page.locator('#prompt').fill('look at this')
    page.locator('#send-button').click()
    expect(chips).to_have_count(0)
    page.locator('[data-action="session"]').first.click()
    expect(chips).to_have_count(0)
    page.locator('[data-action="new"]').first.click()
    expect(page.locator('#prompt')).to_have_value('')
    expect(chips).to_have_count(0)
    # And the next one pasted there stays in that new chat, not in the chat the message made.
    paste_picture(page, 'next.png')
    expect(chips).to_have_count(1)
    page.locator('[data-action="session"]').first.click()
    expect(chips).to_have_count(0)


def test_stop_thinking_is_offered_only_while_the_model_thinks(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => {
      const session = window.__fixture.session;
      session.status = 'running';
      session.messages.push({id: 'live', role: 'assistant', complete: false, blocks: [{type: 'thinking', text: 'I keep circling'}]});
      window.__fixture.emit();
    }""")
    button = page.locator('#run-status [data-action="stop-thinking"]')
    expect(button).to_have_text('Прервать размышления')
    button.click()
    assert page.evaluate("window.__fixture.calls.some(call => call.method === 'stop_thinking')")
    expect(button).to_have_count(0)
    page.evaluate("""() => {
      window.__fixture.session.messages.at(-1).blocks.push({type: 'content', text: 'Answer'});
      window.__fixture.emit();
    }""")
    page.wait_for_timeout(3200)
    expect(page.locator('#run-status [data-action="stop-thinking"]')).to_have_count(0)


def test_a_started_session_opens_from_its_call(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => {
      const session = window.__fixture.session;
      session.status = 'running';
      session.messages.push({id: 'spawn', role: 'assistant', complete: false, blocks: [{type: 'tool', name: 'start_session',
        args: {title: 'Fix parser', task: 'Fix it'}, state: 'done',
        result: 'Started session "Fix parser" (id: 0123456789abcdef0123456789abcdef) in C:/p.'}]});
      window.__fixture.emit();
    }""")
    page.locator('.tool-sequence > summary').last.click()
    page.locator('.tool-block > summary').last.click()
    expect(page.locator('.tool-block').last.locator('.tool-description')).to_have_text('Fix parser')
    open_button = page.locator('.tool-open-session')
    expect(open_button).to_have_attribute('data-id', '0123456789abcdef0123456789abcdef')
    expect(open_button).to_contain_text('Открыть сессию')


def test_skills_install_view_and_remove_from_settings(page):
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="skills"]').click()
    expect(page.locator('#settings-main')).to_contain_text('Тестовая папка (для проверки)')
    page.locator('#skill-url').fill('https://github.com/owner/repo/tree/main/skills/demo-skill')
    page.locator('[data-action="skill-install"][data-kind="github"]').click()
    expect(page.locator('#skill-report')).to_contain_text('Установлено: demo-skill')
    expect(page.locator('#skill-report')).to_contain_text('Пропущено: bad: no SKILL.md')
    install = page.evaluate("window.__fixture.calls.findLast(call => call.method === 'skill_install').args")
    assert install["target"] == "user" and install["kind"] == "github" and install["url"].endswith("demo-skill")
    item = page.locator('.skill-item').filter(has_text='demo-skill')
    expect(item.locator('.skill-source')).to_have_text('основная')
    item.locator('[data-action="skill-view"]').click()
    expect(item.locator('.skill-text')).to_contain_text('# Demo body')
    page.locator('[data-action="skill-install"][data-kind="github"]').click()
    expect(page.locator('#skill-report')).to_contain_text('Уже установлены: demo-skill')
    page.locator('[data-action="skill-replace"]').click()
    expect(page.locator('#skill-report')).to_contain_text('Установлено: demo-skill')
    page.locator('.modal').screenshot(path=str(ARTIFACTS / "skills-page.png"))
    remove = page.locator('.skill-item').filter(has_text='demo-skill').locator('[data-action="skill-remove"]')
    remove.dblclick()  # it asks for another press, in words, and a double click is one
    expect(remove).to_have_text('Нажми ещё раз, чтобы удалить')
    expect(page.locator('.skill-item').filter(has_text='demo-skill')).to_have_count(1)
    remove.click()
    expect(page.locator('.skill-item').filter(has_text='demo-skill')).to_have_count(0)
    expect(page.locator('#skill-report')).to_contain_text('Удалено: demo-skill')


def test_skills_can_go_into_a_folder_i_choose(page):
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="skills"]').click()
    page.locator('#skill-place > summary').click()
    expect(page.locator('#skill-custom')).to_be_hidden()
    page.locator('[data-setting="skills_install_target"]').select_option("custom")
    expect(page.locator('#skill-custom')).to_be_visible()
    page.locator('[data-action="skill-choose-folder"]').click()
    expect(page.locator('#skill-custom-path')).to_have_text('D:/my-skills')
    page.locator('#skill-url').fill('https://github.com/owner/repo')
    page.locator('[data-action="skill-install"][data-kind="github"]').click()
    expect(page.locator('#skill-report')).to_contain_text('D:/my-skills')
    install = page.evaluate("window.__fixture.calls.findLast(call => call.method === 'skill_install').args")
    assert install["target"] == "custom" and install["custom"] == "D:/my-skills"
    page.locator('.modal').screenshot(path=str(ARTIFACTS / "skills-custom.png"))
    page.locator('[data-action="save-settings"]').click()
    assert page.evaluate("window.__fixture.settings.skills_custom_path") == "D:/my-skills"


def test_generation_tab_with_presets_and_own_values(page):
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="generation"]').click()
    expect(page.locator('#param-summary')).to_contain_text('Все параметры — как на сервере')
    temperature = page.locator('[data-param="temperature"]')
    expect(temperature).to_have_class('param-row off')
    expect(temperature.locator('[data-sampling]')).to_have_attribute('placeholder', '1')
    expect(temperature.locator('[data-sampling]')).to_be_disabled()
    expect(temperature).to_be_hidden()  # the presets are enough for most: the parameters wait folded
    page.locator('[data-more="sampling"] > summary').click()
    page.locator('[data-preset="precise"]').click()
    expect(page.locator('[data-preset="precise"]')).to_have_class('preset-chip active')
    expect(temperature.locator('[data-sampling]')).to_have_value('0.2')
    expect(page.locator('#param-summary')).to_contain_text('Температура 0,2')
    expect(page.locator('#param-summary')).to_contain_text('Min-p 0,05')
    # A parameter without a slider is switched on and typed.
    page.locator('[data-param-toggle="max_tokens"]').check()
    page.locator('[data-param="max_tokens"] [data-sampling]').fill('2048')
    away(page)
    page.locator('[data-param-toggle="top_k"]').check()
    page.locator('[data-param="top_k"] [data-param-range]').fill('30')
    expect(page.locator('[data-param="top_k"] [data-sampling]')).to_have_value('30')
    expect(page.locator('[data-preset="precise"]')).not_to_have_class('preset-chip active')
    page.locator('.param-advanced summary').click()
    page.locator('#setting-sampling_extra').fill('{"typical_p": 0.9')
    expect(page.locator('#sampling-extra-note')).to_have_class('error')
    page.locator('#setting-sampling_extra').fill('{"typical_p": 0.9}')
    expect(page.locator('#param-summary')).to_contain_text('typical_p')
    page.locator('.modal').screenshot(path=str(ARTIFACTS / "generation-light.png"))
    page.locator('[data-action="save-settings"]').click()
    assert page.evaluate("window.__fixture.settings.sampling") == {
        "temperature": 0.2, "top_p": 0.9, "top_k": 30, "min_p": 0.05, "max_tokens": 2048}
    assert page.evaluate("window.__fixture.settings.sampling_extra") == '{"typical_p": 0.9}'
    page.evaluate("document.documentElement.dataset.theme = 'dark'")
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="generation"]').click()
    expect(page.locator('[data-param="max_tokens"] [data-sampling]')).to_have_value('2048')
    page.locator('.modal').screenshot(path=str(ARTIFACTS / "generation-dark.png"))
    page.locator('[data-action="sampling-reset"]').click()
    expect(page.locator('#param-summary')).to_contain_text('Все параметры — как на сервере')
    page.locator('[data-action="save-settings"]').click()
    assert page.evaluate("window.__fixture.settings.sampling") == {}


@pytest.mark.parametrize("height,scale", [(940, "1"), (620, "1"), (620, "1.35")])
def test_settings_menu_fits_short_windows_and_large_text(page, height, scale):
    page.set_viewport_size({"width": 1440, "height": height})
    page.evaluate(f"document.documentElement.style.setProperty('--text-scale', '{scale}')")
    page.keyboard.press("Control+,")  # with a wide font the sidebar's own link may be folded away in so low a window
    page.locator('#settings-nav').wait_for()
    layout = page.evaluate("""() => {
      const nav = document.querySelector('#settings-nav'), footer = document.querySelector('.settings-footer');
      const about = nav.querySelector('[data-tab="about"]');
      nav.scrollTop = nav.scrollHeight;
      const n = nav.getBoundingClientRect(), a = about.getBoundingClientRect(), f = footer.getBoundingClientRect();
      return {navBottom: n.bottom, footerTop: f.top, aboutTop: a.top, aboutBottom: a.bottom, navTop: n.top,
              buttons: nav.querySelectorAll('button').length};
    }""")
    assert layout["buttons"] == 35  # Accessibility, Notifications, Extensions, Schedule, Tray, Icons, Profiles, Hooks, Statistics, Voice, Console, Webhooks, Research, Experimental, Commands, Model servers, Proxies, Bug bounty, Locks and Devices joined the tabs
    assert layout["navBottom"] <= layout["footerTop"] + 1
    assert layout["navTop"] <= layout["aboutTop"] and layout["aboutBottom"] <= layout["navBottom"] + 1
    page.locator('.modal').screenshot(path=str(ARTIFACTS / f"settings-menu-{height}-{scale}.png"))


def test_browser_tab_only_watches_while_the_agent_works(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => {
      window.__fixture.browserStarted = true;
      window.__fixture.session.status = 'running';
      window.__fixture.emit();
    }""")
    page.locator('[data-action="toggle-details"]').click()
    page.locator('[data-action="details-tab"][data-tab="browser"]').click()
    image = page.locator('.browser-image')
    expect(image).to_be_visible()
    expect(page.locator('.browser-lock')).to_be_visible()
    expect(page.locator('.browser-status')).to_contain_text('Агент работает с этой страницей')
    for control in ('[data-browser="close"]', '[data-browser="refresh"]', '.browser-url', '[data-browser="new_tab"]'):
        expect(page.locator(control)).to_be_disabled()
    actions = "window.__fixture.calls.filter(call => call.method === 'browser' && call.args.action !== 'frame').map(call => call.args.action)"
    image.hover()
    page.mouse.wheel(0, 400)
    image.click(force=True)
    page.keyboard.type("x")
    page.wait_for_timeout(400)
    assert page.evaluate(actions) == []
    page.screenshot(path=str(ARTIFACTS / "browser-watching.png"))
    page.locator('[data-browser="takeover"]').click()
    expect(page.locator('.browser-lock')).to_be_hidden()
    image.click()
    page.wait_for_function("window.__fixture.calls.some(call => call.method === 'browser' && call.args.action === 'click')")
    # The turn ends: control comes back by itself, and the next turn starts watching again.
    page.evaluate("window.__fixture.session.status = 'idle'; window.__fixture.emit()")
    page.wait_for_timeout(1300)
    expect(page.locator('[data-browser="refresh"]')).to_be_enabled()
    page.evaluate("window.__fixture.session.status = 'running'; window.__fixture.emit()")
    expect(page.locator('.browser-lock')).to_be_visible(timeout=3000)


def test_browser_control_goes_back_to_the_agent_and_opens_in_a_tab(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => {
      window.__fixture.browserStarted = true;
      window.__fixture.session.status = 'running';
      window.__fixture.emit();
    }""")
    page.locator('[data-action="toggle-details"]').click()
    page.locator('[data-action="details-tab"][data-tab="browser"]').click()
    side = page.locator('#details-content')
    side.locator('[data-browser="takeover"]').click()
    expect(side.locator('.browser-driving')).to_be_visible()
    image = side.locator('.browser-image')
    image.dblclick()
    # Both clicks of a double click reach the page, the second as a double click.
    page.wait_for_function("window.__fixture.calls.filter(call => call.method === 'browser' && call.args.action === 'click').length >= 2")
    counts = page.evaluate("window.__fixture.calls.filter(call => call.args?.action === 'click').map(call => call.args.args.count)")
    assert counts[-2:] == [1, 2]
    side.locator('[data-browser="giveback"]').click()
    expect(side.locator('.browser-driving')).to_be_hidden()
    expect(side.locator('.browser-lock')).to_be_visible()
    # The large view: its own tab beside Code, the same browser and the same guard.
    side.locator('[data-browser="open-page"]').click()
    # It keeps to its side, next to Code (Settings -> Appearance), and never scrolls away.
    expect(page.locator('#tabs-left [data-action="browser-tab"]')).to_be_visible()
    big = page.locator('#browser-tab-content')
    expect(big.locator('.browser-image')).to_be_visible()
    expect(big.locator('.browser-lock')).to_be_visible()
    assert big.locator('.browser-image').bounding_box()["width"] > image.bounding_box()["width"]
    big.locator('[data-browser="takeover"]').click()
    expect(big.locator('.browser-driving')).to_be_visible()
    expect(side.locator('.browser-driving')).to_be_visible()
    page.screenshot(path=str(ARTIFACTS / "browser-tab.png"))
    page.locator('#code-tab').click()
    expect(big).to_be_hidden()
    page.locator('#tabs-left [data-action="browser-tab-close"]').click()
    expect(page.locator('[data-action="browser-tab"]')).to_have_count(0)


def sends(page):
    return page.evaluate("window.__fixture.calls.filter(call => call.method === 'send').length")


def wait_sent(page, count=1, timeout=3.0):
    """The page's CSP forbids the eval behind wait_for_function's polling."""
    import time
    deadline = time.monotonic() + timeout
    while sends(page) < count:
        assert time.monotonic() < deadline, "the message was not sent"
        page.wait_for_timeout(50)


def test_a_message_leaves_at_once_and_can_be_taken_back(page):
    page.locator('[data-action="settings"]').click()
    page.locator('[data-setting="send_delay_ms"]').select_option("1000")
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator('.modal')).to_have_count(0)  # saved and applied, not only sent
    assert page.evaluate("window.__fixture.settings.send_delay_ms") == "1000"
    page.locator('[data-action="session"]').click()
    expect(page.locator('#messages')).to_contain_text('Готово.')
    before = page.locator('#messages').inner_text()
    cancelled = "window.__fixture.calls.filter(call => call.method === 'cancel').map(call => call.args)"
    for number, take_back in enumerate((page.locator('#send-button').click, lambda: page.keyboard.press('Escape')), 1):
        page.locator('#prompt').fill('Случайно отправленный текст')
        page.locator('#prompt').press('Enter')
        wait_sent(page, number, timeout=0.5)
        assert page.evaluate("window.__fixture.calls.filter(call => call.method === 'send').at(-1).args.undo") == 1000
        expect(page.locator('#prompt')).to_have_value('')  # free for the next message
        expect(page.locator('#messages')).to_contain_text('Случайно')
        expect(page.locator('#send-button')).to_have_class('send-button pending')
        expect(page.locator('#composer-hint')).to_contain_text('Esc')
        take_back()
        expect(page.locator('#prompt')).to_have_value('Случайно отправленный текст')
        expect(page.locator('#send-button')).not_to_have_class('send-button pending')
        assert page.evaluate(cancelled) == [{"id": "fixture-session", "undo": True}] * number
        expect(page.locator('#messages')).not_to_contain_text('Случайно')
        assert page.locator('#messages').inner_text() == before
    # The same key twice sends once; after that time the message can only be stopped.
    page.locator('#prompt').press('Enter')
    page.locator('#prompt').press('Enter')
    page.wait_for_timeout(1300)
    assert sends(page) == 3 and len(page.evaluate(cancelled)) == 2
    expect(page.locator('#send-button')).not_to_have_class('send-button pending')
    # What is typed right after a message is the next one, and Enter sends it.
    page.locator('#prompt').fill('Второе')
    page.locator('#prompt').press('Enter')
    page.wait_for_timeout(100)
    page.locator('#prompt').press_sequentially('Третье')
    page.locator('#prompt').press('Enter')
    wait_sent(page, 5)
    assert len(page.evaluate(cancelled)) == 2


def test_a_message_for_an_agent_at_work_waits_and_can_be_taken_back(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("window.__fixture.settings.send_delay_ms = 1000; window.__fixture.send('settings', window.__fixture.settings); window.__fixture.session.status = 'running'; window.__fixture.emit()")
    expect(page.locator('#run-status')).to_be_visible()
    page.locator('#prompt').fill('Случайно отправленный текст')
    page.locator('#prompt').press('Enter')
    expect(page.locator('#send-button')).to_have_class('send-button pending')
    page.locator('#send-button').click()
    page.wait_for_timeout(1300)
    assert sends(page) == 0
    expect(page.locator('#prompt')).to_have_value('Случайно отправленный текст')
    # Esc takes it back too; typing again means the Enter was an accident.
    page.locator('#prompt').press('Enter')
    page.keyboard.press('Escape')
    page.locator('#prompt').press('Enter')
    page.locator('#prompt').press_sequentially('!')
    page.wait_for_timeout(1300)
    assert sends(page) == 0
    expect(page.locator('#prompt')).to_have_value('Случайно отправленный текст!')
    # It leaves after the delay, or at once with a second Enter.
    page.locator('#prompt').press('Enter')
    page.wait_for_timeout(400)
    assert sends(page) == 0
    wait_sent(page)
    page.evaluate("window.__fixture.session.status = 'running'; window.__fixture.emit()")
    page.locator('#prompt').fill('Второе')
    page.locator('#prompt').press('Enter')
    page.locator('#prompt').press('Enter')
    page.wait_for_timeout(150)
    assert sends(page) == 2


def test_stop_while_the_engine_connects_returns_the_message(page):
    page.locator('[data-action="session"]').click()
    page.locator('#prompt').fill('Сообщение, которое не дошло')
    page.locator('#prompt').press('Enter')
    wait_sent(page)
    page.evaluate("window.__fixture.session.status = 'starting'; window.__fixture.emit()")
    expect(page.locator('#run-status [data-action="withdraw"]')).to_be_visible()
    page.locator('#stop-button').click()
    expect(page.locator('#prompt')).to_have_value('Сообщение, которое не дошло')
    expect(page.locator('#messages')).not_to_contain_text('Ответ агента')
    assert page.evaluate("window.__fixture.calls.filter(call => call.method === 'cancel').length") == 1


def test_new_chat_draft_follows_the_reader(page):
    page.locator('#prompt').fill('Недописанная задача')
    # A look at another chat and back keeps the text of the new one.
    page.locator('[data-action="session"]').click()
    expect(page.locator('#prompt')).to_have_value('')
    page.locator('[data-action="new"]').first.click()
    expect(page.locator('#prompt')).to_have_value('Недописанная задача')
    # Picking a workspace's + moves the text into that new chat.
    page.locator('.workspace-hint').click()
    page.locator('[data-action="workspace-add-folder"]').click()
    page.locator('#workspace-name').fill('Другой проект')
    page.locator('[data-action="workspace-save"]').click()
    expect(page.locator('#composer-project')).to_contain_text('folder-1')
    expect(page.locator('#prompt')).to_have_value('Недописанная задача')
    page.locator('[data-action="session"]').click()
    page.locator('.workspace-row').hover()
    page.locator('[data-action="workspace-chat"]').first.click()
    expect(page.locator('#prompt')).to_have_value('Недописанная задача')
    # A chat's own draft never moves to another chat.
    page.locator('[data-action="session"]').click()
    page.locator('#prompt').fill('Ответ в старой сессии')
    page.locator('.workspace-row').hover()
    page.locator('[data-action="workspace-chat"]').first.click()
    expect(page.locator('#prompt')).to_have_value('Недописанная задача')


def test_prompt_library_home_cards_menu_and_settings(page):
    cards = page.locator('#suggestions .suggestion')
    expect(cards).to_have_count(6)
    expect(cards.first).to_contain_text('Проверить на уязвимости')
    cards.nth(2).click()
    text = page.locator('#prompt').input_value()
    assert text.startswith('Найди в этом проекте настоящие ошибки') and 'Три подтверждённых бага' in text
    # A system prompt rides on every message: chosen from the Mode menu's prompts.
    page.locator('#mode-button').click()
    page.locator('#popover [data-action="prompt-menu"]').click()
    page.locator('#popover [data-action="prompt-role"][data-id="role-security"]').click()
    expect(page.locator('#mode-button')).to_have_attribute('title', re.compile('Аудитор безопасности'))
    expect(page.locator('#mode-button .mode-count')).to_have_text('1')
    page.locator('#prompt').fill('Проверь вход')
    page.locator('#prompt').press('Enter')
    wait_sent(page)
    sent = page.evaluate("window.__fixture.calls.findLast(call => call.method === 'send').args.system_prompt")
    assert sent.startswith('Ты аудитор безопасности')
    # Own prompts, edits and hiding built-ins.
    page.locator('#mode-button').click()
    page.locator('#popover [data-action="prompt-menu"]').click()
    page.locator('#popover [data-action="prompt-manage"]').click()
    expect(page.locator('#settings-main')).to_contain_text('Системные промпты')
    page.locator('[data-action="prompt-new"][data-kind="task"]').click()
    away(page)
    page.locator('[data-action="prompt-done"]').click()
    expect(page.locator('#prompt-error')).to_contain_text('Нужны название и текст')
    page.locator('#prompt-name').fill('Проверка миграций')
    page.locator('#prompt-text').fill('Проверь миграции базы: ')
    page.locator('[data-action="prompt-icon"][data-icon="layers"]').click()
    page.locator('#prompt-home').check()
    page.locator('[data-action="prompt-done"]').click()
    page.locator('[data-action="prompt-delete"][data-id="task-new"]').click()
    page.locator('[data-action="prompt-edit"][data-id="task-leaks"]').click()
    page.locator('#prompt-name').fill('Утечки')
    page.locator('[data-action="save-settings"]').click()
    settings = page.evaluate("window.__fixture.settings")
    own = {row["id"]: row for row in settings["custom_prompts"]}
    assert "task-leaks" in own and own["task-leaks"]["name"] == "Утечки"
    mine = next(row for row in settings["custom_prompts"] if row["name"] == "Проверка миграций")
    assert mine["kind"] == "task" and mine["home"] and mine["icon"] == "layers"
    assert settings["hidden_prompts"] == ["task-new"]
    page.locator('[data-action="new"]').first.click()
    expect(page.locator('#suggestions')).not_to_contain_text('Создать что-то новое')
    page.locator('#suggestions .suggestion', has_text='Проверка миграций').click()
    prompt = page.locator('#prompt')
    expect(prompt).to_have_value('Проверь миграции базы:')
    assert prompt.evaluate("node => node.selectionStart") == len('Проверь миграции базы:')


def test_other_models_settings_keep_keys_out_of_the_page(page):
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="external"]').click()
    expect(page.locator('#settings-main')).to_contain_text('Моделей пока нет')
    page.locator('[data-action="ext-add"][data-preset="openrouter"]').click()
    page.locator('[data-ext="api_key"]').fill('sk-or-secret-123')
    page.locator('[data-action="ext-test"]').click()
    expect(page.locator('.ext-result')).to_contain_text('Работает')
    page.evaluate("window.__fixtureServerModels = ['gpt-test', 'gpt-mini']")
    page.locator('[data-ext-card] [data-model-show]').click()
    page.locator('[data-model-name="gpt-mini"]').click()
    expect(page.locator('[data-ext="model"]')).to_have_value('gpt-mini')
    expect(page.locator('[data-ext="api_key"]')).to_have_value('sk-or-secret-123')
    page.locator('[data-ext="description"]').fill('Сложные архитектурные вопросы')
    page.locator('[data-ext="access"]').select_option('read')
    page.locator('[data-action="ext-add"][data-preset="local"]').click()
    page.locator('[data-ext="host"]').nth(1).fill('http://down.local:8080/v1')
    page.locator('[data-action="ext-test"]').nth(1).click()
    expect(page.locator('.ext-result.error')).to_contain_text('refused')
    page.locator('[data-action="ext-remove"]').nth(1).click()
    page.locator('[data-setting="external_agents_enabled"]').check()
    page.locator('[data-action="save-settings"]').click()
    settings = page.evaluate("window.__fixture.settings")
    assert settings["external_agents_enabled"] is True
    [row] = settings["external_agents"]
    assert (row["name"], row["model"], row["access"], row["host"]) == ("OpenRouter", "gpt-mini", "read", "https://openrouter.ai/api/v1")
    assert row["description"] == "Сложные архитектурные вопросы"
    test = page.evaluate("window.__fixture.calls.find(call => call.method === 'external_test').args.profile")
    assert test["api_key"] == "sk-or-secret-123" and test["name"] == "OpenRouter"


def test_an_answer_about_a_model_may_come_after_the_settings_were_closed(page):
    """Nothing is asked and nothing breaks then: the page itself says so at its end (uiErrors)."""
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="external"]').click()
    page.locator('[data-action="ext-add"][data-preset="openrouter"]').click()
    page.locator('[data-ext="api_key"]').fill('sk-or-secret-123')
    page.locator('[data-ext="model"]').fill('some/model')
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator(".settings-modal")).to_have_count(0)
    page.wait_for_timeout(1500)
    assert page.evaluate("window.uiErrors") == []


def test_context_meter_says_whose_count_it_shows(page):
    page.locator('[data-action="session"]').click()
    indicator = page.locator('.context-indicator')
    expect(indicator).to_contain_text('≈')
    assert 'оценка' in indicator.get_attribute('title')
    page.evaluate("Object.assign(window.__fixture.session.stats, {context_used: 52000, context_exact: true}); window.__fixture.emit()")
    expect(indicator).to_contain_text('52')
    expect(indicator).not_to_contain_text('≈')
    assert 'по данным сервера' in indicator.get_attribute('title')


def test_context_compaction_reads_as_its_own_step(page):
    page.evaluate("""() => {
      const blocks = window.__fixture.session.messages[1].blocks;
      blocks.splice(1, 0, {type: "tool", name: "compact_context", call_id: "k1", state: "done",
        args: {trigger: "auto", before: 142173, limit: 200000},
        result: ["≈142173 → ≈38210 tokens · summary written by the model", "", "## Task and intent", "Fix the parser."].join(String.fromCharCode(10))});
    }""")
    page.locator('[data-action="session"]').click()
    page.locator('.work-summary').first.click()
    page.locator('.tool-sequence > summary').first.click()
    block = page.locator('.tool-block', has_text='Сжатие контекста')
    expect(block.locator('.tool-name')).to_have_text('Сжатие контекста')
    expect(block.locator('.tool-description')).to_contain_text('автоматически · 142')
    block.locator('summary').click()
    expect(block).to_contain_text('≈142173 → ≈38210')
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    expect(page.locator('#settings-main')).to_contain_text('Автоматическое сжатие контекста')
    page.locator('[data-setting="compact_trigger_percent"]').fill('70')
    page.locator('[data-action="save-settings"]').click()
    assert page.evaluate("window.__fixture.settings.compact_trigger_percent") == 70


def test_markdown_shows_in_the_prompt_box_while_typing(page):
    prompt = page.locator('#prompt')
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    page.locator('[data-setting="composer_markdown"]').check()
    page.locator('[data-action="save-settings"]').click()
    assert page.evaluate('window.__fixture.settings.composer_markdown')
    page.keyboard.press('Escape')
    prompt.click()
    # Code with a long line that wraps, bold, a heading, a list and inline code.
    page.keyboard.insert_text("# Задача\nСделай **важное** и `быстро`:\n- пункт\n```python\n"
                              + "print('очень длинная строка ' * 20)\n```\nКонец " + "слово " * 60)
    field = page.locator('.prompt-field')
    expect(field).to_have_class(re.compile(r'md-live'))
    for selector in ('.md-heading', '.md-strong', '.md-inline-code', '.md-list', '.md-code', '.md-fence'):
        expect(page.locator('.prompt-mirror ' + selector).first).to_be_attached()
    assert page.evaluate("getComputedStyle(document.querySelector('#prompt')).color") == "rgba(0, 0, 0, 0)"
    # The mirror wraps exactly like the textarea: the same height of text, scrolled the same.
    sizes = page.evaluate("""() => {
      const area = document.querySelector('#prompt'), mirror = document.querySelector('.prompt-mirror');
      const text = mirror.firstElementChild, style = getComputedStyle(mirror);
      return {area: area.scrollHeight, text: text.offsetHeight - 60 + parseFloat(style.paddingTop) + parseFloat(style.paddingBottom),
              top: [area.scrollTop, mirror.scrollTop], width: [area.clientWidth, mirror.clientWidth]};
    }""")
    assert abs(sizes["area"] - sizes["text"]) <= 2 and sizes["top"][0] == sizes["top"][1] and sizes["width"][0] == sizes["width"][1]
    page.screenshot(path=str(ARTIFACTS / "prompt-markdown.png"))
    # Switched off: a plain textarea again.
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    page.locator('[data-setting="composer_markdown"]').uncheck()
    page.locator('[data-action="save-settings"]').click()
    expect(field).not_to_have_class(re.compile(r'md-live'))


def test_a_theme_from_another_ai_is_added_and_the_built_in_ones_stay(page):
    css = "(name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim()"
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    # The documentation goes to the clipboard, ready for another AI.
    page.locator('[data-action="theme-docs-copy"]').click()
    docs = page.evaluate("window.__fixture.calls.filter(call => call.method === 'copy').at(-1).args.text")
    assert "agent-sim-theme" in docs and "| `accent` |" in docs and "#0a776c" in docs and "```json" in docs
    # Its answer, pasted whole, with prose around the JSON.
    answer = ('Вот тема:\n```json\n{"format": "agent-sim-theme", "version": 1, "name": "Ночной синий", "base": "dark", '
              '"colors": {"bg": "#0f1722", "card": "#162231", "accent": "#5aa9ff"}, '
              '"fonts": {"code": "\\"JetBrains Mono\\", monospace"}}\n```\nГотово!')
    page.locator('#theme-paste').fill(answer)
    page.locator('[data-action="theme-import"]').click()
    expect(page.locator('.theme-row')).to_have_count(1)
    expect(page.locator('.theme-row')).to_contain_text('Ночной синий')
    assert page.evaluate(css, "--bg") == "#0f1722" and page.evaluate(css, "--accent") == "#5aa9ff"
    assert page.evaluate("document.documentElement.dataset.theme") == "dark"
    assert "JetBrains Mono" in page.evaluate(css, "--font-code")
    # Untouched keys come from the dark base.
    assert page.evaluate(css, "--ink") == "#e2e8f0"
    page.screenshot(path=str(ARTIFACTS / "custom-theme.png"))
    page.locator('[data-action="save-settings"]').click()
    saved = page.evaluate("window.__fixture.settings")
    assert saved["theme"].startswith("custom:") and saved["custom_themes"][0]["name"] == "Ночной синий"
    # Back to the built-in light theme: exactly as before.
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    page.locator('[data-setting="theme"]').select_option("light")
    assert page.evaluate(css, "--bg") == "#f7f9fb" and page.evaluate(css, "--accent") == "#0a776c"
    page.locator('[data-setting="theme"]').select_option("dark")
    assert page.evaluate(css, "--bg") == "#0f1521" and page.evaluate(css, "--accent") == "#34d399"
    # A bad answer says what is wrong instead of breaking anything.
    page.locator('#theme-paste').fill("это не json")
    page.locator('[data-action="theme-import"]').click()
    expect(page.locator('.theme-row')).to_have_count(1)
    # Deleting asks first: Cancel keeps the theme, the second time it goes.
    page.locator('.theme-row [data-action="theme-delete"]').click()
    expect(page.locator('.settings-confirm')).to_contain_text('Ночной синий')
    page.locator('.settings-confirm [data-action="settings-keep"]').click()
    expect(page.locator('.settings-confirm')).to_have_count(0)
    expect(page.locator('.theme-row')).to_have_count(1)
    page.locator('.theme-row [data-action="theme-delete"]').click()
    page.locator('.settings-confirm [data-action="theme-delete-confirm"]').click()
    expect(page.locator('.theme-row')).to_have_count(0)


def test_theme_blocks_change_one_part_and_inherit_the_rest(page):
    page.locator('[data-action="session"]').click()
    css = "([selector, property]) => getComputedStyle(document.querySelector(selector))[property]"

    def style(_script, args):  # the element first: a slow page may not have drawn it yet
        expect(page.locator(args[0]).first).to_be_attached()
        return page.evaluate(css, args)

    page.evaluate("document.activeElement.blur()")
    before = style(css, ['.composer', 'borderTopColor'])
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    page.locator('#theme-paste').fill('{"format": "agent-sim-theme", "version": 1, "name": "Focus", "base": "light", '
                                      '"colors": {"accent": "#00b8d9", "on-accent": "#001018"}, '
                                      '"composer": {"border-focus": "#00e5ff"}, '
                                      '"chat": {"user-message-bg": "#e6f9fc"}, "tool-call": {"name": "#007a99"}}')
    page.locator('[data-action="theme-import"]').click()
    # The label on an accent fill takes on-accent (the primary button, as the send arrow).
    expect(page.locator('#save-settings')).to_have_css('background-color', 'rgb(0, 184, 217)')
    expect(page.locator('#save-settings')).to_have_css('color', 'rgb(0, 16, 24)')
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator('.modal')).to_have_count(0)
    page.evaluate("document.activeElement.blur()")
    # Only the border while typing changes; the box's normal border stays the base's.
    assert style(css, ['.composer', 'borderTopColor']) == before
    page.locator('#prompt').focus()
    expect(page.locator('.composer')).to_have_css('border-top-color', 'rgb(0, 229, 255)')
    expect(page.locator('.message.user').first).to_have_css('background-color', 'rgb(230, 249, 252)')
    page.locator('.work-summary').first.click()
    page.locator('.tool-sequence > summary').first.click()
    expect(page.locator('.tool-name').first).to_have_css('color', 'rgb(0, 122, 153)')
    page.screenshot(path=str(ARTIFACTS / "theme-blocks.png"))


def test_theme_preview_shows_a_conversation_with_its_keys(page):
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    preview = page.locator('.theme-preview')
    expect(preview).to_be_visible()
    expect(preview.locator('.tp-key').first).to_be_hidden()
    page.locator('[data-action="theme-keys"]').click()
    expect(preview.locator('.tp-key', has_text='composer.bg · border-focus · placeholder')).to_be_visible()
    # The preview follows the theme being edited, like the real screen.
    page.locator('#theme-paste').fill('{"name": "Violet", "base": "dark", "colors": {"accent": "#00e5ff"}, '
                                      '"panel": {"tab-indicator": "#a78bfa"}, "sidebar": {"item-active-bg": "#2a1f4a"}}')
    page.locator('[data-action="theme-import"]').click()
    expect(page.locator('.theme-preview.keys')).to_be_visible()
    send = page.locator('.tp-send')
    # A bright accent gets a dark label by itself.
    expect(send).to_have_css('color', 'rgb(22, 19, 15)')
    expect(page.locator('.tp-item.tp-active')).to_have_css('background-color', 'rgb(42, 31, 74)')
    page.locator('.theme-preview').screenshot(path=str(ARTIFACTS / "theme-preview.png"))


def test_the_preview_is_copied_as_a_picture_as_shown(page):
    import base64
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    copies = "window.__fixture.calls.filter(call => call.method === 'copy_image').map(call => call.args.data)"

    def copy(name):
        before = len(page.evaluate(copies))
        page.locator('[data-action="theme-preview-copy"]').click()
        page.wait_for_function(f"() => window.__fixture.calls.filter(call => call.method === 'copy_image').length > {before}")
        png = base64.b64decode(page.evaluate(copies)[-1])
        assert png[:4] == bytes([0x89, 0x50, 0x4E, 0x47]) and len(png) > 20000
        (ARTIFACTS / name).write_bytes(png)
        return png
    # Labels off: the picture is the interface alone.
    plain = copy("theme-preview-plain.png")
    expect(page.locator('.theme-preview')).not_to_have_class(re.compile(r"\bkeys\b"))
    page.locator('[data-action="theme-keys"]').click()
    labelled = copy("theme-preview-copied.png")
    assert labelled != plain
    expect(page.locator('.theme-preview')).to_have_class(re.compile(r"\bkeys\b"))


def test_a_click_shows_every_key_of_a_part(page):
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    page.locator('.tp-user').click()
    info = page.locator('#theme-preview-info')
    for key in ("chat.user-message-bg", "chat.user-message-text", "chat.user-message-border"):
        expect(info).to_contain_text(key)
    expect(page.locator('.tp-user')).to_have_attribute("data-selected", "")
    # A tool call shows its output, painted by tool-call.output.
    output = page.locator('.tp-output')
    expect(output).to_contain_text("return total * 0.9")
    output.click()
    expect(info).to_contain_text("tool-call.output")


def test_search_finds_words_inside_chats_and_opens_that_message(page):
    page.keyboard.press('Control+k')
    page.locator('#session-search').fill('search_project')
    hit = page.locator('#search-hits .search-hit')
    expect(hit).to_have_count(1)
    expect(hit.locator('mark')).to_have_text('search_project')
    expect(hit).to_contain_text('агент')
    hit.click()
    expect(page.locator('.modal')).to_have_count(0)
    expect(page.locator('[data-message="fixture-assistant"]')).to_have_class(re.compile("search-flash"))
    assert any(call["method"] == "search" for call in page.evaluate("window.__fixture.calls"))


def test_background_commands_show_under_the_composer_with_output_and_stop(page):
    page.locator('[data-action="session"]').click()
    chip = page.locator('#background-chip')
    expect(chip).to_be_hidden()
    page.evaluate("""() => {
      const s = window.__fixture.session, now = Date.now() / 1000;
      s.background_running = 1;
      s.background_tasks = [
        {id: "def456", label: "pytest -q", status: "completed", started: now - 300, ended: now - 200, exit_code: 0, output: "y"},
        {id: "abc123", label: "npm run build", status: "running", started: now - 65, exit_code: null, output: "x"}];
      window.__fixture.emit();
    }""")
    expect(chip).to_be_visible()
    expect(chip).to_contain_text('в фоне: 1')
    expect(chip).to_have_class(re.compile("running"))
    chip.click()
    rows = page.locator('.background-row')
    expect(rows).to_have_count(2)
    expect(rows.first).to_contain_text('npm run build')  # the newest first
    expect(rows.first).to_contain_text('работает')
    expect(rows.nth(1)).to_contain_text('код выхода 0')
    expect(rows.nth(1).locator('[data-action="background-stop"]')).to_have_count(0)
    rows.first.locator('[data-action="background-output"]').click()
    expect(page.locator('[data-output="abc123"]')).to_contain_text('build finished')
    rows.first.locator('[data-action="background-stop"]').click()
    calls = page.evaluate("window.__fixture.calls")
    assert any(call["method"] == "background_stop" and call["args"]["task_id"] == "abc123" for call in calls)


def test_the_trash_lists_deleted_chats_and_daily_copies_and_restores(page):
    page.evaluate("""() => { window.__fixture.trash = {days: 30,
      chats: [{id: "gone", title: "Старая задача", project: "F:/work/atlas", deleted: new Date().toISOString(),
               updated: new Date().toISOString(), messages: 4}],
      backups: [{name: "sessions-2026-11-21.sqlite3", date: "2026-11-21", size: 2097152}]}; }""")
    page.locator('#trash-button').click()
    modal = page.locator('.trash-modal')
    expect(modal).to_contain_text('Старая задача')
    expect(modal).to_contain_text('30 дн.')
    expect(modal.locator('.backup-row')).to_contain_text('2026-11-21')
    modal.locator('[data-action="trash-restore"]').click()
    expect(page.locator('#toasts')).to_contain_text('Сессия восстановлена')
    expect(page.locator('.trash-modal')).to_contain_text('Корзина пуста')
    page.locator('.trash-modal [data-action="close-modal"]').first.click()
    # Deleting says where the chat goes.
    page.locator('[data-action="session"]').click(button="right")
    page.locator('[data-action="session-delete"]').click()
    expect(page.locator('.settings-confirm')).to_contain_text('корзину')


def test_notifications_settings_send_a_test_and_the_question_timer_is_chosen(page):
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="notifications"]').click()
    page.locator('[data-setting="notifications_enabled"]').check()
    page.locator('[data-setting="telegram_token"]').fill("123456789:" + "A" * 35)
    page.locator('[data-setting="telegram_chat_id"]').fill("42")
    page.locator('[data-action="notify-test"]').click()
    expect(page.locator('#notify-result')).to_have_text('Проверочное сообщение отправлено')
    test = [call for call in page.evaluate("window.__fixture.calls") if call["method"] == "notify_test"][-1]
    assert test["args"] == {"token": "123456789:" + "A" * 35, "chat_id": "42"}
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    timer = page.locator('[data-setting="ask_user_timeout"]')
    expect(timer.locator('option')).to_have_count(9)
    timer.select_option("60")
    page.locator('[data-action="save-settings"]').click()
    expect(page.locator('.modal')).to_have_count(0)
    saved = [call for call in page.evaluate("window.__fixture.calls") if call["method"] == "save_settings"][-1]["args"]
    assert saved["ask_user_timeout"] == "60" and saved["notifications_enabled"] is True and saved["telegram_chat_id"] == "42"


def test_a_slider_is_dragged_in_the_browser_view(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("window.__fixture.browserStarted = true")
    page.locator('[data-action="toggle-details"]').click()
    page.locator('[data-action="details-tab"][data-tab="browser"]').click()
    image = page.locator('#details-content .browser-image')
    expect(image).to_be_visible()
    box = image.bounding_box()
    x, y = box["x"] + box["width"] * 0.1, box["y"] + box["height"] * 0.5
    page.mouse.move(x, y)
    page.mouse.down()
    for step in range(1, 11):
        page.mouse.move(x + step * box["width"] * 0.05, y + (step % 2))
    expect(page.locator('#details-content .browser-pointer')).to_be_visible()
    page.mouse.up()
    page.wait_for_function("window.__fixture.calls.some(call => call.args?.action === 'release')")
    calls = page.evaluate("window.__fixture.calls.filter(call => call.method === 'browser' && "
                          "['press', 'drag', 'release', 'click'].includes(call.args.action)).map(call => call.args)")
    kinds = [call["action"] for call in calls]
    # Pressed where the drag began, every position passed with the button held, let go at the end.
    assert kinds[0] == "press" and kinds[-1] == "release" and "click" not in kinds and "drag" in kinds
    assert abs(calls[0]["args"]["x"] - 80) < 3 and abs(calls[0]["args"]["y"] - 300) < 3  # page pixels of an 800x600 page
    points = [point for call in calls if call["action"] == "drag" for point in call["args"]["points"]]
    assert len(points) >= 8 and points == sorted(points, key=lambda point: point["x"])
    assert abs(calls[-1]["args"]["x"] - 480) < 3
    expect(page.locator('#details-content .browser-pointer')).to_have_count(0)
    # A press that does not move stays a click.
    page.mouse.click(x, y)
    page.wait_for_function("window.__fixture.calls.some(call => call.args?.action === 'click')")
    assert page.evaluate("window.__fixture.calls.filter(call => call.args?.action === 'press').length") == 1


def test_the_window_reports_its_size_and_the_new_switches_are_there(page):
    page.set_viewport_size({"width": 1200, "height": 800})
    reports = "window.__fixture.calls.filter(call => call.method === 'window_state')"
    for _ in range(60):  # reported within a couple of seconds (the page's rules forbid polling with eval)
        if page.evaluate(reports + ".length"):
            break
        page.wait_for_timeout(100)
    state = page.evaluate(reports + ".at(-1).args")
    assert state["width"] > 0 and state["height"] > 0 and set(state) == {"x", "y", "width", "height", "maximized"}
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="notifications"]').click()
    expect(page.locator('[data-setting="telegram_answers"]')).to_be_attached()
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    expect(page.locator('#settings-main')).to_contain_text('ждёт конца шага агента')
    expect(page.locator('[data-setting="steering_wait"]')).to_be_attached()


def test_a_subagents_running_tool_is_stopped_with_a_reason(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => { window.__fixture.session.subagents = {worker: {id: 'worker', name: 'Проверка', agent: 'verification',
      status: 'running', task: 'Проверить сборку', messages: [{id: 'm', role: 'assistant', complete: false, blocks: [
        {type: 'tool', name: 'run_command', args: {cmd_command: 'npm run build'}, state: 'running', result: ''}]}]}};
      window.__fixture.emit(); }""")
    page.locator('#agent-tabs [data-action="agent-tab"]').click()
    stop = page.locator('#agent-tab-content [data-action="subagent-stop-tool"]')
    expect(stop).to_contain_text('Остановить инструмент: run_command')
    stop.click()
    expect(page.locator('.modal')).to_contain_text('Вызов run_command прервётся')
    page.locator('#subagent-stop-reason').fill('Слишком долго, проверь только src')
    page.locator('[data-action="subagent-stop-tool-confirm"]').click()
    expect(page.locator('.modal')).to_have_count(0)
    call = [row for row in page.evaluate("window.__fixture.calls") if row["method"] == "subagent_stop_tool"][-1]["args"]
    assert call == {"id": "fixture-session", "subagent_id": "worker", "reason": "Слишком долго, проверь только src"}
    # The tool finished: only stopping the whole subagent is left.
    page.evaluate("""() => { const block = window.__fixture.session.subagents.worker.messages[0].blocks[0];
      block.state = 'done'; window.__fixture.emit(); }""")
    expect(stop).to_have_count(0)
    expect(page.locator('#agent-tab-content [data-action="cancel-subagent"]')).to_be_visible()


BREAKDOWN = {
    "parts": [{"key": "messages", "tokens": 511300}, {"key": "system_tools", "tokens": 20900},
              {"key": "mcp_tools", "tokens": 14200}, {"key": "system_prompt", "tokens": 10000},
              {"key": "skills", "tokens": 10000}, {"key": "memory_files", "tokens": 239}],
    "used": 566639, "limit": 1000000, "buffer": 200000, "free": 233361, "until_compact": 233361,
    "deferred": {"mcp_tools": 49400, "system_tools": 0}, "deferred_count": {"mcp_tools": 131, "system_tools": 0},
    "tool_results": 300000, "message_count": 84,
    "tools": {"system_tools": [{"name": "run_command", "tokens": 1500}, {"name": "read_file", "tokens": 700}], "mcp_tools": []},
    "memory": [{"key": "notebook", "tokens": 239}], "server_used": None, "method": "estimate", "time": 1,
}


def open_statistics(page, breakdown=BREAKDOWN):
    page.locator('[data-action="session"]').click()
    page.evaluate("(data) => { window.__fixture.session.context_breakdown = data; window.__fixture.emit(); }", breakdown)
    page.locator('[data-action="toggle-details"]').click()
    page.locator('[data-action="details-tab"][data-tab="activity"]').click()


def builtin(name, view=""):
    """One of the app's own extensions as the bridge hands it to the page, in the view picked for it."""
    from sim_gui.services.extensions import list_extensions
    return next(row for row in list_extensions(Path("nowhere"), [], views={name: view}) if row["id"] == name)


def click_until_called(page, button, called, attempts=3):
    """Click until the page makes the call. A click in an extension's frame was once lost on a busy
    CI runner (never here, on Windows or Linux); these actions are safe to repeat, so the click is
    tried again before the test gives up."""
    for attempt in range(attempts):
        button.click()
        try:
            page.wait_for_function(called, timeout=10_000)
            return
        except PlaywrightTimeout:
            if attempt == attempts - 1:
                raise


def unfold(frame, part):
    """A part of the context block opened: a click in an extension's frame may be lost on a busy runner (see above)."""
    toggle, listed = frame.locator(f'.ctx-toggle[data-part="{part}"]'), frame.locator('.ctx-list')
    toggle.wait_for()
    shown = listed.count()
    for _ in range(3):
        toggle.click()
        try:
            expect(listed).to_have_count(shown + 1, timeout=5000)
            return
        except AssertionError:
            continue
    expect(listed).to_have_count(shown + 1)


def test_the_context_is_shown_by_its_parts(page):
    # A built-in extension: in its own sandboxed frame, right under the figures of Statistics.
    preload(page, [builtin("context-breakdown")])
    open_statistics(page)
    block = page.locator('#details-content .ext-host.builtin .ext-block[data-extension="context-breakdown"]')
    expect(block.locator('header')).to_contain_text('Из чего состоит контекст')
    frame = page.frame_locator('.ext-block[data-extension="context-breakdown"] iframe')
    section = frame.locator('body')
    for text in ("57% занято", "Сообщения", "511,3K", "51,1%", "Встроенные инструменты",
                 "MCP-инструменты (отложенные)", "из них результаты инструментов 300K", "Запас до автосжатия",
                 "Свободно", "До автосжатия: 233,4K"):
        expect(section).to_contain_text(text)
    expect(frame.locator('.ctx-seg')).to_have_count(7)
    unfold(frame, "system_tools")
    expect(frame.locator('.ctx-list')).to_contain_text('run_command')
    unfold(frame, "memory_files")
    expect(frame.locator('.ctx-list').last).to_contain_text('Заметки из памяти')
    click_until_called(page, frame.locator('[data-action="context_exact"]'),
                       "window.__fixture.calls.some((call) => call.method === 'context_breakdown' && call.args.exact)")
    calls = [call for call in page.evaluate("window.__fixture.calls") if call["method"] == "context_breakdown"]
    assert calls[-1]["args"] == {"id": "fixture-session", "exact": True}
    click_until_called(page, frame.locator('[data-action="compact"]'),
                       "window.__fixture.calls.some((call) => call.method === 'send' && call.args.text === '/compact')")
    # The panel's figures come first, then the app's own block, then the rest.
    order = page.evaluate("[...document.querySelector('#details-content').children].map((node) => node.className)")
    assert order[:3] == ["activity-main", "ext-host builtin", "activity-rest"]


def test_the_context_block_stays_loaded_through_turns_and_pinning(page):
    """The block's frame is not torn out and loaded again when a turn ends (it blinked and lost what
    was opened in it), and pinned, the Activity panel keeps it (the side panel took it away and it was
    gone until the next turn)."""
    preload(page, [builtin("context-breakdown")])
    open_statistics(page)
    frame = page.frame_locator('.ext-block[data-extension="context-breakdown"] iframe')
    expect(frame.locator("body")).to_contain_text("57% занято")
    # The panel may draw its blocks once more as the page settles: a click that went to the frame
    # before that is clicked again, so the part is open in the frame the page keeps.
    for _ in range(3):
        unfold(frame, "system_tools")
        try:
            expect(frame.locator('.ctx-list')).to_contain_text('run_command', timeout=3000)
            break
        except AssertionError:
            continue
    expect(frame.locator('.ctx-list')).to_contain_text('run_command')
    page.evaluate("""() => { window.__loads = 0;
      document.querySelector('iframe.ext-frame').addEventListener('load', () => window.__loads++); }""")
    page.evaluate("""async () => { const session = window.__fixture.session; session.status = 'running';
      for (let index = 0; index < 12; index++) { session.stats = { ...(session.stats || {}), out_tok: index * 7 }; window.__fixture.emit();
        await new Promise((resolve) => setTimeout(resolve, 60)); }
      session.status = 'idle'; window.__fixture.emit(); }""")
    page.wait_for_timeout(800)
    assert page.evaluate("window.__loads") == 0
    expect(frame.locator('.ctx-list')).to_contain_text('run_command')  # still open: the same page in the frame
    # Pinned beside the chat: the block goes with the panel and stays there.
    page.locator('[data-action="pin-panel"]').click()
    pinned = page.locator('.pinned-panel[data-tab="activity"] .ext-block[data-extension="context-breakdown"]')
    expect(pinned).to_have_count(1)
    page.wait_for_timeout(600)
    expect(pinned).to_have_count(1)
    expect(page.frame_locator('.pinned-panel .ext-block[data-extension="context-breakdown"] iframe').locator("body")).to_contain_text("57% занято")
    assert page.locator('#details-content .ext-block[data-extension="context-breakdown"]').count() == 0


def preload(page, rows=None, layout=None, examples=(), settings=None):
    """What an earlier run left for the app (extensions, window sizes, settings), set before it starts."""
    if settings is not None:
        page.evaluate("(values) => sessionStorage.setItem('fixtureSettings', JSON.stringify(values))", settings)
    if rows is not None:
        page.evaluate("(view) => sessionStorage.setItem('fixtureExtensions', JSON.stringify(view))",
                      {"extensions": rows, "examples": list(examples), "folder": "F:/x"})
    if layout is not None:
        page.evaluate("(layout) => sessionStorage.setItem('fixtureLayout', JSON.stringify(layout))", layout)
    page.reload()
    page.wait_for_function("window.agentSimReady === true")


def example(name):
    """A bundled example as the bridge hands it to the page."""
    from sim_gui.services.extensions import read_manifest
    folder = Path(__file__).resolve().parents[1] / "sim_gui" / "extension_examples" / name
    return {"id": name, "enabled": True, **read_manifest(folder), "code": (folder / "block.js").read_text(encoding="utf-8"),
            "css": (folder / "block.css").read_text(encoding="utf-8")}


def test_an_extension_lives_under_the_composer_and_opens_its_own_tab(page):
    panel_block = {"id": "side", "enabled": True, "name": "Side block", "places": ["panel"], "data": ["session"], "height": 60,
                   "code": "const d = document.createElement('div'); document.body.append(d);"
                           " Workroom.onData((data) => { d.textContent = Workroom.place + ': ' + data.session.title; });", "css": ""}
    preload(page, [example("context-line"), panel_block])
    page.locator('[data-action="session"]').click()
    page.evaluate("(data) => { window.__fixture.session.context_breakdown = data; window.__fixture.session.stats.tps = 45;"
                  " window.__fixture.emit(); }", BREAKDOWN)
    line = page.frame_locator('#ext-composer iframe').locator('.line')
    expect(line).to_have_text('57% · 566.6K / 1M · 45 т/с')
    # Its own tab beside Code, named after it; a click on the line opens it.
    tab = page.locator('#agent-tabs [data-action="extension-tab"]')
    expect(tab).to_contain_text('Context line')
    line.click()
    expect(page.locator('#extension-tab-content')).to_be_visible()
    expect(page.locator('#messages')).to_be_hidden()
    big = page.frame_locator('#extension-tab-content .ext-block:not([hidden]) iframe')
    expect(big.locator('h2')).to_have_text('Контекст · 57%')
    expect(big.locator('table').first).to_contain_text('Сообщения')
    page.locator('#code-tab').click()
    expect(page.locator('#extension-tab-content')).to_be_hidden()
    # The side panel gets an Extensions tab for blocks with the panel place.
    page.locator('[data-action="toggle-details"]').click()
    extensions_tab = page.locator('[data-action="details-tab"][data-tab="extensions"]')
    expect(extensions_tab).to_be_visible()
    extensions_tab.click()
    expect(page.frame_locator('#details-content .ext-block[data-extension="side"] iframe').locator('div'))\
        .to_have_text('panel: Добавить поиск по проекту')


def saves(page):
    return [call["args"] for call in page.evaluate("window.__fixture.calls") if call["method"] == "save_settings"]


def test_unsaved_settings_are_not_lost_to_a_stray_click(page):
    # Nothing changed: a click beside the dialog closes it, as before; looking through pages changes nothing.
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    page.mouse.click(8, 8)
    expect(page.locator('.settings-modal')).to_have_count(0)
    # Changed: the click asks first, and the dialog stays with the change in it.
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="accessibility"]').click()
    page.locator('#setting-font_size').fill('17')
    page.mouse.click(8, 8)
    question = page.locator('.settings-confirm')
    expect(question).to_contain_text('Изменения не сохранены')
    expect(question.locator('[data-action="settings-keep"]')).to_be_focused()
    question.locator('[data-action="settings-keep"]').click()
    expect(question).to_have_count(0)
    expect(page.locator('#setting-font_size')).to_have_value('17')
    # Esc asks too; Esc again goes back to editing.
    page.keyboard.press('Escape')
    expect(page.locator('.settings-confirm')).to_have_count(1)
    page.keyboard.press('Escape')
    expect(page.locator('.settings-confirm')).to_have_count(0)
    expect(page.locator('.settings-modal')).to_have_count(1)
    # A press inside the dialog that ends outside it (selecting text, dragging the corner) is no click outside.
    box = page.locator('#settings-main').bounding_box()
    page.mouse.move(box["x"] + 40, box["y"] + 40)
    page.mouse.down()
    page.mouse.move(8, 8)
    page.mouse.up()
    expect(page.locator('.settings-modal')).to_have_count(1)
    expect(page.locator('.settings-confirm')).to_have_count(0)
    # Save and close keeps the change.
    page.locator('.settings-modal [data-action="close-modal"]').click()
    page.locator('.settings-confirm [data-action="settings-save-close"]').click()
    expect(page.locator('.settings-modal')).to_have_count(0)
    assert str(saves(page)[-1]["font_size"]) == "17"
    # Close without saving drops it, and nothing is saved.
    count = len(saves(page))
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="agent"]').click()
    page.locator('[data-setting="use_think"]').check()
    page.mouse.click(8, 8)
    page.locator('.settings-confirm [data-action="settings-discard"]').click()
    expect(page.locator('.settings-modal')).to_have_count(0)
    assert len(saves(page)) == count
    # The footer's Cancel is a deliberate choice: it closes without asking.
    page.locator('[data-action="settings"]').click()
    page.locator('#setting-send_delay_ms').evaluate("(select) => { select.value = '0'; select.dispatchEvent(new Event('change', {bubbles: true})); }")
    page.locator('.settings-footer [data-action="settings-discard"]').click()
    expect(page.locator('.settings-modal')).to_have_count(0)
    assert len(saves(page)) == count


def test_settings_can_be_maximized_and_keep_their_size(page):
    page.locator('[data-action="settings"]').click()
    dialog = page.locator('.settings-modal')
    expect(page.locator('.settings-nav-group')).to_have_count(4)
    expect(page.locator('#settings-nav')).to_contain_text('Инструменты')
    page.locator('#settings-maximize').click()
    expect(dialog).to_have_class(re.compile("maximized"))
    calls = [call for call in page.evaluate("window.__fixture.calls") if call["method"] == "layout"]
    assert calls[-1]["args"]["key"] == "settings" and calls[-1]["args"]["value"]["maximized"] is True
    box = dialog.bounding_box()
    viewport = page.viewport_size
    assert box["width"] > viewport["width"] - 90 and box["height"] > viewport["height"] - 90
    page.locator('.settings-modal .modal-header h2').dblclick()
    expect(dialog).not_to_have_class(re.compile("maximized"))
    # A size from an earlier run is used again.
    preload(page, layout={"settings": {"width": 700, "height": 520, "maximized": False}})
    page.locator('[data-action="settings"]').click()
    box = page.locator('.settings-modal').bounding_box()
    assert abs(box["width"] - 700) < 2 and abs(box["height"] - 520) < 2
    preload(page, layout={"settings": {"width": 700, "height": 520, "maximized": True}})
    page.locator('[data-action="settings"]').click()
    expect(page.locator('.settings-modal')).to_have_class(re.compile("maximized"))
    expect(page.locator('#settings-maximize')).to_have_attribute("title", "Вернуть прежний размер")


SPY = """
const out = document.createElement("div");
document.body.append(out);
const found = [];
try { parent.document.title; found.push("parent:open"); } catch (error) { found.push("parent:blocked"); }
try { localStorage.getItem("x"); found.push("storage:open"); } catch (error) { found.push("storage:blocked"); }
fetch("http://127.0.0.1:9/steal").then(() => found.push("fetch:open"), () => found.push("fetch:blocked"))
  .finally(() => { out.textContent = found.join(" "); });
AgentSim.onData((data) => { out.dataset.keys = Object.keys(data).sort().join(","); });
"""


def test_an_extension_block_draws_its_data_in_a_sealed_frame(page):
    spy = {"id": "spy", "enabled": True, "name": "Spy", "places": ["activity"], "data": ["stats"], "height": 60, "code": SPY, "css": ""}
    preload(page, [example("context-bars"), spy])
    open_statistics(page)
    bars = page.frame_locator('.ext-block[data-extension="context-bars"] iframe')
    expect(bars.locator('body')).to_contain_text('Сообщения')
    expect(bars.locator('body')).to_contain_text('511.3K')
    expect(page.locator('.ext-block[data-extension="context-bars"] header')).to_contain_text('Context bars')
    # The block follows new data without being reloaded.
    page.evaluate("() => { window.__fixture.session.context_breakdown.parts[0].tokens = 600000; window.__fixture.emit(); }")
    expect(bars.locator('body')).to_contain_text('600K')
    # The frame cannot reach the app, storage or the network, and sees only what it asked for.
    probe = page.frame_locator('.ext-block[data-extension="spy"] iframe').locator('div')
    expect(probe).to_have_text('parent:blocked storage:blocked fetch:blocked')
    expect(probe).to_have_attribute('data-keys', 'stats')


def test_extensions_are_switched_on_in_settings(page):
    rows = [{"id": "context-bars", "enabled": False, "name": "Context bars", "description": "Bars", "places": ["activity"],
             "data": ["context"], "height": 200},
            {"id": "reader", "enabled": False, "name": "Reader", "description": "", "places": ["activity"], "data": ["messages"], "height": 100},
            {"id": "broken", "enabled": False, "error": "block.js is missing"}]
    preload(page, rows, examples=['tool-usage'])
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="extensions"]').click()
    main = page.locator('#settings-main')
    expect(main).to_contain_text('Видит: разбивку контекста')
    expect(main.locator('.ext-row').nth(1)).to_contain_text('читает переписку')
    expect(main.locator('.ext-row.broken')).to_contain_text('block.js is missing')
    expect(main.locator('[data-extension-toggle="broken"]')).to_be_disabled()
    expect(main.locator('[data-action="extension-example"]')).to_contain_text('tool-usage')
    main.locator('[data-extension-toggle="context-bars"]').check()
    page.locator('[data-action="save-settings"]').click()
    saved = [call for call in page.evaluate("window.__fixture.calls") if call["method"] == "save_settings"][-1]["args"]
    assert saved["extensions_enabled"] == ["context-bars"]


def test_an_unanswered_question_shows_how_long_until_the_agent_goes_on(page):
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => { const s = window.__fixture.session; s.status = "waiting";
      s.question = {id: "q1", kind: "text", message: "Какую базу взять?", deadline: Date.now() / 1000 + 125};
      window.__fixture.emit(); }""")
    expect(page.locator('#question .question-deadline')).to_contain_text('Без ответа агент продолжит сам через 2:0')


def test_a_scrollbar_drag_keeps_frames_from_taking_the_release(page):
    """Released over a frame, the button never comes up in the page and the browser keeps dragging
    the chat's scrollbar with every move of the mouse; frames ignore the mouse during the drag."""
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    state = page.evaluate("""() => { const sc = document.getElementById('conversation-scroll');
      const frame = document.createElement('iframe'); document.body.append(frame);
      const box = sc.getBoundingClientRect(), y = box.top + 40;
      sc.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, clientX: box.left + sc.clientWidth + 1, clientY: y }));
      const during = [document.body.classList.contains('scrollbar-drag'), getComputedStyle(frame).pointerEvents];
      window.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }));
      const after = [document.body.classList.contains('scrollbar-drag'), getComputedStyle(frame).pointerEvents];
      sc.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, clientX: box.left + 40, clientY: y }));
      const onText = document.body.classList.contains('scrollbar-drag');
      window.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }));
      frame.remove();
      return { during, after, onText }; }""")
    assert state == {"during": [True, "none"], "after": [False, "auto"], "onText": False}


def test_an_empty_chat_shows_the_welcome_from_its_top_in_a_short_window(page):
    """The chat keeps its end in view; the welcome, with no messages yet, starts at its logo."""
    page.set_viewport_size({"width": 1440, "height": 700})
    page.wait_for_timeout(300)
    scroll = page.evaluate("document.getElementById('conversation-scroll').scrollTop")
    logo = page.locator(".welcome-logo").bounding_box()
    top = page.locator("#conversation-scroll").bounding_box()["y"]
    assert scroll == 0 and logo["y"] >= top


def test_no_field_in_settings_keeps_the_browsers_own_look(page):
    """Every text field, number field and check box in Settings (with a hook, a webhook, a
    channel and a program open for editing) wears the app's look, never the browser's grey box and blue tick."""
    plain = """(where) => {
      // The browser's own look: a field in a shadow root, where none of the page's rules reach.
      const probe = (type) => { const host = document.createElement('div'); document.body.append(host);
        const node = document.createElement('input'); node.type = type; host.attachShadow({ mode: 'open' }).append(node);
        const style = getComputedStyle(node); const row = [style.backgroundColor, style.borderTopStyle, style.accentColor]; host.remove(); return row; };
      const bare = { text: probe('text'), number: probe('number'), checkbox: probe('checkbox') };
      return [...document.querySelectorAll('#settings-main input')].filter((node) => node.getClientRects().length).flatMap((node) => {
        const kind = node.type === 'checkbox' ? 'checkbox' : ['text', 'number', 'search', 'url', ''].includes(node.type) ? (node.type === 'number' ? 'number' : 'text') : null;
        if (!kind) return [];
        const style = getComputedStyle(node);
        const same = kind === 'checkbox' ? style.appearance !== 'none' && style.accentColor === bare.checkbox[2]
          : style.backgroundColor === bare[kind][0] && style.borderTopStyle === bare[kind][1];
        return same ? [where + ': ' + (node.id || node.parentElement.className) + ' ' + kind] : [];
      }); }"""
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    page.locator('[data-setting="theme"]').select_option("dark")
    bare = []
    for tab in page.eval_on_selector_all('#settings-nav-tabs [data-action="settings-tab"]', "nodes => nodes.map(n => n.dataset.tab)"):
        page.locator(f'#settings-nav-tabs [data-action="settings-tab"][data-tab="{tab}"]').click()
        for action in ["hook-add", "webhook-add", "channel-add", "bounty-new"]:
            button = page.locator(f'#settings-main [data-action="{action}"]')
            if button.count():
                button.first.click()
        page.wait_for_timeout(150)
        bare += page.evaluate(plain, tab)
    assert bare == []


def drag(page, locator, dx, dy):
    """A press on the middle of an element, moved by (dx, dy) screen pixels, let go."""
    box = locator.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx / 2, y + dy / 2)
    page.mouse.move(x + dx, y + dy)
    page.mouse.up()


@pytest.mark.parametrize("scale", [100, 150])
def test_a_window_resizes_from_any_edge_or_corner(page, scale):
    """Not only the bottom-right corner: any edge or corner, for either hand; the window stays
    centred, so the edge taken stays under the pointer, at any interface scale."""
    preload(page, settings={"ui_scale": scale})
    page.locator('[data-action="settings"]').click()
    dialog = page.locator(".settings-modal")
    expect(dialog.locator(":scope > .frame-handle")).to_have_count(8)
    before = dialog.bounding_box()
    drag(page, dialog.locator(".frame-handle.w"), 50, 0)  # the left edge, inwards
    after = dialog.bounding_box()
    assert abs(after["x"] - (before["x"] + 50)) < 3 and abs(after["width"] - (before["width"] - 100)) < 3
    drag(page, dialog.locator(".frame-handle.e"), 30, 0)  # the right edge, outwards again
    after = dialog.bounding_box()
    assert abs(after["width"] - (before["width"] - 40)) < 3
    drag(page, dialog.locator(".frame-handle.nw"), 20, 30)  # the top-left corner, inwards
    smaller = dialog.bounding_box()
    assert abs(smaller["width"] - (after["width"] - 40)) < 3 and abs(smaller["height"] - (after["height"] - 60)) < 3
    # Remembered as the window's own size, in the page's pixels.
    page.wait_for_function("([wide, scale]) => window.__fixture.calls.some((call) => call.method === 'layout' && "
                           "call.args.key === 'settings' && Math.abs(call.args.value.width * scale / 100 - wide) < 3)",
                           arg=[smaller["width"], scale])
    # Maximized, it has no edges to take.
    page.locator("#settings-maximize").click()
    expect(dialog.locator(":scope > .frame-handle.w")).to_be_hidden()


def sidebar_link(page, action):
    """A link under the chats, from its Menu button when the sidebar folded it away."""
    # The sidebar folds its links when it is measured again, by the next frames after a resize.
    page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    link = page.locator(f'.sidebar-bottom .sidebar-link[data-action="{action}"]')
    if link.is_visible():
        return link
    page.locator('#sidebar-more').click()
    return page.locator(f'#popover .folded-link[data-action="{action}"]')


def test_the_interface_scale_enlarges_everything_and_keeps_menus_in_place(page):
    """The whole interface at 150 %: it still fills the window exactly, and what opens at a
    control (a list, a menu) or follows the pointer (a scheme's block) is where it should be."""
    preload(page, settings={"ui_scale": 150})
    assert page.evaluate("document.documentElement.style.zoom") == "1.5"
    shell = page.locator(".app-shell").bounding_box()
    assert abs(shell["height"] - 940) < 2 and abs(shell["width"] - 1440) < 2
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth && document.documentElement.scrollHeight <= innerHeight")
    # The chats stay in sight: the links under them that do not fit fold into the Menu button,
    # Settings the last of them.
    assert page.locator("#sessions").bounding_box()["height"] > 200
    expect(page.locator('#sidebar-more')).to_be_visible()
    expect(page.locator('.sidebar-link[data-action="settings"]')).to_be_visible()
    # The permission menu opens at its button.
    button = page.locator('[data-action="permission-menu"]')
    button.click()
    anchor, menu = button.bounding_box(), page.locator("#popover").bounding_box()
    assert abs(menu["x"] - anchor["x"]) < 20 and (abs(menu["y"] + menu["height"] - anchor["y"]) < 20 or abs(menu["y"] - anchor["y"] - anchor["height"]) < 20)
    page.keyboard.press("Escape")
    # A list in Settings opens right under its field.
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    trigger = page.locator('.settings-main .inline-select').first
    trigger.locator("button").first.click()
    field, listed = trigger.bounding_box(), page.locator(".inline-select-menu").bounding_box()
    assert abs(listed["x"] - field["x"]) < 2 and abs(listed["y"] - (field["y"] + field["height"] + 6)) < 3
    page.keyboard.press("Escape")
    page.locator('[data-action="settings-discard"]').first.click()
    # A scheme's block follows the pointer.
    sidebar_link(page, "schemes-open").click()
    block = page.locator("#scheme-canvas .scheme-block:not(.scheme-finish)").first
    expect(block).to_be_visible()
    start = block.bounding_box()
    drag(page, block.locator(".scheme-block-head"), 60, 40)
    expect(block).to_be_visible()  # drawn again once let go
    moved = block.bounding_box()
    assert abs(moved["x"] - start["x"] - 60) < 4 and abs(moved["y"] - start["y"] - 40) < 4


def test_the_chat_header_keeps_its_buttons_together_at_the_right(page):
    """The bookmark button sits beside the menu at the right, not in the middle of the header, and
    stays there when the changes button comes and goes with a turn's files."""
    page.locator(".session-row, [data-action='open-session']").first.click()
    header = page.locator("#session-topline")
    expect(header).to_be_visible()

    def places():
        top, mark = header.bounding_box(), header.locator('[data-action="bookmarks-open"]').bounding_box()
        menu = header.locator('[data-action="session-menu"]').bounding_box()
        return top, mark, menu

    top, mark, menu = places()
    assert menu["x"] + menu["width"] > top["x"] + top["width"] - 60  # the menu at the right edge
    assert 0 <= menu["x"] - (mark["x"] + mark["width"]) < 12  # the bookmark right beside it
    page.evaluate("document.getElementById('show-change-card').hidden = false")
    _top, mark_after, menu_after = places()
    assert abs(menu_after["x"] - menu["x"]) < 1 and abs(mark_after["x"] - mark["x"]) < 1


def probe_layout(page):
    """`window.layoutProbe` (tests/layout_probe.js): rows pressed against a line, controls over each other."""
    page.add_script_tag(path=str(Path(__file__).with_name("layout_probe.js")))


@pytest.mark.parametrize("scale,font", [(100, 15), (150, 20)])
def test_nothing_in_settings_presses_against_a_line(page, scale, font):
    """A field, a button or a note under a switch's row keeps clear of the row's line on every page of
    Settings (with a hook, a webhook, a channel and a program open for editing), at any scale and text size."""
    preload(page, settings={"ui_scale": scale, "font_size": font})
    probe_layout(page)
    sidebar_link(page, "settings").click()
    cramped = []
    for tab in page.eval_on_selector_all('#settings-nav-tabs [data-action="settings-tab"]', "nodes => nodes.map(n => n.dataset.tab)"):
        page.locator(f'#settings-nav-tabs [data-action="settings-tab"][data-tab="{tab}"]').click()
        for action in ["hook-add", "webhook-add", "channel-add", "bounty-new"]:
            button = page.locator(f'#settings-main [data-action="{action}"]')
            if button.count():
                button.first.click()
        page.wait_for_timeout(150)
        cramped += [f"{tab}: {row}" for row in page.evaluate("layoutProbe.cramped(document.getElementById('settings-main'))")]
    assert cramped == []


@pytest.mark.parametrize("width,scale,font", [(1440, 100, 15), (1200, 150, 15), (1000, 125, 18), (820, 100, 20)])
def test_the_composers_switches_never_run_under_its_buttons(page, width, scale, font):
    """The Mode button with its badge, in a narrow window, at a large scale or with large text: what
    does not fit goes on to the next line, none runs under the model or the send button, and these
    keep together at the bottom right."""
    preload(page, settings={"ui_scale": scale, "font_size": font, "deep_research": True, "active_system_prompt": "role-concise"})
    page.set_viewport_size({"width": width, "height": 900})
    page.locator(".session-row, [data-action='open-session']").first.click()
    expect(page.locator("#mode-button .mode-count")).to_have_text("2")
    probe_layout(page)
    assert page.evaluate("layoutProbe.overlaps(document.querySelector('#composer .composer-controls'), 'button, .control-divider')") == []
    controls, model, send = (page.locator(selector).bounding_box() for selector in ["#composer .composer-controls", "#model-button", "#send-button"])
    zoom = scale / 100  # screen pixels to the page's
    assert (controls["x"] + controls["width"] - (send["x"] + send["width"])) / zoom < 20  # at the right
    assert (controls["y"] + controls["height"] - (send["y"] + send["height"])) / zoom < 16  # on the last line
    assert abs(model["y"] + model["height"] / 2 - (send["y"] + send["height"] / 2)) / zoom < 3  # together


@pytest.mark.parametrize("width,height,scale", [(1366, 768, 150), (1280, 720, 200)])
def test_the_right_panel_stays_in_the_window_at_a_large_scale(page, width, height, scale):
    """The narrow layout counts the interface's scale in: at 150 % on a 1366-pixel screen the chat and
    the right panel fit side by side; narrower still, the panel opens over the chat, never past the
    window's edge. The top bar's buttons stay clear of its tabs with a long folder name."""
    preload(page, settings={"ui_scale": scale})
    page.set_viewport_size({"width": width, "height": height})
    page.locator(".session-row, [data-action='open-session']").first.click()
    page.locator('.topbar [data-action="toggle-details"]').click()
    details = page.locator("#details")
    expect(details).to_be_visible()
    box = details.bounding_box()
    assert box["x"] + box["width"] <= width + 1
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    over = page.evaluate("getComputedStyle(document.getElementById('details')).position") == "absolute"
    assert over == (width * 100 / scale <= 900)
    page.evaluate("document.getElementById('header-project').textContent = 'chat-20261202-164512-a-long-folder-name'")
    probe_layout(page)
    assert page.evaluate("layoutProbe.overlaps(document.querySelector('.topbar'), '.surface-tabs > *, .topbar-actions > *')") == []


VISUAL = """```visual
<div style="border:2px solid var(--accent);border-radius:12px;padding:12px;background:var(--card)">
  <span id="accent" style="color:var(--accent)"><i data-icon="sliders"></i> Mode</span>
</div>
<button id="pick" onclick="sendPrompt('Build variant 2')">Variant 2</button>
<script>sendPrompt('on its own');</script>
```"""


def test_the_agents_visual_is_drawn_in_the_theme_and_its_button_fills_the_prompt(page):
    """A ```visual block is drawn at once in a sandbox, in the theme's colours and with the app's
    icons; its button puts the text after the draft in the message box (never on its own), and its
    code is one click away. While it is still being written, only a note shows."""
    page.locator('[data-action="session"]').click()
    # Still being written: no frame yet.
    page.evaluate("""(text) => {
      const message = window.__fixture.session.messages.at(-1);
      message.complete = false;
      message.blocks = [{type: 'content', text: 'Two layouts:\\n\\n' + text.split('\\n').slice(0, 3).join('\\n')}];
      window.__fixture.session.status = 'running';
      window.__fixture.emit();
    }""", VISUAL)
    expect(page.locator('.visual-drawing')).to_be_visible()
    expect(page.locator('.code-copy-wrap[data-preview="visual"] iframe')).to_have_count(0)
    # No code to show yet: its button is not there, not an empty square beside "copy".
    expect(page.locator('.code-copy-wrap[data-preview="visual"] .code-preview')).to_be_hidden()
    expect(page.locator('.code-copy-wrap[data-preview="visual"] .code-copy')).to_be_visible()
    # Written: drawn.
    page.evaluate("""(text) => {
      const message = window.__fixture.session.messages.at(-1);
      message.complete = true;
      message.blocks = [{type: 'content', text: 'Two layouts:\\n\\n' + text + '\\n\\nWhich one?'}];
      window.__fixture.session.status = 'idle';
      window.__fixture.emit();
    }""", VISUAL)
    wrap = page.locator('.code-copy-wrap[data-preview="visual"]')
    expect(wrap.locator('pre')).to_be_hidden()
    expect(page.locator('.visual-drawing')).to_have_count(0)
    assert wrap.locator('iframe').get_attribute('sandbox') == 'allow-scripts'
    # Nothing from outside: its page loads and sends nothing.
    assert wrap.locator('iframe').get_attribute('src') == 'visual.html'
    policy = (ROOT / "sim_gui/frontend/visual.html").read_text(encoding="utf-8")
    assert "default-src 'none'" in policy and "https:" not in policy and "connect-src" not in policy
    frame = page.frame_locator('.code-copy-wrap[data-preview="visual"] iframe')
    expect(frame.locator('#accent [data-icon] svg')).to_have_count(1)
    accent = page.evaluate("""() => { const probe = document.createElement('span'); probe.style.color = 'var(--accent)';
      document.body.append(probe); const color = getComputedStyle(probe).color; probe.remove(); return color; }""")
    assert frame.locator('#accent').evaluate("node => getComputedStyle(node).color") == accent
    # The script's own call while loading changes nothing; a click adds to the draft.
    prompt = page.locator('#prompt')
    prompt.fill('My notes')
    frame.locator('#pick').click()
    expect(prompt).to_have_value('My notes\n\nBuild variant 2')
    # Its code, and back.
    wrap.hover()
    wrap.locator('[data-action="preview-code"]').click()
    expect(wrap.locator('pre')).to_be_visible()
    expect(wrap.locator('iframe')).to_have_count(0)
    wrap.locator('[data-action="preview-code"]').click()
    expect(wrap.locator('iframe')).to_have_count(1)


def test_the_visual_guides_examples_draw_with_all_their_icons(page):
    """The model learns from the guide's examples: each of them is drawn, every icon in it found."""
    from sim_gui.engine.visual_guide import VISUAL_GUIDE
    examples = re.findall(r"```visual\n(.*?)```", VISUAL_GUIDE, re.S)[1:]  # the first is only the form
    assert len(examples) >= 2
    page.locator('[data-action="session"]').click()
    page.evaluate("(text) => { const m = window.__fixture.session.messages.at(-1); m.blocks = [{type: 'content', text}];"
                  " window.__fixture.emit(); }", "\n\n".join("```visual\n" + body + "```" for body in examples))
    expect(page.locator('.code-copy-wrap[data-preview="visual"] iframe')).to_have_count(len(examples))
    for index, body in enumerate(examples):
        frame = page.frame_locator('.code-copy-wrap[data-preview="visual"] iframe').nth(index)
        expect(frame.locator("[data-icon] svg")).to_have_count(body.count("data-icon="))


def test_a_command_shows_what_the_agent_said_it_is_for(page):
    """run_command's description: it names the row in the chat, heads the command in the list of
    background commands, and is a quiet line above the command on the approval card, where the
    command stays the main thing. A command without one looks as before."""
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => {
      const s = window.__fixture.session, m = s.messages.at(-1), now = Date.now() / 1000;
      m.blocks.push({type: 'tool', id: 't-dev', name: 'run_command', state: 'running',
        args: {cmd_command: 'npm run dev -- --port 5173', description: 'Dev server for the site', background: true}});
      m.blocks.push({type: 'tool', id: 't-git', name: 'run_command', state: 'done', args: {cmd_command: 'git status'}});
      s.background_tasks = [
        {id: 'b1', label: 'npm run dev -- --port 5173', description: 'Dev server for the site', status: 'running',
         started: now - 60, ended: null, exit_code: null, output: ''},
        {id: 'b2', label: 'python -m http.server', description: '', status: 'completed', started: now - 9, ended: now - 3,
         exit_code: 0, output: ''}];
      s.status = 'waiting';
      s.question = {id: 'q-rm', kind: 'tool_confirm', message: 'raw',
        call: {name: 'run_command', args: {cmd_command: 'rm -rf dist build', description: 'Remove the old builds'}},
        view: {title: 'Run in the console', rows: [['Command', 'rm -rf dist build']], notes: [], options: {}}};
      window.__fixture.emit();
    }""")
    # The finished answer's work is folded twice (the work, then its run of calls): unfold both.
    expect(page.locator("#question .question-purpose")).to_be_visible()
    for selector in [".work-group:not([open]) > .work-summary", "details.tool-sequence:not([open]) > summary"]:
        for _ in range(8):  # one at a time: each opened one leaves the list
            folded = page.locator(selector + ":visible")
            if not folded.count():
                break
            folded.first.click()
    row = page.locator(".tool-block summary").filter(has_text="npm run dev")
    expect(row.locator(".tool-purpose")).to_have_text("Dev server for the site")
    expect(row.locator(".tool-description")).to_have_text("npm run dev -- --port 5173")
    plain = page.locator(".tool-block summary").filter(has_text="git status")
    expect(plain.locator(".tool-purpose")).to_have_count(0)
    expect(plain.locator(".tool-name")).to_have_text("run_command")
    card = page.locator("#question")
    expect(card.locator(".question-purpose")).to_have_text("Агент пишет: «Remove the old builds»")
    expect(card.locator(".question-facts")).to_contain_text("rm -rf dist build")
    page.locator("#background-chip").click()
    described = page.locator(".background-row[data-task='b1'] .background-what")
    expect(described.locator("strong")).to_have_text("Dev server for the site")
    expect(described.locator("code")).to_have_text("npm run dev -- --port 5173")
    expect(page.locator(".background-row[data-task='b2'] .background-what")).to_have_count(0)
    expect(page.locator(".background-row[data-task='b2'] code")).to_have_text("python -m http.server")


def test_notices_sit_at_the_top_replace_their_kind_and_close_on_a_click(page):
    """Notices appear under the header, never over the message box or its menus; "on" then "off"
    leaves one notice; the pointer over one keeps it; a click closes it. A switch flipped in the
    Mode menu, which shows the change itself, sends none."""
    page.locator('[data-action="session"]').click()
    # The chat is open: what is switched is its own (a choice made before it opened is another's).
    expect(page.locator('.session-row.active')).to_have_count(1)
    flip = """() => { const node = document.createElement('button'); node.hidden = true;
      node.dataset.action = 'toggle-research'; document.body.append(node); node.click(); node.remove(); }"""
    page.evaluate(flip)
    expect(page.locator('.toast')).to_contain_text('включено')
    page.evaluate(flip)
    notice = page.locator('.toast')
    expect(notice).to_have_count(1)
    expect(notice).to_contain_text('выключено')
    # Just above the message box and what sits over it (the turn's change card), in the chat's column.
    top, header, area = notice.bounding_box(), page.locator('.topbar').bounding_box(), page.locator('#composer-area').bounding_box()
    card = page.locator('#change-card')
    edge = card.bounding_box()["y"] if card.is_visible() else area["y"]
    assert header["y"] + header["height"] <= top["y"] and 0 <= edge - (top["y"] + top["height"]) < 30
    assert abs(top["x"] + top["width"] / 2 - (area["x"] + area["width"] / 2)) < 3
    expect(notice.locator('.toast-close')).to_have_attribute('aria-label', 'Закрыть')
    # Read at leisure: under the pointer it stays past its time; a click closes it.
    notice.hover()
    page.wait_for_timeout(3400)
    expect(notice).to_have_count(1)
    notice.click()
    expect(page.locator('.toast')).to_have_count(0)
    # A menu open over the message box: the notice goes above the menu.
    page.locator('#permission-button').click()
    menu = page.locator('#popover').bounding_box()
    page.evaluate(flip)
    above = page.locator('.toast').bounding_box()
    assert above["y"] + above["height"] <= menu["y"]
    page.locator('.toast').click()
    page.keyboard.press('Escape')
    # In the Mode menu the switch itself shows it: no notice, and the menu stays open.
    page.locator('#mode-button').click()
    switch = page.locator('#popover [data-action="toggle-research"]')
    was = switch.get_attribute('aria-checked')
    switch.click()
    expect(switch).to_have_attribute('aria-checked', 'false' if was == 'true' else 'true')
    page.wait_for_timeout(300)
    expect(page.locator('.toast')).to_have_count(0)


def test_the_visual_guide_names_only_icons_the_app_has():
    from sim_gui.engine.visual_guide import VISUAL_GUIDE, VISUAL_ICONS
    names = set(re.findall(r'^\s{4}"?([a-z][\w-]*)"?:', (ROOT / "sim_gui/frontend/icons.js").read_text(encoding="utf-8"), re.M))
    assert set(VISUAL_ICONS) <= names
    assert ", ".join(VISUAL_ICONS) in VISUAL_GUIDE


def test_an_icon_named_after_an_objects_own_property_is_no_crash(page):
    # data-icon="constructor" in a visual made every render of the answer throw while it streamed.
    shown = page.evaluate("() => ['constructor', '__proto__', 'toString'].map((name) => Icons.icon(name))")
    assert all(item.startswith("<svg") and "function" not in item for item in shown)


def test_the_tab_strips_sideways_scrollbar_is_easy_to_take_hold_of(page):
    """Many subagents' tabs scroll sideways: the scrollbar keeps a band of its own that the pointer can
    take hold of, drawn hair-thin until the pointer is on it."""
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => { const f = window.__fixture; f.session.subagents = {};
      for (let i = 0; i < 16; i++) f.session.subagents['a' + i] = { id: 'a' + i, name: 'Субагент номер ' + i, agent: 'general-purpose',
        status: 'running', task: 'Задача', messages: [] };
      f.emit(); }""")
    strip = page.locator('#agent-tabs')
    expect(strip.locator('.agent-tab')).to_have_count(16)
    assert strip.evaluate("node => node.scrollWidth > node.clientWidth")
    # A headless browser draws no scrollbars: what the page asks for is read from its rules.
    rules = page.evaluate("""() => Object.fromEntries([...document.styleSheets].flatMap((sheet) => [...sheet.cssRules])
      .filter((rule) => (rule.selectorText || '').startsWith('#agent-tabs') && rule.selectorText.includes('scrollbar'))
      .map((rule) => [rule.selectorText, { height: rule.style.height, drawn: rule.style.background }]))""")
    assert float(rules["#agent-tabs::-webkit-scrollbar"]["height"].removesuffix("px")) >= 8, rules
    # At rest only a 3 px line of it is drawn; over the strip, all of it.
    assert "100% 3px no-repeat" in rules["#agent-tabs::-webkit-scrollbar-thumb"]["drawn"], rules
    assert "3px" not in rules["#agent-tabs::-webkit-scrollbar-thumb:hover"]["drawn"], rules


def test_the_mouse_wheel_scrolls_the_tab_strip_sideways(page):
    """Over many tabs the wheel goes sideways, as no list scrolls up or down there; over a strip that
    fits, it does nothing to it."""
    page.locator('[data-action="session"]').click()
    page.evaluate("""() => { const f = window.__fixture; f.session.subagents = {};
      for (let i = 0; i < 16; i++) f.session.subagents['a' + i] = { id: 'a' + i, name: 'Субагент номер ' + i, agent: 'general-purpose',
        status: 'running', task: 'Задача', messages: [] };
      f.emit(); }""")
    strip = page.locator('#agent-tabs')
    expect(strip.locator('.agent-tab')).to_have_count(16)
    strip.hover()
    page.mouse.wheel(0, 300)
    page.wait_for_function("document.querySelector('#agent-tabs').scrollLeft > 100")
    page.mouse.wheel(0, -1000)
    page.wait_for_function("document.querySelector('#agent-tabs').scrollLeft === 0")
