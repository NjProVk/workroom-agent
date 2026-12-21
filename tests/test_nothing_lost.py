"""What the user wrote and what the agent answered stay: "answer again", "edit and send again" and
"continue" stopped or failed before the model was asked, attached files gone or sent again, a
planned retry the user no longer wants, a message for a chat whose engine is just ending."""
from __future__ import annotations

import base64
from copy import deepcopy
import json

import pytest

from sim_gui.engine.process import AgentProcess
from test_qt_bridge import FakeProcess, bridge_with_chat, spin_until

PNG = b"\x89PNG\r\n\x1a\n" + b"picture-bytes"
THUMB = "data:image/jpeg;base64,AAAA"


def answer(identifier, text, **more):
    return {"id": identifier, "role": "assistant", "complete": True, "blocks": [{"type": "content", "text": text}], **more}


def asked(identifier, text, **more):
    return {"id": identifier, "role": "user", "text": text, "attachments": [], "images": [], **more}


@pytest.fixture
def chat(tmp_path, monkeypatch):
    """Two answered questions, the engine's memory of them, and an engine that never gets ready."""
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path)
    session["messages"] = [asked("m0", "set it up"), answer("a0", "It is set up."), asked("m1", "fix the parser"),
                           answer("a1", "Fixed: a long answer.", variants=[{"blocks": [{"type": "content", "text": "Older."}]}], variant_index=1,
                                  bookmarked=True)]
    runtime = bridge.settings.directory / "runtime" / session["id"]
    (runtime / "core").mkdir(parents=True)
    rows = [{"role": "user", "content": "set it up"}, {"role": "assistant", "content": "It is set up."},
            {"role": "user", "content": "fix the parser"}, {"role": "assistant", "content": "Fixed: a long answer."}]
    (runtime / "memory.json").write_text(json.dumps({"version": 2, "messages": rows}), encoding="utf-8")
    (runtime / "core" / "conversation.json").write_text('{"kept": 1}', encoding="utf-8")
    (runtime / "core" / "history.jsonl").write_text('{"kept": 2}\n', encoding="utf-8")
    bridge.responses, bridge.told = [], []
    bridge.response.connect(lambda raw: bridge.responses.append(json.loads(raw)))
    bridge.changed.connect(lambda raw: bridge.told.append(json.loads(raw)))
    bridge.app = app
    yield bridge, session, runtime
    bridge.close()


def files_of(runtime):
    return {name: (runtime / name).read_text(encoding="utf-8") if (runtime / name).exists() else None
            for name in ("memory.json", "core/conversation.json", "core/history.jsonl")}


def rpc(bridge, method, **args):
    bridge.request(json.dumps({"id": "r", "method": method, "args": args}))
    reply = bridge.responses[-1]
    return reply["result"], reply["error"]


def test_answer_again_stopped_before_the_model_was_asked_gives_the_answer_back(chat):
    bridge, session, runtime = chat
    before, files = deepcopy(session["messages"]), files_of(runtime)
    bridge.regenerate({"id": session["id"]})
    assert session["status"] == "starting" and files_of(runtime) != files
    result, _ = rpc(bridge, "cancel", id=session["id"])
    assert session["messages"] == before and session["status"] == "idle" and "regenerating" not in session
    assert files_of(runtime) == files
    # The page is told that nothing goes back into the message field.
    assert result == {"withdrawn": True, "deleted": False, "restored": "again", "text": ""}
    # The next stop, of an ordinary message, takes only that message.
    bridge.send_message({"id": session["id"], "text": "one more"})
    assert rpc(bridge, "cancel", id=session["id"])[0] == {"withdrawn": True, "deleted": False}
    assert session["messages"] == before


def test_an_edited_message_stopped_before_the_model_was_asked_gives_the_chat_and_the_new_text_back(chat):
    bridge, session, runtime = chat
    before, files = deepcopy(session["messages"]), files_of(runtime)
    bridge.edit_message({"id": session["id"], "message_id": "m0", "text": "set it up, better worded", "resend": True})
    result, _ = rpc(bridge, "cancel", id=session["id"])
    assert result == {"withdrawn": True, "deleted": False, "restored": "edit", "text": "set it up, better worded"}
    assert session["messages"] == before and files_of(runtime) == files


