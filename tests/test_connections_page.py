"""Saved connections in the page: the list in Settings -> Connection, and the model menu, where a model of another
connection takes the open chat there and no other."""
import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_connection_page import calls, open_tab  # noqa: E402
from test_frontend import page, preload  # noqa: F401,E402 (fixture)

SAVE, ASKED = '[data-action="save-settings"]', ".settings-confirm"
ROWS = [("c1", "OpenRouter", "https://openrouter.ai/api/v1", "qwen/qwen4-coder", True, 0), ("c2", "Локальная Strata", "http://127.0.0.1:47831/v1", "Qwen4-35B-A3B Q6", False, 4096),
        ("c3", "Claude", "https://api.anthropic.com/v1", "claude-opus-5-5", True, 200000)]


def have(page, count=3, **more):  # noqa: F811
    rows = [dict(zip(("id", "name", "host", "model", "has_key", "window"), row), provider="auto") for row in ROWS[:count]]
    rows += [{"id": f"d{number}", "name": f"Сервер {number}", "host": f"http://10.0.0.{number}:8080/v1", "model": f"model-{number}", "has_key": False, "window": 0, "provider": "auto"}
             for number in range(4, count + 1)]
    page.evaluate("""([rows, more]) => { const f = window.__fixture; Object.assign(f.settings, { connections: rows, connection: 'c1', ollama_host: rows[0].host, model: rows[0].model, has_api_key: true,
      connection_keys: ['ollama_host', 'api_provider', 'model', 'sampling', 'model_context_tokens'], ...more }); f.send('settings', f.settings);
      window.__fixtureLists = { c1: { connected: true, models: ['qwen/qwen4-coder', 'deepseek/deepseek-v4'] }, c2: { connected: true, models: ['Qwen4-35B-A3B Q6', 'Qwen4-14B'] } }; }""", [rows, more])


def chat(page, tokens=6420):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("(tokens) => { const f = window.__fixture; Object.assign(f.session.stats, { context_used: tokens, context_exact: true }); f.session.options = { ...f.session.options, connection: 'c1', "
                  "ollama_host: f.settings.ollama_host, model: f.settings.model }; f.emit(); }", tokens)
    expect(page.locator("#model-button")).to_contain_text("qwen4-coder")


def menu(page):  # noqa: F811
    page.locator("#model-button").click()
    return page.locator("#model-list")


def test_one_press_switches_and_the_fields_below_are_of_the_one_in_use(page):  # noqa: F811
    have(page)
    open_tab(page, "provider")
    rows = page.locator(".connection-row")
    expect(rows).to_have_count(3)
    expect(rows.nth(0)).to_contain_text("сейчас")
    expect(rows.nth(1)).to_contain_text("Qwen4-35B-A3B Q6 · 127.0.0.1:47831 · без ключа")
    expect(page.locator(".connection-head")).to_contain_text("«OpenRouter»")
    rows.nth(1).locator('[data-action="connection-use"]').click()
    expect(rows.nth(1)).to_contain_text("сейчас")
    expect(page.locator(".connection-head")).to_contain_text("«Локальная Strata»")
    expect(page.locator("#setting-model")).to_have_value("Qwen4-35B-A3B Q6")
    expect(rows.nth(1).locator('[data-action="connection-rename"]')).to_be_focused()
    page.locator('.settings-modal [data-action="close-modal"]').first.click()
    expect(page.locator(".settings-modal")).to_have_count(0)  # it is done: nothing to ask about
    expect(page.locator("#model-button")).to_contain_text("Qwen4-35B-A3B Q6")


def test_what_is_typed_for_one_connection_never_goes_to_another(page):  # noqa: F811
    have(page)
    open_tab(page, "provider")
    page.locator("#setting-api_key").fill("sk-typed-for-openrouter")
    use = page.locator('[data-action="connection-use"]')
    use.first.click()
    expect(page.locator(ASKED)).to_contain_text("«OpenRouter»")
    page.locator(f'{ASKED} [data-confirm="no"]').click()
    expect(page.locator("#setting-api_key")).to_have_value("sk-typed-for-openrouter")
    assert not calls(page, "connection_use")
    use.first.click()
    page.locator(f'{ASKED} [data-confirm="yes"]').click()
    expect(page.locator(".connection-row").nth(1)).to_contain_text("сейчас")
    expect(page.locator("#setting-api_key")).to_have_value("")
    page.locator(SAVE).click()
    expect(page.locator(".settings-modal")).to_have_count(0)
    assert not calls(page, "save_settings")[-1].get("api_key")


