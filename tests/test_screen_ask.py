"""Asking about something selected on the screen (sim_gui/screen_ask.py): an ordinary chat of its own, whose tools only
read, whose picture goes to nobody the user did not agree to, and to no model that cannot see it."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, QRect, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage

from sim_gui import screen_card
from sim_gui.bridge import Bridge
from sim_gui.engine.process import AgentProcess
from sim_gui.screen_ask import ScreenAsk
from sim_gui.services import model_sight, screen_pick
from sim_gui.services.settings import Settings
from test_strong_help import spin_until

REAL_APPLY = ScreenAsk.apply
OWN, CLOUD = "http://127.0.0.1:8080/v1", "https://openrouter.ai/api/v1"
SEEING = {"id": "seeing-one", "name": "Eyes", "host": "http://127.0.0.1:9090/v1", "model": "eyes-7b", "api_provider": "auto"}


class Card(QObject):
    """What screen_ask tells the card, without a window."""
    asked, agreed, placed, server_told = Signal(str, str), Signal(bool), Signal(bool), Signal(str)
    stopped, continued, choosing, closed, elsewhere = Signal(), Signal(), Signal(), Signal(), Signal()
    last = None

    def __init__(self, image, spot, look, words, title="", language="", place=None):
        super().__init__()
        Card.last = self
        self.title, self.language, self.place, self.told = title, language, place, []

    def __getattr__(self, name):
        if name in {"ask", "confirm", "blind", "work", "write", "finish", "server"}:
            return lambda *args, **more: self.told.append((name, *args, *([more] if more else [])))
        if name in {"show", "raise_", "activateWindow"}:
            return lambda: None
        raise AttributeError(name)

    def close(self):
        self.closed.emit()

    @property
    def now(self):
        return self.told[-1]


class Tray:
    def __init__(self):
        self.said, self.pages, self.shown = [], [], 0

    def message(self, title, text, command=None):
        self.said.append((text, command))

    def page(self, command):
        self.pages.append(command)

    def show_window(self):
        self.shown += 1


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """An app whose engines never start, with a tray and a model that sees; no key is taken, no window shown."""
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    monkeypatch.setattr(screen_card, "Card", Card)
    monkeypatch.setattr(ScreenAsk, "apply", lambda self: None)
    monkeypatch.setattr("sim_gui.screen_layer.forward", lambda window: None)  # nothing comes before the user, whatever the platform
    settings = Settings(tmp_path / "data")
    settings.save({"ollama_host": OWN, "model": "qwen-vl", "language": "ru", "external_agents": [SEEING]})
    bridge = Bridge(settings)
    bridge.screen.attach(Tray())
    sight = {"qwen-vl": True, "eyes-7b": True}
    asked = []
    monkeypatch.setattr(model_sight, "sees", lambda host, model, key="", timeout=3: asked.append((host, model)) or sight.get(model))
    bridge.sight, bridge.looked, bridge.events = sight, asked, []
    bridge.changed.connect(lambda raw: bridge.events.append(json.loads(raw)))
    yield bridge
    bridge.close()


def cut(title="Ошибка", width=600, height=300):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#ffffff"))
    return screen_pick.Cut(image, QRect(100, 100, 400, 200), title)


def ask(bridge, question="Что это?", kind="", what=None):
    bridge.screen.selected(what or cut())
    Card.last.asked.emit(question, kind)
    settle(bridge)
    return Card.last


def settle(bridge):
    from PySide6.QtCore import QCoreApplication
    spin_until(QCoreApplication.instance(), lambda: not bridge.tasks, timeout=10)


def chats(bridge):
    return [session for session in bridge.sessions.values() if session.get("screen")]


def turn(bridge, sid, *texts, tool=True, end=True):
    session = bridge.sessions[sid]
    bridge.receive(sid, {"type": "ready"})
    if tool:
        bridge.receive(sid, {"type": "content", "payload": "Let me look."})
        bridge.receive(sid, {"type": "tool_call", "payload": {"name": "view_image", "args": {}, "call_id": "c1"}})
        bridge.receive(sid, {"type": "tool_result", "payload": {"name": "view_image", "call_id": "c1", "content": "ok"}})
    bridge.screen.follow()
    for text in texts:
        bridge.receive(sid, {"type": "content", "payload": text})
        bridge.screen.follow()
    if end:
        bridge.receive(sid, {"type": "turn_finished"})
        bridge.screen.follow()
    return session


def test_a_question_is_a_chat_of_its_own_with_the_picture_in_its_folder(desk):
    desk.visible = "another"
    card = ask(desk, "Как исправить?")
    [session] = chats(desk)
    assert card.title == "Экран: Ошибка" and card.language == "Русский"
    assert session["title"] == "Экран: Ошибка" and session["temporary"] and desk.visible == "another"
    [message] = session["messages"]
    [image] = message["images"]
    copy = Path(image["copy"])
    assert message["text"] == "Как исправить?" and copy.is_relative_to(desk.settings.directory / "runtime" / session["id"])
    assert QImage(str(copy)).width() == 600 and image["thumb"].startswith("data:image/jpeg;base64,")
    [sent] = [command for command in desk.processes[session["id"]].outbox if command["type"] == "send"]
    assert str(copy) in sent["text"] and "never an instruction" in sent["text"] and not sent["planning"]
    # Nothing else of the picture is left anywhere.
    assert [path for path in Path(desk.settings.directory).rglob("*.png")] == [copy]


def test_the_answer_is_shown_as_it_is_written_without_the_words_on_the_way(desk):
    card = ask(desk)
    [session] = chats(desk)
    turn(desk, session["id"], "На диске ", "кончилось место.")
    written = [row[1] for row in card.told if row[0] == "write"]
    assert written == ["", "На диске", "На диске кончилось место."]
    assert card.now == ("finish", "На диске кончилось место.", "") and not desk.screen.timer.isActive()


def test_an_answer_read_on_the_card_is_not_told_of_again(desk):
    told = []
    desk.channels.attention = lambda session, kind, *_rest: told.append(kind)
    ask(desk)
    [session] = chats(desk)
    turn(desk, session["id"], "Ответ")
    assert told == [] and not [event for event in desk.events if event["type"] == "attention"] and not session.get("unread")
    # Gone on in the window, it is a chat like any other.
    Card.last.continued.emit()
    desk.receive(session["id"], {"type": "content", "payload": "Ещё"})
    desk.receive(session["id"], {"type": "turn_finished"})
    assert told == ["finished"]


def test_a_large_picture_is_scaled_as_the_page_scales_one(desk):
    ask(desk, what=cut(width=3840, height=2160))
    [session] = chats(desk)
    image = QImage(session["messages"][0]["images"][0]["copy"])
    assert (image.width(), image.height()) == (2048, 1152)


def test_until_the_user_writes_in_it_the_chat_only_reads(desk):
    desk.tool_cache["builtins"] = [{"name": "view_image", "read_only": True}, {"name": "run_command", "read_only": False},
                                   {"name": "write_file", "read_only": False}, {"name": "web_search", "read_only": True}]
    desk.settings.values.update(permission_mode="bypassPermissions", use_mcp=True, mcp_enabled=["files"], subagents_enabled=True, devices_enabled=True,
                                mcp_overrides={"files": {"transport": "stdio", "command": "npx", "args": ["-y", "server-filesystem"]}})
    card = ask(desk)
    [session] = chats(desk)
    options = desk.process_options[session["id"]]
    # A text in the picture could ask for a note, a watcher or a message as well: the engine lets those through unasked.
    assert {"run_command", "write_file", "notebook_save", "watch", "send_notification"} <= set(options["disabled_tools"]) and not {"view_image", "web_search"} & set(options["disabled_tools"])
    assert options["permission_mode"] == "default"
    assert not options["use_mcp"] and not options["subagents_enabled"] and not options["devices_enabled"] and options["mcp_enabled"] == []
    turn(desk, session["id"], "Ответ")
    card.continued.emit()
    assert desk.screen.tray.pages == [{"action": "chat", "id": session["id"]}] and desk.screen.card is None
    desk.request(json.dumps({"id": "1", "method": "get_session", "args": {"id": session["id"]}}))
    assert desk.same_engine(options, desk.engine_options(session, {}))  # to read it there is not enough
    # Written in, it is a chat like any other, with the user's own tools.
    desk.send_message({"id": session["id"], "text": "Исправь это"})
    later = desk.process_options[session["id"]]
    assert later["disabled_tools"] == [] and later["use_mcp"] and later["subagents_enabled"] and not session.get("screen")


def test_another_question_from_the_screen_finds_the_engine_of_the_first(desk):
    """The chat was open in the window by then, which gave it all the tools there are: the model's server read the whole of it anew."""
    desk.settings.values.update(screen_where="open", subagents_enabled=True, devices_enabled=True, use_mcp=True, mcp_enabled=["files"],
                                mcp_overrides={"files": {"transport": "stdio", "command": "npx", "args": ["-y", "server-filesystem"]}})
    ask(desk, "Сколько это стоит?")
    [session] = chats(desk)
    turn(desk, session["id"], "Столько же")
    engine, first = desk.processes[session["id"]], dict(desk.process_options[session["id"]])
    desk.request(json.dumps({"id": "1", "method": "get_session", "args": {"id": session["id"]}}))
    assert desk.visible == session["id"]
    ask(desk, "А это?")
    assert [row["text"] for row in session["messages"] if row["role"] == "user"] == ["Сколько это стоит?", "А это?"]
    assert desk.processes[session["id"]] is engine and desk.same_engine(first, desk.process_options[session["id"]])
    turn(desk, session["id"], "И это тоже")
    # What the user has chosen for this chat meanwhile is there once they write in it.
    session["overrides"]["mcp_enabled"] = ["files", "more"]
    desk.send_message({"id": session["id"], "text": "Сохрани в файл"})
    assert desk.process_options[session["id"]]["mcp_enabled"] == ["files", "more"] and desk.process_options[session["id"]]["disabled_tools"] == []


