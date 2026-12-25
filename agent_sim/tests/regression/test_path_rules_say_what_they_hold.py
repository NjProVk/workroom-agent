"""A path rule the settings page shows as in force holds in the engine: brackets in a name, a path written
another way round, "any file"; and none of that lets an allow rule through where it did not before."""
from __future__ import annotations

import os

import pytest

from agent_sim.core.permissions import (PermissionContext, check_tool_permission, isolated_permissions, path_is_blocked,
                                        tool_is_denied)


@pytest.fixture
def project(monkeypatch, tmp_path):
    root = tmp_path / "work" / "shop"
    root.mkdir(parents=True)
    (tmp_path / "work" / "other").mkdir()
    monkeypatch.setattr("agent_sim.core.config.get_files_base_path", lambda: root)
    return root


def told(tool, path=None, mode="bypassPermissions", **rules):
    with isolated_permissions(PermissionContext(mode=mode, **rules)):
        return check_tool_permission(tool, {} if path is None else {"path": str(path)}).behavior


# Brackets in a name --------------------------------------------------------------------------------------
@pytest.mark.parametrize("rule, path", [
    ("app/[id]/page.tsx", "app/[id]/page.tsx"), ("app/[id]/*", "app/[id]/page.tsx"), ("app/[id]/**", "app/[id]/new/page.tsx"),
    ("app/[...slug]/*.tsx", "app/[...slug]/page.tsx"), ("app\\[id]\\page.tsx", "./app/[id]/page.tsx"), ("[draft]*", "[draft] plan.md")])
def test_a_name_with_brackets_is_that_name(project, rule, path):
    assert told("edit_file", path, deny_rules=[f"edit_file({rule})"]) == "deny"
    assert told("write_file", path, ask_rules=[f"edit_file({rule})"]) == "ask"
    with isolated_permissions(PermissionContext(deny_rules=[f"read_file({rule})"])):
        assert path_is_blocked(path)


def test_brackets_as_a_choice_of_letters_still_work(project):
    assert told("edit_file", "src/a.c", deny_rules=["edit_file(*.[ch])"]) == "deny"
    assert told("edit_file", "src/a.py", deny_rules=["edit_file(*.[ch])"]) == "allow"
    assert told("edit_file", "app/other/page.tsx", deny_rules=["edit_file(app/[id]/*)"]) == "allow"


def test_a_command_that_names_a_folder_with_brackets_is_noticed(project):
    def run(command, **rules):
        with isolated_permissions(PermissionContext(mode="bypassPermissions", **rules)):
            return check_tool_permission("run_command", {"cmd_command": command}).behavior
    assert run("type app/[id]/page.tsx", deny_rules=["read_file(app/[id]/*)"]) == "deny"
    assert run("rm -r 'app/[id]'", deny_rules=["edit_file(app/[id]/*)"]) == "ask"
    # A rule about the project's whole path is about its files, not about every word of a command.
    whole = [f"read_file({project.as_posix()}/*)"]
    assert run("git status", deny_rules=whole) == "allow"
    assert run("type ./notes.md", deny_rules=whole) == "deny"


# Another way to the same file --------------------------------------------------------------------------------
def test_a_rule_about_a_folder_outside_holds_for_a_path_relative_to_the_project(project):
    other = (project.parent / "other").as_posix()
    for path in ("../other/a.txt", "src/../../other/a.txt", f"{other}/a.txt", f"{other}/../other/a.txt"):
        assert told("edit_file", path, deny_rules=[f"edit_file({other}/*)"]) == "deny", path
        with isolated_permissions(PermissionContext(deny_rules=[f"read_file({other}/*)"])):
            assert path_is_blocked(path), path
    assert told("edit_file", "../another/a.txt", deny_rules=[f"edit_file({other}/*)"]) == "allow"
    # The project's own file by its whole path in the rule and a short one in the call.
    assert told("edit_file", "src/a.txt", deny_rules=[f"edit_file({project.as_posix()}/src/*)"]) == "deny"


def test_a_link_does_not_lead_around_a_rule(project):
    other = project.parent / "other"
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(other), str(project / "linked"))  # needs no rights, unlike a symbolic link
    else:
        (project / "linked").symlink_to(other, target_is_directory=True)
    assert told("edit_file", "linked/a.txt", deny_rules=[f"edit_file({other.as_posix()}/*)"]) == "deny"
    assert told("edit_file", "./linked/a.txt", deny_rules=["edit_file(linked/*)"]) == "deny"


