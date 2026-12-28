"""Settings -> Model servers, "Use for chats" of a server that does not run: the app asks whether to start it, one that is
broken is called so, and what became of it is told wherever the user is by then. A server somebody else runs at the same
address is there, whatever the app knows of its own."""
import json
import re
import sys

import pytest

from sim_gui.services import model_servers
from sim_gui.services.settings import Settings
from test_model_servers import free_port, wait_state
from test_qt_bridge import spin_until

# A server with one model, a while after it was started.
LATE = """import json, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
time.sleep(1.5)
class Models(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"data": [{"id": "its-own-model"}]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
HTTPServer(("127.0.0.1", int(sys.argv[1])), Models).serve_forever()
"""


def test_a_server_taken_while_it_starts_gives_the_chats_its_model(tmp_path):
    from PySide6.QtCore import QCoreApplication
    from sim_gui.bridge import Bridge
    app = QCoreApplication.instance() or QCoreApplication([])
    port, said = free_port(), {}
    script = tmp_path / "late.py"
    script.write_text(LATE, encoding="utf-8")
    bridge = Bridge(Settings(tmp_path / "data"))
    bridge.response.connect(lambda raw: said.update({json.loads(raw)["id"]: json.loads(raw)}))

    def ask(method, **args):
        said.clear()
        bridge.request(json.dumps({"id": "q", "method": method, "args": args}))
        spin_until(app, lambda: "q" in said, timeout=10)
        return said["q"]["result"]

    try:
        bridge.settings.save({"model": "the-last-servers-model", "ollama_host": "http://127.0.0.1:9/v1"})
        one = ask("server_save", profile={"name": "Late", "engine": "custom", "manual": True, "fields": {}, "url": f"http://127.0.0.1:{port}/v1",
                                          "command": f'"{sys.executable}" "{script}" {port}'})["id"]
        assert ask("server_there", id=one) is False
        ask("server_start", id=one)
        ask("server_use", id=one)
        assert bridge.settings.values["ollama_host"] == f"http://127.0.0.1:{port}/v1"
        assert bridge.settings.values["model"] == "the-last-servers-model"  # nobody to ask yet
        wait_state(bridge.servers, one, {"ready"})
        spin_until(app, lambda: bridge.settings.values["model"] == "its-own-model", timeout=10)
        assert ask("server_there", id=one) is True
    finally:
        bridge.close()


def test_a_closed_port_is_a_quick_no():
    import time
    began = time.monotonic()
    assert model_servers.listens(f"http://127.0.0.1:{free_port()}/v1") is False
    assert time.monotonic() - began < 1.5  # Windows itself would try for two seconds
    assert model_servers.listens("http://[") is False


# -- The page ----------------------------------------------------------------------------------

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)

SERVER = {"id": "srv-one", "name": "Быстрый", "engine": "custom", "engine_name": "", "manual": True, "command": "run", "fields": {},
          "url": "http://127.0.0.1:8855/v1"}


def servers(page, state, **more):  # noqa: F811
    page.evaluate("(row) => { window.__fixture.servers = [row]; }", {**SERVER, "state": state, **more})
    page.keyboard.press("Control+Comma")
    page.locator('[data-action="settings-tab"][data-tab="servers"]').click()
    return page.locator('.server-card [data-action="server-use"]')


def became(page, state, **more):  # noqa: F811
    page.evaluate("(row) => { window.__fixture.servers = [row]; window.__fixture.send('servers', { servers: [row] }); }", {**SERVER, "state": state, **more})


def asked(page):  # noqa: F811
    return page.evaluate("window.__fixture.calls.map((call) => call.method).filter((name) => ['server_start', 'server_use'].includes(name))")


def test_a_stopped_server_is_started_at_the_users_word(page):  # noqa: F811
    use, box = servers(page, "stopped"), page.locator(".settings-confirm")
    use.click()
    expect(box.locator("h3")).to_have_text("Сервер остановлен. Запустить и работать с ним?")
    box.locator('[data-confirm="no"]').click()
    assert asked(page) == [] and page.locator("#toasts .toast").count() == 0  # nothing has changed
    use.click()
    expect(box).to_be_visible()
    page.keyboard.press("Enter")  # the answer in hand is "start"
    expect(page.locator("#toasts .toast")).to_contain_text("Чаты будут работать с этим сервером, как только он запустится")
    assert asked(page) == ["server_start", "server_use"]
    expect(page.locator(".server-card [data-server-state]")).to_have_text("запускается")
    became(page, "ready")
    expect(page.locator("#toasts .toast")).to_have_text(re.compile("^Чаты теперь работают с этим сервером"))  # in place of the one before


def test_a_broken_server_is_called_broken_and_shows_what_it_said(page):  # noqa: F811
    use, box = servers(page, "failed", code=1), page.locator(".settings-confirm")
    use.click()
    expect(box.locator("h3")).to_have_text("Сервер не запустился. Запустить ещё раз и работать с ним?")
    box.locator('[data-confirm="other"]').click()
    expect(page.locator("[data-server-log]")).to_contain_text("listening")
    assert asked(page) == []
    became(page, "exited", code=0)
    use.click()
    expect(box.locator("h3")).to_contain_text("Сервер завершился")


def test_a_start_that_fails_is_told_wherever_the_user_is(page):  # noqa: F811
    servers(page, "stopped").click()
    page.locator('.settings-confirm [data-confirm="yes"]').click()
    expect(page.locator("#toasts .toast")).to_be_visible()
    page.locator('.settings-modal .modal-header [data-action="close-modal"]').click()
    expect(page.locator(".settings-modal")).to_have_count(0)
    became(page, "failed", code=1)
    note = page.locator("#toasts .toast.error")
    expect(note).to_contain_text(re.compile("Сервер «Быстрый» не запустился, а чаты настроены на него"))
    note.locator(".toast-do", has_text="Вывод").click()
    expect(page.locator(".server-card [data-server-state]")).to_have_text("не запустился · 1")
    expect(page.locator("[data-server-log]")).to_contain_text("listening")
    became(page, "failed", code=1)
    expect(page.locator("#toasts .toast.error")).to_have_count(0)  # said once


def test_a_server_that_runs_is_taken_without_a_question(page):  # noqa: F811
    use = servers(page, "ready")
    use.click()
    expect(page.locator("#toasts .toast")).to_contain_text("Чаты теперь работают с этим сервером")
    # One the app did not start, at the same address: it is there all the same.
    page.evaluate("window.__fixture.serverThere = true")
    became(page, "stopped")
    use.click()
    page.wait_for_function("window.__fixture.calls.filter((call) => call.method === 'server_use').length === 2")
    assert asked(page) == ["server_use", "server_use"] and page.locator(".settings-confirm").count() == 0
