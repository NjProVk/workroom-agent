"""Settings -> Devices in the page (sim_gui/frontend/devices.js), its requests answered by the app's own code
(sim_gui/device_host.py) over a stand-in for the hub: what test_device_host.py does with the real one is only
remembered here."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import re
import time
from types import SimpleNamespace

import pytest

from test_frontend import page  # noqa: F401 (fixture)
from playwright.sync_api import expect
from sim_gui.device_host import DeviceHost
from sim_gui.services import machine_pilot

pytestmark = pytest.mark.skipif(not machine_pilot.available(), reason="machine-pilot's own packages are not installed (setup installs them)")


def machine(name, kind="ssh", **more):
    info = {"system": "Ubuntu 24.04", "shell": "bash", "user": "maria", "hostname": name}
    row = {"id": "m-" + name, "name": name, "kind": kind, "ssh": f"maria@{name}", "labels": [], "info": {**info, **more.pop("info", {})}, "allows": ["read", "write", "run"],
           "how": "ssh" if kind == "ssh" else "digits", "address": f"maria@{name}.example.com" if kind == "ssh" else "192.168.1.31", "via": "ssh" if kind == "ssh" else "network",
           "added": time.time() - 9 * 86400, "seen": time.time() - 40, "online": kind != "ssh", "expected": False, "problem": "", "words": "", "reason": ""}
    return {**row, **more}


class Hub:
    """What the app's side asks of the hub, answered from a list in memory."""

    refused = type("HubError", (Exception,), {"words": "", "reason": ""})

    def __init__(self, host, machines=(), requests=(), journal=()):
        self.host, self.over, self.asked = host, False, []
        self.machines, self.requests, self.journal = list(machines), list(requests), list(journal)
        self.config = {"port": 47900, "listen": "", "name": "DESK", "bluetooth": False, "bluetooth_channel": 22, "ssh": ""}
        self.window, self.listening, self.others, self.trouble = 0, [], [], None
        self.hub = SimpleNamespace(call=self.call)

    def ask(self, method, **params):
        self.asked.append((method, params))
        if self.trouble and method != "status":
            wrong, self.trouble = self.trouble, None
            raise wrong
        row = next((one for one in self.machines if one["id"] == params.get("machine")), None)
        if method == "pair/open":
            self.window, self.listening = time.time() + 300, ["192.168.1.20"]
            return {"until": self.window, "addresses": ["192.168.1.20", "fd00::20"], "port": 47900, "bluetooth": ""}
        if method == "pair/close":
            self.window, self.listening = 0, []
        elif method == "pair/line":
            _client, device = machine_pilot.load()
            self.listening = ["192.168.1.20"]
            line = device.PairingLine(["192.168.1.20", "100.64.0.2"], 47900, bytes(range(32)), b"k" * 16, int(time.time()) + 600)
            return {"line": device.make_line(line), "until": time.time() + 600, "addresses": line.addresses, "port": 47900}
        elif method == "machine/rename":
            row["name"] = params["name"]
        elif method == "machine/label":
            row = next(one for one in self.machines if one["id"] == params["on"][0])
            row["labels"] = [label for label in row["labels"] if label not in params["remove"]] + params["add"]
        elif method == "machine/switch":
            next(one for one in self.machines if one["id"] == params["on"][0])["off"] = params["off"]
        elif method == "machine/screen":
            next(one for one in self.machines if one["id"] == params["on"][0])["screen"] = params["screen"]
        elif method == "screen/stop":
            next(one for one in self.machines if one["id"] == params["on"][0])["screen_use"] = None
        elif method == "machine/remove":
            self.machines.remove(row)
        elif method == "machine/try":
            return {"problem": row["problem"], "words": row["words"], "reason": row["reason"], "seconds": 0.42}
        elif method == "config":
            self.config.update(params.get("set") or {})
            return dict(self.config)
        elif method == "journal":
            return {"entries": self.journal}
        elif method == "pair/answer":
            request = next(one for one in self.requests if one["id"] == params["request"])
            self.requests.remove(request)
            if not params["yes"]:
                return {"machine": None}
            self.machines.append(machine(params["name"] or request["name"], "device", labels=params["labels"]))
            return {"machine": self.machines[-1]}
        elif method == "server/add":
            self.machines.append(machine(params["name"] or params["target"].split("@")[-1], labels=params["labels"], address=params["target"]))
            return {"machine": self.machines[-1]}
        return {}

    async def call(self, method, **params):
        return self.ask(method, **params)

    def do(self, work):
        """On a thread of its own, as the real one: the test's own has a loop already."""
        with ThreadPoolExecutor(1) as pool:
            return pool.submit(asyncio.run, work)

    async def look(self):
        self.show()

    def show(self):
        status = {"name": self.config["name"], "port": self.config["port"], "listening": self.listening, "port_error": "", "folder": "~/.machine-pilot/hub",
                  "bluetooth": {"on": self.config["bluetooth"] in (True, "on"), "available": True, "address": "", "channel": 22, "error": ""},
                  "window_until": self.window, "clients": [{"name": name, "version": "1", "pid": 1} for name in self.others]}
        self.host.seen = {"state": "on", "trouble": None, "status": status, "config": dict(self.config), "machines": self.machines, "requests": self.requests}

    def finish(self, wait=0.0):
        self.over = True


