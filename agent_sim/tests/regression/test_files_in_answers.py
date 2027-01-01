"""A model's server takes words and pictures. What else an MCP server puts into its answer (a file, a sound, a drawing, a link to a file)
is kept in the session's folder or told in words: its bytes are no words, and neither the answer nor the chat breaks over it."""
import asyncio
import base64
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from mcp.types import (AudioContent, BlobResourceContents, CallToolResult, EmbeddedResource, ImageContent, ResourceLink, TextContent,
                       TextResourceContents)

from agent_sim.core import tool_results
from agent_sim.core.chat_client import ChatOpenAI
from agent_sim.core.permissions import PermissionContext, isolated_permissions, resolve_file_path
from agent_sim.mcp_client import given_files

WORDS = TextContent(type="text", text="The report of May: income is up by 12 %.")
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jWZkAAAAASUVORK5CYII=")
PDF = b"%PDF-1.7\n" + bytes(range(256)) * 40
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><rect width="9" height="9"/></svg>'
SOUND = b"RIFF\x24\x00\x00\x00WAVEfmt " + bytes(40)


def letters(data):
    return base64.b64encode(data).decode("ascii")


def embedded(data, uri="file:///reports/May%20report.pdf", kind="application/pdf"):
    return EmbeddedResource(type="resource", resource=BlobResourceContents(uri=uri, mimeType=kind, blob=letters(data)))


def answer(*content):
    """What the agent is given of this answer of a server."""
    async def call_tool(name, arguments):
        return CallToolResult(content=list(content))
    session = SimpleNamespace(call_tool=call_tool)
    given_files.keep(session)
    return asyncio.run(session.call_tool("report", {})).content


def kept(told):
    assert told.type == "text"
    return Path(told.text.partition("]\nSaved to: ")[2])


@pytest.mark.parametrize("block,data,name,kind", [
    (embedded(PDF), PDF, "May report.pdf", "application/pdf"),
    (embedded(PDF, "file:///%C3%9Cbersicht.pdf"), PDF, "\u00dcbersicht.pdf", "application/pdf"),
    (AudioContent(type="audio", data=letters(SOUND), mimeType="audio/wav"), SOUND, "sound.wav", "audio/wav"),
    (ImageContent(type="image", data=letters(SVG), mimeType="image/svg+xml"), SVG, "picture.svg", "image/svg+xml")])
def test_a_file_is_kept_and_its_place_is_told(block, data, name, kind):
    words, told = answer(WORDS, block)
    path = kept(told)
    assert words == WORDS and path.name == name and path.read_bytes() == data
    assert told.text.startswith(f"[File: {name}, {kind}, ") and letters(data)[:40] not in told.text
    with isolated_permissions(PermissionContext(avoid_permission_prompts=True)):  # the agent reads it, and nobody is asked
        assert resolve_file_path(path, operation="read") == path.resolve()


def test_a_file_that_comes_again_is_kept_once_and_another_of_its_name_beside_it():
    first, again, other = (kept(answer(embedded(data))[0]) for data in (PDF, PDF, PDF + b"more"))
    assert first == again != other and other.parent == first.parent and other.suffix == ".pdf"
    assert first.read_bytes() == PDF and other.read_bytes() == PDF + b"more"


@pytest.mark.parametrize("uri,name", [
    ("file:///a/..%2F..%2Fevil.cmd", "evil.cmd"), ("file:///a/..%5C..%5Cevil.cmd", "evil.cmd"), ("file:///x/%2E%2E", "file.pdf"),
    ("file:///con.pdf", "_con.pdf"), ("file:///may%3A%2A.pdf", "may_.pdf"), ("file:///may%E2%80%AEfdp.exe", "may_fdp.exe"), ("report://may", "may.pdf"), ("file:///", "file.pdf"),
    ("https://example.com/may.pdf?key=1#page", "may.pdf"), ("file:///" + "a" * 300 + ".pdf", "a" * 96 + ".pdf"),
    ("file:///may." + "b" * 300, "may." + "b" * 92 + ".pdf")])