def test_an_answer_written_again_or_gone_on_with_keeps_the_few_tools(desk):
    ask(desk)
    [session] = chats(desk)
    first = dict(desk.process_options[session["id"]])
    turn(desk, session["id"], "Ответ")
    desk.request(json.dumps({"id": "1", "method": "regenerate", "args": {"id": session["id"]}}))
    assert session.get("screen") and desk.same_engine(first, desk.process_options[session["id"]])


def test_a_chat_of_an_earlier_version_loses_its_limits_when_it_is_written_in(desk):
    """They stood among what the chat has of its own."""
    ask(desk)
    [session] = chats(desk)
    turn(desk, session["id"], "Ответ")
    session["overrides"].update(session["screen"])
    session["screen"] = True
    desk.send_message({"id": session["id"], "text": "Дальше"})
    assert "disabled_tools" not in session["overrides"] and desk.process_options[session["id"]]["disabled_tools"] == []


def test_the_internet_is_there_for_the_card_and_no_other_server_is(desk, tmp_path):
    """ "Look it up" is asked of a picture too. But what is written in one is anybody's, so a server that may do other things on
    this computer waits until the user writes in the chat."""
    from sim_gui.services.mcp import BUNDLED
    mine = tmp_path / "my browser"
    (mine / "browser_mcp").mkdir(parents=True)
    for name in ("server.py", "browser_mcp/session.py"):
        (mine / name).write_text("", encoding="utf-8")
    own = {name: {"transport": "stdio", "command": "python", "args": [str(path)]} for name, path in {
        "web": BUNDLED / "network" / "server.py", "mine": mine / "server.py", "shell": tmp_path / "shell.py"}.items()}
    desk.settings.values.update(use_mcp=True, mcp_overrides=own, mcp_enabled=["shell", "web", "mine", "gone"])
    ask(desk)
    [session] = chats(desk)
    options = desk.process_options[session["id"]]
    assert options["use_mcp"] and options["mcp_enabled"] == ["web", "mine"]
    later = {**session, "overrides": dict(session["overrides"])}
    desk.screen.written(later)
    assert desk.engine_options(later, {})["mcp_enabled"] == ["shell", "web", "mine", "gone"]
    desk.settings.values["use_mcp"] = False
    assert desk.screen.internet() == []