class App:
    """As much of the bridge as the devices need, without a window."""

    def __init__(self, values=None):
        self.settings = SimpleNamespace(values={"devices_enabled": False, "device_trust": {}, **(values or {})}, keep=lambda: None)
        self.answer, self.told = None, []
        self.own_servers = SimpleNamespace(due=lambda: [], trouble="")  # of a copy that brings in what devices run on (test_package_copy.py)

    def reply(self, _identifier, value=None, error=None):
        self.answer = {"error": error, "result": value}

    def background(self, identifier, work, done=lambda value: None):
        value = work()
        self.reply(identifier, done(value) or value)

    def notify(self, kind, payload):
        self.told.append((kind, payload))

    def lock_setting(self, key, value):
        self.settings.values[key] = value


@pytest.fixture
def tab(page, monkeypatch):  # noqa: F811
    """The page over the app's own code. `page.open(...)` shows the tab with this hub."""
    app = App()
    host = page.host = DeviceHost(app)
    monkeypatch.setattr(host, "apply", lambda: setattr(host, "following", page.hub if app.settings.values["devices_enabled"] else None)
                        or (page.hub.show() if app.settings.values["devices_enabled"] else host.forget()))

    def answer(_method, args):
        try:
            host.request("x", json.loads(args))
        except Exception as exc:
            return json.dumps({"error": str(exc), "result": None})
        return json.dumps(app.answer)
    page.expose_function("fixtureAnswer", answer)
    page.evaluate("() => { window.fixtureAnswers = ['devices']; }")

    def heard(news=None):
        """The hub tells the app of a change."""
        page.hub.show()
        page.evaluate("(payload) => window.__fixture.send('devices', payload)", {**host.view(), "news": news})

    def show(on=True, **hub):
        page.hub = Hub(host, **hub)
        host.forget()
        app.settings.values["devices_enabled"] = on
        host.apply()
        page.locator('[data-action="settings"]').click()
        page.locator('[data-action="settings-tab"][data-tab="devices"]').click()
        root = page.locator("#devices-root")
        expect(root.locator("#devices-on")).to_be_visible()
        return root
    page.show, page.heard, page.app = show, heard, app
    return page


def asked(tab, method):
    return [params for name, params in tab.hub.asked if name == method]


def test_off_as_it_comes_and_nothing_else_is_shown(tab):
    root = tab.show(on=False)
    expect(root).to_contain_text("Пока выключено, приложение ничего не запускает и не слушает")
    expect(root.locator(".devices-tabs")).to_have_count(0)
    root.locator("#devices-on").check()
    expect(root.locator(".devices-start")).to_have_text("Устройств пока нет. Что добавим?")
    assert tab.app.settings.values["devices_enabled"] is True


def test_the_list_says_how_each_device_stands(tab):
    root = tab.show(machines=[
        machine("web1", labels=["web", "prod"]),
        machine("build-pc", "device", info={"system": "Windows 11"}),
        machine("laptop", "device", online=False, seen=time.time() - 7200),
        machine("db1", problem="ssh was not let in", reason="not_let_in", words="maria@db1: Permission denied (publickey)."),
        machine("pixel", "device", allows=["read"], info={"system": "Android 16"})])
    rows = root.locator(".device-row")
    expect(rows).to_have_count(5)
    expect(rows.nth(0)).to_contain_text("По SSH, когда понадобится")
    expect(rows.nth(0).locator(".device-label")).to_have_text(["web", "prod"])
    expect(rows.nth(1)).to_contain_text("На связи · Windows 11")
    expect(rows.nth(2)).to_contain_text("Был на связи 2 часа назад")
    # Why not, in the words of this page, with what to try and what ssh said last.
    expect(rows.nth(3)).to_contain_text("Сервер не впустил")
    expect(rows.nth(3).locator(".devices-command code")).to_have_text("ssh maria@db1.example.com")
    expect(rows.nth(3).locator(".devices-words")).to_have_text("maria@db1: Permission denied (publickey).")
    expect(rows.nth(4)).to_contain_text("только чтение")
    rows.nth(0).locator('[data-action="devices-try"]').click()
    expect(rows.nth(0)).to_contain_text("Отвечает, 0.4 с")


def test_a_computer_nearby_is_added_by_its_digits(tab):
    root = tab.show()
    root.locator("#devices-way-near").click()
    expect(root.locator(".devices-command code").first).to_have_text("uvx machine-pilot-device")
    root.locator("#devices-system-unix").click()
    expect(root.locator(".devices-command code").first).to_contain_text("curl -fsSLO https://github.com/")
    root.locator("#devices-open").click()
    expect(root.locator("[data-until]")).to_have_text(re.compile(r"[45]:\d\d"))
    expect(root).to_contain_text("--hub 192.168.1.20")
    tab.hub.requests = [{"id": "r1", "how": "digits", "machine": {"name": "maria-laptop", "system": "Windows 11", "user": "maria"}, "address": "192.168.1.31",
                         "via": "network", "until": time.time() + 280, "digits": "483 920", "name": "", "labels": [], "by": ""}]
    tab.heard()
    request = root.locator(".device-request")
    expect(request).to_contain_text("maria-laptop просится в список")
    expect(request.locator(".device-digits b")).to_have_text("483 920")
    request.locator("#devices-name-r1").fill("maria-pc")
    label = request.locator("#devices-label-r1")
    label.fill("Дом")
    label.press("Enter")
    expect(request.locator(".field-wrong")).to_contain_text("Метка состоит из латинских букв")
    label.fill("home")
    # Something else is heard meanwhile: what is typed stays, and so does the place in it.
    tab.hub.others = ["claude-code"]
    tab.heard()
    expect(label).to_have_value("home")
    request.locator('[data-action="devices-let"]').click()
    until(tab, lambda: asked(tab, "pair/answer"))
    assert asked(tab, "pair/answer") == [{"request": "r1", "yes": True, "name": "maria-pc", "labels": ["home"]}]
    tab.heard({"added": "maria-pc"})
    expect(tab.locator("#toasts")).to_contain_text("Добавлено: maria-pc")
    expect(root.locator(".device-row strong")).to_have_text("maria-pc")


