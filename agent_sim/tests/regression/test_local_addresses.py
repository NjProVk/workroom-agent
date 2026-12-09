"""An address on this computer or the local network is reached once the user allows it.

The network server refuses such an address with a mark ({{local-address: host:port}}) and reads
the allowed ones from AGENT_WEB_ALLOW_FILE for every request; the MCP wrapper asks the user, writes
the file and calls again. Full access does not ask; a background agent cannot.
"""
import asyncio
from pathlib import Path
import sys

import pytest
from langchain_core.tools import StructuredTool

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from agent_sim.core import confirmation
from agent_sim.core.permissions import PermissionContext, isolated_permissions
from agent_sim.mcp_client import local_access
from agent_sim.mcp_client.client import wrap_mcp_tool

ADDRESS = "127.0.0.1:8080"


@pytest.fixture
def allow_file(tmp_path, monkeypatch):
    path = tmp_path / "web_allow.txt"
    monkeypatch.setenv(local_access.ENV, str(path))
    local_access.set_listed([])
    local_access.reset()
    yield path
    local_access.set_listed([])
    local_access.reset()


def network_tool(allow_file, seen, name="http_request"):
    """Answers as the network server does: refused with the mark until the file allows it."""
    def request(method: str = "GET", url: str = "") -> str:
        listed = allow_file.read_text(encoding="utf-8") if allow_file.exists() else ""
        seen.append(listed)
        if ADDRESS in listed.split():
            return "HTTP 200 OK"
        return (f"Error: blocked URL ({ADDRESS} is on this computer or the local network (127.0.0.1): the agent "
                "reaches such an address only once the user allows it {{local-address: " + ADDRESS + "}}): " + url)
    request.__name__ = name
    return wrap_mcp_tool(StructuredTool.from_function(request, name=name, description="request"),
                         require_confirmation=False, server_name="network")


def answer(monkeypatch, asked, scope):
    def confirm(message, title=None, default=True, is_allowed=None, allow_session=None, session_scope=None, **rest):
        asked.append((message, confirmation.QUESTION_EXTRA.get(), session_scope))
        if scope == "session":
            allow_session()
        return confirmation.ConfirmationDecision(scope != "refused")
    monkeypatch.setattr(confirmation, "confirm_action", confirm)


def test_allowed_for_the_session_the_address_is_asked_about_once(allow_file, monkeypatch):
    asked, seen = [], []
    answer(monkeypatch, asked, "session")
    tool = network_tool(allow_file, seen)
    with isolated_permissions(PermissionContext()):
        assert tool.invoke({"method": "GET", "url": f"http://{ADDRESS}/api"}) == "HTTP 200 OK"
        assert asyncio.run(tool.ainvoke({"method": "GET", "url": f"http://{ADDRESS}/other"})) == "HTTP 200 OK"
    # The card names the address and the request, and carries the address for "always".
    assert len(asked) == 1
    message, extra, scope = asked[0]
    assert ADDRESS in message and f"GET http://{ADDRESS}/api" in message and scope
    assert extra == {"local_address": ADDRESS}
    assert confirmation.QUESTION_EXTRA.get() is None
    assert allow_file.read_text(encoding="utf-8").split() == [ADDRESS]
    assert seen == ["", f"{ADDRESS}\n", f"{ADDRESS}\n"]


def test_allowed_once_the_address_is_open_for_that_call_only(allow_file, monkeypatch):
    asked, seen = [], []
    answer(monkeypatch, asked, "once")
    tool = network_tool(allow_file, seen)
    with isolated_permissions(PermissionContext()):
        assert asyncio.run(tool.ainvoke({"url": f"http://{ADDRESS}/api"})) == "HTTP 200 OK"
    assert seen == ["", f"{ADDRESS}\n"] and allow_file.read_text(encoding="utf-8") == ""


def test_refused_the_call_is_not_made_again(allow_file, monkeypatch):
    asked, seen = [], []
    answer(monkeypatch, asked, "refused")
    tool = network_tool(allow_file, seen)
    with isolated_permissions(PermissionContext()):
        result = tool.invoke({"url": f"http://{ADDRESS}/api"})
    assert result.startswith("Error: blocked URL") and f"The user did not allow {ADDRESS}" in result
    assert len(seen) == 1 and allow_file.read_text(encoding="utf-8") == ""


def test_full_access_does_not_ask(allow_file, monkeypatch):
    monkeypatch.setattr(confirmation, "confirm_action", lambda *a, **k: pytest.fail("full access asked"))
    seen = []
    tool = network_tool(allow_file, seen)
    with isolated_permissions(PermissionContext(mode="bypassPermissions")):
        assert tool.invoke({"url": f"http://{ADDRESS}/api"}) == "HTTP 200 OK"
    assert allow_file.read_text(encoding="utf-8").split() == [ADDRESS]


def test_the_users_list_needs_no_question(allow_file, monkeypatch):
    monkeypatch.setattr(confirmation, "confirm_action", lambda *a, **k: pytest.fail("a listed address was asked about"))
    local_access.set_listed([ADDRESS, "nas.local"])
    seen = []
    tool = network_tool(allow_file, seen)
    with isolated_permissions(PermissionContext()):
        assert tool.invoke({"url": f"http://{ADDRESS}/api"}) == "HTTP 200 OK"
    assert allow_file.read_text(encoding="utf-8").split() == [ADDRESS, "nas.local"]


def test_a_background_agent_gets_the_refusal(allow_file, monkeypatch):
    monkeypatch.setattr(confirmation, "confirm_action", lambda *a, **k: pytest.fail("a background agent asked"))
    seen = []
    tool = network_tool(allow_file, seen)
    with isolated_permissions(PermissionContext(avoid_permission_prompts=True, allow_rules=["http_request"])):
        result = tool.invoke({"url": f"http://{ADDRESS}/api"})
    assert result.startswith("Error: blocked URL") and len(seen) == 1


def test_another_tools_text_is_not_asked_about(allow_file, monkeypatch):
    monkeypatch.setattr(confirmation, "confirm_action", lambda *a, **k: pytest.fail("asked for another tool"))
    seen = []
    tool = network_tool(allow_file, seen, name="read_page")
    with isolated_permissions(PermissionContext()):
        assert "{{local-address:" in tool.invoke({"url": f"http://{ADDRESS}/api"})
    assert len(seen) == 1