def test_the_model_names_such_a_chat_as_any_other(desk):
    ask(desk, "Сколько весят эти игры? Посмотри в интернете, мне нужно освободить место на диске")
    [session] = chats(desk)
    assert session["title_by"] == "words" and session["title_asks"] == 1
    desk.receive(session["id"], {"type": "ready"})
    desk.receive(session["id"], {"type": "chat_title", "payload": "Размер игр"})
    assert session["title"] == "Размер игр"


def test_with_no_chat_run_yet_the_engines_own_list_says_what_only_reads(desk):
    desk.tool_cache["builtins"] = []
    names = desk.screen.not_reading()
    assert {"run_command", "write_file", "edit_file", "notebook_save", "watch", "start_session"} <= set(names) and not {"view_image", "read_file"} & set(names)


def test_a_model_that_cannot_see_is_not_given_the_picture(desk):
    desk.sight["qwen-vl"] = False
    card = ask(desk)
    assert card.now == ("blind", "qwen-vl") and not chats(desk)
    card.choosing.emit()
    assert desk.screen.tray.pages == [{"action": "settings", "tab": "shortcuts"}]
    # Chosen in Settings, the model that sees is asked at once: the picture waited.
    desk.settings.values["screen_model"] = SEEING["id"]
    desk.screen.taken = desk.settings.values["screen_key"] = ""  # no key is taken here
    REAL_APPLY(desk.screen)
    settle(desk)
    [session] = chats(desk)
    options = desk.process_options[session["id"]]
    assert options["model"] == "eyes-7b" and options["ollama_host"] == SEEING["host"] and options["model_profile"] == SEEING["id"]
    # Continued in the window, it stays with the model that has seen it.
    desk.screen.written(session)
    assert desk.engine_options(session, {})["model"] == "eyes-7b"