def until(tab, holds):
    for _ in range(100):
        if holds():
            return
        tab.wait_for_timeout(50)
    raise AssertionError("it never came")


def test_a_server_is_added_or_says_why_not(tab):
    root = tab.show()
    root.locator("#devices-way-server").click()
    root.locator("#devices-server").click()
    expect(root.locator("#devices-target")).to_be_focused()  # nothing is asked without an address
    assert not asked(tab, "server/add")
    root.locator("#devices-target").fill("maria@web1.example.com:2222")
    root.locator("#devices-label-new").fill("web")  # not finished with Enter, and meant all the same
    wrong = tab.hub.refused("ssh was not let in")
    wrong.reason, wrong.words = "not_let_in", "maria@web1: Permission denied (publickey)."
    tab.hub.trouble = wrong
    root.locator("#devices-server").click()
    until(tab, lambda: asked(tab, "server/add"))
    tab.heard()
    failed = root.locator(".devices-failed")
    expect(failed).to_contain_text("Не добавлено: maria@web1.example.com:2222")
    expect(failed.locator(".devices-command code")).to_have_text("ssh maria@web1.example.com -p 2222")
    expect(root.locator("#devices-target")).to_have_value("maria@web1.example.com:2222")  # to be put right
    expect(root.locator(".devices-labels .device-label")).to_have_text("web")
    failed.locator('[data-action="devices-dismiss"]').click()
    expect(failed).to_have_count(0)
    root.locator("#devices-server").click()
    until(tab, lambda: len(asked(tab, "server/add")) == 2)
    assert asked(tab, "server/add")[-1] == {"target": "maria@web1.example.com:2222", "name": "", "labels": ["web"]}
    tab.heard()  # the hub's word that its list is another one comes on its own
    tab.heard({"added": "web1.example.com:2222"})
    expect(root.locator(".device-row")).to_have_count(1)


def test_who_comes_by_the_line_is_in_the_list_and_a_form_begun_stays(tab):
    root = tab.show()
    root.locator("#devices-way-far").click()
    root.locator("#devices-line").click()
    expect(root.locator("#devices-far-command")).to_contain_text("uvx machine-pilot-device pair mp1:")
    tab.hub.machines.append(machine("nas", "device", how="line"))
    tab.heard({"added": "nas", "line": True})
    expect(root.locator(".device-row strong")).to_have_text("nas")
    expect(tab.locator("#toasts")).to_contain_text("Добавлено: nas")
    root.locator("#devices-new").click()
    root.locator("#devices-way-server").click()
    root.locator("#devices-target").fill("maria@web1")
    tab.hub.machines.append(machine("tablet", "device", how="line"))
    tab.heard({"added": "tablet", "line": True})
    expect(tab.locator("#toasts")).to_contain_text("Добавлено: tablet")
    expect(root.locator("#devices-target")).to_have_value("maria@web1")


def test_a_phone_gets_the_whole_command_in_a_code(tab):
    root = tab.show()
    root.locator("#devices-way-phone").click()
    root.locator("#devices-line").click()
    expect(root.locator(".devices-qr svg")).to_be_visible()
    first = root.locator(".devices-qr path").get_attribute("d")
    root.locator("#devices-phone-ios").click()
    expect(root).to_contain_text("iSH")
    assert root.locator(".devices-qr path").get_attribute("d") != first
    root.locator(".devices-more summary").click()
    expect(root.locator(".devices-more code")).to_contain_text("apk add python3 curl")
    expect(root.locator(".devices-more code")).to_contain_text("pair mp1:")


def test_what_a_device_is_called_and_whether_it_asks(tab):
    root = tab.show(machines=[machine("web1", labels=["web"])])
    root.locator('[data-action="devices-edit"]').click()
    expect(tab.locator("#devices-heading")).to_be_focused()
    root.locator("#devices-edit-name").fill("web-main")
    root.locator('[data-action="devices-unlabel"]').click()
    root.locator("#devices-label-edit").press_sequentially("prod,eu ")
    expect(root.locator(".devices-labels .device-label")).to_have_text(["prod", "eu"])
    root.locator("#devices-trust-full").check()
    root.locator("#devices-save").click()
    question = tab.locator(".settings-confirm-box")
    expect(question).to_contain_text("Не спрашивать о командах на web1?")
    question.locator('[data-confirm="no"]').click()
    assert not asked(tab, "machine/rename") and tab.app.settings.values["device_trust"] == {}
    root.locator("#devices-save").click()
    question.locator('[data-confirm="yes"]').click()
    row = root.locator(".device-row")
    expect(row).to_contain_text("web-main")
    expect(row).to_contain_text("без вопросов")
    assert tab.app.settings.values["device_trust"] == {"m-web1": "full"}
    assert asked(tab, "machine/label") == [{"on": ["m-web1"], "add": ["prod", "eu"], "remove": ["web"]}]
    # Settings has nothing to save after that, and lets the window go without a question.
    tab.keyboard.press("Escape")
    expect(tab.locator(".settings-modal")).to_have_count(0)


