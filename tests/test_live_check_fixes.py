"""What a check with a real model found: an answer that came without one tool call is marked, a
finished turn stays in the history whole, the cards show what is approved as it is written, and the
app follows the engine in and out of plan mode."""
from __future__ import annotations

import json

import pytest

from sim_gui.engine.turn_support import question_view
from sim_gui.services.settings import DEFAULT_ENGINE, DEFAULTS, Settings
from sim_gui.task_queue import asked
from test_qt_bridge import FakeProcess, bridge_with_chat
from test_worker_integration import Client, api  # noqa: F401 (fixture: a scripted model server)

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
LEGEND = ("y — выполнить один раз · n — отказать\nr — отказать и написать причину для агента")
PLAN = """# План

1. Прочитать `data.csv`: структура — три столбца
2. Написать `count.py`:

```python
import csv
for row in csv.reader(open("data.csv")):
    print(row)
```

3. Проверка: stdout должен быть `3`
3. Проверка: stdout должен быть `3`"""


def after_last_user(messages):
    users = [index for index, message in enumerate(messages) if message.get("role") == "user"]
    return messages[users[-1]:] if users else messages


# -- A finished turn stays whole, and an answer without tool calls says so -------------------------
def test_new_settings_keep_a_finished_turn_whole_and_saved_ones_take_that_in_once(tmp_path):
    assert DEFAULTS["keep_turn_tools"] is True
    assert Settings(tmp_path / "new").values["keep_turn_tools"] is True
    # Saved before the default changed: taken in once, with the profiles that held the old default.
    old = tmp_path / "old"
    old.mkdir()
    saved = {key: value for key, value in DEFAULTS.items() if key != "defaults_seen"}
    saved.update(keep_turn_tools=False, prompt_cache_marks=False, settings_profiles=[{"id": "p1", "name": "Local", "saved": 1,
                                                            "values": {"keep_turn_tools": False, "model": "m"}}])
    (old / "settings.json").write_text(json.dumps(saved), encoding="utf-8")
    settings = Settings(old)
    assert settings.values["keep_turn_tools"] is True and settings.values["defaults_seen"] == DEFAULTS["defaults_seen"]
    assert settings.values["settings_profiles"][0]["values"]["keep_turn_tools"] is True
    # Switched off after that, it stays off.
    settings.save({"keep_turn_tools": False})
    assert Settings(old).values["keep_turn_tools"] is False
    # A settings file exported before the change brings the old default with it: not taken. One
    # exported after it carries the user's own choice.
    from sim_gui.services import settings_transfer
    file = {"format": settings_transfer.FORMAT, "version": 1, "settings": {"keep_turn_tools": False, "font_size": 17}}
    assert settings_transfer.read(file, DEFAULTS)[0] == {"font_size": 17}
    file["settings"]["defaults_seen"] = 1
    assert settings_transfer.read(file, DEFAULTS)[0] == {"keep_turn_tools": False, "font_size": 17}
    assert settings_transfer.export(settings.values, DEFAULTS, "1.0")["settings"]["defaults_seen"] == DEFAULTS["defaults_seen"]
    # 2: cache marks on OpenRouter are on; switched off after that, they stay off.
    assert settings.values["prompt_cache_marks"] is True
    settings.save({"prompt_cache_marks": False})
    assert Settings(old).values["prompt_cache_marks"] is False


@ENGINE
def test_an_answer_says_how_many_tools_its_turn_called(tmp_path, api):  # noqa: F811
    def main(messages):
        since = after_last_user(messages)
        if "Read notes.txt" in str(since[0].get("content")) and not any(m.get("role") == "tool" for m in since):
            return "read_file", {"path": "notes.txt"}
        return None
    api.main_script = main
    api.final_text = "Done. The file b.txt is created."
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions")
    (client.project / "notes.txt").write_text("a note\n", encoding="utf-8")
    try:
        client.send(type="send", text="Read notes.txt", planning=False)
        assert client.until("turn_usage", timeout=60)["payload"]["tools"] == 1
        client.until("turn_finished", timeout=60)
        # The model reports work and calls nothing: the answer carries that it called no tool.
        client.send(type="send", text="Create b.txt", planning=False)
        assert client.until("turn_usage", timeout=60)["payload"]["tools"] == 0
        client.until("turn_finished", timeout=60)
    finally:
        client.close()
    # A chat without tools has nothing to mark.
    chat = Client(tmp_path / "chat", api, mode="chat")
    try:
        chat.send(type="send", text="Hello")
        assert "tools" not in chat.until("turn_usage", timeout=60)["payload"]
    finally:
        chat.close()


