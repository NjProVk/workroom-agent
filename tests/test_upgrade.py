"""A data folder of the version before 0.10 (1983fe2) in this one, and back: its chats keep their tools to the character, so
the model server keeps its cache of them; what was chosen here outlives a while with the version before."""
import hashlib
import inspect
import json
from pathlib import Path
import re
import time

import pytest

from sim_gui.bridge import Bridge
from sim_gui.services.settings import DEFAULTS, SETTLED, Settings
from test_qt_bridge import bridge_with_chat
from test_worker_integration import api  # noqa: F401 (fixture: a scripted model server)

# The tools of a request of 1983fe2 with the library (empty) and the agent's tools for a model of one's own on, in their order:
# name and the start of the SHA-256 of the description as it was sent (words() says what is left out of it). A description
# changed since needs its old words for the chats of then (services/store.py, BEGAN), not a new line here.
BEFORE = json.loads(Path(__file__).with_name("tools_before.json").read_text(encoding="utf-8"))
NEW = {"chat_titles", "memory_line", "watchers", "point_edit", "show_once", "screen_key"}
# The settings that version throws away.
UNKNOWN = {*NEW, "screen_key_told", "screen_model", "screen_hosts", "connections", "connection", "env_key_host", "library_before", "schedules_monthly"}


def asked(qt, bridge, chat, text="Go on"):
    bridge.send_message({"id": chat["id"], "text": text, "permission_mode": "default"})
    end = time.monotonic() + 90
    while chat["status"] in {"starting", "running", "waiting"} and time.monotonic() < end:
        qt.processEvents()
        time.sleep(0.01)
    assert chat["status"] == "idle" and time.monotonic() < end


def words(tool):
    """The tool without what is this computer's own: the source's indentation, which Python before 3.13 leaves in a docstring,
    the skills that are installed, and the shell with its rules."""
    text = inspect.cleandoc(tool["function"]["description"])
    if tool["function"]["name"] == "load_skill":
        text = re.sub(r"Currently installed: .*?\. (?=Returns the skill body)", "", text, flags=re.S)
    if tool["function"]["name"] == "run_command":
        text = re.sub(r"^Execute a command in .*? and return its output", "Execute a command and return its output", text)
        text = re.sub(r"^(POWERSHELL|SHELL) RULES:\n(- .*\n?)+", "", text, flags=re.M)
    return {**tool, "function": {**tool["function"], "description": text}}