def test_what_is_typed_about_a_device_is_kept_by_save(tab):
    root = tab.show(machines=[machine("web1", labels=["web"])])
    root.locator('[data-action="devices-edit"]').click()
    root.locator("#devices-edit-name").fill("web-main")
    root.locator("#devices-label-edit").fill("prod")
    tab.locator('.settings-modal .modal-header [data-action="close-modal"]').click()
    expect(tab.locator(".settings-confirm")).to_contain_text("Изменения не сохранены")
    tab.locator('[data-action="settings-keep"]').click()
    tab.locator("#settings-tab-general").click()
    tab.locator("#save-settings").click()
    expect(tab.locator(".settings-modal")).to_have_count(0)
    assert [row["name"] for row in asked(tab, "machine/rename")] == ["web-main"]
    # One being added is tried, as its own button does, and the window waits to show what comes of it.
    root = tab.show(machines=[machine("web1")])
    root.locator('[data-action="devices-new"]').click()
    root.locator('[data-way="server"]').click()
    root.locator("#devices-target").fill("maria@web2.example.com")
    tab.locator("#save-settings").click()
    expect(tab.locator(".toast").last).to_be_visible()
    expect(root.locator("#devices-heading")).to_be_visible()


def test_a_device_goes_with_the_users_word_and_tidies_up_if_told(tab):
    root = tab.show(machines=[machine("web1"), machine("laptop", "device", online=False)])
    root.locator('[data-action="devices-remove"]').nth(1).click()
    question = tab.locator(".settings-confirm-box")
    expect(question.locator('[data-confirm="other"]')).to_have_count(0)  # it is not here to be tidied
    question.locator('[data-confirm="no"]').click()
    assert not asked(tab, "machine/remove")
    root.locator('[data-action="devices-remove"]').first.click()
    expect(question).to_contain_text("Твои ключи SSH и сам сервер останутся как есть")
    question.locator('[data-confirm="other"]').click()
    expect(root.locator(".device-row")).to_have_count(1)
    assert asked(tab, "machine/remove") == [{"machine": "m-web1", "clean": True}]


def test_the_journal_has_a_command_and_its_end_in_one_line(tab):
    now = time.time()
    root = tab.show(machines=[machine("web1"), machine("db1")], journal=[
        {"at": now - 60, "action": "run", "client": "Workroom Agent", "job": "j1", "machine": "web1", "command": "uptime", "cwd": ""},
        {"at": now - 59, "action": "end", "client": "Workroom Agent", "job": "j1", "machine": "web1", "state": "ended", "reason": "exit", "exit_code": 0, "seconds": 0.1},
        {"at": now - 50, "action": "run", "client": "claude-code", "job": "j2", "machine": "db1", "command": "false", "cwd": ""},
        {"at": now - 49, "action": "end", "client": "claude-code", "job": "j2", "machine": "db1", "state": "ended", "reason": "exit", "exit_code": 1, "seconds": 0.1},
        {"at": now - 5, "action": "run", "client": "Workroom Agent", "job": "j3", "machine": "web1", "command": "sleep 60", "cwd": ""}])
    root.locator("#devices-tab-journal").click()
    rows = root.locator(".devices-log tbody tr")
    expect(rows).to_have_count(3)
    expect(rows.nth(0)).to_contain_text("идёт")
    expect(rows.nth(1)).to_contain_text("код 1")
    expect(rows.nth(1)).to_contain_text("claude-code")
    expect(rows.nth(2).locator(".good")).to_have_text("код 0")
    root.locator(".devices-filters .inline-select-trigger").click()
    tab.locator(".inline-select-menu [role=option]", has_text="db1").click()
    expect(rows).to_have_count(1)


def test_the_connection_is_the_hubs_and_kept_at_once(tab):
    root = tab.show(machines=[machine("web1")])
    root.locator("#devices-tab-connection").click()
    root.locator("#devices-port").fill("48000")
    root.locator("#devices-port").press("Tab")
    until(tab, lambda: {"set": {"port": "48000"}} in asked(tab, "config"))
    expect(root.locator(".devices-mode").first).to_contain_text("Порт 48000 закрыт")
    root.locator("#devices-bluetooth").check()
    until(tab, lambda: {"set": {"bluetooth": "on"}} in asked(tab, "config"))
    tab.hub.others = ["claude-code"]
    tab.heard()
    expect(root).to_contain_text("Сейчас этим списком пользуются ещё: claude-code.")


