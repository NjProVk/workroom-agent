"""Which commands only look (agent_sim/core/only_looks.py): these may run without a question when the user says so. Whatever is not known
to change nothing is asked about as before."""
from __future__ import annotations

import os
import subprocess

import pytest

from agent_sim.core.only_looks import RULE, only_looks, parts

WINDOWS = os.name == "nt"


@pytest.fixture()
def project(tmp_path):
    folder = tmp_path / "atlas"
    (folder / "src").mkdir(parents=True)
    (folder / "src" / "app.py").write_text("print(1)\n", encoding="utf-8")
    (folder / "two words.txt").write_text("x\n", encoding="utf-8")
    (tmp_path / "secret").mkdir()
    (tmp_path / "secret" / "key.txt").write_text("k\n", encoding="utf-8")
    return folder


def looks(command, project, **more):
    return only_looks({"cmd_command": command, **more}, project, [project])


@pytest.mark.parametrize("command", [
    "ls", "ls -la src", "dir", "pwd", "cat src/app.py", "cat 'two words.txt'", 'cat "two words.txt"', "head -n 20 src/app.py", "tail -5 src/app.py", "wc -l src/app.py",
    "cat src/app.py | head -5", "ls -la && cat src/app.py", "cd src && ls", "cd src; git status", "stat src/app.py", "tree -L 2", "du -sh .", "which python", "date", "echo done",
    "grep -rn 'def ' src", "grep -n print src/app.py | sort | uniq -c", "rg -n print", "rg --files", "find . -name '*.py' -type f", "findstr /s /i print src\\*.py" if WINDOWS else "fgrep print src/app.py",
    "git status", "git status --short", "git diff", "git diff HEAD~1 -- src/app.py", "git diff main..feature --stat", "git log --oneline -20", "git log -p -- src/app.py", "git show HEAD", "git blame src/app.py",
    "git branch", "git branch -a", "git branch --show-current", "git branch --contains HEAD", "git tag", "git tag -l", "git remote -v", "git stash list", "git ls-files", "git rev-parse HEAD", "git --no-pager log -3",
    "git -C src status", "git grep -n print", "git worktree list", "git describe --tags", "git diff --no-index src/app.py 'two words.txt'",
    "node --version", "python -V", "git --version", "go version", "sed -n 10,20p src/app.py", "sed -n '10,20p' src/app.py", "diff src/app.py 'two words.txt'", "ls 2>&1", "ls 2>/dev/null",
    "sort -u src/app.py", "sort -rn", "file src/app.py",
    "echo '=== a: b ==='", "echo -e /api", "find . -newermt 2026-01-01 -name '*.py'", "grep -rn '/api/users' src", "grep -rn --include='*.py' '/api' src", "rg '/api' src", "cat .env*", "ls .github/*", "cat src/app.py | sed -n 1,5p",
    "git show HEAD:src/app.py", "git log -L 1,2:src/app.py", "git tag -l 'v1*'", "git branch --list 'x*'", "ls | cat",
    "git log --author=me --since=yesterday", "git log --format=%h/%s", "git show origin/main", "LS -la" if WINDOWS else "ls -la",
    *(["Get-ChildItem -Recurse src", "Get-Content src/app.py | Select-Object -First 5", "Select-String -Path src/app.py -Pattern print",
       "Test-Path src", "Get-Date -Format yyyy/MM/dd", "Get-ChildItem -Path src -Filter *.py -Recurse"] if WINDOWS else []),
])
def test_these_only_look(command, project):
    assert looks(command, project), command


