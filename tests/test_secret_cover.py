"""The user's secrets on their own screen: a tool's answer reaches the page with signs in place of them."""
import json

import pytest

from sim_gui.services.outputs import Outputs
from test_qt_bridge import bridge_with_chat

WORD, TOKEN = "cupcake_" + "now", "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
SIGN = "[[SECRET:shop_password]]"


def step(result, **more):
    return {"type": "tool", "name": "read_file", "state": "done", "args": {"path": ".env"}, "result": result, **more}


@pytest.fixture
def chat(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path, {"ollama_host": "http://127.0.0.1:8080/v1", "model": "m"})
    session["options"].update(ollama_host="http://127.0.0.1:8080/v1", model="m")
    desk = bridge.lock_desk.secret_desk
    desk.call("secrets_save", {"name": "shop password", "kind": "password", "source": "kept", "value": WORD}, str(tmp_path))
    session["messages"].append({"id": "a1", "role": "assistant", "blocks": [step(f"DB_PASSWORD={WORD}\nGIT={TOKEN}\n"), {"type": "content", "text": "Read."}]})
    said = []
    bridge.changed.connect(said.append)
    bridge.response.connect(said.append)

    def ask(method, **args):
        import time
        bridge.request(json.dumps({"id": "q", "method": method, "args": {"id": session["id"], **args}}))
        until = time.monotonic() + 15
        while time.monotonic() < until:
            app.processEvents()
            answer = next((row for row in map(json.loads, said) if row.get("id") == "q"), None)
            if answer:
                said[:] = [row for row in said if json.loads(row).get("id") != "q"]
                assert answer["error"] is None, answer["error"]
                return answer["result"]
            time.sleep(0.005)
        raise AssertionError("no answer")
    ask("bootstrap", incremental=True)
    ask("get_session")
    said.clear()
    yield bridge, session, said, ask, desk
    bridge.close()


def test_a_step_opens_with_a_sign_and_the_sign_with_a_click(chat):
    bridge, session, said, ask, _desk = chat
    whole = json.dumps(session)
    shown = ask("chat_step", message_id="a1", index=0)
    assert shown["result"] == f"DB_PASSWORD={SIGN}\nGIT={TOKEN}\n"  # what looks like a key is hidden from no model here
    assert ask("secrets_peek", mark=SIGN) == WORD
    assert ask("secrets_peek", mark="[[SECRET:nobody]]") == "" and ask("secrets_peek", mark="x") == ""
    assert json.dumps(session) == whole and WORD not in "".join(said)
    bridge.settings.save({"secret_mask": "all"})
    result = ask("chat_step", message_id="a1", index=0)["result"]
    mark = result.split("GIT=")[1].strip()
    assert TOKEN not in result and mark.startswith("[[SECRET_") and ask("secrets_peek", mark=mark) == TOKEN
    # After a restart nobody has seen that step yet, and the sign the model wrote still opens.
    bridge.lock_desk.secret_desk.cover.masks.clear()
    assert ask("secrets_peek", mark=mark) == TOKEN


def test_a_turn_at_work_shows_none_either(chat):
    bridge, session, said, _ask, _desk = chat
    session["messages"].append({"id": "a2", "role": "assistant", "blocks": []})
    session["subagents"] = {"g": {"id": "g", "name": "Helper", "status": "running", "messages": [{"id": "g1", "role": "assistant", "blocks": []}]}}
    bridge.mark(session)
    bridge.publish_dirty()
    session["messages"][-1]["blocks"].append(step(f"password={WORD}", state="running"))
    bridge.mark(session)
    bridge.publish_dirty()
    session["messages"][-1]["blocks"][-1].update(state="done")
    bridge.mark(session)
    bridge.publish_dirty()
    bridge.mark(session, True)  # the whole chat, its last step with all its words
    text = "".join(said)
    assert SIGN in text and WORD not in text and len(said) >= 4


def test_a_subagents_transcript_too(chat):
    bridge, session, said, ask, _desk = chat
    session["subagents"] = {"g": {"id": "g", "name": "Helper", "status": "running", "messages": [{"id": "g1", "role": "assistant", "blocks": [step(f"password={WORD}")]}]}}
    assert ask("subagent_messages", subagent_id="g")[0]["blocks"][0]["result"] == "password=" + SIGN
    session["subagents"]["g"]["messages"][0]["blocks"].append(step(f"again: password={WORD}"))
    bridge.dirty_agents.setdefault(session["id"], set()).add("g")
    bridge.mark(session)
    bridge.publish_dirty()
    assert "again: password=" + SIGN in "".join(said) and WORD not in "".join(said)


@pytest.mark.parametrize("before", [3990, 3985, 4000, 100])
def test_a_long_answer_shows_no_half_of_one_at_its_edges(chat, before):
    bridge, session, _said, ask, _desk = chat
    text = "x" * (before - 10) + "\npassword=" + WORD + "\n" + ("line of words\n" * 1700) + "password=" + WORD + "\n" + "tail\n" * 3000 + "password=" + WORD
    long = Outputs(bridge.settings.directory / "runtime" / session["id"]).capture({"name": "read_file", "content": text})
    session["messages"][-1]["blocks"][0] = step(long["content"], output=long["output"], result_chars=long["result_chars"])
    shown = ask("chat_step", message_id="a1", index=0)
    parts, at = [shown["result"]], shown["output"]["preview_chars"]
    assert at >= 4000
    for limit in (24010, 7, 24000, 24000):
        page = ask("tool_output", output_id=long["output"]["id"], offset=at, limit=limit, path=".env")
        parts.append(page["text"])
        assert page["next_offset"] + page["remaining_chars"] == len(text) and (page["next_offset"] > at or at == len(text))
        at = page["next_offset"]
    assert "".join(parts) == text.replace(WORD, SIGN) and all(WORD[:4] not in part for part in parts)


def test_what_a_model_may_see_the_user_sees_too(chat):
    bridge, session, _said, ask, desk = chat
    plain = session["messages"][1]["blocks"][0]["result"]
    desk.call("secrets_mode", {"mode": "cloud"})
    assert ask("chat_step", message_id="a1", index=0)["result"] == plain  # the model is on this computer
    session["options"]["ollama_host"] = "https://api.example.com/v1"
    assert SIGN in ask("chat_step", message_id="a1", index=0)["result"]
    desk.call("secrets_cover", {"on": False})
    assert ask("chat_step", message_id="a1", index=0)["result"] == plain and ask("secrets_peek", mark=SIGN) == ""
    assert desk.view()["covered"] is False


def test_a_change_of_the_secrets_reaches_the_steps_the_page_has(chat):
    _bridge, _session, said, ask, desk = chat
    held = ask("get_session")["messages"][1]["blocks"][0]["held"]
    ask("secrets_cover", on=False)
    news = [json.loads(row) for row in said if json.loads(row).get("type") == "session"]
    assert news and news[-1]["payload"]["messages"][1]["blocks"][0]["held"] != held