def test_continue_stopped_before_the_model_was_asked_keeps_the_cut_off_mark(chat):
    bridge, session, runtime = chat
    session["messages"][-1].update(interrupted=True)
    session["messages"][-1]["blocks"].append({"type": "error", "text": "Connection lost"})
    before, files = deepcopy(session["messages"]), files_of(runtime)
    bridge.continue_answer({"id": session["id"]})
    result, _ = rpc(bridge, "cancel", id=session["id"])
    assert result["restored"] == "continue" and session["messages"] == before and files_of(runtime) == files


def test_an_engine_that_does_not_start_gives_the_answer_back_and_says_why(chat):
    bridge, session, runtime = chat
    before, files = deepcopy(session["messages"]), files_of(runtime)
    bridge.regenerate({"id": session["id"]})
    process = bridge.processes[session["id"]]
    process.event.emit({"type": "error", "payload": "Cannot start Python: no such file"})
    process.event.emit({"type": "worker_exit", "payload": None})
    process.exited.emit()
    assert session["messages"] == before and session["status"] == "idle" and files_of(runtime) == files
    assert any(row["type"] == "toast" and "Cannot start Python" in row["payload"] for row in bridge.told)


def test_an_answer_written_again_is_not_brought_back_once_the_model_is_asked(chat):
    bridge, session, runtime = chat
    bridge.regenerate({"id": session["id"]})
    process = bridge.processes[session["id"]]
    process.ready = True
    process.event.emit({"type": "ready", "payload": {}})
    assert session["status"] == "running" and not bridge.aside
    process.event.emit({"type": "content", "payload": "A new answer"})
    process.event.emit({"type": "turn_finished"})
    assert [row["id"] for row in session["messages"][:3]] == ["m0", "a0", "m1"]
    last = session["messages"][-1]
    assert last["blocks"][0]["text"] == "A new answer" and len(last["variants"]) == 2


def test_the_app_closed_while_the_engine_starts_keeps_the_old_answer(tmp_path, monkeypatch):
    from sim_gui.bridge import Bridge
    from sim_gui.services.settings import Settings
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path)
    session["messages"].append(answer("a1", "The old answer."))
    before = deepcopy(session["messages"])
    bridge.regenerate({"id": session["id"]})
    bridge.close()
    again = Bridge(Settings(tmp_path / "data"))
    try:
        assert again.sessions[session["id"]]["messages"] == before
    finally:
        again.close()


def test_a_missing_attached_file_is_named_and_the_answer_stays(chat, tmp_path):
    bridge, session, runtime = chat
    session["messages"][2]["attachments"] = [{"path": "notes/gone.txt", "size": 4}]
    before, files = deepcopy(session["messages"]), files_of(runtime)
    for method, args in (("regenerate", {}), ("message_edit", {"message_id": "m1", "text": "again", "resend": True})):
        _, error = rpc(bridge, method, id=session["id"], **args)
        assert error == "The attached file notes/gone.txt is no longer there"
        assert session["messages"] == before and session["status"] == "idle" and files_of(runtime) == files


def test_an_answer_again_that_cannot_be_sent_leaves_the_chat_as_it_was(chat, monkeypatch):
    bridge, session, runtime = chat
    before, files = deepcopy(session["messages"]), files_of(runtime)

    def broken(*_args):
        raise OSError("no more processes")
    monkeypatch.setattr(bridge, "start_process", broken)
    _, error = rpc(bridge, "regenerate", id=session["id"])
    assert "no more processes" in error and session["messages"] == before and session["status"] == "idle"
    assert files_of(runtime) == files


def test_pictures_and_files_go_with_the_message_sent_again(chat, tmp_path):
    bridge, session, runtime = chat
    (tmp_path / "notes.txt").write_text("from the project\n", encoding="utf-8")
    session["messages"] = []
    bridge.send_message({"id": session["id"], "text": "look at these", "attachments": ["notes.txt"],
                         "images": [{"name": "shot.png", "data": base64.b64encode(PNG).decode(), "thumb": THUMB}],
                         "files": [{"name": "log.txt", "data": base64.b64encode(b"a line of the log").decode()}]})

    def pictures(prompt):
        from pathlib import Path
        lines = prompt.split("<attached_images>")[1].split("</attached_images>")[0].splitlines()
        return [Path(line[2:]).read_bytes() for line in lines if line.startswith("- ")]

    for resend in (lambda: bridge.regenerate({"id": session["id"]}),
                   lambda: bridge.edit_message({"id": session["id"], "message_id": session["messages"][0]["id"], "text": "look again",
                                                "resend": True})):
        session["status"] = "idle"
        session["messages"].append(answer("a", "Seen."))
        resend()
        prompt = bridge.processes[session["id"]].outbox[-1]["text"]
        assert pictures(prompt) == [PNG] and "a line of the log" in prompt and "from the project" in prompt
        shown = session["messages"][0]
        assert [row["name"] for row in shown["images"]] == ["shot.png"]
        assert [row["path"] for row in shown["attachments"]] == ["notes.txt", "log.txt"]


