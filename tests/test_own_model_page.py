"""One's own model on the page, with the app's own bridge behind it: the setup's step, the window behind
"Change", the download, the check and its failures, and what was downloaded in Settings."""
from __future__ import annotations

import json
import time

import pytest

from sim_gui.services import model_catalog
from sim_gui.services.own_model import models, trial
from test_own_model import BARE, ONLY, computer, gguf, head, sha, site, stored, until, world  # noqa: F401 (fixtures)
from test_qt_bridge import bridge_with_chat, spin_until

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import open_page, preload  # noqa: E402

GOOD = {"answer": True, "tool": True, "speed": 61.2, "model": "M-Q4"}


class Desk:
    """The page and the app: what the page asks goes through the bridge, what the bridge says goes back."""

    def __init__(self, page, app, bridge):
        self.page, self.app, self.bridge, self.answers, self.events = page, app, bridge, {}, []
        bridge.response.connect(lambda raw: self.answers.__setitem__(json.loads(raw)["id"], json.loads(raw)))
        bridge.changed.connect(lambda raw: self.events.append(json.loads(raw)))
        self.count = 0
        page.expose_function("ownBackend", self.ask)

    def ask(self, method, args):
        self.count += 1
        identifier = f"own-{self.count}"
        self.bridge.request(json.dumps({"id": identifier, "method": method, "args": args}))
        spin_until(self.app, lambda: identifier in self.answers)
        answer = self.answers.pop(identifier)
        return {"result": answer["result"], "error": answer["error"]}

    def spin(self, wanted, timeout=20):
        """The app's events reach the page until wanted() is true."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.app.processEvents()
            while self.events:
                event = self.events.pop(0)
                if event["type"] in ("own_model", "servers"):
                    self.page.evaluate("(event) => window.__fixture.send(event.type, event.payload)", event)
            if wanted():
                return
            self.page.wait_for_timeout(20)
        raise AssertionError(self.page.locator("[data-own]").inner_text())

    def card(self):
        return self.page.locator("[data-own]")

    def settings(self):
        self.page.locator('[data-action="settings"]').click()
        self.page.locator('[data-action="settings-tab"][data-tab="servers"]').click()


@pytest.fixture
def desk(world, site, tmp_path, monkeypatch):  # noqa: F811
    app, bridge, _session = bridge_with_chat(tmp_path / "bridge")
    own = world.app()
    own.proxy, own.changed = bridge.own_model.own.proxy, bridge.own_model.own.changed
    bridge.own_model.own = own
    monkeypatch.setattr(own, "crowded", lambda: None)  # not what this computer's own card holds now
    monkeypatch.setattr(model_catalog, "SMALL", 0)
    monkeypatch.setattr(model_catalog, "model_roots", lambda _folders: [])
    monkeypatch.setattr(model_catalog, "find_programs", lambda _engine, _given="": {"program": "", "resolved": "", "found": []})
    results = [GOOD]

    def launch(runner, row, control, step=None):
        for name in ("start", "answer", "tool"):
            step(name)
            control.wait(0.02)
        return results.pop(0) if len(results) > 1 else results[0]
    monkeypatch.setattr(trial, "launch", launch)
    monkeypatch.setattr("agent_sim.core.server_probe.detect_context", lambda _url: 48128)
    with playwright.sync_playwright() as pw:
        browser, page = open_page(pw)
        made = Desk(page, app, bridge)
        made.results, made.world, made.site = results, world, site
        yield made
        assert page.evaluate("window.uiErrors") == []
        browser.close()
    bridge.close()


def setup(desk):
    desk.page.evaluate("sessionStorage.setItem('fixtureFresh', '1')")
    preload(desk.page)
    desk.page.locator('.setup-modal [data-action="setup-language"][data-code="ru"]').click()
    desk.page.locator('[data-action="setup-next"]').click()


def test_from_the_setup_to_a_working_model_in_one_press(desk):
    setup(desk)
    card = desk.card()
    expect(card.locator('[data-action="own-start"]')).to_be_enabled()
    expect(card).to_contain_text("llama.cpp")
    expect(card).to_contain_text("подходит лучше всего")
    expect(card).to_contain_text("С 127.0.0.1, только после нажатия")
    assert not desk.site.seen  # nothing was asked before the press
    desk.site.slow = 0.01
    card.locator('[data-action="own-start"]').click()
    desk.spin(lambda: card.locator(".own-bar").count())
    card.locator('[data-action="own-pause"]').click()
    expect(card).to_contain_text("На паузе")
    # The user goes on through the setup meanwhile.
    desk.page.locator('[data-action="setup-next"]').click()
    desk.page.locator('[data-action="setup-next"]').click()
    expect(desk.page.locator(".setup-summary")).to_contain_text("Своя модель, готовится")
    desk.page.locator('[data-action="setup-go"][data-step="1"]').click()
    desk.site.slow = 0
    card.locator('[data-action="own-resume"]').click()
    desk.spin(lambda: "48" in card.inner_text() and card.locator('[data-own-input="autostart"]').count())
    expect(card).to_contain_text("M Q4 работает")
    expect(card).to_contain_text("61 т/с")
    expect(card).to_contain_text("Выбрана для новых чатов")
    profile = desk.bridge.settings.values["model_servers"][0]
    assert profile["autostart"] and desk.bridge.settings.values["ollama_host"] == profile["url"] and desk.bridge.settings.values["model"] == "M-Q4"
    card.locator('[data-own-input="autostart"]').click()
    desk.spin(lambda: not desk.bridge.settings.values["model_servers"][0]["autostart"])
    desk.page.locator('[data-action="setup-next"]').click()
    desk.page.locator('[data-action="setup-next"]').click()
    expect(desk.page.locator(".setup-summary")).to_contain_text("M Q4")


def test_a_repository_is_searched_and_its_build_brings_its_table(desk, monkeypatch):
    monkeypatch.setattr(models, "SMALL", 0)
    files = {"M-Q4_K_S-00001-of-00002.gguf": head(**{**BARE, "part": (0, 2, 2)}), "M-Q6_K-00001-of-00002.gguf": head(**{**BARE, "part": (0, 2, 2)}),
             "ngram/M-ngram-Q8_0.gguf": head(**ONLY), "ngram/M-ngram-IQ4_NL.gguf": head(tensors=ONLY["tensors"], name="x")}
    api = "/api/models/org/Big?expand%5B%5D=sha&expand%5B%5D=gguf&expand%5B%5D=cardData&expand%5B%5D=gated"
    desk.site.files[api] = json.dumps({"sha": "abc", "cardData": {"license": "mit"}, "gguf": {"total": 9 * 10 ** 9}}).encode()
    desk.site.files["/api/models/org/Big/tree/abc?recursive=true"] = json.dumps(
        [{"path": path, "size": len(data), "lfs": {"oid": sha(data)}} for path, data in files.items()]).encode()
    desk.site.files |= {"/org/Big/resolve/abc/" + path: data for path, data in files.items()}
    setup(desk)
    desk.card().locator('[data-action="own-change"][data-tab="model"]').click()
    window = desk.page.locator(".own-dialog")
    window.locator('[data-own-input="query"]').fill("https://huggingface.co/org/Big/tree/main")
    window.locator('[data-own-input="query"]').press("Enter")
    expect(window.locator('[data-own-input="repo_build"]')).to_be_visible()
    window.locator('[data-own-input="repo_build"]').select_option("Q4_K_S")
    expect(window.locator('[data-own-input="repo_table"] option:checked')).to_contain_text("M-ngram-IQ4_NL.gguf")
    expect(window).to_contain_text("вместе с ней скачается одна таблица")
    window.locator('[data-action="own-apply"]').click()
    expect(window).to_have_count(0)
    expect(desk.card()).to_contain_text("Big Q4_K_S")
    desk.card().locator('[data-action="own-start"]').click()
    desk.spin(lambda: "работает" in desk.card().inner_text())
    from pathlib import Path
    folder = Path(desk.bridge.own_model.own.folders()["models"]) / "org" / "Big"
    assert sorted(path.name for path in folder.iterdir()) == ["M-Q4_K_S-00001-of-00002.gguf", "M-ngram-IQ4_NL.gguf"]
    assert ' --ple "' in desk.bridge.settings.values["model_servers"][0]["command"]


def test_the_window_closes_by_esc_alone_and_keeps_what_was_chosen(desk, tmp_path):
    setup(desk)
    desk.card().locator('[data-action="own-change"][data-tab="engine"]').click()
    window = desk.page.locator(".own-dialog")
    expect(window.locator('[data-action="own-engine"][data-key="llamacpp"]')).to_have_attribute("aria-checked", "true")
    desk.page.keyboard.press("Escape")
    expect(window).to_have_count(0)
    expect(desk.page.locator(".setup-modal")).to_be_visible()
    desk.card().locator('[data-action="own-change"][data-tab="engine"]').click()
    window.locator('[data-own-input="build"]').select_option("vulkan")
    window.locator('[data-action="own-tab"][data-key="where"]').click()
    window.locator('[data-own-input="folder_models"]').fill("relative")
    window.locator('[data-action="own-apply"]').click()
    expect(window).to_contain_text("Эта папка не подходит: relative")
    window.locator('[data-own-input="folder_models"]').fill(str(tmp_path / "Другая папка"))
    window.locator('[data-action="own-apply"]').click()
    expect(window).to_have_count(0)
    expect(desk.card()).to_contain_text("Vulkan")
    expect(desk.card()).to_contain_text("Другая папка")


def test_a_folder_is_written_over_while_the_window_is_drawn_anew(desk):
    setup(desk)
    desk.card().locator('[data-action="own-change"][data-tab="engine"]').click()
    window = desk.page.locator(".own-dialog")
    window.locator('[data-action="own-tab"][data-key="where"]').click()
    folder = window.locator('[data-own-input="folder_models"]')
    folder.click()
    desk.page.keyboard.press("Control+a")
    desk.page.evaluate("window.__fixture.send('own_model', null)")
    desk.page.keyboard.type("D:/models")
    expect(folder).to_have_value("D:/models")


def test_failures_say_what_to_do(desk, monkeypatch):
    type(desk.world).starts = False
    desk.settings()
    desk.page.locator('[data-action="own-show-card"]').click()
    card = desk.card()
    card.locator('[data-action="own-start"]').click()
    desk.spin(lambda: card.locator('[data-action="own-build"]').count())
    expect(card).to_contain_text("Эта сборка движка здесь не работает")
    expect(card.locator('[data-action="own-build"]').first).to_contain_text("Попробовать Vulkan")
    # The next build starts, and then the model does not fit.
    desk.results[:] = [{"key": "memory", "next": "smaller", "line": "failed to allocate CUDA0 buffer", "holders": [{"pid": 7, "name": "game.exe", "memory": 9 * 2 ** 30}]}, GOOD]
    card.locator('[data-action="own-build"]').first.click()
    desk.spin(lambda: card.locator('[data-action="own-launch"]').count())
    expect(card).to_contain_text("Не хватило видеопамяти")
    expect(card).to_contain_text("9 ГБ занимает game.exe")
    card.locator(".own-said summary").click()
    expect(card.locator("pre")).to_have_text("failed to allocate CUDA0 buffer")
    before = desk.bridge.settings.values["model_servers"][0]["url"]
    monkeypatch.setattr("sim_gui.services.own_model.profile.free_port", lambda wanted, taken=(): wanted + 7)  # the server that ran still holds its port
    card.locator('[data-action="own-launch-cpu"]').click()
    desk.spin(lambda: "работает" in card.inner_text())
    rows = desk.bridge.settings.values["model_servers"]
    assert rows[0]["url"] == before  # the chats that use it find it where it was
    assert len(rows) == 1 and "-ngl 0" in rows[0]["command"] and "--fit" not in rows[0]["command"]


def test_a_busy_card_is_named_and_nothing_is_started_until_the_user_says(desk, monkeypatch):
    crowd = [{"free": 2 ** 29, "need": 15 * 2 ** 30, "holders": [{"pid": 7, "name": "strata.exe", "memory": 14 * 2 ** 30}]}]
    monkeypatch.setattr(desk.bridge.own_model.own, "crowded", lambda: crowd[0])
    started = []
    real = trial.launch
    monkeypatch.setattr(trial, "launch", lambda *args: started.append(1) or real(*args))
    setup(desk)
    card = desk.card()
    card.locator('[data-action="own-start"]').click()
    desk.spin(lambda: card.locator('[data-action="own-launch-force"]').count())
    expect(card).to_contain_text("Модель пока не запускалась: свободно 512 МБ видеопамяти, а ей нужно около 15 ГБ. Сейчас 14 ГБ занимает strata.exe")
    assert not started and card.locator('[data-action="own-smaller"]').count() == 0
    crowd[0] = None  # the user closed it
    card.locator('[data-action="own-launch"]').click()
    desk.spin(lambda: "работает" in card.inner_text())
    assert started == [1]


def test_the_next_day_the_card_says_whether_the_model_runs(desk, monkeypatch):
    setup(desk)
    card = desk.card()
    card.locator('[data-action="own-start"]').click()
    desk.spin(lambda: "работает" in card.inner_text())
    desk.bridge.own_model.trial = None  # the app opened anew: the check of yesterday is forgotten
    monkeypatch.setattr(desk.bridge.servers, "state", lambda _id: {"state": "starting"})
    desk.bridge.servers_event.emit()
    desk.spin(lambda: "запускается" in card.inner_text())
    monkeypatch.setattr(desk.bridge.servers, "state", lambda _id: {"state": "ready"})
    desk.bridge.servers_event.emit()
    desk.spin(lambda: "работает" in card.inner_text())
    monkeypatch.setattr(desk.bridge.servers, "state", lambda _id: {"state": "stopped"})
    desk.bridge.servers_event.emit()
    desk.spin(lambda: card.locator('[data-action="own-launch"]').count())


def test_a_connection_made_meanwhile_is_left_alone(desk):
    setup(desk)
    desk.site.slow = 0.01
    desk.card().locator('[data-action="own-start"]').click()
    desk.bridge.update_configuration({"ollama_host": "https://openrouter.ai/api/v1", "model": "cloud"})
    desk.site.slow = 0
    desk.spin(lambda: "работает" in desk.card().inner_text())
    expect(desk.card()).to_contain_text("Чаты работают через другое подключение")
    assert desk.bridge.settings.values["model"] == "cloud"


def test_what_was_downloaded_is_looked_after_in_settings(desk, tmp_path):
    desk.settings()
    page = desk.page
    page.locator('[data-action="own-show-card"]').click()
    desk.card().locator('[data-action="own-start"]').click()
    desk.spin(lambda: "работает" in desk.card().inner_text() and page.locator(".own-shelf .own-row").count() == 4)
    shelf = page.locator(".own-shelf")
    expect(shelf).to_contain_text("llama.cpp 1.2.0")
    expect(shelf).to_contain_text("M-Q4")
    shelf.locator('[data-action="own-remove-model"]').click()
    asked = page.locator(".settings-confirm")
    expect(asked).to_contain_text("Удалить M-Q4 с диска?")
    expect(asked).to_contain_text("Из списка серверов тоже исчезнет: M Q4.")
    asked.locator('[data-confirm="yes"]').click()
    expect(shelf.locator('[data-action="own-remove-model"]')).to_have_count(0)
    # Its server and the finished job are gone with it: nothing offers to start what is not there.
    desk.spin(lambda: desk.card().locator('[data-action="own-start"]').count())
    assert desk.bridge.settings.values["model_servers"] == [] and desk.bridge.own_model.view() is None
    shelf.locator('[data-action="own-remove-engine"]').click()
    asked.locator('[data-confirm="yes"]').click()
    expect(shelf).to_have_count(0)
    assert not list((tmp_path / "Мои движки").iterdir()) and not list((tmp_path / "Мои модели").iterdir())
    expect(desk.card()).not_to_be_empty()


def test_the_card_in_settings_keeps_its_button_after_something_is_deleted(desk, tmp_path):
    own = desk.bridge.own_model.own
    own.start(own.plan(desk.world.choice(program=str(gguf(tmp_path / "server.exe")))))
    until(own, "ready")
    own.forget()
    gguf(tmp_path / "Мои модели" / "a" / "theirs.gguf")  # lies in the same folder, and is no download of the app
    desk.settings()
    expect(desk.page.locator('[data-action="own-remove-model"]')).to_have_count(1)
    desk.page.locator('[data-action="own-remove-model"]').click()
    desk.page.locator('.settings-confirm [data-confirm="yes"]').click()
    expect(desk.page.locator(".own-shelf")).to_have_count(0)
    expect(desk.card().locator('[data-action="own-show-card"]')).to_be_visible()


def test_a_move_names_what_goes_and_leaves_the_rest(desk, tmp_path):
    page, folder = desk.page, tmp_path / "Мои модели"
    gguf(folder / "a" / "theirs.gguf")
    desk.settings()
    page.locator('[data-action="own-show-card"]').click()
    desk.card().locator('[data-action="own-start"]').click()
    desk.spin(lambda: "работает" in desk.card().inner_text() and page.locator(".own-shelf .own-row").count() == 4)
    page.evaluate("(path) => { window.__fixture.picked = path; }", str(tmp_path / "there"))
    page.locator('[data-action="own-move"][data-key="models"]').click()
    asked = page.locator(".settings-confirm")
    expect(asked).to_contain_text(f"Перенести в {tmp_path / 'there'} скачанное приложением")
    expect(asked).to_contain_text("Остальные файлы останутся на месте")
    asked.locator('[data-confirm="yes"]').click()
    expect(page.locator(".own-shelf")).to_contain_text(str(tmp_path / "there"))
    assert (folder / "a" / "theirs.gguf").is_file() and (tmp_path / "there" / "org" / "M" / "M-Q4.gguf").is_file()
    row = desk.bridge.settings.values["model_servers"][0]
    assert str(tmp_path / "there") in row["command"] and str(folder) not in row["command"]


def test_a_model_of_ollamas_is_deleted_with_the_server_that_ran_it(desk, tmp_path, monkeypatch):
    own = desk.bridge.own_model.own
    row = {**models.table()[0], "ollama": {"name": "m:4b", "size": 10, "vision": 0}}
    monkeypatch.setattr(models, "table", lambda: [row])
    monkeypatch.setattr(trial, "pull", lambda _program, name, folder, _proxy, _port, _control, _progress: stored(tmp_path / "Мои модели" / "workroom-ollama", name))
    desk.settings()
    own.start(own.plan({"engine": "ollama", "program": str(gguf(tmp_path / "ollama.exe")), "model": "m"}))
    page = desk.page
    line = page.locator(".own-shelf .own-row", has_text="m:4b")
    desk.spin(lambda: "работает" in desk.card().inner_text() and line.count())
    assert len(desk.bridge.settings.values["model_servers"]) == 1
    line.locator('[data-action="own-remove-model"]').click()
    asked = page.locator(".settings-confirm")
    expect(asked).to_contain_text("Удалить m:4b с диска?")
    expect(asked).to_contain_text("Из списка серверов тоже исчезнет: M.")
    asked.locator('[data-confirm="yes"]').click()
    # Its server would fetch it anew at the next start: it goes too, and so does the finished job.
    desk.spin(lambda: not line.count() and desk.card().locator('[data-action="own-show-card"]').count())
    assert desk.bridge.settings.values["model_servers"] == [] and not (tmp_path / "Мои модели" / "workroom-ollama").exists()


def test_the_agents_tools_are_there_only_in_chats_begun_with_them(desk, monkeypatch):
    bridge = desk.bridge
    old = next(iter(bridge.sessions.values()))
    bridge.update_configuration({"own_model_tools": False})
    assert bridge.place_options({}, old)["chat_model_tools"] is False
    bridge.update_configuration({"own_model_tools": True})
    assert bridge.place_options({}, old)["chat_model_tools"] is False
    fresh = {**old, "id": "fresh", "messages": [{"id": "m1", "role": "user", "text": "hi"}]}
    fresh.pop("own_model_tools")
    assert bridge.place_options({}, {**fresh, "began": 0})["chat_model_tools"] is False  # of a version without them
    assert bridge.place_options({}, fresh)["chat_model_tools"] is True
    listing = bridge.own_model.listing()
    row = listing["models"][0]
    assert (row["model"], row["build"], row["role"]) == ("m", "Q4", "best") and row["folder"] == bridge.own_model.own.folders()["models"]
    wrong = bridge.own_model.fetch({"model": "m", "build": "Q4", "size_gb": row["size_gb"] + 5, "folder": row["folder"]})
    assert "do not match" in wrong["error"] and bridge.own_model.view() is None
    assert bridge.own_model.fetch({"model": "m", "build": "Q4", "size_gb": row["size_gb"], "folder": row["folder"]})["started"]
    desk.spin(lambda: (bridge.own_model.view() or {}).get("trial", {}) and bridge.own_model.view()["trial"]["state"] == "done")
