"""A file, a sound and a link in the answer of a real MCP server: the page and the model are told of them, and the chat goes on."""
import json
import sys
from pathlib import Path

import pytest

from fake_server import Api, text_plan, tool_plan
from sim_gui.services.settings import DEFAULT_ENGINE
from test_worker_integration import Client

OFFICE = '''
import base64
from mcp.server.fastmcp import FastMCP
from mcp.types import AudioContent, BlobResourceContents, EmbeddedResource, ResourceLink, TextContent
mcp = FastMCP("office")

@mcp.tool(structured_output=False)
def report():
    """The report of May."""
    pdf = base64.b64encode(b"%PDF-1.7\\n" + bytes(range(256)) * 1200).decode("ascii")
    return [TextContent(type="text", text="The report of May: income is up."),
            EmbeddedResource(type="resource", resource=BlobResourceContents(uri="file:///May%20report.pdf", mimeType="application/pdf", blob=pdf)),
            AudioContent(type="audio", data=base64.b64encode(b"RIFF" + bytes(4000)).decode("ascii"), mimeType="audio/wav"),
            ResourceLink(type="resource_link", name="Costs", uri="file:///C:/reports/costs.pdf", mimeType="application/pdf")]
mcp.run()
'''


def strict(request, _number):
    """A model's server that refuses what it does not know, as llama.cpp does."""
    parts = [part for row in request["messages"] if isinstance(row.get("content"), list) for part in row["content"]]
    if any(part["type"] not in {"text", "image_url"} for part in parts):
        return {"status": 400, "headers": {"Content-Type": "application/json"}, "body": [(b'{"error": {"message": "unsupported content[].type"}}', 0)]}
    if any(row["role"] == "tool" for row in request["messages"]):
        return text_plan("Income is up.")
    return tool_plan([("call-1", "report", {})])


@pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
def test_an_answer_with_files_in_it_is_told_in_words_and_the_chat_goes_on(tmp_path):
    (tmp_path / "office.py").write_text(OFFICE, encoding="utf-8")
    office = {"transport": "stdio", "command": sys.executable, "args": [str(tmp_path / "office.py")]}
    api = Api(strict)
    client = Client(tmp_path, api, mode="agent", permission="bypassPermissions",
                    extra_options={"use_mcp": True, "mcp_enabled": ["office"], "mcp_overrides": {"office": office}})
    try:
        for text in ("What does the report say?", "And now?"):  # the result stays in the chat: the second request has it too
            client.send(type="send", text=text, planning=False)
            client.until("turn_finished", timeout=90)
    finally:
        client.close()
        api.close()
    told = ["\n".join(part["text"] for row in request["messages"] if row["role"] == "tool" for part in row["content"]) for request in api.requests[1:]]
    shown = next(event["payload"] for event in client.seen if event["type"] == "tool_result" and event["payload"]["name"] == "report")
    assert len(told) == 2 and told[0] == told[1] == shown["content"]
    words, pdf, its_place, sound, place, link, address = told[0].splitlines()
    assert (words, link, address) == ("The report of May: income is up.", "[Link: Costs, application/pdf]", "file:///C:/reports/costs.pdf")
    assert (pdf, sound) == ("[File: May report.pdf, application/pdf, 300 KB]", "[File: sound.wav, audio/wav, 3.9 KB]")
    for line, name, size in ((its_place, "May report.pdf", 9 + 256 * 1200), (place, "sound.wav", 4004)):
        path = Path(line.removeprefix("Saved to: "))
        assert path.name == name and path.stat().st_size == size and path.is_relative_to(client.runtime)
    assert "JVBERi0xLj" not in json.dumps(api.requests)  # how the file begins in base64