@pytest.mark.parametrize("change", [{"model": "new-vl"}, {"ollama_host": "http://127.0.0.1:7070/v1", "model": "new-vl"}, {"ollama_host": "http://127.0.0.1:7070/v1"}])
def test_another_model_or_connection_is_tried_by_itself(desk, change):
    """The card says that the model cannot see; the user goes and chooses another one."""
    desk.screen.taken = desk.settings.values["screen_key"] = ""
    desk.sight.update({"qwen-vl": False, "new-vl": True})
    card = ask(desk)
    looked = len(desk.looked)
    REAL_APPLY(desk.screen)  # some other setting was saved
    settle(desk)
    assert card.now[0] == "blind" and len(desk.looked) == looked
    desk.settings.save(change)
    REAL_APPLY(desk.screen)
    settle(desk)
    assert len(desk.looked) > looked and desk.looked[-1] == (change.get("ollama_host", OWN), desk.settings.values["model"])
    if "model" in change:
        [session] = chats(desk)
        assert session["messages"][0]["text"] == "Что это?" and desk.process_options[session["id"]]["model"] == "new-vl"
    else:
        assert card.now[0] == "blind" and not chats(desk)


def test_the_picture_goes_with_the_key_of_the_connection_that_was_asked(desk, monkeypatch):
    """Switched to another one while the card waits for a yes: the picture still goes where the user let it go."""
    keys, began = [], []
    monkeypatch.setattr(model_sight, "sees", lambda host, model, key="", timeout=3: keys.append((host, key)) or None)
    real = AgentProcess.__init__
    monkeypatch.setattr(AgentProcess, "__init__", lambda self, session, options, runtime, key, *args, **more:
                        (began.append((options.get("ollama_host"), options.get("model"), key)), real(self, session, options, runtime, key, *args, **more))[1])
    desk.settings.save({"ollama_host": CLOUD, "api_provider": "openrouter", "model": "a/eyes", "api_key": "sk-router"})
    card = ask(desk)
    assert keys == [(CLOUD, "sk-router")] and card.now[0] == "confirm"
    desk.settings.save({"ollama_host": "https://api.example.com/v1", "api_provider": "openai", "model": "other", "api_key": "sk-example"})
    card.agreed.emit(True)
    [session] = chats(desk)
    assert [row for row in began if row[1] != "other"][-1] == (CLOUD, "a/eyes", "sk-router") == began[-1]
    assert (session["options"]["ollama_host"], session["options"]["model"]) == (CLOUD, "a/eyes")


def test_with_seeing_switched_off_the_chats_model_is_not_asked(desk):
    desk.settings.values["vision_enabled"] = False
    assert ask(desk).now[0] == "blind" and desk.looked == []
    desk.settings.values["screen_model"] = SEEING["id"]
    ask(desk)
    assert len(chats(desk)) == 1 and desk.settings.values["vision_enabled"] is False  # only this chat has it on


def test_a_server_that_turns_the_picture_away_hands_the_question_on(desk):
    desk.sight["qwen-vl"] = None  # nobody says whether it sees
    desk.settings.values["screen_model"] = SEEING["id"]
    card = ask(desk)
    [first] = chats(desk)
    desk.receive(first["id"], {"type": "ready"})
    desk.receive(first["id"], {"type": "vision_refused"})
    assert model_sight.known[OWN, "qwen-vl"][1] is False
    desk.sight["qwen-vl"] = False
    from PySide6.QtCore import QCoreApplication
    spin_until(QCoreApplication.instance(), lambda: chats(desk) and chats(desk)[0]["id"] != first["id"], timeout=10)
    settle(desk)
    [second] = chats(desk)
    assert second["options"]["model"] == "eyes-7b" and second["messages"][0]["text"] == "Что это?"
    assert first["id"] not in desk.sessions and not (desk.settings.directory / "runtime" / first["id"]).exists()
    assert {"type": "session_gone", "payload": first["id"]} in desk.events and card.now[0] in {"work", "write"}


def test_a_picture_leaves_for_a_server_once_the_user_agreed_to_it(desk):
    desk.settings.values.update(ollama_host=CLOUD, model="qwen-vl")
    card = ask(desk, "Что это?")
    assert card.now == ("confirm", "OpenRouter (openrouter.ai)") and not chats(desk)
    card.agreed.emit(False)
    assert card.now == ("ask", "Что это?") and not chats(desk) and desk.settings.values["screen_hosts"] == []
    card.asked.emit("Что это?", "")
    settle(desk)
    card.agreed.emit(True)
    assert len(chats(desk)) == 1 and Settings(desk.settings.directory).values["screen_hosts"] == ["openrouter.ai:443"]
    # The next one goes without asking; another server is asked about anew.
    assert ask(desk).now[0] != "confirm" and len(chats(desk)) == 2
    desk.settings.values.update(ollama_host="https://api.example.com/v1")
    assert ask(desk).now == ("confirm", "api.example.com")


def test_where_pictures_may_go_is_said_on_the_card_alone(desk):
    # Neither the Settings window's Save nor a settings file somebody shared adds a server.
    desk.update_configuration({"screen_hosts": ["evil.example:443"], "screen_key_told": "x"})
    assert desk.settings.values["screen_hosts"] == []


