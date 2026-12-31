"""What the page shows of a copy that uv, pipx or pip has installed: the app's own servers on their way, and the command that updates it."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page, preload  # noqa: F401,E402 (fixture)

CATALOG = """(own) => { const kept = window.__fixture.kept ||= window.__fixture.catalog, row = (name, coming) => ({ name, transport: "stdio", overridden: false, enabled: name === "network", bundled: true, own: false, browser: false, coming });
  window.__fixture.catalog = () => ({ ...kept(), mcp: ["network", "browser"].map((name) => row(name, own.coming.includes(name))), tools: { builtins: [], mcp: {} }, own_servers: own });
  if (own.told) window.__fixture.send("own_servers", own); }"""


def servers(page, coming, trouble="", told=True):  # noqa: F811
    page.evaluate(CATALOG, {"coming": coming, "trouble": trouble, "told": told})


UPDATE = """() => window.__fixture.send("update", { available: true, version: "0.15.0", current: "0.14.0", page: "https://github.com/NjProVk/workroom-agent/releases/tag/v0.15.0", notes: "", install: false,
  command: "curl -fsSL https://github.com/NjProVk/workroom-agent/releases/latest/download/install.sh | sh" })"""


def calls(page, method):  # noqa: F811
    return [call["args"] for call in page.evaluate("window.__fixture.calls") if call["method"] == method]


def test_a_server_on_its_way_says_so_and_one_that_did_not_come_why(page):  # noqa: F811
    servers(page, ["network"], told=False)
    page.locator('[data-action="settings"]').first.click()
    page.locator('[data-action="settings-tab"][data-tab="mcp"]').click()
    network, browser = (page.locator(".mcp-server", has=page.locator("strong", has_text=name)) for name in ("network", "browser"))
    expect(network.locator("header small")).to_contain_text("Устанавливается")
    expect(network.locator(".mcp-tools-load")).to_have_count(0)  # it has nothing to ask yet
    expect(browser.locator(".mcp-tools-load")).to_be_visible()
    servers(page, ["network"], "ERROR: No matching distribution")
    expect(network.locator("header small")).to_contain_text("Не установлен")
    expect(network.locator(".mcp-error strong")).to_have_text("Не удалось скачать то, на чём работает сервер.")
    expect(network.locator(".mcp-error code")).to_have_text("ERROR: No matching distribution")
    network.locator('[data-action="own-servers-again"]').click()
    page.wait_for_function("() => window.__fixture.calls.some((call) => call.method === 'own_servers_again')")
    servers(page, [])
    expect(network.locator("header small")).to_contain_text("Ещё не запускался")
    expect(network.locator(".mcp-error")).to_have_count(0)
    assert page.evaluate("window.uiErrors") == []


def devices(page, monkeypatch):  # noqa: F811
    """Settings -> Devices over the app's own view of them, in a copy without the part they run on. told(whether it is on its way, what went wrong)."""
    from sim_gui.device_host import DeviceHost
    from sim_gui.services import machine_pilot
    from test_devices_page import App
    app = App()
    host = DeviceHost(app)
    monkeypatch.setattr(machine_pilot, "available", lambda: False)

    def told(coming=True, trouble=""):
        app.own_servers = SimpleNamespace(due=lambda: ["machine-pilot"] if coming else [], trouble=trouble)
        page.evaluate("(view) => window.__fixture.send('devices', view)", host.view())
    page.locator('[data-action="settings"]').first.click()
    page.locator('[data-action="settings-tab"][data-tab="devices"]').click()
    told()
    return page.locator("#devices-root"), told


def test_what_devices_run_on_did_not_come_and_is_asked_for_again(page, monkeypatch):  # noqa: F811
    """"It takes about a minute" stood there for good, with no word of what went wrong and nothing to press."""
    root, told = devices(page, monkeypatch)
    expect(root).to_contain_text("ещё устанавливается")
    told(trouble="ERROR: No matching distribution")
    expect(root).not_to_contain_text("ещё устанавливается")
    expect(root.locator(".mcp-error strong")).to_have_text("Не удалось скачать то, на чём работают устройства.")
    expect(root.locator(".mcp-error code")).to_have_text("ERROR: No matching distribution")
    root.locator('[data-action="own-servers-again"]').click()
    assert calls(page, "own_servers_again") == [{}]
    told()
    expect(root).to_contain_text("ещё устанавливается")
    expect(root.locator("button")).to_have_count(0)
    told(coming=False, trouble="ERROR: No matching distribution")  # of another server: this part comes with the setup
    expect(root).to_contain_text("Части для устройств не установлены")
    assert page.evaluate("window.uiErrors") == []


def test_the_command_that_updates_the_app_is_there_to_copy(page):  # noqa: F811
    page.evaluate(UPDATE)
    banner = page.locator("#update-banner")
    expect(banner).to_contain_text("Вышел Workroom Agent 0.15.0")
    expect(banner).to_contain_text("У тебя 0.14.0. Закрой приложение, и его значок в трее тоже, потом введи в терминале:")
    command = "curl -fsSL https://github.com/NjProVk/workroom-agent/releases/latest/download/install.sh | sh"
    expect(banner.locator("code")).to_have_text(command)
    expect(banner.locator('[data-action="update-install"]')).to_have_count(0)
    banner.locator('[data-action="update-copy"]').click()
    expect(page.locator(".toast").last).to_contain_text("Скопировано")
    assert calls(page, "copy") == [{"text": command}]
    # In a narrow window as well the command has a line of its own, and goes on after a slash.
    page.set_viewport_size({"width": 460, "height": 900})
    # Letter by letter, for a line may also end at a space, and the letters of each system are of another width.
    lines = banner.locator("code").evaluate("""(node) => { let top = 0; const lines = {}, walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
      for (let text; (text = walker.nextNode());) for (let at = 0; at < text.length; at++) { const range = document.createRange(); range.setStart(text, at); range.setEnd(text, at + 1);
        const boxes = range.getClientRects(); if (boxes.length) top = Math.round(boxes[boxes.length - 1].top); (lines[top] ||= []).push(text.data[at]); }
      return Object.values(lines).map((line) => line.join('')); }""")
    assert len(lines) >= 2 and all(line.endswith(("/", " ")) for line in lines[:-1]) and "".join(lines) == command, lines