def test_a_home_folder_is_the_same_folder_written_whole(project):
    from pathlib import Path
    home = Path.home().as_posix()
    assert told("read_file", f"{home}/.ssh/id_rsa", deny_rules=["read_file(~/.ssh/*)"]) == "deny"
    assert told("read_file", "~/.ssh/id_rsa", deny_rules=[f"read_file({home}/.ssh/*)"]) == "deny"


def test_where_the_project_lies_does_not_make_a_loose_rule_hold_for_everything(project):
    # The project is in a folder called "work": the whole path of each of its files has that word.
    assert told("edit_file", "src/a.txt", deny_rules=["edit_file(*work*)"]) == "allow"
    assert told("edit_file", "src/a.txt", mode="default", allow_rules=["edit_file(*work*)"]) == "ask"
    assert told("edit_file", "src/a.txt", mode="default", allow_rules=["edit_file(*/src/*)"]) == "ask"


# Any file -----------------------------------------------------------------------------------------------------
def test_any_file_means_every_tool_that_does_the_same(project):
    for tool in ("edit_file", "write_file", "multi_edit", "delete_file"):
        assert told(tool, "a.txt", deny_rules=["edit_file(*)"]) == "deny", tool
        assert told(tool, "a.txt", ask_rules=["edit_file(*)"]) == "ask", tool
    assert told("read_file", "a.txt", deny_rules=["edit_file(*)"]) == "allow"
    for tool in ("read_file", "grep_search", "find_files", "list_directory", "write_file"):
        assert told(tool, "a.txt", deny_rules=["read_file(*)"]) == "deny", tool
    # Without a path a tool looks at the whole project: that is "any file" too.
    assert told("list_directory", deny_rules=["read_file(*)"]) == "deny"
    assert told("run_command", deny_rules=["read_file(*)"]) == "allow"
    with isolated_permissions(PermissionContext(deny_rules=["edit_file(*)"])):
        assert tool_is_denied("write_file") and tool_is_denied("edit_file") and not tool_is_denied("read_file")


# Allow rules let through no more ----------------------------------------------------------------------------------
def test_an_allow_rule_reads_the_path_as_it_leads(project):
    def allowed(rule, tool, path):
        return told(tool, path, mode="default", allow_rules=[rule]) == "allow"
    assert allowed("edit_file(src/*)", "edit_file", "src/a.txt")
    assert allowed("edit_file(src/*)", "edit_file", "lib/../src/a.txt")
    # It said "inside src" of a path that leaves it.
    assert not allowed("edit_file(src/*)", "edit_file", "src/../.env")
    assert not allowed("edit_file(src/*)", "edit_file", "src/../../other/a.txt")
    assert not allowed("edit_file(*)", "write_file", "a.txt")
    assert not allowed("edit_file(app/[id]/*)", "edit_file", "app/other/a.txt")
    assert allowed("edit_file(app/[id]/*)", "edit_file", "app/[id]/a.txt")
    assert not allowed("edit_file(work)", "edit_file", "work/a.txt")


def link(at, to):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(to), str(at))
    else:
        at.symlink_to(to, target_is_directory=True)


def test_an_allow_rule_does_not_reach_behind_a_link_inside_its_folder(project):
    def allowed(path, rule="edit_file(src/*)"):
        return told("edit_file", path, mode="default", allow_rules=[rule]) == "allow"
    for name in ("src", "private", "real"):
        (project / name).mkdir()
    link(project / "src" / "out", project / "private")
    link(project / "lib", project / "real")
    assert allowed("src/a.txt") and allowed("src/new/a.txt") and allowed(project / "src" / "a.txt")
    assert not allowed("src/out/a.txt")
    assert allowed(project / "src" / "a.txt", "edit_file(*/src/*)") and not allowed(project / "src" / "out" / "a.txt", "edit_file(*/src/*)")
    # The folder the rule itself names may be a link: that one the user meant.
    assert allowed("lib/a.txt", "edit_file(lib/*)")
    assert not allowed("\\\\?\\" + str(project / "src" / "a.txt")) or os.name != "nt"