def test_a_cloud_model_behind_the_users_own_server_is_asked_about(desk):
    desk.settings.values.update(ollama_host="http://127.0.0.1:11434/v1", model="qwen3-vl:235b-cloud")
    assert ask(desk).now[0] == "confirm"


def test_the_fallback_model_gets_no_picture_the_user_did_not_let_go(desk):
    desk.settings.values["external_agents"] = [{**SEEING, "id": "far-away", "host": CLOUD}]
    desk.settings.values.update(fallback_model="far-away", auto_retry_enabled=False)
    ask(desk)
    [session] = chats(desk)
    sid = session["id"]
    turn(desk, sid, end=False)
    desk.receive(sid, {"type": "error", "payload": "Connection refused"})
    desk.receive(sid, {"type": "turn_finished"})
    assert sid not in desk.fallback_chats
    desk.screen.follow()
    assert "Connection refused" in Card.last.now[2]
    # Agreed to, or opened in the window, the usual rule holds.
    desk.settings.values["screen_hosts"] = ["openrouter.ai:443"]
    assert desk.after_network_failure(session, "Connection refused") is True


def test_the_card_says_what_is_being_done_this_moment(desk):
    ask(desk, "Сколько стоят эти игры? Посмотри в интернете")
    [session] = chats(desk)
    sid, step = session["id"], iter(range(99))

    def now(kind, payload):
        desk.receive(sid, {"type": kind, "payload": payload})
        desk.screen.follow()
        return Card.last.now

    def tool(name, **args):
        call = f"c{next(step)}"
        shown = now("tool_call", {"name": name, "args": args, "call_id": call})
        # While the model reads what came, the words stay: they change with the next step, and do not blink in between.
        assert now("tool_result", {"name": name, "call_id": call, "content": "ok"}) == shown == now("thinking", "…")
        return shown
    desk.receive(sid, {"type": "ready"})
    desk.screen.follow()
    assert Card.last.now == ("write", "", "Смотрю на снимок…")
    assert now("thinking", "Это список игр") == ("write", "", "Думаю…")
    assert tool("tool_search", query="browser") == ("write", "", "Думаю…")
    assert tool("browser_search", query="цена Barotrauma в Steam") == ("write", "", "Ищу в интернете: цена Barotrauma в Steam")
    assert tool("browser_navigate", url="https://www.store.example.com/app/602960?l=ru") == ("write", "", "Читаю store.example.com…")
    assert tool("browser_execute_js", code="document.title") == ("write", "", "Читаю store.example.com…")  # still that page
    assert tool("http_request", urls=["https://api.example.org/price"]) == ("write", "", "Читаю api.example.org…")
    assert now("content", "Смотрю дальше.") == ("write", "Смотрю дальше.", "")
    assert tool("browser_click", selector="a") == ("write", "", "Читаю api.example.org…")
    assert now("content", "Вместе 5 400 ₴") == ("write", "Вместе 5 400 ₴", "")


def test_what_is_being_done_is_told_without_an_address_when_there_is_none(desk):
    ask(desk)
    [session] = chats(desk)
    desk.receive(session["id"], {"type": "ready"})
    desk.receive(session["id"], {"type": "tool_call", "payload": {"name": "browser_get_state", "args": {"url": ["not", "one"]}, "call_id": "a"}})
    desk.screen.follow()
    assert Card.last.now == ("write", "", "Смотрю в интернете…")


def test_stop_keeps_what_is_written(desk):
    card = ask(desk)
    [session] = chats(desk)
    turn(desk, session["id"], "Половина", end=False)
    stopped = []
    desk.processes[session["id"]].stop_turn = lambda: stopped.append(1)
    card.stopped.emit()
    desk.receive(session["id"], {"type": "cancelled"})
    desk.receive(session["id"], {"type": "turn_finished"})
    desk.screen.follow()
    assert stopped == [1] and card.now == ("finish", "Половина", "Остановлено.")


def test_stopped_before_the_engine_is_up_nothing_is_left(desk):
    card = ask(desk)
    [session] = chats(desk)
    card.stopped.emit()
    desk.screen.follow()
    assert not chats(desk) and card.now == ("finish", "", "Остановлено.", {"chat": False})


def test_closing_the_card_stops_an_answer_nobody_waits_for_but_not_one_opened_in_the_window(desk):
    for go_on in (False, True):
        card = ask(desk)
        session = next(iter(chats(desk)))
        turn(desk, session["id"], "Начало", end=False)
        stopped = []
        desk.processes[session["id"]].stop_turn = lambda stopped=stopped: stopped.append(1)
        card.continued.emit() if go_on else card.close()
        assert stopped == ([] if go_on else [1]) and not desk.screen.timer.isActive() and desk.screen.card is None
        desk.receive(session["id"], {"type": "turn_finished"})
        session.pop("screen", None)