def test_what_is_typed_about_the_connection_outlives_news_of_the_hub(tab):
    """The page is drawn anew when the addresses are read or a device comes: on a slow computer that was in the middle of a
    word, which was gone, and leaving the field kept nothing."""
    root = tab.show(machines=[machine("web1")])
    root.locator("#devices-tab-connection").click()
    root.locator("#devices-port").click()
    root.locator("#devices-port").fill("48000")
    tab.hub.others = ["claude-code"]
    tab.heard()
    expect(root).to_contain_text("Сейчас этим списком пользуются ещё: claude-code.")
    expect(root.locator("#devices-port")).to_have_value("48000")
    expect(root.locator("#devices-port")).to_be_focused()
    tab.keyboard.press("Tab")
    until(tab, lambda: {"set": {"port": "48000"}} in asked(tab, "config"))
    name = root.locator("#devices-computer")
    name.fill("den")
    tab.hub.others = []
    tab.heard()
    expect(root).not_to_contain_text("claude-code")
    tab.keyboard.type("-pc")
    expect(name).to_have_value("den-pc")
    tab.keyboard.press("Tab")
    until(tab, lambda: {"set": {"name": "den-pc"}} in asked(tab, "config"))
    assert len(asked(tab, "config")) == 2  # each is kept once


def test_a_number_marked_to_be_written_over_stays_marked(tab):
    """The addresses came between the marking and the typing: the new port was written before the old one, 4800047900."""
    root = tab.show(machines=[machine("web1")])
    root.locator("#devices-tab-connection").click()
    port = root.locator("#devices-port")
    port.click()
    tab.keyboard.press("Control+a")
    tab.hub.others = ["claude-code"]
    tab.heard()
    expect(root).to_contain_text("claude-code")
    tab.keyboard.type("48000")
    expect(port).to_have_value("48000")
    # What does not hold goes back, also in the field that is still typed into.
    tab.hub.trouble = tab.hub.refused("The port is taken")
    tab.keyboard.press("Enter")
    expect(tab.locator("#toasts")).to_contain_text("The port is taken")
    expect(port).to_have_value("47900")


def test_a_device_that_asks_while_another_page_is_open_is_told(tab):
    tab.show()
    tab.keyboard.press("Escape")
    tab.hub.requests = [{"id": "r1", "how": "digits", "machine": {"name": "laptop"}, "address": "192.168.1.31", "via": "network", "until": time.time() + 280,
                         "digits": "111 222", "name": "", "labels": [], "by": ""}]
    tab.heard()
    expect(tab.locator("#toasts")).to_contain_text("laptop просится в список: Настройки → Устройства")


@pytest.mark.parametrize("language, forward", [("ru", "ArrowRight"), ("ar", "ArrowLeft")])
def test_the_arrows_go_along_the_tabs_and_the_ways_as_they_are_seen(tab, language, forward):
    """The keys come from roles.js, as in every other row of tabs and choice of one."""
    tab.evaluate("(language) => { const f = window.__fixture; f.settings.language = language; f.send('settings', f.settings); }", language)
    root = tab.show(machines=[machine("web1")])
    root.locator("#devices-tab-list").focus()
    tab.keyboard.press(forward)
    expect(root.locator("#devices-tab-journal")).to_be_focused()
    expect(root.locator("#devices-tab-journal")).to_have_attribute("aria-selected", "true")
    tab.keyboard.press("End")
    expect(root.locator("#devices-tab-connection")).to_have_attribute("aria-selected", "true")
    tab.keyboard.press("Home")
    expect(root.locator("#devices-tab-list")).to_be_focused()
    root.locator("#devices-new").click()
    root.locator("#devices-way-server").click()
    root.locator("#devices-way-server").focus()
    tab.keyboard.press(forward)
    expect(root.locator("#devices-way-near")).to_be_focused()
    expect(root.locator("#devices-way-near")).to_have_attribute("aria-checked", "true")


def test_a_card_of_a_device_has_the_lasting_answer_only_with_full_access(page):  # noqa: F811
    ask = lambda more: page.evaluate("""(more) => { const s = window.__fixture.session; s.status = 'waiting';
      s.question = { id: 'q1', kind: 'machine', purpose: 'machine', message: 'Run', view: { title: 'Выполнить команду на устройствах?', rows: [['$', 'uptime'], ['Устройства', 'laptop (Windows 11)']], notes: [], options: { a: 'всё на этих устройствах в этом чате' }, args: 0 }, ...more };
      window.__fixture.emit(); }""", more)
    ask({})
    page.locator('[data-action="session"]').first.click()
    card = page.locator("#question")
    expect(card.locator('[data-value="y"]')).to_be_visible()
    expect(card.locator('[data-value="t"]')).to_have_count(0)
    # What the command is for stands above it, as it does over a command on this computer.
    ask({"id": "q2", "devices": ["m-1"], "call": {"name": "machine_run", "args": {"command": "uptime", "on": ["m-1"], "description": "Давно ли включён ноутбук"}}})
    expect(card.locator(".question-purpose")).to_contain_text("Давно ли включён ноутбук")
    expect(card.locator('[data-value="t"]')).to_have_text("Больше не спрашивать")
    card.locator('[data-value="t"]').click()
    assert page.evaluate("window.__fixture.calls.findLast((call) => call.method === 'answer').args.value") == "t"


