"""Git worktrees: a chat, a scheme's run or a webhook's run that works on a branch of its own, in a
folder of its own (in the app's data folder), so that parallel work never mixes and the project's
own working copy stays as the user left it.

Settings -> Agent -> worktree_mode: "off" (the project folder, as before), "chat" (each new chat in
its own branch) or "shared" (the chats of a workspace in one branch together). Schemes and
webhooks have their own switch (each run in its own branch). Files git ignores (dependencies,
.env) are not in a worktree. The branch is merged into the project, or deleted with its folder,
from the chat's menu.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path

from agent_sim.core import folders
from .workspace import SAFE_GIT
from .wrong import Wrong

MODES = ("off", "chat", "shared")
PREFIX = "workroom/"
# Nobody is there to type a password or to fill in a commit message.
QUIET = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_EDITOR": "true", "GIT_MERGE_AUTOEDIT": "no"}


def git(folder, *args, timeout: int = 180) -> tuple[bool, str]:
    try:
        done = subprocess.run(["git", *SAFE_GIT, *args], cwd=str(folder), capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout, env={**os.environ, **QUIET},
                              creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"{type(exc).__name__}: {exc}"
    return done.returncode == 0, ((done.stdout or "") + (done.stderr or "")).strip()


def top(folder) -> str | None:
    """The repository's own folder that holds folder, or None when it is in none (or git is missing)."""
    if not folder or not Path(folder).is_dir():
        return None
    ok, output = git(folder, "rev-parse", "--show-toplevel", timeout=30)
    return str(Path(output.splitlines()[-1]).resolve()) if ok and output else None


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:32] or "work"


def home(data_dir, repo: str, name: str) -> Path:
    """Where a worktree lives: <data>/worktrees/<repository>-<hash>/<name>/<repository's folder name>,
    so the folder a chat shows is still named as the project is."""
    key = hashlib.sha1(str(Path(repo).resolve()).casefold().encode()).hexdigest()[:8]
    return Path(data_dir) / "worktrees" / f"{slug(Path(repo).name)}-{key}" / slug(name) / Path(repo).name


def known(repo: str) -> set[str]:
    ok, output = git(repo, "worktree", "list", "--porcelain", timeout=30)
    if not ok:
        return set()
    return {str(Path(line[len("worktree "):]).resolve()).casefold() for line in output.splitlines() if line.startswith("worktree ")}


def create(data_dir, project: str, name: str, branch: str) -> dict:
    """A worktree of the repository that holds project, on branch (made from the project's current
    commit, or taken again when it exists, as a shared one is), and where in it the project's own
    folder is. Raises ValueError with git's words when it cannot be made."""
    repo = top(project)
    if repo is None:
        raise ValueError("The folder is not in a git repository")
    ok, base_commit = git(repo, "rev-parse", "HEAD", timeout=30)
    if not ok:
        raise ValueError("The project has no commit yet: commit once, then a branch can be made from it")
    _, base = git(repo, "rev-parse", "--abbrev-ref", "HEAD", timeout=30)
    inner = Path(project).resolve().relative_to(Path(repo))
    root = home(data_dir, repo, name)
    if str(root.resolve()).casefold() not in known(repo):
        if root.exists():  # a folder left behind by a worktree git no longer knows
            folders.remove(root)
        root.parent.mkdir(parents=True, exist_ok=True)
        git(repo, "worktree", "prune", timeout=60)
        exists, _ = git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", timeout=30)
        args = ["worktree", "add", str(root), branch] if exists else ["worktree", "add", "-b", branch, str(root), "HEAD"]
        ok, output = git(repo, *args, timeout=600)
        if not ok:
            raise ValueError("A branch of its own could not be made: " + output[-500:])
    return {"path": str(root / inner) if str(inner) != "." else str(root), "root": str(root), "repo": repo,
            "project": str(Path(project).resolve()), "branch": branch,
            "base": base.strip() if base.strip() != "HEAD" else "", "base_commit": base_commit.strip()[:40]}


def commit_all(info: dict, message: str) -> tuple[bool, str]:
    """What is not committed yet in the worktree, committed on its branch (nothing to commit is fine)."""
    ok, output = git(info["root"], "status", "--porcelain")
    if not ok:
        return False, output
    if not output.strip():
        return True, ""
    ok, output = git(info["root"], "add", "-A")
    if ok:
        ok, output = git(info["root"], "commit", "-m", message)
    return ok, output


def half_done(repo) -> str:
    """What the person has begun in the project with git and not finished, or "" (resolved conflicts of theirs live nowhere else)."""
    ok, folder = git(repo, "rev-parse", "--absolute-git-dir", timeout=30)
    if not ok:
        raise ValueError("git cannot read the project: " + folder[-300:])
    for name, what in (("MERGE_HEAD", "merge"), ("rebase-merge", "rebase"), ("rebase-apply", "rebase"), ("CHERRY_PICK_HEAD", "cherry-pick"),
                       ("REVERT_HEAD", "revert")):
        if (Path(folder.splitlines()[-1]) / name).exists():
            return what
    return "merge" if git(repo, "ls-files", "--unmerged", timeout=30)[1] else ""


def merge(info: dict, message: str) -> dict:
    """The branch, with what is not committed yet, merged into the branch the project has checked
    out. A conflict leaves the project as it was (the merge is taken back) and says so. A merge of the person's own that
    is not finished is not touched: taking ours back would take theirs."""
    begun = half_done(info["repo"])
    if begun:
        raise Wrong(f"Your own git {begun} in the project is not finished: finish it or take it back, then merge the chat's branch. "
                    "Nothing was touched", "worktreeHalfDone", what=begun)
    ok, output = commit_all(info, message)
    if not ok:
        return {"ok": False, "error": "The work could not be committed: " + output[-600:]}
    _, target = git(info["repo"], "rev-parse", "--abbrev-ref", "HEAD", timeout=30)
    ok, output = git(info["repo"], "merge", "--no-ff", "--no-edit", "-m", f"Merge {info['branch']}: {message}", info["branch"])
    if not ok:
        if half_done(info["repo"]):  # git stops on a conflict with the merge begun, and refuses other things before it begins
            back, said = git(info["repo"], "merge", "--abort", timeout=60)
            if not back:
                return {"ok": False, "error": "The merge stopped and git could not take it back; see `git status` in the project: " + said[-600:],
                        "target": target.strip()}
        return {"ok": False, "error": "The merge stopped and was taken back, the project is as it was: " + output[-600:],
                "target": target.strip()}
    return {"ok": True, "target": target.strip(), "output": output[-600:]}


def remove(info: dict, delete_branch: bool = True) -> dict:
    """The worktree's folder gone, and its branch with it (what was not merged is lost)."""
    ok, output = git(info["repo"], "worktree", "remove", "--force", info["root"], timeout=300)
    if not ok and Path(info["root"]).exists():
        folders.remove(info["root"])
        git(info["repo"], "worktree", "prune", timeout=60)
    if delete_branch:
        git(info["repo"], "branch", "-D", info["branch"], timeout=60)
    holder = Path(info["root"]).parent
    if holder.exists() and not any(holder.iterdir()):
        holder.rmdir()
    return {"ok": True}