@pytest.mark.parametrize("answer, sent", [("yes", "new"), ("other", "change"), ("no", None)])
def test_another_address_is_asked_about(page, answer, sent):  # noqa: F811
    have(page)
    open_tab(page, "provider")
    page.locator("#setting-ollama_host").fill("https://openrouter.ai/api/v2")  # the same server
    page.locator("#setting-ollama_host").fill("https://api.groq.com/openai/v1")
    page.locator(SAVE).click()
    expect(page.locator(ASKED)).to_contain_text("Это другой сервер")
    expect(page.locator(f'{ASKED} [data-confirm="yes"]')).to_be_focused()  # Enter keeps the old one safe
    page.locator(f'{ASKED} [data-confirm="{answer}"]').click()
    if sent is None:
        expect(page.locator("#setting-ollama_host")).to_have_value("https://api.groq.com/openai/v1")
        assert not calls(page, "save_settings")
        return
    expect(page.locator(".settings-modal")).to_have_count(0)
    assert calls(page, "save_settings")[-1]["new_address"] == sent


def test_one_is_saved_as_new_renamed_and_deleted_from_the_keyboard(page):  # noqa: F811
    have(page, 2)
    open_tab(page, "provider")
    page.locator('[data-action="connection-new"]').press("Enter")
    name = page.locator("#connection-name")
    expect(name).to_be_focused()
    name.press("Enter")
    expect(page.locator(".field-wrong")).to_have_text("Впиши название.")
    page.locator("#setting-model").fill("a/cheap")
    name.fill("Дешёвая")
    name.press("Enter")
    rows = page.locator(".connection-row")
    expect(rows).to_have_count(3)
    expect(rows.nth(2)).to_contain_text("Дешёвая")
    expect(rows.nth(2)).to_contain_text("a/cheap")
    sent = calls(page, "connection_save")[-1]
    assert sent["name"] == "Дешёвая" and sent["values"]["model"] == "a/cheap"
    rows.nth(1).locator('[data-action="connection-rename"]').press("Enter")
    page.locator(".connection-rename").fill("Дома")
    page.locator(".connection-rename").press("Enter")
    expect(rows.nth(1)).to_contain_text("Дома")
    expect(rows.nth(1).locator('[data-action="connection-rename"]')).to_be_focused()
    page.keyboard.press("Enter")
    page.locator(".connection-rename").fill("Не то")
    page.keyboard.press("Escape")
    expect(rows.nth(1)).to_contain_text("Дома")
    for left in (2, 1):
        rows.nth(0).locator('[data-action="connection-delete"]').click()
        expect(page.locator(ASKED)).to_contain_text("ключ сотрутся")
        page.locator(f'{ASKED} [data-confirm="yes"]').click()
        expect(rows).to_have_count(left)
    expect(page.locator('[data-action="connection-delete"]')).to_have_count(0)  # the last one stays


def test_the_menu_has_the_models_by_connection_and_picks_for_this_chat_alone(page):  # noqa: F811
    have(page)
    chat(page)
    items = menu(page)
    expect(items.get_by_role("group")).to_have_count(3)
    first = items.get_by_role("group", name="OpenRouter · сейчас")
    expect(first.locator(".menu-item")).to_have_count(2)
    expect(first.locator('[aria-current="true"]')).to_contain_text("qwen/qwen4-coder")
    expect(items.locator(".menu-note").first).to_contain_text("прочитает переписку заново: ≈6")
    strata = items.get_by_role("group", name="Локальная Strata")
    expect(strata.locator(".menu-note")).to_contain_text("Сначала она сожмётся")  # 6 420 tokens into 4 096
    expect(items.get_by_role("group", name="Claude").locator(".menu-note")).to_have_count(0)
    assert [row.get("connection") for row in calls(page, "models")] == ["c1"]  # another server is asked only when the user wants it
    strata.locator('[data-action="connection-models"]').click()
    expect(strata.locator('[data-value="Qwen4-14B"]')).to_be_visible()
    page.locator("#model-search").fill("14b")
    expect(items.locator(".menu-item")).to_have_text(["Использовать 14b", "Qwen4-14B"])
    page.locator("#model-search").press("ArrowDown")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(page.locator("#model-button")).to_contain_text("Qwen4-14B")
    assert calls(page, "pick_model") == [{"id": "fixture-session", "connection": "c2", "model": "Qwen4-14B"}] and not calls(page, "connection_use")
    # The settings go elsewhere: this chat stays, a new one follows.
    page.evaluate("() => { const f = window.__fixture; Object.assign(f.settings, { connection: 'c3', ollama_host: 'https://api.anthropic.com/v1', model: 'claude-opus-5-5' }); f.send('settings', { ...f.settings }); }")
    expect(page.locator("#model-button")).to_contain_text("Qwen4-14B")
    page.locator('[data-action="new"]').first.click()
    expect(page.locator("#model-button")).to_contain_text("claude-opus-5-5")


