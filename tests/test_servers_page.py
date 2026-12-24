"""What the page says of MCP servers that are still starting or did not start, and the user's own time for one."""
import time

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page, preload  # noqa: F401,E402 (fixture)
from test_rules_page import opened, sent  # noqa: E402


def test_the_line_names_the_servers_the_message_waits_for(page):  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    say = """([names, until]) => { const s = window.__fixture.session; s.status = 'starting';
      s.stats = { ...s.stats, turn_started: Date.now() / 1000 - 3, mcp_wait: names && { names, until } }; window.__fixture.emit(); }"""
    line = page.locator("#run-status")
    page.evaluate(say, [["github"], time.time() + 12])
    expect(line).to_contain_text("Запускается MCP: github")
    expect(line).to_contain_text("· 3 с")
    expect(line.locator('[data-action="withdraw"]')).to_be_visible()
    page.evaluate(say, [["github", "files", "mail", "calendar"], time.time() + 12])
    expect(line).to_contain_text("Запускается MCP: github, files, +2")
    # What an engine before this one waited for is not this one's.
    page.evaluate(say, [["github"], time.time() - 1])
    expect(line).to_contain_text("Движок запускается")
    page.evaluate(say, [None, 0])
    expect(line).to_contain_text("Движок запускается")


def test_a_server_that_did_not_start_is_named_in_the_answer_with_the_way_to_it(page):  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    page.evaluate("""() => { const s = window.__fixture.session, last = s.messages.at(-1);
      last.blocks.push({ type: 'notice', key: 'mcpServerFailed', params: { name: 'github' }, detail: 'The server stopped: Error: no token', text: '' });
      window.__fixture.emit(); }""")
    notice = page.locator(".notice-block").last
    expect(notice).to_contain_text("MCP-сервер github не запустился, агент работает без него — The server stopped: Error: no token")
    notice.locator('button').click()
    expect(page.locator('#settings-tab-mcp')).to_have_attribute("aria-selected", "true")


def test_a_server_gets_a_time_of_its_own(page):  # noqa: F811
    page.evaluate("""() => { window.fixtureAnswers = ['mcp_config']; window.fixtureAnswer = (method, args) => { window.asked = JSON.parse(args);
      return Promise.resolve(JSON.stringify({ error: null, result: window.asked.action === 'get'
        ? { transport: 'stdio', command: 'npx', args: ['slow'], env: {}, start_timeout: 90, call_timeout: 600 } : window.__fixture.catalog() })); }; }""")
    opened(page, "mcp")
    page.locator('#mcp-config-editor > summary').click()
    page.locator('#mcp-name').fill("slow")
    page.locator('#mcp-command').fill("npx")
    wait, save = page.locator('#mcp-wait'), page.locator('[data-action="mcp-save"]')
    expect(wait).to_have_value("")
    expect(page.locator('label[for="mcp-wait"]')).to_have_text("Сколько ждать запуска, секунд")
    for wrong in ("5000", "скоро", "-1", "1.5"):
        wait.fill(wrong)
        save.click()
        expect(page.locator('.field-wrong')).to_have_text("Впиши целое число секунд от 0 до 3600 или оставь поле пустым.")
    wait.fill("120")
    save.click()
    page.wait_for_function("window.asked?.action === 'save'")
    assert page.evaluate("window.asked.config") == {"transport": "stdio", "command": "npx", "args": [], "env": {}, "start_timeout": 120}
    # An existing one shows its own, and what the form has no field for stays with it.
    page.locator('.mcp-server [data-action="mcp-edit"]').first.click()
    expect(wait).to_have_value("90")
    wait.fill("")
    save.click()
    page.wait_for_function("window.asked?.action === 'save' && window.asked.config.args.length")
    assert page.evaluate("window.asked.config") == {"transport": "stdio", "command": "npx", "args": ["slow"], "env": {}, "call_timeout": 600}


def test_a_server_that_ran_out_of_time_tells_where_to_give_it_more(page):  # noqa: F811
    page.evaluate("""() => { const tools = window.__fixture.catalog().tools; const name = window.__fixture.catalog().mcp[0].name;
      window.__name = name; const plain = window.__fixture.catalog; window.__fixture.failed = (error) => {
        window.__fixture.send('tools', { ...tools, mcp: { ...tools.mcp, [name]: { status: 'failed', error, tools: [] } } }); }; }""")
    opened(page, "mcp")
    card = page.locator(".mcp-server").filter(has=page.locator(".mcp-error")).first
    page.evaluate("window.__fixture.failed('RuntimeError: no licence')")
    expect(card).to_contain_text("Проверь команду запуска")
    expect(card).not_to_contain_text("долго")
    page.evaluate("window.__fixture.failed('It timed out: no answer in 60 s')")
    expect(card).to_contain_text("Если он просто долго запускается, дай ему больше времени в настройках сервера.")
    expect(card).not_to_contain_text("Проверь команду запуска")