def test_a_device_is_switched_off_and_stays_in_the_list(tab):
    root = tab.show(machines=[machine("web1"), machine("laptop", "device")])
    rows = root.locator(".device-row")
    switch = rows.nth(1).get_by_role("checkbox", name="Использовать устройство laptop")
    expect(switch).to_be_checked()
    place = switch.bounding_box()
    switch.uncheck()
    expect(rows.nth(1)).to_have_class(re.compile(r"\boff\b"))
    assert switch.bounding_box() == place  # it stays under the mouse, though a button of the row is gone
    expect(rows.nth(1).locator(".device-state")).to_have_text("Выключено, агент им не пользуется")
    expect(switch).to_be_focused()
    # There is nothing to try there now; the rest stays: its settings, and taking it off the list.
    expect(rows.nth(1).locator('[data-action="devices-try"]')).to_have_count(0)
    expect(rows.nth(1).locator('[data-action="devices-edit"], [data-action="devices-remove"]')).to_have_count(2)
    expect(rows.nth(0).locator('[data-action="devices-try"]')).to_have_count(1)
    switch.check()
    expect(rows.nth(1).locator(".device-state")).to_have_text("На связи")
    assert asked(tab, "machine/switch") == [{"on": ["m-laptop"], "off": True}, {"on": ["m-laptop"], "off": False}]


@pytest.mark.parametrize("width", [1820, 1000])
def test_a_device_that_does_not_answer_is_switched_off_and_its_neighbour_stays_on(tab, width):
    """What is said under its name goes when it is switched off; the switch stays under the hand, not the next one's."""
    tab.set_viewport_size({"width": width, "height": 700})
    root = tab.show(machines=[machine("web1"), machine("db1", problem="ssh was not let in", reason="not_let_in", words="maria@db1: Permission denied (publickey)."),
                              machine("laptop", "device", screen="look", screen_use={"right": "look", "by": "Workroom Agent", "since": time.time()})])
    rows, places = root.locator(".device-row"), lambda: [one.bounding_box() for one in rows.nth(1).locator('input.switch, [data-action="devices-edit"], [data-action="devices-remove"]').all()]
    expect(rows.nth(1).locator(".device-trouble")).to_be_visible()
    rows.nth(1).scroll_into_view_if_needed()
    before = places()
    x, y = before[0]["x"] + before[0]["width"] / 2, before[0]["y"] + before[0]["height"] / 2
    tab.mouse.click(x, y)
    expect(rows.nth(1).locator(".device-trouble")).to_have_count(0)
    assert places() == before
    tab.mouse.click(x, y)  # on again, and once more off
    expect(rows.nth(1).locator(".device-trouble")).to_be_visible()
    tab.mouse.click(x, y)
    expect(rows.nth(1)).to_have_class(re.compile(r"\boff\b"))
    assert asked(tab, "machine/switch") == [{"on": ["m-db1"], "off": off} for off in (True, False, True)]
    # The buttons stand on the line of the name, whatever is said under it.
    for row in rows.all():
        name, switch = row.locator("strong").first.bounding_box(), row.locator("input.switch").bounding_box()
        assert name["y"] - 6 <= switch["y"] and switch["y"] + switch["height"] <= name["y"] + 44


def test_a_screen_is_opened_to_the_agent_by_its_owner_alone(tab):
    """Closed as it comes. To look is chosen, to control is asked about once more, and what the agent does there is seen here."""
    root = tab.show(machines=[machine("laptop", "device"), machine("web1", screen_reason="none", screen_text="It has no desktop.")])
    row = root.locator(".device-row", has_text="laptop")
    expect(row.locator(".channel-badge")).to_have_count(0)
    root.locator("#devices-edit-m-laptop").click()
    expect(root.locator("#devices-screen-off")).to_be_checked()
    root.locator("#devices-screen-look").check()
    root.locator("#devices-save").click()
    expect(row.locator(".channel-badge")).to_have_text("видит экран")
    root.locator("#devices-edit-m-laptop").click()
    root.locator("#devices-screen-control").check()
    root.locator("#devices-save").click()
    question = tab.locator(".settings-confirm-box")
    expect(question).to_contain_text("Дать агенту управлять экраном laptop?")
    question.locator('[data-confirm="no"]').click()
    root.locator("#devices-save").click()
    question.locator('[data-confirm="yes"]').click()
    expect(row.locator(".channel-badge.open")).to_have_text("управляет экраном")
    assert asked(tab, "machine/screen") == [{"on": ["m-laptop"], "screen": "look"}, {"on": ["m-laptop"], "screen": "control"}]
    # While it works there, with a way to end it at once.
    tab.hub.machines[0]["screen_use"] = {"right": "control", "by": "Workroom Agent", "since": time.time()}
    tab.heard()
    expect(row.locator(".device-live")).to_contain_text("Агент управляет этим экраном")
    row.get_by_role("button", name="Остановить").click()
    expect(row.locator(".device-live")).to_have_count(0)
    assert asked(tab, "screen/stop") == [{"on": ["m-laptop"]}]
    root.locator("#devices-edit-m-web1").click()
    expect(root).to_contain_text("Рабочего стола на этом устройстве сейчас нет.")


