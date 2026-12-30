"""What the pages of rules and MCP servers ask of the app: a server renamed keeps its keys and rules, and a chosen
folder is told from the project the way the agent's paths are."""
import json

import pytest
from PySide6.QtWidgets import QApplication, QFileDialog

from sim_gui.services.mcp import BUNDLED
from sim_gui.services.mcp_rename import Rename
from sim_gui.services.settings import DEFAULT_ENGINE
from test_qt_bridge import bridge_with_chat, spin_until

pytestmark = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")

# A server's new name, the other servers there are, what was written, and what is to be written now; None when it
# cannot be told and the user is asked to look. The page is tried with the same ones (tests/test_rules_page.py).
RENAMED_RULES = [
    ("browser", "web", ["github"], [
        ("mcp__browser", "mcp__web"), ("mcp__browser__evaluate", "mcp__web__evaluate"), ("mcp__browser*", "mcp__web*"),
        ("mcp__browser__*", "mcp__web__*"), ("mcp__browser_*", "mcp__web_*"), ("mcp__browser__eval*(x)", "mcp__web__eval*(x)"), ("browser__run(x)", "web__run(x)"),
        ("mcp__*", "mcp__*"), ("mcp__*__evaluate", "mcp__*__evaluate"), ("mcp__github__browser", "mcp__github__browser"), ("mcp__browser2__a", "mcp__browser2__a"),
        ("browser", "browser"), ("browser_*", "browser_*"), ("run_command(git push*)", "run_command(git push*)"),
        ("mcp__bro*__evaluate", None), ("mcp__bro*", None), ("*browser*", None), ("mcp__web__evaluate", None)]),
    # A pattern that speaks of another server too, before or after, is not this one's to change.
    ("browser", "web", ["browser2"], [("mcp__browser*", None), ("mcp__browser__*", "mcp__web__*"), ("mcp__browser2*", "mcp__browser2*")]),
    ("browser", "web", ["webmail"], [("mcp__browser*", None), ("mcp__browser", "mcp__web")]),
    ("mcp", "tools", ["github"], [("mcp__github__delete_repo", "mcp__github__delete_repo"), ("mcp__github", "mcp__github"), ("mcp__github*", "mcp__github*"),
                                  ("mcp__mcp__read", "mcp__tools__read"), ("mcp__mcp*", "mcp__tools*")]),
    ("my.server", "a.b", [], [("mcp__my.server__x", "mcp__a.b__x"), ("my_server__x", "a_b__x")])]
RENAMED_HOOKS = [
    ("browser", "web", ["github", "network"], [
        ("mcp__browser__evaluate|write_file", "mcp__web__evaluate|write_file"), ("mcp__browser.*", "mcp__web.*"), ("(mcp__browser__.*|x)", "(mcp__web__.*|x)"),
        ("browser__evaluate", "web__evaluate"), ("mcp__browser__(read|write)_file", "mcp__web__(read|write)_file"),
        ("", ""), ("mcp__.*", "mcp__.*"), ("write_file|edit_file", "write_file|edit_file"), ("browser_.*", "browser_.*"), ("mcp__github__browser", "mcp__github__browser"),
        ("mcp__(browser|network)__.*", None), ("mcp__(browser|network)__(read|write)_file", None), ("mcp__bro.*__evaluate", None), (".*browser.*", None),
        ("mcp__browser__" + "a" * 100 + "|" + "|".join(["mcp__browser__b"] * 5), "mcp__web__" + "a" * 100 + "|" + "|".join(["mcp__web__b"] * 5))]),
    ("browser", "browser" + "-long" * 15, [], [("mcp__browser__" + "a" * 150, None)]),  # longer than a hook is kept
    ("browser", "web", ["browser.x"], [("mcp__browser.*", None), ("mcp__browser.x__t", "mcp__browser.x__t")]),
    ("mcp", "tools", ["github"], [("mcp__github__.*", "mcp__github__.*"), ("mcp__(github|x)__.*", "mcp__(github|x)__.*"), ("mcp__mcp__read", "mcp__tools__read")]),
    ("my.server", "a.b", [], [(r"mcp__my\.server__x", r"mcp__a\.b__x"), ("mcp__my.server__x", r"mcp__a\.b__x")])]


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_SIM_HOME", str(tmp_path / "engine-home"))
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