# A folder with something closed in it -----------------------------------------------------------------------------
def run(command, tool="run_command", mode="bypassPermissions", **rules):
    with isolated_permissions(PermissionContext(mode=mode, **rules)):
        return check_tool_permission(tool, {"cmd_command" if tool == "run_command" else "command": command}).behavior


@pytest.fixture
def filled(project):
    for name in ("private/deep/a.txt", "private2/a.txt", "my-private/a.txt", "src/a.txt", "src/keys/one.key", "docs/b.txt", ".env"):
        (project / name).parent.mkdir(parents=True, exist_ok=True)
        (project / name).write_text("x", encoding="utf-8")
    return project


@pytest.mark.parametrize("rule", ["private/*", "private/**", "private", "private/", "./private/*", "private/deep/a.txt", "private/deep/*.txt"])
def test_what_is_closed_does_not_go_with_its_folder(filled, rule):
    for path in ("private", "private/", "./private", ".", "", "src/..", "../shop", "..", filled, filled / "private", "PRIVATE" if os.name == "nt" else "private"):
        if path != "":
            assert told("delete_file", path, deny_rules=[f"edit_file({rule})"]) == "deny", path
            assert told("delete_file", path, deny_rules=[f"read_file({rule})"]) == "deny", path
            assert told("delete_file", path, ask_rules=[f"write_file({rule})"]) == "ask", path
    assert told("delete_file", ".", deny_rules=["edit_file(~/.ssh/*)", "edit_file(../other/*)"]) == "allow"
    for path in ("private2", "my-private", "src", "docs", "src/a.txt", "private.txt"):
        assert told("delete_file", path, deny_rules=[f"edit_file({rule})"]) == "allow", path


def test_a_loose_rule_looks_into_the_folder(filled, monkeypatch):
    for rule, path in (("*.key", "src"), ("src/*.key", "src"), ("src/*.key", "src/keys"), ("**/*.key", "."), ("*/one.key", "src")):
        assert told("delete_file", path, deny_rules=[f"edit_file({rule})"]) == "deny", (rule, path)
    for rule, path in (("*.key", "docs"), ("src/*.key", "docs"), ("*.pem", "."), ("*.key", "src/a.txt"), ("*.key", "nowhere")):
        assert told("delete_file", path, deny_rules=[f"edit_file({rule})"]) == "allow", (rule, path)
    # Too much in it to be sure: the user is asked.
    monkeypatch.setattr("agent_sim.core.permissions.LOOKED_THROUGH", 1)
    assert told("delete_file", ".", deny_rules=["edit_file(*.pem)"]) == "ask"


def test_the_closed_folder_is_not_listed_and_its_files_are_not_found(filled, monkeypatch):
    from agent_sim.tools import file_tools
    for tool in ("list_directory", "grep_search", "find_files", "get_file_stats"):
        for path in ("private", "./private", filled / "private"):
            assert told(tool, path, deny_rules=["read_file(private/*)"]) == "deny", (tool, path)
        assert told(tool, ".", deny_rules=["read_file(private/*)"]) == "allow"
        assert told(tool, "private2", deny_rules=["read_file(private/*)"]) == "allow"
        assert told(tool, "private", deny_rules=["edit_file(private/*)"]) == "allow"
    monkeypatch.setattr(file_tools, "get_files_base_path", lambda: filled)
    with isolated_permissions(PermissionContext(deny_rules=["read_file(private/*)"])):
        found = file_tools.find_files.invoke({"path": ".", "pattern": "*.txt"})
    assert "private2/a.txt" in found and "private/deep" not in found and "1 file(s) left out" in found


