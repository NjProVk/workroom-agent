"""The chat's context breakdown adds up with what the model server counted, and says what left it; the meter says how full the
context is between two such counts, a picture from a tool in it too."""
import json
import sys
from types import SimpleNamespace

import pytest

from fake_server import Api, text_plan, tool_plan
from sim_gui.engine import context_breakdown
from sim_gui.services.settings import DEFAULT_ENGINE
from test_worker_integration import Client

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")


def test_between_turns_the_breakdown_takes_the_servers_figure():
    assert context_breakdown.server_figure(SimpleNamespace(meter=None, next_start=48213)) == 48213
    # While a turn runs, its messages are not in the history yet: no figure to size to.
    assert context_breakdown.server_figure(SimpleNamespace(meter=object(), next_start=48213)) is None
    assert context_breakdown.server_figure(SimpleNamespace(meter=None, next_start=None)) is None


def test_the_last_turns_tool_calls_and_results_are_counted_apart():
    calls = [{"name": "read_file", "args": {"path": "app.py"}, "result": "print('hi')"},
             {"name": "run_command", "args": {"command": "pytest"}, "result": ""}]
    worker = SimpleNamespace(options={}, previous_tools=calls)
    dropped = context_breakdown.dropped_text(worker)
    assert any("read_file" in row for row in dropped) and "print('hi')" in dropped and "" not in dropped
    # Settings -> Agent keeps the whole turn: nothing left the context.
    assert context_breakdown.dropped_text(SimpleNamespace(options={"keep_turn_tools": True}, previous_tools=calls)) == []


# -- A picture from a tool, between two counts of the server -----------------------------------------
# What the engine sets aside for a message with a picture (agent_sim/core/summarize.py): servers count one their own way.
PICTURE = 1024
CAMERA = '''
import base64, random, struct, zlib
from mcp.server.fastmcp import FastMCP
from mcp.types import ImageContent, TextContent
mcp = FastMCP("camera")

def part(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

@mcp.tool(structured_output=False)
def look():
    """The screen as a picture: noise, which does not get smaller, so 320 by 320 dots are 300 KB."""
    rows = b"".join(b"\\0" + random.randbytes(960) for _ in range(320))
    png = (b"\\x89PNG\\r\\n\\x1a\\n" + part(b"IHDR", struct.pack(">IIBBBBB", 320, 320, 8, 2, 0, 0, 0))
           + part(b"IDAT", zlib.compress(rows, 1)) + part(b"IEND", b""))
    return [TextContent(type="text", text="The screen: one window, a table of 12 rows."),
            ImageContent(type="image", data=base64.b64encode(png).decode("ascii"), mimeType="image/png")]
mcp.run()
'''


def tokens(prompt, completion):
    return {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion}


def looked(tmp_path, model, **options):
    """What the app was told in a turn of a model that looks at the screen through a server of the user's own."""
    (tmp_path / "camera.py").write_text(CAMERA, encoding="utf-8")
    camera = {"transport": "stdio", "command": sys.executable, "args": [str(tmp_path / "camera.py")]}
    api = Api(model)
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions",
                    extra_options={"use_mcp": True, "mcp_enabled": ["camera"], "mcp_overrides": {"camera": camera}, **options})
    try:
        client.send(type="send", text="What is on the screen?", planning=False)
        client.until("turn_finished", timeout=90)
        return client.seen
    finally:
        client.close()
        api.close()


def fullest(events):
    """The most the context was said to hold once the model had asked for the picture."""
    asked = next(index for index, event in enumerate(events) if event["type"] == "tool_call" and event["payload"]["name"] == "look")
    return max(event["payload"]["context_used"] for event in events[asked:]
               if event["type"] == "telemetry" and "context_used" in event["payload"])


@ENGINE
def test_a_picture_from_a_tool_fills_the_chats_context_as_a_picture_not_as_its_letters(tmp_path):
    def model(request, _number):
        if any(row["role"] == "tool" for row in request["messages"]):
            return text_plan("One window.", usage=tokens(3900, 5))
        return tool_plan([("call-1", "look", {})], usage=tokens(3000, 12))
    # The server's count of the first request and its answer, then the picture and the few words with it.
    assert 3012 + PICTURE < fullest(looked(tmp_path, model)) < 3012 + PICTURE + 200


@ENGINE
def test_a_picture_from_a_tool_fills_a_subagents_context_as_a_picture_not_as_its_letters(tmp_path):
    def model(request, _number):
        child = any("You have a separate conversation" in str(row.get("content")) for row in request["messages"])
        if any(row["role"] == "tool" for row in request["messages"]):
            return text_plan("One window.", usage=tokens(1700, 5) if child else tokens(3100, 5))
        if child:
            return tool_plan([("call-2", "look", {})], usage=tokens(800, 12))
        return tool_plan([("call-1", "delegate_task", {"task": "Look at the screen", "name": "Watcher", "agent": "general-purpose"})],
                         usage=tokens(3000, 12))
    seen = looked(tmp_path, model, subagents_enabled=True, subagents_allow_mcp=True)
    child = [event["payload"]["event"] for event in seen if event["type"] == "subagent_event"]
    assert 812 + PICTURE < fullest(child) < 812 + PICTURE + 200


def test_a_result_counts_as_the_model_is_sent_it():
    from agent_sim.core.summarize import count_tokens
    from sim_gui.engine.turn_support import result_tokens
    letters = "iVBORw0KGgoAAAANSUhEUg" * 15000
    words = {"type": "text", "text": "It's the \"screen\":\n{one} [window]", "id": "lc_1"}
    # A list of blocks, and the same list in the words of str(): that is how the agent's events carry it.
    for picture in ({"type": "image", "id": "lc_2", "base64": letters, "mime_type": "image/png"},
                    {"type": "image", "data": letters, "mimeType": "image/png"}):
        assert PICTURE < result_tokens([words, picture]) == result_tokens(str([words, picture])) < PICTURE + 100
    # What view_image of the engine returns.
    assert PICTURE < result_tokens(json.dumps({"is_vision_content": True, "screenshot_base64": letters, "url": "shot.png"})) < PICTURE + 100
    # Words are words, a list in them too; so are the letters of a picture that a tool gives as text: the model reads them all.
    for text in ("HTTP 200 OK", "[1, 2, 3]", "[{'type': 'text'", str([words]), json.dumps([{"type": "image", "data": letters}])):
        assert result_tokens(text) == count_tokens(text)