def test_the_journal_says_what_was_done_with_a_screen(tab):
    now = time.time()
    root = tab.show(machines=[machine("laptop", "device")], journal=[
        {"at": now, "action": "halt", "client": "Workroom Agent", "machine": "laptop", "done": 1, "why": "person"},
        {"at": now - 1, "action": "control", "client": "Workroom Agent", "machine": "laptop", "steps": ["click at 320,240", "type 14 characters"]},
        {"at": now - 2, "action": "control", "client": "Workroom Agent", "machine": "laptop", "steps": ["press ctrl+s"]},
        {"at": now - 3, "action": "look", "client": "Workroom Agent", "machine": "laptop", "what": "the screen"},
        {"at": now - 4, "action": "screen", "machine": "laptop", "right": "control", "by": "Workroom Agent"},
        {"at": now - 5, "action": "off", "machine": "laptop", "by": "Workroom Agent"}][::-1])
    root.locator('[data-action="devices-tab"][data-tab="journal"]').click()
    rows = root.locator(".devices-log tbody tr")
    expect(rows).to_have_count(5)
    expect(rows.nth(0)).to_contain_text("шагов сделано: 1 из 2")
    expect(rows.nth(0)).to_contain_text("click at 320,240; type 14 characters")
    expect(rows.nth(1)).to_contain_text("сделано")
    expect(rows.nth(2)).to_contain_text("Снимок экрана")
    expect(rows.nth(3)).to_contain_text("Смотреть и управлять")
    expect(rows.nth(4)).to_contain_text("Выключено")


def test_the_screen_of_a_device_is_seen_in_the_answer(page):  # noqa: F811
    """The last picture alone, and without opening the list of calls. Pictures of other tools stay in their calls."""
    def shown(*calls, complete=False):
        blocks = [{"type": "tool", "name": name, "args": {"on": "laptop"}, "state": "done", "result": "", "started": 1, "ended": 2, "media": [{"id": f"{identifier}.png", "bytes": 9000}]} for name, identifier in calls]
        page.evaluate("""([blocks, complete]) => { const session = window.__fixture.session; session.status = complete ? "idle" : "running";
          session.messages = [{ id: "u", role: "user", text: "Посмотри", attachments: [] }, { id: "a", role: "assistant", complete, blocks: complete ? [...blocks, { type: "content", text: "Готово." }] : blocks }];
          session.changes = null; window.__fixture.emit(); }""", [blocks, complete])
    page.locator('[data-action="session"][data-id="fixture-session"]').first.click()
    screen = page.locator("#messages .device-screen")
    shown(("screenshot", "own"))
    expect(page.locator("#messages .tool-sequence")).to_have_count(1)
    expect(screen).to_have_count(0)
    shown(("machine_screen", "first"))
    expect(screen).to_have_count(1)
    expect(screen.locator("img")).to_have_attribute("src", re.compile("^data:image"))
    expect(screen.locator("figcaption")).to_have_text("laptop")
    first = screen.element_handle()
    shown(("machine_screen", "first"), ("machine_run", "none"))
    assert first.evaluate("(node) => node.isConnected")  # the same picture is not drawn anew
    shown(("machine_screen", "first"), ("pilot__machine_control_2", "second"), complete=True)
    expect(page.locator("#messages")).to_contain_text("Готово.")
    expect(screen).to_have_count(1)
    assert not first.evaluate("(node) => node.isConnected")  # another picture stands in its place
    expect(screen.locator("img")).to_have_attribute("src", re.compile("^data:image"))
    screen.click()
    expect(page.locator(".media-viewer")).to_be_visible()


def test_a_click_is_shown_on_the_picture_before_it_is_allowed(page):  # noqa: F811
    """The card says "Click: 160, 25", which is nowhere for a person. On the picture it is a place."""
    page.evaluate("""() => { const canvas = document.createElement("canvas"); canvas.width = 200; canvas.height = 100;
      const draw = canvas.getContext("2d"); draw.fillStyle = "#89a"; draw.fillRect(0, 0, 200, 100); window.__fixtureMedia = canvas.toDataURL(); }""")
    page.locator('[data-action="session"][data-id="fixture-session"]').first.click()

    def shown(state, *steps, on="obs_7"):
        look = {"type": "tool", "name": "machine_screen", "args": {"on": "laptop"}, "state": "done", "result": "laptop · obs_7 · the screen, 200x100", "started": 1, "ended": 2, "media": [{"id": "one.png", "bytes": 900}]}
        use = {"type": "tool", "name": "machine_control", "args": {"on": "laptop", "observation_id": on, "steps": list(steps)}, "state": state, "started": 3}
        page.evaluate("""(blocks) => { const session = window.__fixture.session; session.status = "running";
          session.messages = [{ id: "u", role: "user", text: "Нажми", attachments: [] }, { id: "a", role: "assistant", complete: false, blocks }]; session.changes = null; window.__fixture.emit(); }""", [look, use])
    click = {"tool": "click", "args": {"x": 160, "y": 25}}
    marks = page.locator("#messages .device-screen .screen-aim")
    shown("running", click)
    expect(marks).to_have_count(1)
    expect(marks).to_have_text("")
    at, box = marks.bounding_box(), page.locator("#messages .device-screen img").bounding_box()
    assert abs(at["x"] + at["width"] / 2 - box["x"] - box["width"] * 0.8025) < 1.5 and abs(at["y"] + at["height"] / 2 - box["y"] - box["height"] * 0.255) < 1.5
    # Several of them bear the numbers they have on the card; typing has no place, and a drag has two.
    shown("running", click, {"tool": "type_text", "args": {"text": "42"}}, {"tool": "drag", "args": {"start_x": 10, "start_y": 10, "end_x": 90, "end_y": 60}})
    expect(marks).to_have_text(["1", "3", "3"])
    shown("running", click, on="obs_6")  # meant on an earlier picture: not a place on this one
    expect(marks).to_have_count(0)
    shown("running", click)
    expect(marks).to_have_count(1)
    shown("done", click)
    expect(marks).to_have_count(0)


