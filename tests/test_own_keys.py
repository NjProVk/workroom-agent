"""Keys of the user's own: which are kept, which settings a key may switch, and what the app opens for them."""
from __future__ import annotations

import json

import pytest

from sim_gui.bridge import PAGE_ONLY
from sim_gui.services import own_keys
from sim_gui.services.settings import DEFAULTS, Settings
from sim_gui.services.settings_transfer import brought, export
from sim_gui.services.wrong import Wrong
from test_qt_bridge import bridge_with_chat


def key(**more):
    return {"id": "k1", "keys": "Alt+Q", "action": "command", "value": "previous-chat", "label": "Previous chat", "send": False, **more}


def test_the_keys_are_kept_as_they_are_pressed(tmp_path):
    settings = Settings(tmp_path / "data")
    rows = [key(), key(id="k2", keys="Ctrl+Alt+1", action="text", value="Fix it\nand run the tests", label="  Fix   it ", send=True),
            key(id="k3", keys="F8", action="switch", value="reduce_motion" if "reduce_motion" in DEFAULTS else sorted(own_keys.switchable(DEFAULTS))[0]), key(id="k4", keys="", action="chat", value="abc")]
    saved = settings.save({"own_shortcuts": rows})["own_shortcuts"]
    assert [row["keys"] for row in saved] == ["Alt+Q", "Ctrl+Alt+1", "F8", ""]
    assert saved[1]["label"] == "Fix it" and saved[1]["value"] == "Fix it\nand run the tests" and saved[1]["send"] is True
    assert Settings(tmp_path / "data").values["own_shortcuts"] == saved
    assert "own_shortcuts" in PAGE_ONLY  # no engine starts anew for a key


@pytest.mark.parametrize("keys", ["Q", "Shift+Q", "Alt+Ctrl+Q", "Alt", "Alt+", "+Q", "Alt+Q+W", "F13", "Alt+Ю", "Alt+Q "])
def test_a_press_that_is_none_is_refused(keys):
    assert not own_keys.possible(keys)
    with pytest.raises(ValueError):
        own_keys.clean([key(keys=keys)], DEFAULTS)


@pytest.mark.parametrize("rows", [
    [key(), key(id="k2")],  # one press, two things
    [key(), key(keys="Alt+W")],  # one name
    [key(id=f"k{n}", keys="") for n in range(61)], [key(action="run")], ["Alt+Q"], {"Alt+Q": "x"}, [key(id="Bad id")]])
def test_rows_that_cannot_be_are_refused(rows):
    with pytest.raises(ValueError):
        own_keys.clean(rows, DEFAULTS)


def test_a_row_that_lacks_something_is_told_at_its_place():
    for row, field in ((key(action="text", value="  "), "value"), (key(action="url", value="example.com"), "value"), (key(action="folder", value=""), "value")):
        with pytest.raises(Wrong) as wrong:
            own_keys.clean([key(id="k0", keys="Alt+0"), row], DEFAULTS)
        assert (wrong.value.told["tab"], wrong.value.told["row"], wrong.value.told["field"]) == ("shortcuts", 1, field)


def test_no_key_switches_off_what_protects_or_lets_more_in():
    can = own_keys.switchable(DEFAULTS)
    assert len(can) > 30 and all(isinstance(DEFAULTS[name], bool) for name in can)
    for name in ("secret_guard", "outside_frame", "rule_of_two", "hunk_review", "notebook_confirm", "command_snapshots", "loop_guard_enabled",
                 "phone_page", "webhooks_enabled", "schedules_enabled", "telegram_approvals", "use_mcp", "hooks_enabled", "own_model_tools"):
        assert name in DEFAULTS and name not in can, name
        with pytest.raises(ValueError):
            own_keys.clean([key(action="switch", value=name)], DEFAULTS)
    # What a later version has no more does not keep the settings from being saved: the page says that it is gone.
    assert own_keys.clean([key(action="switch", value="was_once")], DEFAULTS)[0]["value"] == "was_once"


def test_the_page_is_told_what_a_key_may_switch(tmp_path):
    settings = Settings(tmp_path / "data")
    assert settings.public()["switchable"] == sorted(own_keys.switchable(DEFAULTS))


@pytest.fixture
def desk(tmp_path, monkeypatch):
    _app, bridge, _session = bridge_with_chat(tmp_path, {"language": "en", "schedules": [{"id": "nightly", "name": "Nightly", "prompt": "build", "repeat": "daily", "time": "03:00"}],
        "own_shortcuts": [key(id="site", keys="Alt+1", action="url", value="https://example.com/a"), key(id="here", keys="Alt+2", action="folder", value=str(tmp_path)),
                          key(id="gone", keys="Alt+3", action="folder", value=str(tmp_path / "no")), key(id="night", keys="Alt+4", action="task", value="nightly"),
                          key(id="lost", keys="Alt+5", action="task", value="was"), key(id="words", keys="Alt+6", action="text", value="Fix it")]})
    opened, started, answers = [], [], {}
    monkeypatch.setattr("sim_gui.bridge.QDesktopServices.openUrl", lambda url: opened.append(url.toLocalFile() or url.toString()))
    monkeypatch.setattr(bridge, "start_schedule", lambda row, manual=False: started.append((row["id"], manual)))
    bridge.response.connect(lambda raw: answers.update({json.loads(raw)["id"]: json.loads(raw)}))

    def press(name):
        bridge.request(json.dumps({"id": name, "method": "own_key", "args": {"id": name}}))
        return answers.pop(name)
    yield press, opened, started, tmp_path
    bridge.close()


def test_the_app_opens_and_starts_what_the_page_cannot(desk):
    press, opened, started, folder = desk
    assert press("site")["result"] == "" and press("here")["result"] == ""
    assert opened[0] == "https://example.com/a" and opened[1].replace("\\", "/") == str(folder).replace("\\", "/")
    assert press("night")["result"] == "Nightly" and started == [("nightly", True)]
    assert "no" in press("gone")["error"] and press("lost")["error"] and len(opened) == 2
    # Only what the user has set up, and only what is the app's to do.
    assert press("nobody")["error"] and press("words")["error"]


def test_keys_go_with_the_settings_but_open_no_folder_of_another_computer():
    rows = [key(), key(id="k2", keys="Alt+2", action="folder", value="//evil.test/share"), key(id="k3", keys="Alt+3", action="folder", value="C:/projects")]
    file = export({"own_shortcuts": rows}, DEFAULTS, "1")
    assert file["settings"]["own_shortcuts"] == rows
    assert [row["id"] for row in brought(file["settings"], DEFAULTS)["own_shortcuts"]] == ["k1", "k3"]
