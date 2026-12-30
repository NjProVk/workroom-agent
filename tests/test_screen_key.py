"""The key that works in any program (sim_gui/services/screen_key.py) and what the user is told of it. No key of the
system is taken here: the system is played by a dict of the keys other programs hold."""
from __future__ import annotations

import json

import pytest

from sim_gui.bridge import Bridge
from sim_gui.engine.process import AgentProcess
from sim_gui.services import screen_key, screen_pick
from sim_gui.services.screen_key import Key, parse
from sim_gui.services.settings import Settings
from test_screen_ask import Tray


class System:
    """Which keys are held and by whom."""

    def __init__(self, *others, letters=None):
        self.others, self.ours, self.letters = set(others), {}, letters or {}

    @staticmethod
    def name(held, key):
        return "+".join([name for name in ("Ctrl", "Alt", "Shift", "Meta") if name in held] + [key])

    def grab(self, held, key, pressed):
        name = self.name(held, key)
        if name in self.others or name in self.ours:
            return None
        self.ours[name] = pressed
        return lambda: self.ours.pop(name)

    def types(self, held, key):
        return self.letters.get(self.name(held, key), "")

    def key(self):
        return Key(self.grab, self.types)


def test_what_can_be_such_a_key():
    assert parse("Ctrl+Alt+S") == ({"Ctrl", "Alt"}, "S") and parse("F9") == (frozenset(), "F9") and parse("Shift+F10") == ({"Shift"}, "F10")
    assert parse("Ctrl+Shift+Meta+5") == ({"Ctrl", "Shift", "Meta"}, "5")
    for wrong in ("S", "Shift+S", "Ctrl+", "Ctrl+Ы", "Alt+Ctrl+S", "Ctrl+F25", "", None, "Ctrl+Alt+S\n"):
        assert parse(wrong) is None, wrong
    assert screen_key.code("S") == 0x53 and screen_key.code("F9") == 0x78 and screen_key.code("5") == 0x35


def test_the_key_is_taken_changed_and_given_back():
    system = System()
    key, heard = system.key(), []
    key.pressed.connect(lambda: heard.append(1))
    assert key.take("Ctrl+Alt+S") == {"error": ""} and list(system.ours) == ["Ctrl+Alt+S"]
    system.ours["Ctrl+Alt+S"]()
    assert heard == [1]
    assert key.wrong("Ctrl+Alt+S") == {"error": ""}  # its own key is free to it
    assert key.take("Ctrl+Alt+Q") == {"error": ""} and list(system.ours) == ["Ctrl+Alt+Q"]
    assert key.take("") == {"error": ""} and system.ours == {}


def test_a_key_another_program_has_is_said_to_be_with_one_that_is_free():
    system = System("Ctrl+Alt+S", "Ctrl+Alt+Q")
    key = system.key()
    assert key.take("Ctrl+Alt+S") == {"error": "busy", "offer": "Ctrl+Alt+F9"} and system.ours == {}
    assert key.take("Shift+A")["error"] == "invalid"


def test_a_system_that_gives_no_keys_does_not_stop_the_app():
    def none(*_args):
        raise OSError("No X server")
    assert Key(none, lambda *_args: "").take("Ctrl+Alt+S") == {"error": "busy", "offer": ""}


def test_a_key_that_types_a_letter_is_left_to_it():
    system = System(letters={"Ctrl+Alt+S": "ś"})
    assert system.key().take("Ctrl+Alt+S") == {"error": "letter", "letter": "ś", "offer": "Ctrl+Alt+Q"} and system.ours == {}


def page(bridge, **args):
    """What the page is told when it asks."""
    answers = []
    bridge.response.connect(lambda raw: answers.append(json.loads(raw)))
    bridge.request(json.dumps({"id": "1", "method": "screen", "args": args}))
    return answers[-1]["result"]


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    monkeypatch.setattr(screen_pick, "way", lambda *_args: "layer")
    made = []

    def start(system, **values):
        settings = Settings(tmp_path / "data")
        if values:
            settings.save(values)
        bridge = Bridge(settings)
        made.append(bridge)
        monkeypatch.setattr(screen_key, "Key", lambda: Key(system.grab, system.types))
        bridge.events = []
        bridge.changed.connect(lambda raw: bridge.events.append(json.loads(raw)))
        bridge.screen.attach(Tray())
        return bridge
    yield start
    for bridge in made:
        bridge.close()


def test_the_app_has_its_key_from_the_first_start_and_gives_it_back(app):
    system = System()
    bridge = app(system)
    assert list(system.ours) == ["Ctrl+Alt+S"] and bridge.screen.tray.said == []
    bridge.update_configuration({"screen_key": ""})
    bridge.screen.apply()  # what the tray does when the settings change
    assert system.ours == {}
    bridge.update_configuration({"screen_key": "Ctrl+Shift+F9"})
    bridge.screen.apply()
    assert list(system.ours) == ["Ctrl+Shift+F9"]
    bridge.close()
    assert system.ours == {}


def test_a_taken_key_is_told_of_once_and_shown_in_settings(app):
    system = System("Ctrl+Alt+S")
    bridge = app(system, language="ru")
    [(said, command)] = bridge.screen.tray.said
    assert "Ctrl+Alt+S занято другой программой" in said and command == {"action": "settings", "tab": "shortcuts"}
    assert page(bridge, action="state") == {"key": "Ctrl+Alt+S", "command": "", "error": "busy", "offer": "Ctrl+Alt+Q"}
    assert [event["payload"]["error"] for event in bridge.events if event["type"] == "screen"] == ["busy"]
    # The next start says nothing more; Settings still does.
    again = app(system)
    assert again.screen.tray.said == [] and again.screen.status()["error"] == "busy"
    # A key pressed in Settings is looked at before it is saved, and not kept.
    assert page(again, action="try", key="Ctrl+Alt+Q") == {"error": ""} and system.ours == {}


def test_a_key_that_cannot_be_one_is_not_saved(app):
    bridge = app(System())
    with pytest.raises(ValueError):
        bridge.settings.save({"screen_key": "Shift+A"})


def test_where_the_system_gives_keys_the_command_is_shown(app, monkeypatch):
    system = System()
    monkeypatch.setattr(screen_pick, "way", lambda *_args: "system")
    bridge = app(system)
    assert system.ours == {} and bridge.screen.status()["command"].replace('"', "").endswith("main.py --screen")