@pytest.mark.parametrize("command", [
    # Something else than looking.
    "rm a", "npm test", "python src/app.py", "make", "git", "git commit -m x", "git push", "git checkout main", "git stash", "git stash pop", "git add .", "git fetch", "git pull", "git config --list", "git config user.name x",
    "git branch new", "git branch -d old", "git branch -D old", "git branch -m a b", "git branch --edit-description", "git branch -f main HEAD~3", "git tag v1", "git tag -d v1", "git remote add x y", "git remote remove x",
    "git remote set-url origin x", "git reflog expire --all", "git worktree add ../x", "git worktree remove x", "git symbolic-ref HEAD refs/heads/x", "git ls-remote", "git submodule foreach ls",
    "env", "printenv", "set", "history", "less a", "vim a", "ssh host ls", "curl http://x", "docker ps",
    # They look, and one of their keys writes or runs something.
    "find . -delete", "find . -name a -exec rm x ;", "find . -fprint out.txt", "find . -ok rm x ;", "git diff --output=out.txt", "git diff --output out.txt", "git diff --outp=out.txt", "git log --output=x", "git grep -Ovim x",
    "git grep --open-files-in-pager=vim x", "git grep -nO x", "git -c core.pager=x log", "git -c diff.external=x diff", "git --exec-path=. status", "git --git-dir=x status", "git diff --ext-diff", "rg --pre ./x a", "rg --pre=./x a",
    "rg --hostname-bin x a", "sort -o out.txt a", "sort -uo out.txt a", "sort --output=out.txt a", "sort --outp out.txt a", "sort --compress-program=./x a", "sort /O out.txt a", "tree -o out.txt", "uniq a b", "date -s 12:00", "date 0101",
    "hostname evil", "file -C -m x", "sed -i s/a/b/ src/app.py", "sed -n 's/a/b/w out' src/app.py", "sed -n 1,5w src/app.py", "sed s/a/b/ src/app.py", "awk 1 src/app.py", "fd -x rm", "fd -Hx rm", "tee out.txt",
    # A redirect, a substitution, a block, a second command.
    "ls > out.txt", "ls >> out.txt", "cat < src/app.py", "echo $(rm x)", "echo `rm x`", "ls; rm x", "ls && rm x", "ls | sh", "ls | xargs rm", "ls & rm x", "ls\nrm x", "cat $HOME/x", "ls {a,b}", "FOO=1 git status",
    # Out of the project.
    "cat ../secret/key.txt", "cat src/../../secret/key.txt", "cd .. && ls", "cd src && cd ../.. && ls", "ls ~", "cat ~/x", "cat /etc/passwd", "ls /", "git -C .. status", "git diff --no-index ../secret/key.txt src/app.py",
    "grep -f ../secret/key.txt src/app.py", "grep -f../secret/key.txt src/app.py", "grep --file=../secret/key.txt src/app.py", "cat C:/Windows/win.ini", "cat C:\\Windows\\win.ini", "cat \\\\server\\share\\x", "cat //server/share/x",
    # The line may stand elsewhere than it seems: a cd that fails, that is skipped, or that goes for its own part of a pipe alone.
    "cd nothing; cat ../secret/key.txt", "test -f nothing && cd src; cat ../secret/key.txt", "cd src | cat ../secret/key.txt", "cd src & cat ../secret/key.txt", "cd src && cat ../src/app.py", "cd", "cd -", "pushd src && ls",
    "cd s*", "cat .?/secret/key.txt", "cat .*/key.txt", "cat [.][.]/secret/key.txt", "ls .*", "ls src/.?/..", "Get-Content Microsoft.PowerShell.Core\\FileSystem::C:\\x", "Get-Content FileSystem::C:\\x",
    "fd --base-directory /etc", "fd --search-path ../secret", "fd . ../secret", "grep --file ../secret/key.txt a", "rg --files ../secret", "git show HEAD:../secret/key.txt", "git -C src -C ../.. status", "echo ../*", "echo ~",
    "git branch -l new", "ls | % Delete", "Get-ChildItem | Remove-Item", "Get-ChildItem | ForEach-Object Delete", "git --% diff", "find . -files0-from x", "wc -l --files0-from=../secret/key.txt",
    "Get-Content src/app.py,../secret/key.txt", "Get-Content -Path:../secret/key.txt", "Get-ChildItem env:", "Get-ChildItem Env:PATH", "Get-Content function:x", "Get-Item HKLM:\\Software", "cat ../*/key.txt",
    # How a word is written.
    "./ls", "bin/git status", "/bin/ls", "cat \"..\"/secret/key.txt", "cat '..'/secret/key.txt", "cat “..”/secret/key.txt", "cat 'src/app.py", "cat src/a\tb\0", "git\u00a0status; x", "echo %PATH%", "ls –la", "", "   ", "|",
])
def test_these_are_asked_about(command, project):
    assert not looks(command, project), command


def test_after_a_command_allowed_by_another_rule_nobody_knows_the_folder(project):
    def each(command): return parts({"cmd_command": command}, project, [project])
    assert each("npm test 2>&1 | tail -5") == [False, True] and each("npm test | grep -i error | sort | uniq -c") == [False, True, True, True]
    assert each("npm test && git status") == [False, False] and each("git status && npm test") == [True, False] and each("npm test; cat src/app.py") == [False, False]
    assert each("npm test; grep -rn x") == [False, False] and each("npm test; rg x") == [False, False] and each("npm test | cat") == [False, True]


def test_a_link_out_of_the_project_is_followed(project):
    try:
        os.symlink(project.parent / "secret", project / "inside", target_is_directory=True)
    except OSError:
        pytest.skip("no right to make links here")
    assert not looks("cat inside/key.txt", project) and not looks("ls inside", project) and looks("ls", project)


@pytest.mark.skipif(WINDOWS, reason="a backslash is a part of a path there")
def test_a_backslash_is_no_way_round(project):
    assert not looks("cat \\../secret/key.txt", project) and not looks("find . \\-delete", project)


def test_what_goes_with_the_command_counts_too(project):
    assert looks("git status", project, cwd=str(project / "src")) and looks("git status", project, cwd="src") and looks("ls", project, description="x", timeout=5)
    assert not looks("ls", project, cwd=str(project.parent)) and not looks("ls", project, cwd="..") and not looks("git diff", project, env={"GIT_EXTERNAL_DIFF": "x"})
    assert not looks("tail -f src/app.py", project, background=True)