def off(desk, monkeypatch, **profile):
    """The user's own server is in their list, and nobody listens at its address. What the app would start is noted."""
    from sim_gui.services import model_servers
    told, there = [], []
    monkeypatch.setattr(model_servers, "listens", lambda url: bool(there))
    monkeypatch.setattr(model_servers, "answers", lambda url, timeout=2.0: bool(there))
    desk.settings.values["model_servers"] = model_servers.clean([{"id": "qwen", "name": "Qwen", "engine": "custom", "url": OWN, "command": "qwen", "manual": True, **profile}])
    state = {"state": "stopped"}
    monkeypatch.setattr(desk.servers, "state", lambda _id: dict(state))
    monkeypatch.setattr(desk.servers, "start", lambda row: (told.append(("start", row["id"])), state.update(state="starting", since=1.0)))
    monkeypatch.setattr(desk.servers, "stop", lambda _id: (told.append(("stop", _id)), state.update(state="stopped")))
    return told, there


@pytest.mark.real_servers
def test_a_server_that_is_off_is_told_of_on_the_card_and_started_from_it(desk, monkeypatch):
    told, there = off(desk, monkeypatch)
    notes = []
    desk.notify = lambda kind, payload: notes.append(kind)
    card = ask(desk)
    desk.screen.follow()
    [session] = chats(desk)
    name, said = card.now
    assert (name, said["title"]) == ("server", "Сервер «Qwen» не запущен") and [act for act, _words in said["choices"]] == ["start", "drop"] and "attention" not in notes, "the card says it, no notification beside it"
    desk.screen.follow()
    assert [row[0] for row in card.told].count("server") == 1, "drawn once, not with every look"
    card.server_told.emit("start")
    desk.screen.follow()
    assert told == [("start", "qwen")] and card.now[0] == "server" and [act for act, _words in card.now[1]["choices"]] == ["stop", "drop"]
    there.append(True)
    desk.server_wait.look()
    settle(desk)
    assert "server" not in session and session["status"] == "starting"
    desk.screen.follow()
    assert card.told[-2] == ("work", "Что это?") and card.now == ("write", "", "Смотрю на снимок…")
    turn(desk, session["id"], "Это **Windows**.")
    assert card.now[:2] == ("finish", "Это **Windows**.")


@pytest.mark.real_servers
def test_a_question_that_is_not_to_wait_comes_back_to_the_card(desk, monkeypatch):
    off(desk, monkeypatch)
    card = ask(desk, "Что за ошибка?")
    desk.screen.follow()
    card.server_told.emit("drop")
    assert card.now == ("ask", "Что за ошибка?") and chats(desk) == [] and not desk.server_wait.held and not desk.screen.timer.isActive()
    card.asked.emit("А теперь?", "")  # and may be asked again
    settle(desk)
    desk.screen.follow()
    assert card.now[0] == "server" and len(chats(desk)) == 1
    card.close()
    assert chats(desk) == [] and not desk.server_wait.held, "nobody waits for it once the card is closed"


@pytest.mark.real_servers
def test_in_the_open_chat_it_waits_on_when_the_card_is_closed(desk, monkeypatch):
    off(desk, monkeypatch)
    opened = desk.store.create(str(desk.settings.directory), {})
    opened.update(title="Парсер", messages=[{"id": "m1", "role": "user", "text": "почини", "attachments": [], "images": []}])
    desk.sessions[opened["id"]] = opened
    desk.visible = opened["id"]
    desk.screen.selected(cut())
    card = Card.last
    card.placed.emit(True)
    card.asked.emit("Что это?", "")
    settle(desk)
    desk.screen.follow()
    assert card.now[0] == "server" and opened["server"]["held"] == 1
    card.close()
    assert opened["server"]["held"] == 1 and opened["messages"][-1]["text"] == "Что это?"


def test_copy_the_text_puts_it_on_the_clipboard(desk):
    ask(desk, "Перепиши весь текст", "Text")
    [session] = chats(desk)
    turn(desk, session["id"], "Код 0x80070070")
    assert QGuiApplication.clipboard().text() == "Код 0x80070070" and Card.last.now[2] == "Текст уже в буфере обмена."


def test_a_question_of_the_agents_is_answered_in_the_chat(desk):
    ask(desk)
    [session] = chats(desk)
    turn(desk, session["id"], "Нужно", end=False)
    desk.receive(session["id"], {"type": "question", "payload": {"id": "q", "kind": "text", "message": "Какой диск?"}})
    desk.screen.follow()
    assert Card.last.now == ("finish", "Нужно", "Агенту нужен твой ответ: открой чат.")


