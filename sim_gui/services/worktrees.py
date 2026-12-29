"""Git worktrees: a chat, a scheme's run or a webhook's run that works on a branch of its own, in a
folder of its own (in the app's data folder), so that parallel work never mixes and the project's
own working copy stays as the user left it.

Settings -> Agent -> worktree_mode: "off" (the project folder, as before), "chat" (each new chat in
its own branch) or "shared" (the chats of a workspace in one branch together). Schemes and
webhooks have their own switch (each run in its own branch). Files git ignores (dependencies,
.env) are not in a worktree. The branch is merged into the project, or deleted with its folder,
from the chat's menu. Once nobody works there any more (its last chat is deleted for good), the folder
goes, and the branch with it unless some of its work is nowhere else (retire).
"""
from __future__ import annotations

import filecmp
import hashlib
import os
import re
import subprocess
import time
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
    return str(Path(output.splitlines()[0]).resolve()) if ok and output else None


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:32] or "work"


def home(data_dir, repo: str, name: str) -> Path:
    """Where a worktree lives: <data>/worktrees/<repository>-<hash>/<name>/<repository's folder name>,
    so the folder a chat shows is still named as the project is."""
    key = hashlib.sha1(str(Path(repo).resolve()).casefold().encode()).hexdigest()[:8]
    return Path(data_dir) / "worktrees" / f"{slug(Path(repo).name)}-{key}" / slug(name) / Path(repo).name


def holder(data_dir, folder) -> str:
    """The worktree of the app's that folder is in (see home); "" for any other folder."""
    try:
        inside = Path(folder or ".").relative_to(Path(data_dir) / "worktrees").parts
    except ValueError:
        return ""
    return str(Path(data_dir, "worktrees", *inside[:3])) if len(inside) >= 3 else ""


def _whole(root) -> bool:
    """The folder still has its tie to git. Without it git would look around the folder, and the app's data may lie in a repository of
    the person's: a home folder kept in git."""
    return Path(root, ".git").is_file()


def read(root) -> dict | None:
    """What git says of a worktree nobody has the record of; None: git does not know it."""
    ok, output = git(root, "worktree", "list", "--porcelain", timeout=30) if _whole(root) else (False, "")
    first = next((line[len("worktree "):] for line in output.splitlines() if line.startswith("worktree ")), "") if ok else ""
    if not first:
        return None
    ok, branch = git(root, "symbolic-ref", "--quiet", "--short", "HEAD", timeout=30)
    return {"root": str(root), "repo": first, "branch": branch.strip() if ok else ""}


def known(repo) -> dict[Path, str]:
    """{worktree: its branch} of the repository. Raises ValueError with git's words when it cannot tell."""
    ok, output = git(repo, "worktree", "list", "--porcelain", timeout=30)
    if not ok:
        raise ValueError("git cannot tell the project's worktrees: " + output[-300:])
    found, root = {}, None
    for line in output.splitlines():
        word, _, rest = line.partition(" ")
        if word == "worktree":
            root = Path(rest).resolve()
            found[root] = ""
        elif word == "branch" and root:
            found[root] = rest.removeprefix("refs/heads/")
    return found


def _forget(repo, root) -> None:
    """git's own record of a worktree goes with its folder, and those of worktrees that were made inside it. Not by `git worktree
    prune`: that forgets the person's too, when the disk they are on is not there at the moment."""
    ok, common = git(repo, "rev-parse", "--git-common-dir", timeout=30)
    spots = tuple(os.path.normcase(place) + os.sep for place in (os.path.abspath(root), Path(root).resolve()))
    for place in Path(repo, common.split("\n")[0].strip()).glob("worktrees/*/gitdir") if ok else ():
        try:
            where = os.path.join(place.parent, os.fsdecode(place.read_bytes()).strip())
        except OSError:
            continue
        if os.path.normcase(os.path.normpath(where)).startswith(spots):
            folders.remove(place.parent)