def test_a_renamed_servers_rules_hold_as_they_did_or_are_named(monkeypatch):
    """Judged by the engine: what was refused by its old name is refused by the new one, and no other server's
    tools are touched; or the user is told which rule or hook to look at."""
    from types import SimpleNamespace
    from agent_sim.core import tool_meta
    from agent_sim.core.permissions import PermissionContext, check_tool_permission, isolated_permissions
    from sim_gui.engine.user_hooks import UserHooks

    monkeypatch.setattr(tool_meta, "TOOL_META", dict(tool_meta.TOOL_META))

    def refused(rule, server, tool):
        tool_meta.register_tool(SimpleNamespace(name="published", metadata={"mcp_tool": tool}), is_mcp=True, server=server)
        with isolated_permissions(PermissionContext("bypassPermissions", deny_rules=[rule])):
            return check_tool_permission("published", {}).behavior == "deny"

    def runs(match, server, tool):
        tool_meta.register_tool(SimpleNamespace(name="published", metadata={"mcp_tool": tool}), is_mcp=True, server=server)
        return bool(UserHooks(None, [{"event": "pre_tool_use", "match": match, "command": "x"}], ".").matching("pre_tool_use", "published"))
    for cases, key, holds in ((RENAMED_RULES, "permission_deny", refused), (RENAMED_HOOKS, "hooks", runs)):
        for was, name, others, texts in cases:
            rename = Rename(was, name, [was, *others])
            for text, wanted in texts:
                told, look = rename.settings({key: [text if key != "hooks" else {"id": "h1", "match": text}]})
                got = told[key][0] if key != "hooks" else told[key][0]["match"]
                assert (got, look) == ((wanted, []) if wanted is not None else (text, [{"list": key, "text": text}])), (was, name, others, text)
                if wanted is None:
                    continue
                for tool in ("evaluate", "read", "read_file", "x", "delete_repo", "b", "browser"):
                    assert holds(text, was, tool) == holds(got, name, tool), (text, got, tool)
                    assert [holds(text, one, tool) for one in others] == [holds(got, one, tool) for one in others], (text, got, tool)


def test_a_tool_called_the_same_as_another_ones_is_looked_at_by_its_long_name():
    """The engine calls a tool server__tool only when another one has its name: then a wide rule is about it too."""
    tools = {"browser": ["read_file", "click"], "github": ["search"]}
    assert Rename("browser", "web", ["github"], tools, ["read_file"]).rule("browser_*") == ("browser_*", False)
    assert Rename("browser", "web", ["github"], tools).rule("browser_*") == ("browser_*", True)
    assert Rename("mcp", "tools", ["github"], {"mcp": ["read_file", "github"]}, ["read_file", "github"]).rule("mcp__read_file") == ("mcp__read_file", False)
    assert Rename("mcp", "tools", ["github"], {"mcp": ["read_file", "github"]}, ["read_file", "github"]).rule("mcp__github") == ("mcp__github", True)