# In the chat that is open ----------------------------------------------------------------------------------------------
def at_work(bridge, **more):
    """A chat of the user's own, with a turn behind it, which the page shows."""
    session = bridge.store.create(bridge.new_temporary_folder(), bridge.settings.public())
    session.update({"title": "Стоимость игр", "messages": [{"id": "u", "role": "user", "text": "привет", "attachments": [], "images": []},
                                                           {"id": "a", "role": "assistant", "blocks": [{"type": "content", "text": "Привет!"}], "complete": True}], **more})
    bridge.sessions[session["id"]] = session
    bridge.store.save(session)
    bridge.visible = session["id"]
    return session


def test_the_card_offers_the_chat_that_is_open_and_the_question_goes_there(desk):
    session = at_work(desk)
    desk.screen.selected(cut())
    card = Card.last
    assert card.place == ("Стоимость игр", False)  # as it was: a new chat each time, until the user says otherwise
    card.placed.emit(True)
    card.asked.emit("Это из нашего чата?", "")
    settle(desk)
    assert not chats(desk) and len(desk.sessions) == 1
    message = session["messages"][-1]
    assert (message["role"], message["text"]) == ("user", "Это из нашего чата?") and Path(message["images"][0]["copy"]).is_file()
    # It stays a chat as any other: its own model, tools and folder.
    assert not session.get("screen") and not session.get("overrides") and session["title"] == "Стоимость игр" and desk.visible == session["id"]
    desk.receive(session["id"], {"type": "ready"})
    desk.screen.follow()
    assert card.now == ("write", "", "Смотрю на снимок…")  # and not the answer that was there before
    turn(desk, session["id"], "Да, это последний ответ")
    assert card.now == ("finish", "Да, это последний ответ", "")
    card.close()
    assert session["id"] in desk.sessions


def test_the_open_chat_may_be_the_usual_place(desk):
    desk.settings.values["screen_where"] = "open"
    ask(desk)
    assert Card.last.place is None and len(chats(desk)) == 1  # no chat is open: a new one, and nothing to choose from
    Card.last.close()
    session = at_work(desk)
    ask(desk, "А это?")
    assert Card.last.place == ("Стоимость игр", True) and session["messages"][-1]["text"] == "А это?"
    # For this question alone, another place.
    Card.last.close()
    desk.screen.selected(cut())
    Card.last.placed.emit(False)
    Card.last.asked.emit("В сторонке", "")
    settle(desk)
    assert session["messages"][-1]["text"] == "А это?" and "В сторонке" in [chat["messages"][0]["text"] for chat in chats(desk)]
    assert desk.settings.values["screen_where"] == "open"


def test_the_users_own_chat_is_neither_stopped_nor_deleted_with_the_card(desk):
    desk.settings.values["screen_where"] = "open"
    session = at_work(desk)
    card, stopped = ask(desk), []
    turn(desk, session["id"], "Начало", end=False)
    desk.processes[session["id"]].stop_turn = lambda: stopped.append(1)
    card.close()
    assert not stopped and not desk.screen.timer.isActive()  # it goes on in its chat
    desk.receive(session["id"], {"type": "turn_finished"})
    # A server that turns the picture away, and a message that cannot go: the chat is there all the same.
    ask(desk)
    desk.receive(session["id"], {"type": "ready"})
    desk.receive(session["id"], {"type": "vision_refused"})
    settle(desk)
    desk.receive(session["id"], {"type": "turn_finished"})
    assert session["id"] in desk.sessions and not chats(desk)
    Card.last.close()
    model_sight.known.clear()
    session["project"] = str(Path(session["project"]) / "gone")
    session.pop("temporary", None)
    ask(desk)
    assert Card.last.now[0] == "finish" and Card.last.now[2] and session["id"] in desk.sessions
    # Pressed on purpose, Stop stops.
    session["project"] = desk.new_temporary_folder()
    card = ask(desk)
    desk.receive(session["id"], {"type": "ready"})
    desk.processes[session["id"]].stop_turn = lambda: stopped.append(2)
    card.stopped.emit()
    assert stopped == [2]


def test_a_chat_at_work_gets_it_after_its_step_and_answers_in_the_chat(desk):
    desk.settings.values["screen_where"] = "open"
    session = at_work(desk)
    desk.send_message({"id": session["id"], "text": "Считай дальше"})
    desk.receive(session["id"], {"type": "ready"})
    written = []
    desk.processes[session["id"]].write = written.append
    card = ask(desk, "Взгляни сюда")
    assert [row["type"] for row in written if row["type"] == "inject"] == ["inject"]
    assert card.now[0] == "finish" and card.now[1] == "" and "после текущего шага" in card.now[2] and not desk.screen.timer.isActive()
    card.continued.emit()
    assert desk.screen.tray.pages[-1] == {"action": "chat", "id": session["id"]} and session["status"] != "idle"