def create(data_dir, project: str, name: str, branch: str) -> dict:
    """A worktree of the repository that holds project, on branch (made from the project's current
    commit, or taken again when it exists, as a shared one is), and where in it the project's own
    folder is. aside: a folder that was in its place, and git no longer knows it. Raises ValueError with git's words when it
    cannot be made."""
    repo = top(project)
    if repo is None:
        raise ValueError("The folder is not in a git repository")
    ok, base_commit = git(repo, "rev-parse", "HEAD", timeout=30)
    if not ok:
        raise ValueError("The project has no commit yet: commit once, then a branch can be made from it")
    _, base = git(repo, "rev-parse", "--abbrev-ref", "HEAD", timeout=30)
    inner = Path(project).resolve().relative_to(Path(repo))
    root, there, aside = home(data_dir, repo, name), known(repo), None
    own = Path(data_dir).resolve() / "worktrees"
    was = next((place for place, its in there.items() if its == branch and place.is_dir() and place.is_relative_to(own)), None)
    if was and was != root.resolve():  # the project's folder was moved, and the worktree is where it was made
        root = was
    if not root.is_dir() or root.resolve() not in there:
        if _whole(root):  # git no longer knows it, as when the project is cloned anew: what was written there may be nowhere else
            number = next(number for number in range(1, 10_000) if not root.parent.with_name(f"{root.parent.name}-{number}").exists())
            aside = root.parent.with_name(f"{root.parent.name}-{number}") / root.name
            folders.carry(root.parent, aside.parent)
        elif root.exists():  # the rest of one that a program held open when it went
            folders.remove(root)
        root.parent.mkdir(parents=True, exist_ok=True)
        _forget(repo, root)  # or the other way round: the folder was deleted by hand
        exists, _ = git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", timeout=30)
        args = ["worktree", "add", str(root), branch] if exists else ["worktree", "add", "-b", branch, str(root), "HEAD"]
        ok, output = git(repo, "-c", "checkout.workers=4", *args, timeout=600)  # thousands of files are laid out twice as fast
        if not ok:
            raise ValueError("A branch of its own could not be made: " + output[-500:])
    return {"path": str(root / inner) if str(inner) != "." else str(root), "root": str(root), "repo": repo,
            "project": str(Path(project).resolve()), "branch": branch,
            "base": base.strip() if base.strip() != "HEAD" else "", "base_commit": base_commit.strip()[:40],
            **({"aside": str(aside)} if aside else {})}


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
    """The worktree's folder gone, and its branch with it (what was not merged is lost). Not by `git worktree remove`: on Windows
    it goes through a junction, and a folder of the project that was linked into the worktree (node_modules) was emptied."""
    until = time.monotonic() + 5  # an engine or a console that is ending holds it for a moment more
    while not folders.remove(info["root"]) and time.monotonic() < until:
        time.sleep(0.3)
    if not Path(info["root"], ".git").exists():  # what a program holds of the folder goes later
        _forget(info["repo"], info["root"])
    if delete_branch:
        git(info["repo"], "branch", "-D", info["branch"], timeout=60)
    holder = Path(info["root"]).parent
    if holder.exists() and not any(holder.iterdir()):
        holder.rmdir()
    return {"ok": True}


def alone(repo, tip: str, but: str = "") -> int | None:
    """Commits up to tip that no branch (but itself left out), no tag and nothing fetched has. None: git cannot tell, and what it
    cannot tell of is not deleted."""
    ok, output = git(repo, "rev-list", "--count", tip, "--not", *([f"--exclude={but}"] if but else []), "--branches", "--remotes", "--tags", timeout=120)
    first = output.split("\n")[0].strip()  # its warnings come after the answer
    return int(first) if ok and first.isdigit() else None


def _linked(path) -> bool:
    return os.path.islink(path) or getattr(os.path, "isjunction", lambda _path: False)(path)