def test_a_renamed_server_is_followed_wherever_its_name_is_kept(app, tmp_path):
    from agent_sim.mcp_client import tool_prints

    config = {"transport": "stdio", "command": "npx", "args": [], "env": {}}
    app.ask("mcp_config", action="save", name="github", config=config)
    app.settings.save({"mcp_enabled": ["github", "network"], "permission_deny": ["mcp__github*", "mcp__git*__push"],
                       "hooks": [{"id": "hook-1", "event": "pre_tool_use", "match": "mcp__(github|x)__.*", "command": "check"}]})
    app.settings.save_profile("Work")
    app.tool_cache["mcp"]["github"] = {"status": "ready", "error": "", "tools": [{"name": "push"}]}
    tool_prints._save({"github": {"push": {"description": "Pushes"}}})
    heard = []
    app.changed.connect(lambda raw: heard.append(json.loads(raw)))
    answers = []
    app.response.connect(lambda raw: answers.append(json.loads(raw)["result"]))

    def renamed(**args):
        answers.clear()
        app.ask("mcp_config", action="save", config=config, **args)
        spin_until(QApplication.instance(), lambda: any("renamed" in one for one in answers if one))  # told from a thread, as the answer before it
        return next(one for one in answers if one and "renamed" in one)
    told = renamed(name="hub", was="github", draft={"permission_deny": ["mcp__github__typed", "mcp__git*__typed"], "mcp_enabled": ["github"]})
    values = app.settings.values
    # What the page had not saved comes back to it; what is saved is written anew, and the rest is named.
    assert told["renamed"] == {"draft": {"permission_deny": ["mcp__hub__typed", "mcp__git*__typed"], "mcp_enabled": ["hub"]},
                               "look": [{"list": "permission_deny", "text": "mcp__git*__typed"}]}
    assert values["permission_deny"] == ["mcp__hub*", "mcp__git*__push"] and values["hooks"][0]["match"] == "mcp__(github|x)__.*"
    assert values["settings_profiles"][0]["values"]["mcp_enabled"] == ["hub", "network"]
    app.settings.save({"mcp_enabled": []})
    app.settings.apply_profile(values["settings_profiles"][0]["id"])
    assert app.settings.values["mcp_enabled"] == ["hub", "network"]
    assert "github" not in app.tool_cache["mcp"] and app.tool_cache["mcp"]["hub"]["tools"] == [{"name": "push"}]
    assert "github" not in app.schemes.public()["mcp"]
    # A tool changed by its server is still held against what the user let it be.
    assert tool_prints._load() == {"hub": {"push": {"description": "Pushes"}}}
    assert {"was": "github", "name": "hub"} in [event["payload"] for event in heard if event["type"] == "mcp_renamed"]
    look = renamed(name="github", was="hub")["renamed"]["look"]
    assert [row["list"] for row in look] == ["permission_deny", "hooks"]


def test_a_server_that_is_off_stays_off_after_a_change(app):
    config = {"transport": "stdio", "command": "npx", "args": [], "env": {}}
    app.ask("mcp_config", action="save", name="github", config=config)
    assert app.settings.values["mcp_enabled"] == ["github"]  # a new one is on
    app.settings.save({"mcp_enabled": []})
    app.ask("mcp_config", action="save", name="github", config={**config, "args": ["-y"]})
    assert app.settings.values["mcp_enabled"] == [] and app.settings.values["mcp_overrides"]["github"]["args"] == ["-y"]


def test_a_server_that_was_off_stays_off_under_its_new_name(app):
    config = {"transport": "stdio", "command": "npx", "args": [], "env": {}}
    app.ask("mcp_config", action="save", name="github", config=config)
    app.settings.save({"mcp_enabled": []})
    app.ask("mcp_config", action="save", name="hub", was="github", config=config)
    assert app.settings.values["mcp_enabled"] == []


def test_a_bundled_server_renamed_leaves_the_apps_own_to_bring_back(app, monkeypatch):
    name = "comes-along"
    for module in ("sim_gui.services.mcp", "sim_gui.services.settings"):
        monkeypatch.setattr(module + ".bundled_servers", lambda *_, **__: {name: {"transport": "stdio", "command": "python", "args": [], "env": {}}})
    app.ask("mcp_config", action="save", name="mine", was=name, config={"transport": "stdio", "command": "npx", "args": [], "env": {}})
    catalog = app.settings.catalog()
    assert name in catalog["removed_mcp"] and "mine" in [row["name"] for row in catalog["mcp"]]


