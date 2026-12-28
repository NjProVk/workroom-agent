"""A real engine: a command no pattern can hold for, allowed until the end of the chat, runs again unasked; any other one is asked about."""
from __future__ import annotations

from test_worker_integration import Client, api, pytestmark  # noqa: F401


def test_a_line_with_brackets_is_allowed_word_for_word(tmp_path, api):  # noqa: F811
    lines = ['echo "(3 passed)"', 'echo "(3 passed)"', 'echo "(4 passed)"']

    def script(messages):
        began = max(number for number, message in enumerate(messages) if message.get("role") == "user")
        done = sum(message.get("role") == "tool" for message in messages[began:])
        return ("run_command", {"cmd_command": lines[done], "description": f"step {done}"}) if done < len(lines) else None
    api.main_script = script
    client = Client(tmp_path, api, mode="agent", extra_options={"planning_enabled": False})
    try:
        client.send(type="send", text="Check it", planning=False)
        first = client.until("question")["payload"]
        assert first["call"]["allow"] == [] and first["call"]["same"].startswith("=") and first["view"]["rows"][0] == ["$", lines[0]]
        client.send(type="permission_rules", allow=[f"run_command({first['call']['same']})"], ask=[], deny=[])  # as Bridge.allow_here does
        client.send(type="answer", id=first["id"], value="y")
        second = client.until("question")["payload"]
        assert second["call"]["args"]["cmd_command"] == lines[2] and second["call"]["same"] != first["call"]["same"]
        ran = [str(event["payload"]) for event in client.seen if event["type"] == "tool_result"]
        assert len(ran) == 2 and all("(3 passed)" in result for result in ran)  # the same one again, and nobody was asked
        client.send(type="answer", id=second["id"], value="n")
        client.until("turn_finished")
    finally:
        client.close()