def inside(info: dict) -> list[str]:
    """The repositories in the worktree with work that is nowhere else: a clone, a submodule, a worktree of another. Git takes each
    for one link, and what was done in it is not on the chat's branch."""
    from sim_gui.engine.command_snapshots import REMADE_FOLDERS
    root = Path(info["root"])
    going = [root.resolve(), Path(git(root, "rev-parse", "--absolute-git-dir", timeout=30)[1].split("\n")[0]).resolve()]

    def work(folder) -> bool:
        ok, dirty = git(folder, "status", "--porcelain", timeout=120)
        if not ok or dirty or not git(folder, "rev-parse", "--verify", "--quiet", "HEAD", timeout=30)[0]:
            return True
        ok, common = git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir", timeout=30)
        kept = ("--remotes", "--tags")
        if ok and not any(Path(common.split("\n")[0]).resolve().is_relative_to(place) for place in going):
            ok, count = git(folder, "rev-list", "--count", "HEAD", "--not", "--branches", *kept, timeout=120)
        else:
            # The commit the project names of it is the project's own word that it is somewhere.
            _, named = git(info["repo"], "rev-parse", "--verify", "--quiet", f"HEAD:{Path(folder).relative_to(root).as_posix()}", timeout=30)
            ok, count = git(folder, "rev-list", "--ignore-missing", "--count", "HEAD", "--branches", "--not", *kept, *named.split()[:1], timeout=120)
            ok = ok and not git(folder, "rev-parse", "--verify", "--quiet", "refs/stash", timeout=30)[0]
        return not ok or count.split("\n")[0].strip() != "0"
    found = []
    for folder, names, files in os.walk(root):
        if folder != str(root) and (".git" in names or ".git" in files):
            names.clear()
            if work(folder):
                found.append(Path(folder).relative_to(root).as_posix())
        names[:] = [name for name in names if name not in REMADE_FOLDERS and not _linked(os.path.join(folder, name))]
    return found