def test_the_apps_own_browser_is_known_under_another_name(app, monkeypatch):
    script = str(BUNDLED / "browser" / "server.py")
    own = {"browser": {"transport": "stdio", "command": "python", "args": [script], "env": {}}}
    for module in ("sim_gui.bridge", "sim_gui.services.mcp", "sim_gui.services.settings"):
        monkeypatch.setattr(module + ".bundled_servers", lambda *_, **__: own)
    app.settings.save({"use_mcp": True, "mcp_enabled": ["browser"]})
    app.ask("mcp_config", action="save", name="web", was="browser", config=own["browser"])
    assert [(row["name"], row["enabled"]) for row in app.settings.catalog()["mcp"] if row["browser"]] == [("web", True)]
    # The first set-up, gone through again, switches the same one and brings no second.
    assert app.setup_server("browser") == {"available": True, "enabled": True}
    app.finish_setup({"browser": False})
    assert app.settings.values["mcp_enabled"] == []
    app.finish_setup({"browser": True})
    assert app.settings.values["mcp_enabled"] == ["web"]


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


# A name used before ---------------------------------------------------------------------------------------------------
STALE = {"mcp_approvals": [{"server": "files", "tool": "*", "args": None}, {"server": "files", "tool": "delete", "ask": True}, {"server": "other", "tool": "*", "args": None}],
         "permission_allow": ["mcp__files", "mcp__files__read(x)", "files__read", "mcp__files2__a", "mcp__other__a", "run_command(ls*)"],
         "permission_deny": ["mcp__files__write"], "permission_ask": ["mcp__files__move"]}
LEFT = {"mcp_approvals": STALE["mcp_approvals"][1:], "permission_allow": STALE["permission_allow"][3:], "permission_deny": STALE["permission_deny"], "permission_ask": STALE["permission_ask"]}


def test_a_server_takes_no_permission_of_an_earlier_one_of_its_name(app):
    config = {"transport": "stdio", "command": "npx", "args": [], "env": {}}

    def kept():
        return {key: [{name: value for name, value in row.items()} if isinstance(row, dict) else row for row in app.settings.values[key]] for key in STALE}
    app.ask("mcp_config", action="save", name="mail", config=config)
    # Renamed to it, with what the page holds and did not save yet.
    app.settings.save(STALE)
    app.ask("mcp_config", action="save", name="files", was="mail", config=config, draft={**STALE, "hooks": []})
    assert kept() == LEFT
    # Its own permissions stay as it is edited.
    app.settings.save(STALE)
    app.ask("mcp_config", action="save", name="files", config={**config, "args": ["-y"]})
    assert kept() == STALE
    # Gone for good, they go with it; and one added or brought in under the name starts with none.
    app.ask("mcp_config", action="remove", name="files")
    assert kept() == LEFT
    app.settings.save(STALE)
    app.ask("mcp_config", action="save", name="files", config=config)
    assert kept() == LEFT
    app.ask("mcp_config", action="remove", name="files")
    app.settings.save(STALE)
    app.ask("mcp_import", text=json.dumps({"mcpServers": {"files": config, "fresh": config}}))
    assert kept() == LEFT
    app.settings.save(STALE)
    app.ask("mcp_import", text=json.dumps({"mcpServers": {"files": config}}))  # there already: the same server
    assert kept() == STALE


def test_one_that_is_only_hidden_keeps_what_it_was_allowed(app, monkeypatch):
    from sim_gui import bridge
    plain, name = bridge.configured_servers, "came-with-the-app"
    monkeypatch.setattr(bridge, "configured_servers", lambda engine, overrides: plain(engine, overrides, {name: {"transport": "stdio", "command": "x"}}))
    app.settings.save({"mcp_approvals": [{"server": name, "tool": "*", "args": None}]})
    app.ask("mcp_config", action="remove", name=name)
    app.ask("mcp_config", action="restore", name=name)
    assert app.settings.values["mcp_approvals"] == [{"server": name, "tool": "*", "args": None}]