def test_a_new_chat_takes_what_was_picked_before_its_first_message(page):  # noqa: F811
    have(page)
    page.locator('[data-action="new"]').first.click()
    items = menu(page)
    expect(items.locator(".menu-note")).to_have_count(0)  # nothing to read anew
    items.locator('[data-value="claude-opus-5-5"]').click()
    expect(page.locator("#model-button")).to_contain_text("claude-opus-5-5")
    assert not calls(page, "pick_model")
    page.locator("#prompt").fill("Привет")
    page.locator("#send-button").click()
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'send')")
    assert (calls(page, "send")[-1]["connection"], calls(page, "send")[-1]["model"]) == ("c3", "claude-opus-5-5")


def test_the_menu_says_who_answers_now_and_reads_what_is_added(page):  # noqa: F811
    have(page)
    chat(page)
    page.evaluate("() => { const f = window.__fixture; f.session.status = 'running'; f.emit(); }")
    menu(page).locator('[data-value="claude-opus-5-5"]').click()
    menu(page)
    note = page.locator(".popover > .menu-note")
    expect(note).to_contain_text("Сейчас отвечает qwen/qwen4-coder")
    expect(note).to_contain_text("со следующего ответа")
    page.keyboard.press("Escape")
    page.evaluate("() => { const f = window.__fixture; f.session.status = 'idle'; f.emit(); }")
    menu(page)
    expect(note).to_have_count(0)


def test_who_uses_it_is_said_before_it_is_deleted(page):  # noqa: F811
    have(page)
    page.evaluate("""window.__fixtureReply = (method) => method === 'connection_users'
      ? { result: [{ kind: 'schemes', names: ['Разбор', 'Отчёт'] }, { kind: 'watchersTitle', names: ['Новости'] }] } : null""")
    open_tab(page, "provider")
    page.locator('[data-action="connection-delete"][data-connection="c2"]').click()
    expect(page.locator(ASKED)).to_contain_text("Им пользуются: Схемы: Разбор, Отчёт; Дозорные: Новости.")
    page.locator(f'{ASKED} [data-confirm="no"]').click()
    assert not calls(page, "connection_delete")


def test_a_webhook_whose_connection_is_gone_says_so_until_its_model_is_chosen_anew(page):  # noqa: F811
    have(page)
    hook = {"id": "h1", "name": "Parser", "scheme": "", "project": "F:/work", "instructions": "", "permission_mode": "acceptEdits", "model": "Home-14B", "connection": "gone",
            "git": "none", "after_command": "", "notify": True, "close_engine": True, "enabled": True, "worktree": False, "running": []}
    page.evaluate("""(hook) => { window.__fixtureReply = (method, args) => (method.startsWith('webhook') ? { result: { enabled: false, host: '127.0.0.1', port: 8787, schemes: [], hooks: [hook], id: 'h1' } } : null); }""", hook)
    open_tab(page, "webhooks")
    page.locator('[data-action="webhook-edit"]').click()
    lost = page.locator("#webhooks-root .connection-lost")
    expect(lost).to_contain_text("с которым выбрана модель Home-14B, больше нет")
    page.locator("#hook-name").fill("Parser 2")
    page.locator('[data-action="webhook-save"]').click()
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'webhook_save')")
    assert calls(page, "webhook_save")[-1]["connection"] == "gone"  # another change does not send the work elsewhere
    page.locator('[data-action="webhook-edit"]').click()
    page.locator("#hook-model").fill("qwen/qwen4-coder")
    page.locator("#hook-model").press("Tab")
    expect(lost).to_have_count(0)
    page.locator('[data-action="webhook-save"]').click()
    page.wait_for_function("window.__fixture.calls.filter((call) => call.method === 'webhook_save').length === 2")
    assert calls(page, "webhook_save")[-1]["connection"] == "now"