@ENGINE
def test_the_bridge_keeps_the_tool_count_with_the_answer(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    sid = session["id"]
    bridge.processes[sid] = FakeProcess()
    session["messages"].append({"id": "a1", "role": "assistant", "blocks": [{"type": "content", "text": "Done."}]})
    try:
        bridge.receive(sid, {"type": "turn_usage", "payload": {"read": 900, "written": 12, "calls": 1, "exact": True, "tools": 0}})
        assert session["messages"][-1]["usage"]["tools"] == 0
        bridge.receive(sid, {"type": "turn_usage", "payload": {"read": 900, "written": 12, "calls": 1, "exact": True}})
        assert "tools" not in session["messages"][-1]["usage"]
    finally:
        bridge.close()


# -- The cards show what is approved as it is written --------------------------------------------
def test_a_plan_card_keeps_the_plan_out_of_its_facts():
    message = (f"Утвердить план\nПлан 1a2b3c4d5e6f\nФайл: C:\\data\\plans\\1a2b3c4d5e6f.md\n\n{PLAN}\n\n"
               f"Разрешить выполнение этого плана?\n\n{LEGEND}")
    view = question_view(message, plan=PLAN, plan_id="1a2b3c4d5e6f")
    assert view["title"] == "Утвердить план"
    assert view["rows"] == [["Файл", "C:\\data\\plans\\1a2b3c4d5e6f.md"]]
    assert view["notes"] == ["Разрешить выполнение этого плана?"]
    shown = json.dumps(view, ensure_ascii=False)
    assert "data.csv" not in shown and "stdout" not in shown and "import csv" not in shown
    assert view["options"]["y"] == "Выполнить один раз"
    # The board never approves a plan from its card: there is no room to read it there.
    assert asked({"id": "q", "kind": "confirm", "message": message, "view": view, "plan": PLAN})["partial"] is True


EDIT = """@@ -7,4 +7,5 @@
     return rows
 
-def render(rows):
-    pass
+def render(rows, align=""):
+    \"\"\"align: one letter per column\"\"\"
+    pass"""


def test_an_edit_is_shown_as_its_change_with_every_line_in_its_place():
    message = f"Change a file (diff)\nTool: edit_file\nChange the file: src/table.py\n\n--- a/src/table.py\n+++ b/src/table.py\n{EDIT}\n\n{LEGEND}"
    view = question_view(message)
    assert view["title"] == "Change a file (diff)" and view["rows"] == [["Tool", "edit_file"], ["Change the file", "src/table.py"]] and view["notes"] == []
    assert view["diff"] == EDIT.split("\n") and view["options"]["y"]  # the indents, the empty line, both "pass", and the colon stays code
    # Of several files each is named; a long change that was cut says so under it.
    two = f"Apply the patch:\n\n--- a/one.py\n+++ b/one.py\n@@ -1 +1 @@\n-a\n+b\n--- a/two.py\n+++ /dev/null\n@@ -1,2 +0,0 @@\n--- a comment of SQL\n-x\n\n{LEGEND}"
    assert question_view(two)["diff"] == ["— one.py", "@@ -1 +1 @@", "-a", "+b", "— two.py", "@@ -1,2 +0,0 @@", "--- a comment of SQL", "-x"]
    cut = question_view(f"Write a file (diff)\n\n--- /dev/null\n+++ b/n.py\n@@ -0,0 +1,90 @@\n+one: 1\n+two\n... [preview truncated: 88 more line(s)] ...\n\n{LEGEND}")
    assert cut["diff"] == ["@@ -0,0 +1,90 @@", "+one: 1", "+two", "… (+88)"] and not cut["notes"] and not cut["rows"]
    assert "diff" not in question_view("Run?\nTool: x\n--- not a change\n" + LEGEND)
    # A board has no room for it, so it is opened in its chat; a phone and a channel get its first lines.
    question = {"id": "q", "kind": "confirm", "message": message, "view": view}
    assert asked(question)["partial"] is True
    from sim_gui.task_queue import change_lines
    whole = EDIT.split("\n")
    assert change_lines(question, blank=True) == whole and change_lines(question, 3, blank=True) == [*whole[:3], f"… (+{len(whole) - 3})"]
    assert change_lines(question) == [line for line in whole if line != " "]  # a message has no empty lines of the code around
    assert change_lines({"view": {"rows": []}}) == []
    # To a person in a messenger the place is said in words.
    words = {"diffLines": "Lines {from}–{to}", "diffLine": "Line {line}", "hunkNewFile": "new file"}.get
    assert change_lines(question, text=words)[0] == "[Lines 7–11]" and change_lines({"view": {"diff": ["@@ -0,0 +1 @@", "+a"]}}, text=words) == ["[new file]", "+a"]
    assert change_lines({"view": {"diff": ["@@ -9 +8 @@", "-a", "+b", "@@ -1,20 +0,0 @@"]}}, text=words) == ["[Line 8]", "-a", "+b", "[Lines 1–20]"]


def test_the_engines_own_card_shows_the_call_itself():
    patch = "--- /dev/null\n+++ b/hello.txt\n@@ -0,0 +1 @@\n+привет"
    message = ("Разрешение инструмента\napply_patch\npatch:\n  --- /dev/null\n  +++ b/hello.txt\n  @@ -0,0 +1 @@\n  +привет\n"
               f"fuzzy: true\n\n{LEGEND}")
    view = question_view(message, call={"name": "apply_patch", "args": {"patch": patch, "fuzzy": True}})
    assert view["title"] == "Разрешение инструмента: apply_patch"
    assert view["rows"] == [["patch", patch], ["fuzzy", "true"]] and view["args"] == 2 and view["notes"] == []
    # A console command: the command is the card's first fact, its other arguments follow.
    command = "Set-Content -Path private/secret.txt -Value x"
    reason = "Confirmation required by rule: write_file(private/*) (the command names private/secret.txt)"
    text = f"Разрешение инструмента\nterminal_run\ncommand: {command}\ntimeout_seconds: 30\n{reason}\n\n{LEGEND}"
    view = question_view(text, command, call={"name": "terminal_run", "args": {"command": command, "timeout_seconds": 30}},
                         reason=reason)
    assert view["title"] == "Разрешение инструмента: terminal_run"
    assert view["rows"] == [["$", command], ["timeout_seconds", "30"]] and view["args"] == 1
    assert view["notes"] == [reason]
    assert "{'command'" not in json.dumps(view) and "requires confirmation" not in json.dumps(view)
    # What the agent says a command is for stands above the command on the page: not a fact too.
    view = question_view(text, command, call={"name": "run_command", "args": {"cmd_command": command, "description": "Write it"}})
    assert view["rows"] == [["$", command]]


def test_a_rules_reason_is_told_in_the_interfaces_language():
    from sim_gui.engine.worker import Worker
    worker = Worker.__new__(Worker)
    worker.options = {"language": "ru"}
    told = worker.card_reason("Confirmation required by rule: write_file(private/*) (the command names private/secret.txt)")
    assert told == "Твоё правило write_file(private/*) требует разрешения: в команде названо private/secret.txt."
    assert worker.card_reason("Confirmation required by rule: edit_file(private/*) (the call names private/a (1).txt)") == \
        "Твоё правило edit_file(private/*) требует разрешения: в вызове названо private/a (1).txt."
    assert worker.card_reason("Confirmation required by rule: read_file(*.env) (the folder src is too large to look through, and files the rule "
                              "closes may be in it)") == ("Твоё правило read_file(*.env) требует разрешения: папка src слишком велика, чтобы просмотреть "
                                                          "её целиком, в ней могут быть файлы, закрытые правилом.")
    assert worker.card_reason("Confirmation required by rule: edit_file(config/**)") == "Твоё правило edit_file(config/**) требует разрешения."
    assert worker.card_reason("A change inside .git can make git run programs.") == "A change inside .git can make git run programs."
    assert worker.card_reason("") == ""


@ENGINE
def test_a_plan_is_approved_as_written_and_the_app_hears_the_mode_it_went_back_to(tmp_path, api):  # noqa: F811
    def main(messages):
        since = after_last_user(messages)
        if "Plan it" in str(since[0].get("content")) and not any(m.get("role") == "tool" for m in since):
            return "exit_plan_mode", {"approved_plan": PLAN}
        return None
    api.main_script = main
    client = Client(tmp_path, api, mode="agent", permission="acceptEdits")
    try:
        # The mode picked in the app: no enter_plan_mode came before the plan.
        client.send(type="permission", mode="plan")
        client.send(type="send", text="Plan it", planning=False)
        question = client.until("question", timeout=60)["payload"]
        assert question["purpose"] == "plan" and question["plan"] == PLAN
        shown = json.dumps(question["view"], ensure_ascii=False)
        assert "import csv" not in shown and "stdout" not in shown
        client.send(type="answer", id=question["id"], value="y")
        # Approved: the engine went back to the mode plan mode was entered from, and says so.
        assert client.until("permission_mode", timeout=60)["payload"] == "acceptEdits"
        client.until("turn_finished", timeout=60)
        result = next(event["payload"] for event in client.seen
                      if event["type"] == "tool_result" and event["payload"].get("name") == "exit_plan_mode")
        assert "approved by the user" in result["content"] and "Enter plan mode" not in result["content"]
    finally:
        client.close()


@ENGINE
def test_the_bridge_follows_the_engines_mode(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    sid = session["id"]
    bridge.processes[sid] = FakeProcess()
    bridge.process_options[sid] = {"permission_mode": "plan"}
    session["options"]["permission_mode"] = "plan"
    try:
        bridge.receive(sid, {"type": "permission_mode", "payload": "default"})
        assert session["options"]["permission_mode"] == "default" and bridge.process_options[sid]["permission_mode"] == "default"
        bridge.receive(sid, {"type": "permission_mode", "payload": "anything"})
        assert session["options"]["permission_mode"] == "default"
    finally:
        bridge.close()


# -- An MCP tool's result is shown as its text ---------------------------------------------------
def test_an_mcp_result_is_its_text_not_a_python_list(tmp_path):
    from langchain_core.messages.content import create_image_block
    from agent_sim.models.agent.run import AgentModel
    from sim_gui.services.outputs import Outputs
    blocks = [{"type": "text", "text": "HTTP 200 OK\nURL: https://example.com\n\nExample Domain", "id": "lc_0b3d"}]
    assert AgentModel._result_text(blocks) == "HTTP 200 OK\nURL: https://example.com\n\nExample Domain"
    assert AgentModel._result_text("plain") == "plain"
    # A picture stays in the list: the app takes it out for the chat.
    picture = [{"type": "text", "text": "A chart"}, {"type": "image", "data": "AAAA"}]
    assert AgentModel._result_text(picture) == str(picture)
    outputs = Outputs(tmp_path / "runtime")
    # Under either name: the client's adapter renamed it once, and no screenshot was shown in a chat any more.
    dot = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jWZkAAAAASUVORK5CYII="
    for shot in ({"type": "image", "data": dot, "mimeType": "image/png"}, dict(create_image_block(base64=dot, mime_type="image/png"))):
        for content in ([{"type": "text", "text": "The screen"}, shot], str([{"type": "text", "text": "The screen"}, shot])):
            shown = outputs.capture({"name": "screenshot", "content": content})
            assert len(shown["media"]) == 1 and shown["content"] == "The screen\n[Image]"
    # An engine that still sends the list as Python text, and a subagent's result (the list itself).
    for content in (str(blocks), blocks):
        shown = outputs.capture({"name": "fetch", "content": content})["content"]
        assert shown == "HTTP 200 OK\nURL: https://example.com\n\nExample Domain"
    assert outputs.capture({"name": "run", "content": "[1, 2, 3]"})["content"] == "[1, 2, 3]"


# -- "Continue" after "Stop" ---------------------------------------------------------------------
def test_what_a_continued_answer_repeats_at_the_seam_is_taken_out():
    from sim_gui.services.store import mend_continuation, seam
    assert seam("Дорогой друг. Если это", "Если это письмо дошло, значит я жива.") == ("Дорогой друг. Если это", " письмо дошло, значит я жива.")
    assert seam("She said it was", " time to go.") is None  # it went on as asked
    assert seam("in the", "then they left") == ("in the ", "then they left")  # no repeat: two words that met
    assert seam("почему за", "заводную пружину крутят") == ("почему ", "заводную пружину крутят")  # a word cut in two
    assert seam("He stopped.", "\n\nThen he went on.") is None and seam("It was 4", "2 degrees") == ("It was 4 ", "2 degrees")
    story = "# The attic clock\n\nIt had not ticked for forty years, and nobody in the house remembered who wound it last."
    assert seam(story, story + " Then, one night, it struck.") == ("", story + " Then, one night, it struck.")
    # The same block went on (a model that does not reason).
    message = {"blocks": [{"type": "content", "text": "Дорогой друг. Если этоЕсли это письмо дошло."}],
               "continued": {"block": 0, "length": len("Дорогой друг. Если это")}}
    assert mend_continuation(message) and message["blocks"][0]["text"] == "Дорогой друг. Если это письмо дошло."
    assert "continued" not in message
    # Reasoning stood between the two parts: the answer is one text again, after the reasoning.
    message = {"blocks": [{"type": "content", "text": "Дорогой друг. Если это"}, {"type": "thinking", "text": "Go on."},
                          {"type": "content", "text": "Если это письмо дошло."}], "continued": {"block": 0, "length": 22}}
    assert mend_continuation(message)
    assert [block["type"] for block in message["blocks"]] == ["thinking", "content"]
    assert message["blocks"][1]["text"] == "Дорогой друг. Если это письмо дошло."
    # Nothing repeated: the two parts are still one text, after the reasoning.
    message = {"blocks": [{"type": "content", "text": "На этот чердак"}, {"type": "thinking", "text": "Go on."},
                          {"type": "content", "text": "не бывает с первого раза."}], "continued": {"block": 0, "length": 14}}
    assert mend_continuation(message) and [block["type"] for block in message["blocks"]] == ["thinking", "content"]
    assert message["blocks"][1]["text"] == "На этот чердак не бывает с первого раза."
    # Tools between them: the agent did more than continue, nothing is touched.
    message = {"blocks": [{"type": "content", "text": "Reading it"}, {"type": "tool", "name": "read_file"},
                          {"type": "content", "text": "Reading it again."}], "continued": {"block": 0, "length": 10}}
    assert not mend_continuation(message) and len(message["blocks"]) == 3


@ENGINE
def test_continue_asks_for_the_next_words_only_and_marks_where_the_answer_stood(tmp_path, monkeypatch):
    app, bridge, session = bridge_with_chat(tmp_path)
    sid = session["id"]
    process = FakeProcess()

    def start(chat, options):
        bridge.processes[chat["id"]] = process
        bridge.process_options[chat["id"]] = dict(options)
        return process

    monkeypatch.setattr(bridge, "start_process", start)
    partial = "# Чердачные часы\n\n" + "Они не шли сорок лет. " * 60 + "Если это"
    session["messages"].append({"id": "a1", "role": "assistant", "cancelled": True, "blocks": [{"type": "content", "text": partial}]})
    try:
        bridge.continue_answer({"id": sid})
        answer = session["messages"][-1]
        assert answer["continued"] == {"block": 0, "length": len(partial)} and "cancelled" not in answer
        sent = next(row for row in process.written if row.get("type") == "send")["text"]
        assert "from the exact place" in sent and "add no heading" in sent
        # Only the answer's last lines go with the request: the whole of it is in the conversation.
        assert sent.endswith(partial[-600:]) and "# Чердачные часы" not in sent
        bridge.receive(sid, {"type": "content", "payload": "Если это письмо дошло, я жива."})
        bridge.receive(sid, {"type": "turn_finished"})
        assert answer["blocks"][0]["text"].endswith("Если это письмо дошло, я жива.") and "continued" not in answer
        assert "Если этоЕсли" not in answer["blocks"][0]["text"]
    finally:
        bridge.close()


# -- The cache mark's causes ------------------------------------------------------------------------
def worker_for_usage():
    from sim_gui.engine.worker import Worker
    worker = Worker.__new__(Worker)
    worker.turn_usage = {"calls": 0, "prompt": 0, "completion": 0}
    worker.turn_cache, worker.cache_held, worker.cache_prompt, worker.cache_reasoned = [], None, None, False
    worker.turn_speed, worker.meter, worker.turn_prompt, worker.server_tokens = 0, None, None, 0
    worker.turn_cost, worker.turn_provider = {"usd": 0.0, "calls": 0}, ""  # what the turn cost, who served it
    worker.cache_provider, worker.turn_switches = "", []
    worker.provider, worker.model_host = "", ""  # a server of the user's own
    return worker


def test_an_answer_that_reasoned_is_not_counted_as_lost_cache():
    worker = worker_for_usage()
    # A chat's first answer: 238 tokens of prompt, 338 written, reasoning first.
    worker.on_usage({"prompt": 238, "completion": 338, "cached": 0, "fresh": 238, "reasoned": True, "cause": "first"})
    # The next turn: the server found the last prompt; the answer's reasoning never came back to it.
    worker.turn_usage, worker.turn_cache = {"calls": 0, "prompt": 0, "completion": 0}, []
    worker.on_usage({"prompt": 469, "completion": 30, "cached": 234, "fresh": 235, "reasoned": True, "cause": ""})
    assert worker.turn_cache[-1]["lost"] == 0
    # Inside a turn the reasoning goes back with the tool call, so the whole answer is in the cache.
    worker.on_usage({"prompt": 900, "completion": 40, "cached": 120, "fresh": 780, "reasoned": False, "cause": ""})
    assert worker.turn_cache[-1]["lost"] == 469 + 30 - 120
    # An answer without reasoning is found whole at the next turn; what is missing then is lost.
    worker.turn_usage, worker.turn_cache = {"calls": 0, "prompt": 0, "completion": 0}, []
    worker.on_usage({"prompt": 1500, "completion": 20, "cached": 100, "fresh": 1400, "cause": ""})
    assert worker.turn_cache[-1]["lost"] == 900 + 40 - 100


def test_a_compactions_summary_is_not_the_agents_last_request():
    from agent_sim.core.summarize import SUMMARIZING
    from sim_gui.engine import model_gate
    model_gate.CACHE_SEEN.clear()
    system = {"role": "system", "content": "You are an agent."}
    tools = [{"name": "read_file"}]
    first = {"model": "m", "tools": tools, "messages": [system, {"role": "user", "content": "Read the files"},
                                                        {"role": "assistant", "content": "Read."}, {"role": "user", "content": "Go on"}]}
    assert model_gate.call_facts(first)["cause"] == "first"
    token = SUMMARIZING.set(True)
    try:
        summary = model_gate.call_facts({"model": "m", "messages": [{"role": "system", "content": "You write summaries."},
                                                                    {"role": "user", "content": "Summarize."}]})
    finally:
        SUMMARIZING.reset(token)
    assert summary.get("summary") is True and "cause" not in summary
    after = {"model": "m", "tools": tools, "messages": [system, {"role": "system", "name": "context_summary", "content": "Summary."},
                                                        {"role": "user", "content": "Go on"}]}
    assert model_gate.call_facts(after)["cause"] == "history"


def test_the_servers_own_speed_is_kept_for_an_answer_too_short_to_time():
    from sim_gui.engine import model_gate
    from sim_gui.engine.turn_support import Speed
    usage = model_gate.usage_of({"timings": {"prompt_n": 20, "cache_n": 400, "predicted_n": 30, "predicted_per_second": 66.24}})
    assert usage["speed"] == 66.2 and usage["completion"] == 30
    assert "speed" not in model_gate.usage_of({"timings": {"prompt_n": 20, "cache_n": 400, "predicted_n": 30}})
    short = Speed()
    short.event(10.0, "content", "Матвей")
    assert short.rate(30) == 0  # nothing to time: the app shows the server's figure, or none