def test_the_card_shows_the_place_of_a_click_close_up(page):  # noqa: F811
    """The card pushes the picture out of sight just when the place matters, so the card has that part of it."""
    page.evaluate("""() => { const canvas = document.createElement("canvas"); canvas.width = 1280; canvas.height = 720;
      const draw = canvas.getContext("2d"); draw.fillStyle = "#89a"; draw.fillRect(0, 0, 1280, 720); draw.fillStyle = "#0a0"; draw.fillRect(1200, 690, 60, 20); window.__fixtureMedia = canvas.toDataURL(); }""")
    page.locator('[data-action="session"][data-id="fixture-session"]').first.click()

    def asked(name, *steps):
        page.evaluate("""([name, steps]) => { const session = window.__fixture.session; session.status = "running";
          session.messages = [{ id: "u", role: "user", text: "Нажми", attachments: [] }, { id: "a", role: "assistant", complete: false, blocks: [
            { type: "tool", name: "machine_screen", args: { on: "laptop" }, state: "done", result: "laptop · obs_7 · the screen, 1280x720", started: 1, ended: 2, media: [{ id: "one.png", bytes: 900 }] }] }];
          session.question = { id: name + steps.length, kind: "machine", purpose: "machine", message: "", change_lines: ["Клик"], view: { title: "Управлять?", rows: [["Устройства", "laptop"]], notes: [], options: {} },
            call: { name, args: { on: "laptop", observation_id: "obs_7", steps } } }; window.__fixture.emit(); }""", [name, list(steps)])
    near = page.locator("#question .screen-near")
    pieces, marks = near.locator(".screen-piece"), near.locator(".screen-aim")

    def whole(piece):
        """Every mark of it, with its number, is seen whole."""
        box = piece.bounding_box()
        for one in piece.locator(".screen-aim, .screen-aim > b").all():
            place = one.bounding_box()
            assert box["x"] <= place["x"] and place["x"] + place["width"] <= box["x"] + box["width"] and box["y"] <= place["y"] and place["y"] + place["height"] <= box["y"] + box["height"], (box, place)
    asked("machine_control", {"tool": "click", "args": {"x": 1230, "y": 690}})
    expect(near).to_be_visible()
    # In a corner of the screen: the mark is on its button, and the picture still fills the card.
    box, mark, image = pieces.bounding_box(), marks.bounding_box(), near.locator("img").bounding_box()
    assert 100 < box["height"] <= 152 and image["width"] == pytest.approx(1280, abs=1)
    assert mark["x"] + mark["width"] / 2 - image["x"] == pytest.approx(1230.5, abs=1) and mark["y"] + mark["height"] / 2 - image["y"] == pytest.approx(690.5, abs=1)
    assert image["x"] + image["width"] == pytest.approx(box["x"] + box["width"], abs=2) and image["y"] + image["height"] == pytest.approx(box["y"] + box["height"], abs=2)
    # Two places far apart have a piece each, as large as they are on that screen. At its very edge a mark is still whole.
    asked("machine_control", {"tool": "click", "args": {"x": 353, "y": 3}}, {"tool": "click", "args": {"x": 1278, "y": 700}})
    expect(marks).to_have_text(["1", "2"])
    expect(pieces).to_have_count(2)
    for piece in pieces.all():
        whole(piece)
        assert piece.locator("img").bounding_box()["width"] == pytest.approx(1280, abs=1)
    # Two that lie together share one, and more than a few are marked on the whole picture.
    asked("machine_control", {"tool": "click", "args": {"x": 353, "y": 100}}, {"tool": "click", "args": {"x": 420, "y": 120}}, {"tool": "press_keys", "args": {"keys": "enter"}})
    expect(pieces).to_have_count(1)
    expect(marks).to_have_text(["1", "2"])
    whole(pieces)
    asked("machine_control", *({"tool": "click", "args": {"x": 100 + 230 * n, "y": 50 + 150 * (n % 5)}} for n in range(5)))
    expect(marks).to_have_text(["1", "2", "3", "4", "5"])
    expect(pieces).to_have_count(1)
    whole(pieces)
    asked("machine_control", {"tool": "type_text", "args": {"text": "42"}})
    expect(page.locator("#question .question-actions")).to_be_visible()
    expect(near).to_have_count(0)
    # A subagent asks: the picture is in its own transcript.
    page.evaluate("""() => { const session = window.__fixture.session, step = { tool: "click", args: { x: 640, y: 300 } };
      session.subagents = { s1: { id: "s1", name: "Проверка ноутбука", status: "running", messages: session.messages } }; session.messages = [];
      session.question = { ...session.question, id: "from-subagent", subagent_id: "s1", subagent_name: "Проверка ноутбука", call: { name: "machine_control", args: { on: "laptop", observation_id: "obs_7", steps: [step] } } };
      window.__fixture.emit(); }""")
    expect(near.locator(".screen-aim")).to_have_count(1)
    asked("machine_run")
    expect(near).to_have_count(0)