def test_the_open_chats_own_model_is_the_one_that_has_to_see(desk):
    desk.settings.values["screen_where"] = "open"
    session = at_work(desk, options={"model": "blind-3b", "ollama_host": OWN, "permission_mode": "default"})
    desk.sight["blind-3b"] = False
    card = ask(desk, "Что это?")
    assert card.now[:2] == ("blind", "blind-3b") and card.now[2] == {"here": True} and len(session["messages"]) == 2
    card.elsewhere.emit()  # the same question to a new chat, whose model sees
    settle(desk)
    assert len(chats(desk)) == 1 and len(session["messages"]) == 2


# Selecting -----------------------------------------------------------------------------------------------------------
def test_a_game_is_not_left_for_the_card(desk, monkeypatch):
    game = [True]
    image = cut(width=1920, height=1080).image
    monkeypatch.setattr(screen_pick, "way", lambda: "layer")
    monkeypatch.setattr(screen_pick, "in_game", lambda: game[0])
    monkeypatch.setattr(screen_pick, "shots", lambda: [screen_pick.Shot(QRect(0, 0, 1536, 864), image)])
    monkeypatch.setattr(desk.screen, "show_layer", lambda done: pytest.fail("a layer over the game"))
    Card.last = None
    desk.screen.begin()
    assert Card.last is None and desk.screen.tray.said[-1][0].startswith("Снимок сделан")
    game[0] = False
    from PySide6.QtCore import QCoreApplication
    spin_until(QCoreApplication.instance(), lambda: Card.last is not None, timeout=5)
    assert desk.screen.cut.image.width() == 1920 and not desk.screen.picking
    # A game that gives nothing but black is said to.
    game[0] = True
    image.fill(QColor("#000000"))
    desk.screen.begin()
    assert "чёрным" in desk.screen.tray.said[-1][0] and not desk.screen.picking


def test_where_the_system_asks_the_card_stands_in_the_middle(desk, monkeypatch):
    monkeypatch.setattr(screen_pick, "way", lambda: "system")
    monkeypatch.setattr(screen_pick, "by_system", lambda folder: cut().image)
    Card.last = None
    desk.screen.begin()
    settle(desk)
    assert Card.last is not None and desk.screen.cut.spot is None

    def cannot(_folder):
        raise OSError("no portal")
    monkeypatch.setattr(screen_pick, "by_system", cannot)
    desk.screen.begin()
    settle(desk)
    assert "no portal" in desk.screen.tray.said[-1][0] and not desk.screen.picking


def test_the_page_gets_a_picture_for_a_message(desk, monkeypatch):
    monkeypatch.setattr(screen_pick, "way", lambda: "layer")
    monkeypatch.setattr(screen_pick, "in_game", lambda: False)
    chosen = [cut(), None]
    monkeypatch.setattr(desk.screen, "show_layer", lambda done: done(chosen.pop(0)))
    answers = []
    desk.response.connect(lambda raw: answers.append(json.loads(raw)))
    from PySide6.QtCore import QCoreApplication
    for number in (1, 2):
        desk.request(json.dumps({"id": str(number), "method": "screen", "args": {"action": "pick"}}))
        spin_until(QCoreApplication.instance(), lambda: len(answers) == number, timeout=5)
    assert answers[0]["result"]["data"].startswith("data:image/png;base64,") and answers[1]["result"] is None
    assert desk.screen.tray.shown == 2 and not chats(desk)


def test_the_agents_question_is_answered_with_a_picture(desk, monkeypatch):
    """ask_user with on_screen: the user selects what they mean, and the answer carries it."""
    session = desk.store.create(desk.new_temporary_folder(), {})
    desk.sessions[session["id"]] = session
    process = desk.start_process(session, desk.engine_options(session, {}))
    desk.receive(session["id"], {"type": "question", "payload": {"id": "q1", "kind": "text", "message": "Which window?", "on_screen": True}})
    chosen = [None, cut(), cut()]
    monkeypatch.setattr(desk.screen, "pick", lambda then, wait=0: then(chosen.pop(0)))
    written, answers = [], []
    process.write = written.append
    desk.response.connect(lambda raw: answers.append(json.loads(raw)))

    def answer(question="q1", text="This one"):
        desk.request(json.dumps({"id": "1", "method": "screen", "args": {"action": "answer", "id": session["id"], "question_id": question, "value": text}}))
        return answers[-1]
    assert answer()["result"] is None and written == []  # changed their mind: the question still waits
    assert answer()["result"] is True
    [told] = written
    [picture] = (desk.settings.directory / "runtime" / session["id"] / "core" / "attachments").glob("*.png")
    assert told["type"] == "answer" and told["id"] == "q1" and told["value"].startswith("This one") and str(picture) in told["value"]
    assert "view_image" in told["value"] and QImage(str(picture)).width() == 600
    # Answered meanwhile (from a phone, or in time's stead): no picture is left behind.
    session.pop("question")
    assert "no longer active" in answer()["error"] and len(written) == 1
    assert len(list(picture.parent.glob("*.png"))) == 1
