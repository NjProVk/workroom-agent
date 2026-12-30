"""The first-run setup, provider presets, settings carried to another computer, and updates."""
from __future__ import annotations

import hashlib
import io
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from sim_gui.services import providers, settings_transfer, updates
from sim_gui.services.settings import DEFAULTS

DEFAULT_PRESETS = list(providers.PRESETS)
from test_qt_bridge import bridge_with_chat


@pytest.fixture
def model_server():
    """A model server that lists two models, for the key "good" only when it asks for one."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.rstrip("/") != "/v1/models":
                self.send_error(404)
                return
            if self.server.needs_key and self.headers.get("Authorization") != "Bearer good":
                self.send_error(401)
                return
            body = json.dumps({"data": [{"id": "qwen3-coder"}, {"id": "llama-3.3"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.needs_key = False
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


def test_a_server_lists_its_models_and_a_refused_key_says_so(model_server):
    url = f"http://127.0.0.1:{model_server.server_port}/v1"
    assert providers.list_models(url) == {"ok": True, "models": ["llama-3.3", "qwen3-coder"]}
    model_server.needs_key = True
    refused = providers.list_models(url, "secret-wrong-key")
    assert not refused["ok"] and refused["error"] == "the key was refused" and "secret" not in json.dumps(refused)
    assert providers.list_models(url, "good")["ok"]
    assert not providers.list_models("ftp://example")["ok"]
    # Every preset ends with /v1 (the engine adds it to an address without), and clouds say where keys are.
    assert all(row["url"].endswith("/v1") for row in providers.PRESETS)
    assert all(row.get("local") or row.get("keys", "").startswith("https://") for row in providers.PRESETS)


def test_local_servers_are_found_on_their_ports(model_server, monkeypatch):
    monkeypatch.setattr(providers, "PRESETS", [
        {"id": "here", "name": "Here", "url": f"http://127.0.0.1:{model_server.server_port}/v1", "provider": "auto", "local": True},
        {"id": "gone", "name": "Gone", "url": "http://127.0.0.1:9/v1", "provider": "auto", "local": True},
        {"id": "cloud", "name": "Cloud", "url": "https://example.invalid/v1", "provider": "auto", "keys": "https://x"}])
    found = providers.detect_local(timeout=1)
    assert [row["id"] for row in found] == ["here"] and found[0]["models"] == ["llama-3.3", "qwen3-coder"]


def test_strata_and_llama_cpp_on_one_address_are_told_apart(model_server, monkeypatch):
    # Both answer on :8080/v1; Strata's /health names it, llama.cpp's does not.
    url = f"http://127.0.0.1:{model_server.server_port}/v1"
    monkeypatch.setattr(providers, "PRESETS", [
        {"id": "llamacpp", "name": "llama.cpp", "url": url, "provider": "llamacpp", "local": True},
        {"id": "strata", "name": "Strata", "url": url, "provider": "strata", "local": True}])
    asked = []
    monkeypatch.setattr(providers, "detect_provider", lambda address, timeout=2.0: asked.append(address) or "strata")
    assert [row["id"] for row in providers.detect_local(timeout=1)] == ["strata"] and asked == [url]
    monkeypatch.setattr(providers, "detect_provider", lambda address, timeout=2.0: "")
    assert [row["id"] for row in providers.detect_local(timeout=1)] == ["llamacpp"]
    assert any(row["id"] == "strata" and row["provider"] == "strata" for row in DEFAULT_PRESETS)
    # The question itself: /health with {"service": "strata"} (llama.cpp's says {"status": "ok"}).
    monkeypatch.undo()
    assert providers.detect_provider(url, timeout=1) == ""  # this server has no /health
    assert providers.detect_provider("http://127.0.0.1:9/v1", timeout=1) == ""

    class Health(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"service": "Strata", "status": "ok"} if self.path == "/health" else {}).encode()
            self.send_response(200 if self.path == "/health" else 404)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    strata = ThreadingHTTPServer(("127.0.0.1", 0), Health)
    threading.Thread(target=strata.serve_forever, daemon=True).start()
    try:
        assert providers.detect_provider(f"http://127.0.0.1:{strata.server_port}/v1", timeout=1) == "strata"
    finally:
        strata.shutdown()

    class App(BaseHTTPRequestHandler):
        """The Strata app's own address: its page at every other path, the models named as Strata's."""
        owner = "strata"

        def do_GET(self):
            listing = self.path == "/v1/models"
            body = json.dumps({"data": [{"id": "qwen", "owned_by": self.owner}]}).encode() if listing else b"<!doctype html><title>Strata</title>"
            self.send_response(200)
            self.send_header("Content-Type", "application/json" if listing else "text/html")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    app = ThreadingHTTPServer(("127.0.0.1", 0), App)
    threading.Thread(target=app.serve_forever, daemon=True).start()
    try:
        assert providers.detect_provider(f"http://127.0.0.1:{app.server_port}/v1", timeout=1) == "strata"
        App.owner = "llamacpp"
        assert providers.detect_provider(f"http://127.0.0.1:{app.server_port}/v1", timeout=1) == ""
    finally:
        app.shutdown()


def test_the_setup_saves_the_server_model_and_key(tmp_path):
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "en"})
    try:
        assert DEFAULTS["setup_done"] is False and DEFAULTS["update_check"] is True
        options = bridge.worker_options()
        assert not {"setup_done", "update_check", "update_skipped", "update_checked"} & set(options)
        result = bridge.finish_setup({"language": "de", "theme": "dark", "url": "https://openrouter.ai/api/v1", "ui_scale": 150, "font_size": 18,
                                      "provider": "openrouter", "model": "qwen/qwen3-coder", "key": "sk-or-test", "update_check": False})
        values = bridge.settings.values
        assert values["setup_done"] and values["language"] == "de" and values["theme"] == "dark"
        assert values["ui_scale"] == 150 and values["font_size"] == 18  # tried on in the first step
        assert values["ollama_host"] == "https://openrouter.ai/api/v1" and values["api_provider"] == "openrouter"
        assert values["model"] == "qwen/qwen3-coder" and values["update_check"] is False
        assert bridge.settings.api_key() == "sk-or-test" and "sk-or-test" not in json.dumps(result)
        # Skipped: only that it ran, and the language picked before.
        bridge.finish_setup({"language": "fr"})
        values = bridge.settings.values  # a save puts a new dict in place
        assert values["language"] == "fr" and values["ollama_host"] == "https://openrouter.ai/api/v1"
    finally:
        bridge.close()


def test_the_setup_offers_the_browser_off_and_saves_the_choice(tmp_path, monkeypatch):
    import sim_gui.bridge as bridge_module
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "en", "mcp_enabled": ["mine"]})
    try:
        # Offered only when the browser came with its packages; off on a fresh install.
        monkeypatch.setattr(bridge_module, "bundled_servers", lambda **_: {})
        assert bridge.setup_server("browser") == {"available": False, "enabled": False}
        monkeypatch.setattr(bridge_module, "bundled_servers", lambda **_: {"browser": {}})
        assert bridge.setup_server("browser") == {"available": True, "enabled": False}
        assert DEFAULTS["use_mcp"] is False and DEFAULTS["mcp_enabled"] == []
        # Ticked: MCP on, the browser beside the servers already chosen.
        bridge.finish_setup({"language": "en", "browser": True})
        values = bridge.settings.values
        assert values["use_mcp"] is True and values["mcp_enabled"] == ["mine", "browser"]
        assert bridge.setup_server("browser")["enabled"] is True
        # Skipped (no choice sent): as it was. Unticked: the browser goes, the others stay.
        bridge.finish_setup({"language": "en"})
        assert bridge.settings.values["mcp_enabled"] == ["mine", "browser"]
        bridge.finish_setup({"language": "en", "browser": False})
        assert bridge.settings.values["mcp_enabled"] == ["mine"] and not bridge.setup_server("browser")["enabled"]
    finally:
        bridge.close()


def test_the_setup_offers_the_internet_on_and_saves_the_choice(tmp_path, monkeypatch):
    import sim_gui.bridge as bridge_module
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "en", "mcp_enabled": ["mine"]})
    try:
        monkeypatch.setattr(bridge_module, "bundled_servers", lambda **_: {})
        assert bridge.setup_server("network") == {"available": False, "enabled": True}
        # Offered when it came with its packages, and on at first: an agent without the internet guesses.
        monkeypatch.setattr(bridge_module, "bundled_servers", lambda **_: {"network": {}, "browser": {}})
        assert bridge.setup_server("network") == {"available": True, "enabled": True}
        bridge.finish_setup({"language": "en", "network": True, "browser": True})
        values = bridge.settings.values
        assert values["use_mcp"] is True and values["mcp_enabled"] == ["mine", "network", "browser"]
        # Once set up, it shows what was chosen: unticked, it goes and stays off.
        bridge.finish_setup({"language": "en", "network": False})
        assert bridge.settings.values["mcp_enabled"] == ["mine", "browser"]
        assert bridge.setup_server("network") == {"available": True, "enabled": False}
    finally:
        bridge.close()


def test_settings_go_to_another_computer_without_secrets_or_paths(tmp_path, monkeypatch):
    from sim_gui.services.secrets import protect
    app, bridge, _session = bridge_with_chat(tmp_path, {"language": "en"})
    try:
        values = bridge.settings.values
        values.update(theme="dark", font_size=17, protected_key=protect("sk-private"), key_host=values["ollama_host"] or "http://localhost:11434", external_agents=[
            {"id": "cloud", "name": "Cloud", "host": "https://api.example.com/v1", "model": "m", "api_provider": "auto",
             "reasoning": "default", "access": "none", "protected_key": protect("sk-other")}])
        bridge.schemes.save({"name": "Team", "project": str(tmp_path), "blocks": [{"name": "Solo"}]})
        data = settings_transfer.export(values, DEFAULTS, "0.4.0")
        text = json.dumps(data)
        assert data["format"] == "workroom-agent-settings" and data["settings"]["font_size"] == 17
        assert "protected_" not in text and "sk-" not in text
        assert not {"engine_path", "default_project", "workspaces", "notify_channels", "webhook_hooks", "setup_done"} & set(data["settings"])
        assert data["settings"]["external_agents"][0]["host"] == "https://api.example.com/v1"
        with pytest.raises(ValueError, match="not a Workroom Agent settings file"):
            settings_transfer.read({"format": "other"}, DEFAULTS)
        with pytest.raises(ValueError, match="newer Workroom Agent"):
            settings_transfer.read({**data, "version": 99}, DEFAULTS)
        # Taken in on another computer: the scheme's folder is not there, so it works in the default one.
        data["settings"].update(font_size=13, theme="light", engine_path="C:/elsewhere", protected_key="x", unknown_key=1)
        data["settings"]["schemes"][0]["project"] = str(tmp_path / "missing")
        file = tmp_path / "settings.json"
        file.write_text(json.dumps(data), encoding="utf-8")
        from PySide6.QtWidgets import QFileDialog
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(file), ""))
        engine = values["engine_path"]
        taken = bridge.import_settings()
        values = bridge.settings.values
        assert taken["schemes"] == 1 and values["font_size"] == 13 and values["theme"] == "light"
        assert values["engine_path"] == engine and bridge.settings.api_key() == "sk-private"
        assert "unknown_key" not in values and bridge.schemes.rows()[0]["project"] == ""
    finally:
        bridge.close()


def test_versions_compare_and_only_the_installer_updates_itself(tmp_path, monkeypatch):
    assert updates.newer("0.10.0", "0.9.9") and updates.newer("1.0.0", "1.0.0-beta.2") and not updates.newer("0.4.0", "0.4.0")
    assert updates.newer("v0.4.1", "0.4.0") and not updates.newer("0.4.0-rc.1", "0.4.0")
    setup = {"name": "WorkroomAgent-0.5.0-windows-x64-setup.exe",
             "url": "https://github.com/NjProVk/workroom-agent/releases/download/v0.5.0/a.exe",
             "size": 5, "digest": "sha256:" + hashlib.sha256(b"hello").hexdigest()}
    release = {"version": "0.5.0", "assets": [setup, {**setup, "name": "WorkroomAgent-0.5.0-macos-arm64.dmg"}]}
    monkeypatch.setattr(updates, "bundle", lambda: {"kind": "portable"})
    assert updates.installer_for(release) is None
    monkeypatch.setattr(updates, "bundle", lambda: {"kind": "installer"})
    monkeypatch.setattr(updates.sys, "platform", "win32")
    monkeypatch.setattr(updates.platform, "machine", lambda: "AMD64")
    assert updates.installer_for(release) == setup
    assert updates.installer_for({"assets": [{**setup, "digest": ""}]}) is None  # unchecked: not installed

    class Answer(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False
    monkeypatch.setattr(updates.urllib.request, "urlopen", lambda *args, **kwargs: Answer(b"hello"))
    path = updates.download(setup, tmp_path / "updates")
    assert path.read_bytes() == b"hello"
    monkeypatch.setattr(updates.urllib.request, "urlopen", lambda *args, **kwargs: Answer(b"tampered"))
    with pytest.raises(ValueError, match="does not match"):
        updates.download({**setup, "name": "other.exe"}, tmp_path / "updates")
    assert not list((tmp_path / "updates").glob("other*"))
    with pytest.raises(ValueError, match="github.com"):
        updates.download({**setup, "url": "https://example.com/a.exe"}, tmp_path / "updates")
    # Another repository on github.com is no update of this app.
    with pytest.raises(ValueError, match="this app's releases"):
        updates.download({**setup, "url": "https://github.com/someone/else/releases/download/v9/a.exe"}, tmp_path / "updates")


def test_a_fresh_install_opens_the_setup_and_saves_its_choices():
    playwright = pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import expect
    from test_frontend import open_page

    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        try:
            page.evaluate("sessionStorage.setItem('fixtureFresh', '1')")
            page.reload()
            page.wait_for_function("window.agentSimReady === true")
            wizard = page.locator(".setup-modal")
            # In the system's language (the browser's: English), then switched at once.
            expect(wizard).to_contain_text("Welcome to Workroom Agent")
            wizard.locator('[data-action="setup-language"][data-code="ru"]').click()
            expect(wizard).to_contain_text("Добро пожаловать в Workroom Agent")
            wizard.locator('[data-action="setup-theme"][data-theme="dark"]').click()
            # The interface's scale and its text size, tried on: the window changes at once.
            for _ in range(2):
                wizard.locator('[data-action="setup-size"][data-key="ui_scale"][data-step="10"]').click()
            assert page.evaluate("document.documentElement.style.zoom") == "1.2"
            # Drawn again at each press, the step stays where it was: the sizes are still in view.
            sizes, body = wizard.locator(".setup-size").bounding_box(), wizard.locator(".setup-body").bounding_box()
            assert body["y"] <= sizes["y"] and sizes["y"] + sizes["height"] <= body["y"] + body["height"] + 1
            expect(wizard.locator('[data-setup-value="ui_scale"]')).to_have_text("120%")
            wizard.locator('[data-setup="font_size"]').fill("18")
            wizard.locator('[data-setup="font_size"]').dispatch_event("change")
            assert page.evaluate("getComputedStyle(document.body).fontSize") == "18px"
            wizard.locator('[data-action="setup-next"]').click()
            # The local server found is chosen with its models.
            expect(wizard.locator(".setup-server.chosen")).to_contain_text("Ollama")
            expect(wizard.locator(".setup-status")).to_contain_text("Подключено: моделей 2")
            # A cloud instead: a refused key stops the way on; the right one lists the models.
            wizard.locator('[data-action="setup-cloud"][data-id="openrouter"]').click()
            wizard.locator('[data-setup="key"]').fill("bad-key")
            wizard.locator('[data-action="setup-next"]').click()
            expect(wizard.locator(".setup-status")).to_contain_text("Сервер не принял ключ")
            expect(wizard.locator(".setup-steps .current")).to_contain_text("Модель")
            wizard.locator('[data-setup="key"]').fill("good-key")
            wizard.locator('[data-action="setup-check"]').click()
            wizard.locator('[data-setup="model"]').select_option("qwen/qwen3-coder")
            wizard.locator('[data-action="setup-next"]').click()
            wizard.locator('[data-action="setup-folder"]').click()
            expect(wizard.locator(".setup-folder")).to_contain_text("F:/work/new-project")
            wizard.locator('[data-action="setup-next"]').click()
            expect(wizard.locator(".setup-summary")).to_contain_text("OpenRouter · qwen/qwen3-coder")
            # A card of the summary goes back to its step.
            wizard.locator('.setup-fact[data-step="2"]').click()
            expect(wizard.locator(".setup-steps .current")).to_contain_text("Папка")
            wizard.locator('[data-action="setup-next"]').click()
            # The internet for the agent: offered, on at first, with what it costs.
            expect(wizard.locator('[data-setup="network"]')).to_be_checked()
            expect(wizard.locator(".setup-network")).to_contain_text("2000")
            # The browser for the agent: offered, off until ticked, with what it costs.
            choice = wizard.locator('[data-setup="browser"]')
            expect(choice).not_to_be_checked()
            expect(wizard.locator(".setup-check")).to_contain_text("5000")
            choice.check()
            wizard.locator('[data-action="setup-finish"]').click()
            expect(wizard).to_have_count(0)
            finished = next(call["args"] for call in page.evaluate("window.__fixture.calls") if call["method"] == "setup_finish")
            assert finished == {"language": "ru", "theme": "dark", "update_check": True, "ui_scale": 120, "font_size": 18,
                                "url": "https://openrouter.ai/api/v1",
                                "provider": "openrouter", "model": "qwen/qwen3-coder", "key": "good-key", "network": True,
                                "browser": True}
            # Settings -> About: a newer version is out; skipping it remembers which.
            page.locator('[data-action="settings"]').click()
            page.locator('[data-action="settings-tab"][data-tab="about"]').click()
            page.locator('[data-action="update-check-now"]').click()
            banner = page.locator("#update-banner")
            expect(banner).to_contain_text("Вышел Workroom Agent 0.5.0")
            banner.locator('[data-action="update-skip"]').click()
            expect(banner).to_have_count(0)
            assert any(call["method"] == "update_skip" and call["args"] == {"version": "0.5.0"}
                       for call in page.evaluate("window.__fixture.calls"))
            # Settings -> Profiles: to another computer and back.
            page.locator('[data-action="settings-tab"][data-tab="profiles"]').click()
            page.locator('[data-action="settings-import"]').click()
            expect(page.locator(".toast").last).to_contain_text("Взято настроек: 118, схем: 2")
            assert page.evaluate("window.uiErrors") == []
        finally:
            browser.close()