def hidden(info: dict) -> list[str] | None:
    """Files git does not see, so they are on no branch, and that are not the same in the project: a key, a database, a report. What
    is made anew by itself (dependencies, a cache, a log) is no loss. A folder with many of them is named once. None: git cannot tell."""
    from sim_gui.engine.command_snapshots import REMADE, REMADE_FOLDERS
    root, repo, until = Path(info["root"]), Path(info["repo"]), time.monotonic() + 5

    def own(name: str) -> bool:
        if REMADE.fullmatch(name.rsplit("/", 1)[-1]):
            return False
        try:  # too many to compare: the rest are named all the same
            return time.monotonic() > until or not (repo / name).is_file() or not filecmp.cmp(root / name, repo / name)
        except OSError:
            return True
    ok, output = git(root, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory", timeout=120)
    if not ok:
        return None
    found = []
    for line in output.split("\0"):
        if not line or REMADE_FOLDERS.intersection(line.split("/")) or _linked(root / line):
            continue
        if not line.endswith("/"):
            found += [line] * ((root / line).is_file() and own(line))
            continue
        files = []
        for folder, names, within in os.walk(root / line):
            if ".git" in names or ".git" in within:  # a repository: see inside
                names.clear()
                continue
            names[:] = [name for name in names if name not in REMADE_FOLDERS and not _linked(os.path.join(folder, name))]
            files += [name for name in (Path(folder, one).relative_to(root).as_posix() for one in within) if own(name)]
        found += files if len(files) <= 3 else [f"{line} ({len(files)})"]
    return sorted(found)


def unmerged(info: dict) -> dict | None:
    """The work that is on this branch and nowhere else; loose: some of it is not even committed, or git cannot tell; hidden: files
    that go with the folder whatever is done with the branch. None: there is nothing of it."""
    loose, unseen = False, []
    if Path(info["root"]).is_dir():
        ok, output = git(info["root"], "status", "--porcelain", timeout=120) if _whole(info["root"]) else (False, "")
        unseen = hidden(info) if ok else []
        loose = not ok or bool(output) or unseen is None or bool(inside(info))
    commits = alone(info["repo"], f"refs/heads/{info['branch']}", info["branch"]) if info["branch"] else 0
    if commits is None:  # deleted meanwhile, or git cannot say
        commits, loose = 0, loose or git(info["repo"], "show-ref", "--verify", f"refs/heads/{info['branch']}", timeout=30)[0]
    return {"branch": info["branch"], "commits": commits, "loose": loose, "hidden": unseen or []} if commits or loose or unseen else None


def rescue(info: dict, message: str) -> tuple[str, str]:
    """What is not committed yet goes to the branch. It is kept, not published: no hook, no signature and no missing name of the
    person's stands in the way. ("", "") when it is there, else what keeps it out (see retire)."""
    root = info["root"]
    ok, output = git(root, "status", "--short", timeout=120) if _whole(root) else (False, "not a git repository")
    if not ok:
        return "git", output[-300:]
    if own := inside(info):
        return "inside", ", ".join(own)
    ok, output = git(root, "add", "-A", timeout=600)
    if not ok:
        return "git", output[-300:]
    if git(root, "diff", "--cached", "--quiet", timeout=120)[0]:
        return "", ""
    name = () if git(root, "var", "GIT_COMMITTER_IDENT", timeout=30)[0] else \
        ("-c", "user.useConfigOnly=false", "-c", "user.name=Workroom Agent", "-c", "user.email=workroom-agent@localhost")
    ok, output = git(root, *name, "-c", "commit.gpgsign=false", "commit", "--no-verify", "-m", message, timeout=600)
    return ("", "") if ok else ("git", output[-300:])


def retire(root: str, info: dict | None, message: str, drop: bool = False, unasked: bool = False) -> tuple[str, str]:
    """Nobody works in this worktree any more: the folder goes, and the branch too, unless some of its work is nowhere else. What
    is not committed goes to the branch first; what cannot be put there keeps the folder. info: None when nobody has the record of
    it. drop: the person gave that work up. unasked: nobody was told that the folder goes, and files git does not see keep it.
    Returns ("", ""), or why the folder stays: "open" (a program holds it), "inside" (a repository of its own is in it), "hidden"
    or "git", with git's words."""
    there = Path(root).is_dir()
    info = info or (read(root) if there else None)
    if info is None:
        if there and not drop and Path(root, ".git").exists():
            return "git", git(root, "status", "--short", timeout=60)[1][-300:]
        folders.remove(root)  # the rest of one that was held open when it went
    elif drop:
        remove(info, bool(info["branch"]))
    else:
        repo, branch = info["repo"], info["branch"]
        if there:
            unseen = hidden(info) if unasked and _whole(root) else []
            if unseen is None:
                return "git", "ls-files"
            if unseen:
                return "hidden", ", ".join(unseen[:4]) + ("…" if len(unseen) > 4 else "")
            kept_out = rescue(info, message)
            if kept_out[0]:
                return kept_out
            if not git(root, "symbolic-ref", "--quiet", "HEAD", timeout=30)[0]:  # on no branch: such commits would go with the folder
                ok, tip = git(root, "rev-parse", "HEAD", timeout=30)
                tip = tip.split("\n")[0].strip()
                if not ok:
                    return "git", tip[-300:]
                if alone(repo, tip) != 0:
                    ok, output = git(repo, "branch", f"{branch or PREFIX + 'kept'}-{tip[:7]}", tip, timeout=60)
                    if not ok:
                        return "git", output[-300:]
        remove(info, delete_branch=False)
        if branch and alone(repo, f"refs/heads/{branch}", branch) == 0:
            git(repo, "branch", "-D", branch, timeout=60)
    return ("open", "") if Path(root).exists() else ("", "")


def strays(data_dir, taken: set[str], days: float) -> list[str]:
    """Worktrees of the app's that no chat works in: untouched for so long (what versions before 0.11.2 left behind), or the rest
    of one that a program held open when it went."""
    found = []
    for root in Path(data_dir, "worktrees").glob("*/*/*"):
        if not root.is_dir() or str(root).casefold() in taken:
            continue
        rest = not (root / ".git").exists()
        ok, inside = (True, "") if rest else git(root, "rev-parse", "--absolute-git-dir", timeout=30)
        try:
            newest = max(path.stat().st_mtime for path in [root, *(Path(inside, name) for name in ("HEAD", "index", "logs/HEAD") if inside)] if path.exists())
        except (OSError, ValueError):
            continue
        if ok and newest < time.time() - (3600 if rest else days * 86400):  # one that is being made this moment is no rest
            found.append(str(root))
    return found