def test_a_block_whose_connection_is_gone_says_so(page):  # noqa: F811
    have(page)
    block = {"id": "a", "name": "One", "prompt": "", "x": 40, "y": 60, "start": True, "main": True, "tools": "all", "tool_list": [], "mcp": False, "subagents": False,
             "model": "Home-14B", "connection": "gone", "permission_mode": "", "helpers": []}
    page.evaluate("""(block) => { const scheme = { id: 's1', name: 'Разбор', project: 'F:/work', blocks: [block], links: [], permission_mode: 'acceptEdits', max_steps: 20, mode: 'chain', checks: { commands: [] }, after: { commands: [] } };
      window.__fixtureReply = (method, args) => (method === 'schemes' ? { result: { schemes: [scheme], runs: [], tools: [], profiles: [], mcp: [] } } : method === 'scheme_save' ? { result: { id: 's1', schemes: [scheme], runs: [], tools: [], profiles: [], mcp: [] } } : null); }""", block)
    page.locator('[data-action="schemes-open"]').first.click()
    page.locator('[data-block="a"] .scheme-block-head').click()
    form = page.locator("#scheme-inspector")
    for part in form.locator("details").all():
        part.evaluate("(node) => { node.open = true; }")
    expect(form.locator(".connection-lost")).to_contain_text("Home-14B")
    form.locator('[data-scheme-field="block.model"]').fill("qwen4")
    expect(form.locator(".connection-lost")).to_have_count(0)
    page.locator('[data-action="scheme-save"]').first.click()
    page.wait_for_function("window.__fixture.calls.some((call) => call.method === 'scheme_save')")
    assert calls(page, "scheme_save")[-1]["blocks"][0]["connection"] == "now"


def test_the_menu_shows_where_a_connection_goes_whatever_its_name(page):  # noqa: F811
    have(page)
    page.evaluate("""() => { const f = window.__fixture; f.settings.connections.push({ id: 'c9', name: 'OpenRouter · openrouter.ai', host: 'https://openrouter.ai.evil.example/v1', model: 'a/b', has_key: false,
      window: 0, provider: 'auto', imported: true }); f.send('settings', { ...f.settings }); }""")
    chat(page)
    items = menu(page)
    expect(items.locator(".connection-label small")).to_have_text(["openrouter.ai", "127.0.0.1:47831", "api.anthropic.com", "openrouter.ai.evil.example"])
    expect(items.get_by_role("group").last).to_have_accessible_name("OpenRouter · openrouter.ai · из файла · openrouter.ai.evil.example")
    boxes = items.locator(".connection-label").evaluate_all("(rows) => rows.map((row) => row.scrollWidth <= row.clientWidth)")
    assert all(boxes)
    page.keyboard.press("Escape")
    open_tab(page, "provider")
    expect(page.locator(".connection-row").last).to_contain_text("из файла")


def test_a_key_of_another_port_is_taken_only_by_its_button(page):  # noqa: F811
    have(page, key_offer={"connection": "c2", "name": "Локальная Strata", "host": "http://127.0.0.1:47831/v1", "own": False}, has_api_key=False)
    open_tab(page, "provider")
    button = page.locator('[data-action="connection-key-take"]')
    expect(button).to_have_text("Взять ключ подключения «Локальная Strata» (127.0.0.1:47831)")
    page.evaluate("""window.__fixtureReply = (method) => method === 'connection_key_take'
      ? { result: { ...window.__fixture.settings, key_offer: null, has_api_key: true } } : null""")
    button.click()
    expect(button).to_have_count(0)
    assert calls(page, "connection_key_take") == [{"connection": "c2"}]


def test_with_one_connection_the_menu_is_as_it_was(page):  # noqa: F811
    have(page, 1)
    chat(page)
    items = menu(page)
    expect(items.locator(".menu-item")).to_have_count(2)
    expect(items.locator(".menu-label, .menu-note")).to_have_count(0)


def test_a_chat_the_locks_keep_at_home_says_so(page):  # noqa: F811
    have(page)
    chat(page)
    page.evaluate("window.__fixtureReply = (method) => (method === 'pick_model' ? { error: 'lockedChat' } : null)")
    menu(page).locator('[data-value="claude-opus-5-5"]').click()
    expect(page.locator(".toast.error")).to_be_visible()
    expect(page.locator(".toast.error")).not_to_contain_text("lockedChat")
    expect(page.locator("#model-button")).to_contain_text("qwen4-coder")


def test_a_look_through_every_page_changes_nothing(page):  # noqa: F811
    have(page)
    open_tab(page, "provider")
    page.locator(SAVE).click()
    expect(page.locator(".settings-modal")).to_have_count(0)
    before = calls(page, "save_settings")[-1]
    page.locator('[data-action="settings"]').first.click()
    for tab in page.locator("#settings-nav-tabs button").evaluate_all("(rows) => rows.map((row) => row.dataset.tab)"):
        page.locator(f"#settings-tab-{tab}").click()
    page.locator(SAVE).click()
    expect(page.locator(".settings-modal")).to_have_count(0)
    after = calls(page, "save_settings")[-1]
    keys = ["ollama_host", "model", "api_key", "sampling", "connection", "connections", "model_context_tokens", "new_address"]
    assert {key: after.get(key) for key in keys if after.get(key)} == {key: before.get(key) for key in keys if before.get(key)}