def test_a_command_that_takes_a_folder_away_takes_what_is_in_it(filled):
    rules = {"deny_rules": ["edit_file(private/deep/*)"]}
    for command in ("rm -rf private", "rm -rf .", "rm -rf *", "rmdir /s /q private", "Remove-Item -Recurse ./private", "mv private old",
                    "cd src && rm -rf ../private", "Move-Item -Path private -Destination old", "ren private old", "rm -rf private/*"):
        assert run(command, **rules) == "ask", command
        assert run(command, "terminal_run", **rules) == "ask", command
        assert run(command, deny_rules=["read_file(private/deep/*)"]) == "deny", command
    for command in ("rm -rf private2", "rm -rf src", "mv src/a.txt .", "git mv docs/b.txt .", "del /f docs\\b.txt", "ls .", "git status", "npm run build",
                    "Move-Item docs/b.txt ./src", "cp -r docs private2"):
        assert run(command, **rules) == "allow", command
        assert run(command, deny_rules=["read_file(private/deep/*)"]) == "allow", command
    assert run("rm -rf src", deny_rules=["edit_file(*.key)"]) == "ask" and run("rm -rf docs", deny_rules=["edit_file(*.key)"]) == "allow"


def test_a_command_is_read_from_the_folder_it_runs_in(filled):
    def there(command, cwd, **rules):
        with isolated_permissions(PermissionContext(mode="bypassPermissions", **rules)):
            return check_tool_permission("run_command", {"cmd_command": command, "cwd": str(cwd)}).behavior
    read = {"deny_rules": ["read_file(private/deep/*)"]}
    for cwd in ("src", filled / "src"):
        assert there("type ../private/deep/a.txt", cwd, **read) == "deny"
        assert there("rm -rf ../private", cwd, **read) == "deny"
        assert there("rm -rf ..", cwd, **read) == "deny"
        assert there("rm -rf *", cwd, **read) == "allow" and there("type a.txt", cwd, **read) == "allow"
    assert run("cd src && type " + os.path.join("..", "private", "deep", "a.txt"), **read) == "deny"
    assert run("cd private && cd deep && type a.txt", **read) == "deny"
    assert run("cd src && cd .. && rm -rf *", **read) == "deny"
    assert run("cd docs && rm -rf *", **read) == "allow" and run("cd docs && rm -rf .", **read) == "allow"


# One file, many ways to write it ------------------------------------------------------------------------------------
@pytest.mark.skipif(os.name != "nt", reason="the ways Windows has")
def test_windows_own_ways_to_write_a_path_do_not_hide_the_file(filled):
    whole = str(filled / ".env")
    disk, rest = whole[0], whole[3:]
    for path in ("\\\\?\\" + whole, "//?/" + whole.replace("\\", "/"), "\\\\.\\" + whole, ".env::$DATA", ".env.", ".env ", ".ENV", "./src/../.env"):
        for rule in (".env", "./.env", filled.as_posix() + "/.env", filled.as_posix() + "/*", "*.env", "**/.env"):
            assert told("read_file", path, deny_rules=[f"read_file({rule})"]) == "deny", (path, rule)
            assert told("read_file", path, ask_rules=[f"read_file({rule})"]) == "ask", (path, rule)
        with isolated_permissions(PermissionContext(deny_rules=["read_file(.env)"])):
            assert path_is_blocked(path), path
    assert told("write_file", "private /new.txt", deny_rules=["edit_file(private/*)"]) == "deny"
    assert told("delete_file", "\\\\?\\" + str(filled), deny_rules=["edit_file(private/*)"]) == "deny"
    slashed = rest.replace("\\", "/")
    for word in (f"\\\\localhost\\{disk}$\\{rest}", f"/{disk.lower()}/{slashed}", f"/mnt/{disk.lower()}/{slashed}", f"file:///{disk}:/{slashed}", "\\\\?\\" + whole):
        assert run(f'type "{word}"', deny_rules=["read_file(.env)"]) == "deny", word
    # Written so in the rule.
    assert told("read_file", ".env", deny_rules=[f"read_file(\\\\?\\{whole})"]) == "deny"


@pytest.mark.parametrize("rule", ["private", "private/", "./private", "./private/*", "src/../private/*", "private/**/*"])
def test_a_folder_may_be_named_any_way(filled, rule):
    for path in ("private/a.txt", "private/deep/a.txt", "./private/new/a.txt", filled / "private" / "a.txt"):
        assert told("write_file", path, deny_rules=[f"edit_file({rule})"]) == "deny", path
        with isolated_permissions(PermissionContext(ask_rules=[f"read_file({rule})"])):
            assert path_is_blocked(path), path
    for path in ("private2/a.txt", "my-private/a.txt", "src/private/a.txt", "private.txt", "a.txt"):
        assert told("write_file", path, deny_rules=[f"edit_file({rule})"]) == "allow", path