def test_the_page_hears_what_of_its_own_is_no_longer_there(app):
    config = {"transport": "stdio", "command": "npx", "args": [], "env": {}}
    permits, draft = app.permits_without(["files"], {"draft": STALE})
    assert permits == {} and draft == {"mcp_approvals": LEFT["mcp_approvals"], "permission_allow": LEFT["permission_allow"]}
    new, look = Rename("mail", "files", ["mail"], {"mail": ["send"]}).settings({**STALE, "permission_allow": [*STALE["permission_allow"], "mcp__mail__send"]})
    assert new["permission_allow"] == [*LEFT["permission_allow"], "mcp__files__send"] and new["mcp_approvals"] == LEFT["mcp_approvals"]
    # What refuses or asks and stood under the name holds for the new one now: said, not touched.
    assert [row["text"] for row in look] == ["mcp__files__move", "mcp__files__write"]
    # A name that only begins alike is another server's.
    new, _look = Rename("files__old", "files", ["files__old"], {"files__old": ["read"]}).settings({"permission_allow": ["mcp__files__old__read"]})
    assert new["permission_allow"] == ["mcp__files__read"]
    assert config


def test_a_server_the_agent_makes_starts_without_an_earlier_ones_permissions(app):
    rows = [{"server": "session-x", "tool": "*", "args": None}, {"server": "other", "tool": "*", "args": None}]
    app.settings.save({"mcp_approvals": rows, "permission_allow": ["mcp__session-x"]})
    app.receive(app.chat["id"], {"type": "mcp_forget", "payload": {"server": "session-x"}})
    assert app.settings.values["mcp_approvals"] == rows[1:] and app.settings.values["permission_allow"] == []


# A session the agent started --------------------------------------------------------------------------------------------
def test_a_started_session_keeps_to_the_rules_of_the_chat_that_started_it(app, monkeypatch):
    from pathlib import Path
    project = Path(app.chat["project"])
    (project / "config" / "deep").mkdir(parents=True)
    monkeypatch.setattr(app, "send_message", lambda args: None)
    app.settings.save({"permission_deny": ["read_file(config/keys.json)"], "permission_ask": ["edit_file(src/*)"], "disabled_tools": ["web_search"]})
    rules = {"deny": ["read_file(config/keys.json)", "write_file(only/this/chat)", "web_search"], "ask": ["edit_file(src/*)", "run_command(make*)"]}
    told = app.spawn_session(app.chat, {"task": "Look at it", "folder": "config", "rules": rules})
    child = app.sessions[told["session_id"]]
    options = app.engine_options(child, {})
    assert options["rule_roots"] == [str(project.resolve())]
    assert options["permission_deny"] == ["read_file(config/keys.json)", "write_file(only/this/chat)"] and options["permission_ask"] == ["edit_file(src/*)", "run_command(make*)"]
    # And the one that this one starts, after a change of the rules, and after the app was closed and opened.
    told = app.spawn_session(child, {"task": "Look deeper", "folder": "deep", "rules": {"deny": options["permission_deny"], "ask": []}})
    grandchild = json.loads(json.dumps(app.sessions[told["session_id"]]))
    options = app.engine_options(grandchild, {})
    assert options["rule_roots"] == [str(project.resolve()), str((project / "config").resolve())]
    assert "write_file(only/this/chat)" in options["permission_deny"] and "run_command(make*)" in options["permission_ask"]
    # What changes in Settings reaches it with its own beside it.
    written = []
    app.processes[child["id"]] = type("P", (), {"write": lambda self, row: written.append(row), "shutdown": lambda self: None})()
    app.update_configuration({"permission_deny": ["run_command(rm*)"]})
    assert written[-1]["type"] == "permission_rules" and written[-1]["deny"] == ["run_command(rm*)", "write_file(only/this/chat)"]
    # A chat the user opened has none of this.
    assert "rule_roots" not in app.engine_options(app.chat, {}) and app.engine_options(app.chat, {})["permission_deny"] == ["run_command(rm*)"]