# -- A planned retry -----------------------------------------------------------------------------

def failed_turn(bridge, session, process):
    """The connection was lost in the middle of an answer: a retry is planned."""
    session["status"] = "running"
    bridge.processes[session["id"]] = process
    bridge.process_options[session["id"]] = bridge.engine_options(session, {})
    bridge.receive(session["id"], {"type": "content", "payload": "Half of it"})
    bridge.receive(session["id"], {"type": "error", "payload": "Connection error."})
    bridge.receive(session["id"], {"type": "turn_finished"})
    assert session["retry"]["message"] == session["messages"][-1]["id"]


def test_a_planned_retry_does_not_touch_another_answer(chat):
    bridge, session, _ = chat
    bridge.settings.values["auto_retry_delay"] = 0
    process = FakeProcess()
    failed_turn(bridge, session, process)
    bridge.send_message({"id": session["id"], "text": "delete everything in build/"})
    assert "retry" not in session
    bridge.receive(session["id"], {"type": "content", "payload": "I am deleting"})
    bridge.receive(session["id"], {"type": "cancelled"})
    bridge.receive(session["id"], {"type": "turn_finished"})
    written = len(process.written)
    assert not spin_until_quiet(bridge, lambda: len(process.written) > written)
    assert session["messages"][-1]["cancelled"] and session["status"] == "idle"


def spin_until_quiet(bridge, check, seconds=0.4):
    try:
        spin_until(bridge.app, check, timeout=seconds)
        return True
    except AssertionError:
        return False


def test_a_planned_retry_goes_on_with_the_answer_that_failed(chat):
    bridge, session, _ = chat
    bridge.settings.values["auto_retry_delay"] = 0
    process = FakeProcess()
    failed_turn(bridge, session, process)
    spin_until(bridge.app, lambda: process.written, timeout=5)
    assert "retry" not in session and session["status"] != "idle"
    assert "The answer so far ends with:\nHalf of it" in process.written[-1]["text"]


@pytest.mark.parametrize("method", ["cancel", "retry_cancel"])
def test_a_planned_retry_can_be_cancelled(chat, method):
    bridge, session, _ = chat
    bridge.settings.values["auto_retry_delay"] = 0
    over = []
    bridge.queue.chat_finished = over.append
    process = FakeProcess()
    process.stop_turn = lambda: None
    failed_turn(bridge, session, process)
    assert not over  # its turn is not over while a retry is planned
    rpc(bridge, method, id=session["id"])
    assert "retry" not in session and over == [session["id"]]
    assert not spin_until_quiet(bridge, lambda: process.written)
    assert session["messages"][-1]["interrupted"]  # "Continue" is still there


def test_a_retry_planned_before_the_app_closed_is_forgotten(tmp_path):
    from sim_gui.bridge import Bridge
    from sim_gui.services.settings import Settings
    app, bridge, session = bridge_with_chat(tmp_path)
    session["retry"] = {"message": "a1", "at": 1}
    bridge.store.save(session)
    bridge.close()
    again = Bridge(Settings(tmp_path / "data"))
    try:
        assert "retry" not in again.sessions[session["id"]]
    finally:
        again.close()


# -- An engine on its way out --------------------------------------------------------------------

def test_an_engine_that_is_ending_gets_no_message(chat):
    bridge, session, _ = chat
    others = [bridge.store.create(session["project"], {}) for _ in range(2)]
    for number, other in enumerate(others):
        other["updated"] = f"2999-01-0{number + 1}"
        bridge.sessions[other["id"]] = other
        bridge.processes[other["id"]] = FakeProcess()
    ending = FakeProcess()
    ending.alive = lambda: True
    ending.exited = AgentProcess.exited.__get__(AgentProcess(session, {}, bridge.settings.directory / "x", "", bridge))
    bridge.processes[session["id"]] = ending
    bridge.process_options[session["id"]] = bridge.engine_options(session, {})
    bridge.trim_idle_processes()
    bridge.send_message({"id": session["id"], "text": "are you there?"})
    assert not ending.written
    process = bridge.processes[session["id"]]
    assert process is not ending and process.after is ending and process.outbox[-1]["text"] == "are you there?"
