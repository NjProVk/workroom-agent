"""What the pages of rules and MCP servers ask of the app: a server renamed keeps its keys and rules, and a chosen
folder is told from the project the way the agent's paths are."""
import json

import pytest
from PySide6.QtWidgets import QFileDialog

from sim_gui.services.settings import DEFAULT_ENGINE
from test_qt_bridge import bridge_with_chat

pytestmark = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")


@pytest.fixture
def app(tmp_path, monkeypatch):
    # No window of the system's opens from a test, whatever is asked for.
    for name in ("getOpenFileName", "getExistingDirectory"):
        monkeypatch.setattr(QFileDialog, name, lambda *a, **k: pytest.fail("a system window was asked for"))
    _qt, bridge, session = bridge_with_chat(tmp_path)
    replies = []
    bridge.response.connect(lambda raw: replies.append(json.loads(raw)))

    def ask(method, **args):
        replies.clear()
        bridge.request(json.dumps({"id": "x", "method": method, "args": args}))
        return replies[-1] if replies else {}
    bridge.ask, bridge.chat = ask, session
    yield bridge
    bridge.close()


def test_a_renamed_server_keeps_its_keys_and_takes_its_rules_along(app):
    config = {"transport": "stdio", "command": "npx", "args": [], "env": {"TOKEN": "ghp_secret"}}
    app.ask("mcp_config", action="save", name="github", config=config)
    app.ask("mcp_config", action="save", name="other", config={**config, "env": {"TOKEN": "of_other"}})
    app.settings.save({"mcp_enabled": ["github", "other"], "permission_deny": ["mcp__github__push", "github__run(x)", "mcp__github2__a", "github"],
                       "mcp_approvals": [{"server": "github", "tool": "read", "args": None}, {"server": "other", "tool": "*", "args": None}],
                       "hooks": [{"id": f"hook-{number}", "event": "pre_tool_use", "match": match, "command": "check"}
                                 for number, match in enumerate(("run_command|mcp__github__push|mcp__github2__a", "(mcp__github__.*|x)", ""))]})
    edited = {**config, "env": {"TOKEN": "********", "MODE": "x"}}
    # Another server's name is refused, and nothing of either is touched.
    told = app.ask("mcp_config", action="save", name="other", was="github", config=edited)
    assert told["wrong"]["key"] == "wrongMcpTaken" and told["wrong"]["field"] == "name"
    values = app.settings.values
    assert values["mcp_overrides"]["other"]["env"] == {"TOKEN": "of_other"} and "github" in values["mcp_overrides"]
    app.ask("mcp_config", action="save", name="git.hub", was="github", config=edited)
    values = app.settings.values
    assert values["mcp_overrides"]["git.hub"]["env"] == {"TOKEN": "ghp_secret", "MODE": "x"} and "github" not in values["mcp_overrides"]
    assert values["mcp_enabled"] == ["git.hub", "other"]
    assert [rule["server"] for rule in values["mcp_approvals"]] == ["git.hub", "other"]
    # A refusal by the tool's whole name follows as well, in the way the engine writes that name.
    assert values["permission_deny"] == ["mcp__git.hub__push", "git_hub__run(x)", "mcp__github2__a", "github"]
    # So do the hooks, whose names are a pattern; and back again.
    matches = lambda: [hook["match"] for hook in app.settings.values["hooks"]]  # noqa: E731
    assert matches() == [r"run_command|mcp__git\.hub__push|mcp__github2__a", r"(mcp__git\.hub__.*|x)", ""]
    app.ask("mcp_config", action="save", name="github", was="git.hub", config=edited)
    assert matches() == ["run_command|mcp__github__push|mcp__github2__a", "(mcp__github__.*|x)", ""]


def test_a_server_that_was_off_stays_off_under_its_new_name(app):
    config = {"transport": "stdio", "command": "npx", "args": [], "env": {}}
    app.ask("mcp_config", action="save", name="github", config=config)
    app.settings.save({"mcp_enabled": []})
    app.ask("mcp_config", action="save", name="hub", was="github", config=config)
    assert app.settings.values["mcp_enabled"] == []


def test_a_bundled_server_renamed_leaves_the_apps_own_to_bring_back(app, monkeypatch):
    name = "comes-along"
    for module in ("sim_gui.services.mcp", "sim_gui.services.settings"):
        monkeypatch.setattr(module + ".bundled_servers", lambda *a: {name: {"transport": "stdio", "command": "python", "args": [], "env": {}}})
    app.ask("mcp_config", action="save", name="mine", was=name, config={"transport": "stdio", "command": "npx", "args": [], "env": {}})
    catalog = app.settings.catalog()
    assert name in catalog["removed_mcp"] and "mine" in [row["name"] for row in catalog["mcp"]]


def test_a_chosen_folder_is_told_from_the_project_also_in_a_branch_of_its_own(app, tmp_path, monkeypatch):
    (tmp_path / "src" / "deep").mkdir(parents=True)
    branch = tmp_path.parent / (tmp_path.name + "-branch")
    (branch / "lib").mkdir(parents=True)
    chosen = {}
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(chosen["path"]))

    def told(path):
        chosen["path"] = path
        return app.ask("project_file", id=app.chat["id"], folder=True)["result"]
    assert told(tmp_path / "src" / "deep")["inside"] == "src/deep" and told(tmp_path)["inside"] == "."
    outside = told(tmp_path.parent)
    assert outside["inside"] == "" and outside["full"] == tmp_path.parent.resolve().as_posix()
    # The chat works in a copy of the project: a folder of either is the same folder of its files.
    app.chat.update(project=str(branch), worktree={"project": str(tmp_path), "branch": "b"})
    assert told(tmp_path / "src")["inside"] == "src" and told(branch / "lib")["inside"] == "lib"