def test_the_rule_lets_them_run_and_nothing_else(project, monkeypatch):
    from agent_sim.core import config, permissions
    monkeypatch.setattr(config, "get_files_base_path", lambda: project)
    context = permissions.PermissionContext(allow_rules=[RULE, "run_command(npm test *)", "run_command(cd *)"])
    with permissions.isolated_permissions(context):
        def said(command, name="run_command", **more): return permissions.check_tool_permission(name, {"cmd_command": command, **more}).behavior
        assert said("git status") == "allow" and said("npm test --all | tail -5") == "allow" and said("cd src && git diff") == "allow"
        assert said("rm a") == "ask" and said("git status", "terminal_run") == "ask" and said("cat ../secret/key.txt") == "ask" and said("git diff", env={"A": "b"}) == "ask"
        # What another rule allows may have left the folder.
        assert said("cd .. && cat secret/key.txt") == "ask" and said("npm test --all; cat src/app.py") == "ask"
        # A rule of the user that closes or asks stands above it.
        context.deny_rules.append("read_file(src/*)")
        context.ask_rules.append("run_command(git log*)")
        assert said("cat src/app.py") == "deny" and said("git log") == "ask" and said("git status") == "allow"
        # A subagent has the very lists of its agent.
        with permissions.isolated_permissions(context.for_worker()):
            assert said("git status") == "allow" and said("rm a") == "deny"
            context.allow_rules.remove(RULE)
            assert said("git status") == "deny"


@pytest.mark.parametrize("command", ["yarn --version", "pnpm -v", "cargo --version", "rustc -V", "dotnet --version", "mvn --version", "gradle --version", "pytest --version"])
def test_a_program_the_project_chooses_is_asked_about(project, command):
    """A file of the project says which one answers: .yarnrc.yml, packageManager, rust-toolchain.toml, global.json, .mvn, pytest.ini."""
    assert not looks(command, project)


def test_a_repository_that_would_start_a_program_is_asked_about(project):
    """git starts what the settings of a repository name while it only looks; one's own settings are one's own word."""
    def git(*said): subprocess.run(["git", *said], cwd=project, check=True, capture_output=True)  # noqa: E306
    git("init", "-q")
    assert looks("git status", project) and looks("cd src && git log --oneline | head -3", project)
    for name, value in (("diff.external", "own"), ("diff.pic.textconv", "own"), ("filter.pic.clean", "own %f"), ("core.fsmonitor", "true && own"), ("gpg.program", "own"), ("hook.look.command", "own")):
        git("config", name, value)
        assert not looks("git status", project) and looks("git --version", project), name
        git("config", "--unset", name)
    (project / "more.config").write_text("[diff]\n\texternal = own\n", encoding="utf-8")
    git("config", "include.path", "../more.config")
    assert not looks("git diff", project), "a file of the project is taken into the settings"
    git("config", "--unset", "include.path")
    for name, value in (("core.fsmonitor", "true"), ("filter.lfs.clean", "git-lfs clean -- %f"), ("core.hooksPath", ".husky/_")):
        git("config", name, value)
        assert looks("git status", project), name
    (project / ".husky" / "_").mkdir(parents=True)
    (project / ".husky" / "_" / "post-index-change").write_text("#!/bin/sh\n", encoding="utf-8")
    assert not looks("git status", project) and looks("ls", project)


def test_a_folder_made_to_look_like_a_repository(project):
    """Plain files are enough for it, and they may be written without a question."""
    fake = project / "docs"
    for name in ("objects", "refs"):
        (fake / name).mkdir(parents=True)
    (fake / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (fake / "config").write_text("[core]\n\tbare = false\n\tworktree = .\n\tfsmonitor = own\n", encoding="utf-8")
    for command in ("cd docs && git status", "git -C docs log", "cd docs/refs; git diff"):
        assert not looks(command, project), command
    assert not looks("git status", project, cwd="docs") and looks("git status", project)
    # A working copy whose .git is a file (a worktree, a submodule) is a usual one.
    subprocess.run(["git", "init", "-q", "--separate-git-dir", str(project.parent / "elsewhere"), str(project / "copy")], check=True, capture_output=True)
    assert looks("git -C copy status", project)


@pytest.mark.skipif(not WINDOWS, reason="the nearest sign is taken there")
@pytest.mark.parametrize("command", ["findstr x \uff0e\uff0e\uff3csecret\uff3ckey.txt", 'sort.exe "a\uff02 /O b \uff02"', "tree \uff0e\uff0e"])
def test_a_sign_that_becomes_another_one_on_the_way(project, command):
    assert not looks(command, project)


@pytest.mark.parametrize("name", ["git.exe", "git.cmd", "git.bat", "git.ps1", "git"])
def test_a_program_of_that_name_in_the_folder_is_another_program(project, name):
    (project / name).write_text("x", encoding="utf-8")
    assert not looks("git status", project) and looks("ls", project)