def prints(request):
    return [[tool["function"]["name"], hashlib.sha256(json.dumps(words(tool), ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]] for tool in request["tools"]]


def usual(api):  # noqa: F811
    return {"ollama_host": f"http://127.0.0.1:{api.server_port}/v1", "api_provider": "llamacpp", "model": "desktop-fixture", "language": "en",
            "engine_ready": False, "use_mcp": False, "planning_enabled": False, "own_model_tools": True, "project_library": True}


def test_a_chat_of_the_version_before_has_its_tools_to_the_character(tmp_path, monkeypatch, api):  # noqa: F811
    monkeypatch.setenv("AGENT_SIM_HOME", str(tmp_path / "engine"))
    api.main_script = lambda messages: None  # a plain answer
    qt, bridge, chat = bridge_with_chat(tmp_path, usual(api))
    chat["messages"] = [{"id": "m1", "role": "user", "text": "Hello", "attachments": [], "images": []}, {"id": "a1", "role": "assistant", "complete": True, "blocks": [{"type": "content", "text": "Hi"}]}]
    chat["own_model_tools"] = True  # as that version kept it with the chat
    chat.pop("began", None)
    bridge.store.save(chat)
    bridge.close()
    file = tmp_path / "data" / "settings.json"
    before = {key: value for key, value in json.loads(file.read_text(encoding="utf-8")).items() if key not in UNKNOWN}
    file.write_text(json.dumps({**before, "defaults_seen": 3}), encoding="utf-8")
    (tmp_path / "data" / "settings.json.new").unlink(missing_ok=True)
    bridge = Bridge(Settings(tmp_path / "data"))
    try:
        old = bridge.sessions[chat["id"]]
        asked(qt, bridge, old)
        assert prints(api.requests[-1]) == BEFORE
        there = set(bridge.sessions)
        bridge.fork_session({"id": old["id"], "message_id": old["messages"][1]["id"]})
        copy = bridge.sessions[(set(bridge.sessions) - there).pop()]
        assert copy["began"] == 0 and not copy["watch_tools"]
        # One begun here has what is new, and no tools of an empty library.
        fresh = bridge.store.create(str(tmp_path), {})
        bridge.sessions[fresh["id"]] = fresh
        asked(qt, bridge, fresh, "Hello")
        names = {tool["function"]["name"]: tool["function"] for tool in api.requests[-1]["tools"]}
        assert "watch" in names and "library_search" not in names and "on_page" in names["ask_user"]["parameters"]["properties"]
    finally:
        bridge.close()


# The settings -----------------------------------------------------------------------------------------------------------
class Folder:
    """A data folder, and the version before as far as its settings go: it keeps what it knows and throws the rest away."""

    def __init__(self, path):
        self.path, self.file = path, path / "settings.json"
        path.mkdir(exist_ok=True)

    def read(self):
        return json.loads(self.file.read_text(encoding="utf-8"))

    def before(self, **changes):
        saved = self.read() if self.file.exists() else {}
        known = {**{key: value for key, value in DEFAULTS.items() if key not in UNKNOWN}, **dict.fromkeys(SETTLED, False), "scheme_team_mode": False, "answer_check": False}
        known.pop("watchers")
        values = {**known, **{key: value for key, value in saved.items() if key in known}, "defaults_seen": 3, **changes}
        assert all(row["repeat"] in {"once", "daily", "weekdays", "interval"} for row in values["schedules"])  # else it saves nothing at all
        self.file.write_text(json.dumps(values), encoding="utf-8")
        return values

    def now(self):
        return Settings(self.path)


@pytest.fixture
def folder(tmp_path):
    return Folder(tmp_path / "data")


def test_what_came_on_is_still_on_once_it_was_used(folder):
    folder.before()
    settings = folder.now()
    assert all(settings.values[key] for key in SETTLED) and folder.read()["defaults_seen"] == DEFAULTS["defaults_seen"]
    # Used, and nothing saved in Settings: the next start is no other.
    (folder.path / "library" / "a").mkdir(parents=True)
    (folder.path / "task-queue.json").write_text("{}", encoding="utf-8")
    assert all(folder.now().values[key] for key in SETTLED)


def test_tasks_put_away_whole_stay_away(folder):
    folder.before(task_queue=False, task_board=False)
    (folder.path / "task-queue.json").write_text("{}", encoding="utf-8")
    values = folder.now().values
    assert not values["task_queue"] and not values["task_board"] and values["turn_facts"]
    # The queue in use, and a board nobody had chosen yet.
    folder.before(task_queue=True, task_board=False)
    (folder.path / "settings.json.new").unlink(missing_ok=True)
    assert folder.now().values["task_board"]


def test_a_task_of_every_month_does_not_stop_the_version_before(folder):
    row = lambda name, **more: {"id": name, "name": name, "prompt": "Do it", "time": "09:00", "enabled": True, **more}  # noqa: E731
    settings = folder.now()
    settings.save({"schedules": [row("task-a", repeat="daily"), row("task-b", repeat="monthly", day=5), row("task-c", repeat="daily")]})
    assert [one["id"] for one in settings.values["schedules"]] == ["task-a", "task-b", "task-c"]
    assert [one["id"] for one in folder.now().values["schedules"]] == ["task-a", "task-b", "task-c"]
    kept = folder.before(font_size=17)
    assert [one["id"] for one in kept["schedules"]] == ["task-a", "task-c"]
    again = folder.now().values["schedules"]
    assert [(one["id"], one["repeat"]) for one in again] == [("task-a", "daily"), ("task-b", "monthly"), ("task-c", "daily")] and again[1]["day"] == 5 and "at" not in again[1]


def test_what_was_chosen_outlives_a_while_with_the_version_before(folder):
    folder.before()
    settings = folder.now()
    settings.save({"ollama_host": "http://127.0.0.1:8080/v1", "model": "small", **{key: False for key in NEW - {"screen_key"}}, "screen_key": "", "screen_model": "",
                   "task_board": False, "turn_facts": False, "own_model_tools": False, "project_library": False})
    settings.save({"ollama_host": "https://openrouter.ai/api/v1", "model": "big"})
    settings.keep()
    names = [row["name"] for row in settings.values["connections"]]
    assert len(names) == 2
    old = folder.before(font_size=18)
    assert old["scheme_team_mode"] and old["answer_check"]  # a team's scheme runs there, and a project's check too
    values = folder.now().values
    assert not any(values[key] for key in NEW) and [row["name"] for row in values["connections"]] == names and values["font_size"] == 18
    assert {key for key in SETTLED if values[key]} == {"task_queue"}
    # What was changed there holds here as well, and another server there is a connection of its own.
    folder.before(turn_facts=True, task_queue=False, ollama_host="http://192.168.1.7:8000/v1", model="other")
    values = folder.now().values
    assert values["turn_facts"] and not values["task_queue"]
    assert sorted(row["values"]["model"] for row in values["connections"]) == ["big", "other", "small"] and values["model"] == "other"
    folder.before(ollama_host="http://127.0.0.1:8080/v1", model="small")
    values = folder.now().values
    assert len(values["connections"]) == 3 and next(row for row in values["connections"] if row["id"] == values["connection"])["values"]["model"] == "small"


def test_a_check_switched_off_there_does_not_begin_here(folder):
    check = {"folder": str(folder.path), "commands": ["echo ok"], "when": "changed"}
    folder.now().save({"answer_checks": [check]})
    assert folder.now().values["answer_checks"][0]["enabled"]
    folder.before(answer_check=False)
    assert not folder.now().values["answer_checks"][0]["enabled"]


def test_a_damaged_copy_of_what_is_new_stops_nothing(folder):
    folder.before()
    folder.now()
    (folder.path / "settings.json.new").write_text("{", encoding="utf-8")
    assert folder.now().values["chat_titles"]
    folder.before()
    assert folder.now().values["chat_titles"]