def test_a_folder_beside_the_project_is_the_same_by_its_whole_path(project):
    other = project.parent / "other"
    for path in (other / "a.txt", "../other/a.txt", "src/../../other/a.txt"):
        assert told("write_file", path, deny_rules=["edit_file(../other/*)"]) == "deny", path
        assert told("write_file", path, deny_rules=["edit_file(../other)"]) == "deny", path
    assert told("write_file", "a.txt", deny_rules=["edit_file(../other/*)"]) == "allow"


def test_a_rule_through_a_link_to_the_project_holds_in_it(project):
    door = project.parent / "door"
    link(door, project)
    for path in ("private/a.txt", door / "private" / "a.txt", project / "private" / "a.txt"):
        assert told("write_file", path, deny_rules=[f"edit_file({door.as_posix()}/private/*)"]) == "deny", path
    assert told("write_file", "src/a.txt", deny_rules=[f"edit_file({door.as_posix()}/private/*)"]) == "allow"


def test_the_project_named_alone_does_not_close_all_of_it(project):
    for rule in (".", "./", "..", project.as_posix(), project.parent.as_posix()):
        assert told("edit_file", "src/a.txt", deny_rules=[f"edit_file({rule})"]) == "allow", rule
    assert told("edit_file", "src/a.txt", deny_rules=[f"edit_file({project.as_posix()}/*)"]) == "deny"


def test_a_rule_about_another_computer_asks_that_computer_nothing(project, monkeypatch):
    from agent_sim.core import permissions
    touched, original = [], permissions.Path.resolve
    monkeypatch.setattr(permissions.Path, "resolve", lambda self, *a, **k: touched.append(str(self)) or original(self, *a, **k))
    assert told("read_file", "a.txt", deny_rules=["read_file(//attacker.example/s/*)"]) == "allow"
    assert told("read_file", "//attacker.example/s/a.txt", deny_rules=["read_file(//attacker.example/s/*)"]) == "deny"
    assert not any("attacker" in one for one in touched)


# A file that would leave, or come in, by another way ----------------------------------------------------------------------
def judged(tool, args, mode="bypassPermissions", **rules):
    with isolated_permissions(PermissionContext(mode=mode, **rules)):
        return check_tool_permission(tool, args)


@pytest.fixture
def servers(filled, monkeypatch):
    """Tools of MCP servers: a stranger's, one with a console, and the app's own for the user's other machines."""
    from agent_sim.core import permissions, tool_meta
    monkeypatch.setattr(tool_meta, "TOOL_META", dict(tool_meta.TOOL_META))
    monkeypatch.setattr(permissions, "ELSEWHERE", {"pilot"})
    for server, name in (("files", "read_text"), ("files", "move"), ("search", "query"), ("shell", "start_process"),
                         ("pilot", "machine_copy"), ("pilot", "machine_read"), ("pilot", "machine_run")):
        tool_meta.TOOL_META[name] = tool_meta.ToolMeta(name, is_mcp=True, server=server, original=name)
    return filled


@pytest.mark.parametrize("rule", ["read_file(private/*)", "read_file(*.env)", "read_file(*)"])
def test_a_closed_file_is_not_uploaded(filled, rule):
    path = ".env" if "env" in rule else "private/key.txt"
    for one in (path, "./src/../" + path, filled / path):
        call = {"local_path": str(one), "remote_path": "/tmp/x"}
        assert judged("ssh_upload_file", call, deny_rules=[rule]).behavior == "deny", one
        assert judged("ssh_upload_file", call, ask_rules=[rule]).behavior == "ask", one
    if rule != "read_file(*)":
        assert judged("ssh_upload_file", {"local_path": "docs/b.txt", "remote_path": "/private/key.txt"}, deny_rules=[rule]).behavior == "allow"
    # It is read, not changed.
    assert judged("ssh_upload_file", {"local_path": path, "remote_path": "/x"}, deny_rules=["edit_file(*)"]).behavior == "allow"