def test_a_servers_name_for_a_file_is_only_a_name(uri, name):
    path = kept(answer(embedded(PDF, uri))[0])
    assert path.name == name and path.parent == tool_results.get_session_dir() / given_files.FOLDER


def test_a_link_is_told_in_words():
    def link(uri, **more):
        return ResourceLink(**{"type": "resource_link", "name": "May", "uri": uri, **more})
    told = answer(WORDS, link("file:///C:/reports/may.pdf", description="Income and costs", mimeType="application/pdf", size=2048),
                  link("file:///C:/reports/chart.png", mimeType="image/png"), link("notes://12"))
    assert told[0] == WORDS and [one.text for one in told[1:]] == [
        "[Link: May, Income and costs, application/pdf, 2 KB]\nfile:///C:/reports/may.pdf", "[Link: May, image/png]\nfile:///C:/reports/chart.png",
        "[Link: May]\nnotes://12"]


def test_words_and_pictures_stay_as_they_came():
    whole = [WORDS, ImageContent(type="image", data=letters(PNG), mimeType="image/png"), embedded(PNG, "file:///shot.png", "image/png"),
             EmbeddedResource(type="resource", resource=TextResourceContents(uri="file:///may.csv", mimeType="text/csv", text="May;120")),
             ResourceLink(type="resource_link", name="Chart", uri="https://example.com/chart.png", mimeType="image/png")]
    assert answer(*whole) == whole
    assert not (tool_results.get_session_dir() / given_files.FOLDER).exists()


def test_a_file_that_cannot_be_kept_is_said_so_and_the_rest_of_the_answer_comes(monkeypatch):
    broken = EmbeddedResource(type="resource", resource=BlobResourceContents(uri="file:///may.pdf", mimeType="application/pdf", blob="no base64!"))

    def full():
        raise OSError("No space left on device")
    words, told = answer(WORDS, broken)
    assert words == WORDS and told.text.startswith("[File: may.pdf, application/pdf]\nIt could not be saved: ")
    monkeypatch.setattr(given_files, "get_session_dir", full)
    words, told = answer(WORDS, embedded(PDF))
    assert words == WORDS and "It could not be saved: No space left on device" in told.text


@pytest.mark.parametrize("block", [
    {"type": "file", "url": "file:///C:/reports/may.pdf", "mime_type": "application/pdf"},
    {"type": "file", "base64": letters(PDF), "mime_type": "application/pdf"}, {"type": "file", "base64": letters(PDF)},
    {"type": "image", "url": "file:///C:/reports/chart.png", "mime_type": "image/png"},
    {"type": "image", "base64": letters(SVG), "mime_type": "image/svg+xml"}])
def test_a_chat_with_such_a_block_in_it_goes_on(block):
    """Kept there by versions up to 0.14.1, or returned by a tool of one's own: every request of the chat failed from then on."""
    sent = []

    def server(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "1", "object": "chat.completion", "model": "m", "choices": [
            {"index": 0, "message": {"role": "assistant", "content": "Yes."}, "finish_reason": "stop"}]})
    result = ToolMessage([{"type": "text", "text": WORDS.text}, block], tool_call_id="a", name="report")
    model = ChatOpenAI(model="m", base_url="http://model.invalid/v1", api_key="k", max_retries=0, http_client=httpx.Client(transport=httpx.MockTransport(server)))
    history = [HumanMessage("The report?"), AIMessage("", tool_calls=[{"id": "a", "name": "report", "args": {}}]), result, HumanMessage("And now?")]
    assert model.invoke(history).content == "Yes."
    whole = json.dumps(sent[0]["messages"])
    parts = [part["type"] for row in sent[0]["messages"] if isinstance(row["content"], list) for part in row["content"]]
    assert WORDS.text in whole and set(parts) <= {"text"} and letters(PDF)[:40] not in whole and letters(SVG)[:40] not in whole
    assert result.content[1] == block  # the history stays as it is