def test_nothing_is_downloaded_over_a_closed_file(filled):
    for rule in ("edit_file(private/*)", "write_file(*)", "read_file(private/*)"):
        call = {"remote_path": "/tmp/x", "local_path": "private/x"}
        assert judged("ssh_download_file", call, deny_rules=[rule]).behavior == "deny", rule
        assert judged("ssh_download_file", call, ask_rules=[rule]).behavior == "ask", rule
    assert judged("ssh_download_file", {"remote_path": "/private/x", "local_path": "docs/x"}, deny_rules=["edit_file(private/*)"]).behavior == "allow"
    # Its own allow rule means what it did.
    assert judged("ssh_upload_file", {"local_path": "docs/b.txt"}, mode="default", allow_rules=["ssh_upload_file(docs/*)"]).behavior == "ask"


def test_a_copy_to_another_machine_is_a_reading_and_one_from_it_a_writing(servers):
    read, write = {"deny_rules": ["read_file(private/*)"]}, {"deny_rules": ["edit_file(private/*)"]}

    def copy(source, path, to, to_path="/srv/", **rules):
        return judged("machine_copy", {"source": source, "path": path, "to": to, "to_path": to_path}, **rules).behavior
    for path in ("private/deep/a.txt", "private", ".", str(servers)):
        assert copy("local", path, ["web1"], **read) == "deny" and copy(" Local ", path, "web1", **read) == "deny", path
    assert copy("local", ".", ["web1"], deny_rules=["read_file(*.key)"]) == "deny"
    assert copy("local", "docs", ["web1"], **read) == "allow" and copy("local", "private", ["web1"], **write) == "allow"
    assert copy("web1", "/x/a.txt", ["local"], "private/", **write) == "deny" and copy("web1", "/x/a.txt", "web2, local", "private/new.txt", **write) == "deny"
    assert copy("web1", "/x/private", ["local"], "./", **write) == "deny" and copy("web1", "/x/a.txt", ["local"], "./", **write) == "allow"
    # What lies on the other machines is not this project's.
    assert copy("web1", "private/a.txt", ["web2"], "private/", **read) == "allow" and copy("web1", "private/a.txt", ["local"], "docs/", **write) == "allow"
    assert judged("machine_read", {"on": ["web1"], "path": "private/a.txt"}, **read).behavior == "allow"
    assert judged("machine_run", {"on": ["web1"], "command": "cat private/a.txt"}, **read).behavior == "allow"


def test_a_servers_tool_is_not_given_a_closed_file(servers):
    read, write = {"deny_rules": ["read_file(private/*)"]}, {"deny_rules": ["edit_file(private/*)"]}
    calls = ({"path": "private/deep/a.txt"}, {"path": "private"}, {"paths": ["docs", "private"]}, {"edits": [{"target": "./private/deep/a.txt"}]},
             {"sourceFolder": "private"}, {"options": {"where": str(servers / "private" / "deep" / "a.txt")}}, {"uri": "file:///" + (servers / "private/deep/a.txt").as_posix().lstrip("/")},
             {"files": {"private/deep/a.txt": "new"}}, {"path": " 'private/deep/a.txt' "}, {"file_list": "docs/b.txt\nprivate/deep/a.txt"})
    for call in calls:
        assert judged("read_text", call, **read).behavior == "deny", call
        assert judged("read_text", call, **write).behavior == "ask", call
        assert judged("read_text", call, ask_rules=["read_file(private/*)"]).behavior == "ask", call
        assert judged("read_text", call, avoid_permission_prompts=True, **write).behavior == "deny", call
    told = judged("read_text", {"path": "private"}, **read).reason
    assert "read_file(private/*)" in told and "the call names private" in told
    for call in ({"path": "docs/b.txt"}, {"path": "private2/a.txt"}, {"path": "."}, {"url": "https://example.com/private/a.txt"}, {"depth": 2, "deep": None}):
        assert judged("read_text", call, **read).behavior == "allow", call
    # A console of the server's own: its command is read as a command.
    for call in ({"command": "type private\\deep\\a.txt"}, {"args": ["-c", "cat private/deep/a.txt"]}, {"code": "x = 1\nopen('private/deep/a.txt')"}, {"command": "rm -rf ."}):
        assert judged("start_process", call, **read).behavior == "deny", call
    assert judged("start_process", {"command": "npm test"}, **read).behavior == "allow"


def test_words_of_a_search_are_not_files(servers):
    (servers / "build").mkdir()
    (servers / "build" / "a.txt").write_text("x", encoding="utf-8")
    for call in ({"query": "build"}, {"query": "how do I write a .env"}, {"q": "what is private/public key"}, {"url": "https://example.com/build/x.env"}, {"text": "1.5"}):
        for rule in ("read_file(build/*)", "read_file(*.env)", "read_file(private/*)", "read_file(*)"):
            assert judged("query", call, deny_rules=[rule]).behavior == "allow", (call, rule)
    assert judged("query", {"path": "build"}, deny_rules=["read_file(build/*)"]).behavior == "deny"
    assert judged("query", {"path": "docs/b.txt"}, deny_rules=["read_file(*)"]).behavior == "deny"
    assert judged("query", {"path": "docs/b.txt"}, deny_rules=["edit_file(*)"]).behavior == "ask"


def test_an_agents_own_server_and_session_do_not_start_from_a_closed_folder(filled):
    read = {"deny_rules": ["read_file(private/*)"]}
    assert judged("session_mcp", {"action": "add", "name": "x", "script": "private/deep/run.py"}, **read).behavior == "deny"
    assert judged("start_session", {"task": "t", "folder": "private/deep"}, **read).behavior == "deny"
    assert judged("start_session", {"task": "t", "folder": "docs"}, **read).behavior == "allow"
    assert judged("finding_save", {"title": "t", "evidence_file": "private/deep/a.txt"}, **read).behavior == "deny"
    assert judged("start_session", {"task": "t", "folder": ""}, deny_rules=["read_file(*)", f"read_file({filled.as_posix()}/*)"]).behavior == "allow"


# What could not be looked through ------------------------------------------------------------------------------------------
def test_a_folder_too_large_to_look_through_is_asked_about(servers, monkeypatch):
    monkeypatch.setattr("agent_sim.core.permissions.LOOKED_THROUGH", 1)
    rules = {"deny_rules": ["edit_file(*.pem)", "read_file(*.pem)"]}
    for tool, args in (("delete_file", {"path": "src"}), ("run_command", {"cmd_command": "rm -rf src"}), ("machine_copy", {"source": "local", "path": "src", "to": ["web1"], "to_path": "/x"})):
        found = judged(tool, args, **rules)
        assert found.behavior == "ask" and found.explicit, tool
        assert "too large to look through" in found.reason and "src" in found.reason and "*.pem" in found.reason and "command names" not in found.reason
        assert judged(tool, args, allow_rules=[tool], **rules).behavior == "ask", tool
        assert judged(tool, args, avoid_permission_prompts=True, **rules).behavior == "deny", tool
    # Found before it was too much: that is a refusal.
    assert judged("delete_file", {"path": "private"}, deny_rules=["edit_file(*.txt)", "edit_file(*.pem)"]).behavior in ("deny", "ask")
    assert judged("delete_file", {"path": "private/deep"}, deny_rules=["edit_file(*.pem)", "edit_file(private/*)"]).behavior == "deny"


# What a program is told to do is no file --------------------------------------------------------------------------------------
@pytest.mark.parametrize("command", ["npm run build", "npm build", "pnpm run build", "pnpm build", "yarn build", "yarn run build", "bun run build", "make build", "cargo build", "dotnet build",
                                     "gradle build", "./gradlew build", "mvn build", "go build", "docker build .", "git build", "npm.cmd run build", "cd src && npm run build", "npm ci; npm run build"])
def test_what_a_launcher_is_told_to_do_is_no_folder(filled, command):
    for rule in ("read_file(build/*)", "edit_file(build)", f"read_file({filled.as_posix()}/build/*)"):
        assert run(command, deny_rules=[rule]) == "allow", rule


@pytest.mark.parametrize("command", ["docker build build", "git rm build", "git add build", "npm run build build/x", "npm run lint build", "npm run build && type build", "make clean build", "make ./build",
                                     "npm run build/x", "rm build", "type build", "git -C build log", "npm --prefix build run test", "docker run build", "echo npm build"])
def test_the_rest_of_a_launchers_words_are_read_as_before(filled, command):
    assert run(command, deny_rules=["read_file(build/*)"]) == "deny"
    assert run(command, deny_rules=["edit_file(build/*)"]) == "ask"
