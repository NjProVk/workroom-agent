"""Skills: read their frontmatter, list them, install them from a folder, a ZIP or GitHub, remove them.

A skill is a folder with SKILL.md (Cursor-compatible frontmatter: name, description, optional
disable-model-invocation). Sources, lowest priority first: the engine's own folder, the extra
folder the engine is given (the test folder while it is selected), and the user folder
~/.agent_sim/skills. A name in a later source hides the same name in an earlier one.

Installing copies files only; nothing in a skill is run.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import uuid
import zipfile

import yaml

from agent_sim.core import paths

from .wrong import Wrong

_HEADER = re.compile(r"\A﻿?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", re.S)
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}\Z")
MAX_FILES = 2000
MAX_BYTES = 50 * 2 ** 20
SKIP = {".git", "__pycache__", "node_modules", ".venv", "venv"}
GITHUB = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/(?:tree|blob)/([^/]+)(?:/(.+?))?)?/?\Z")
GITHUB_API = "https://api.github.com"
GITHUB_RAW = "https://raw.githubusercontent.com"
TARGETS = {"test", "user", "engine", "custom"}


def skill_metadata(text: str) -> dict:
    match = _HEADER.match(text)
    if not match:
        return {}
    header = match.group(1) + "\n"
    try:
        value = yaml.safe_load(header)
        return value if isinstance(value, dict) else {}
    except yaml.YAMLError:
        # Keep a usable description when an unrelated field contains invalid YAML.
        # Parse only this scalar and its indented continuation; never parse the body.
        lines = header.splitlines()
        for index, line in enumerate(lines):
            if not line.startswith("description:"):
                continue
            scalar = [line]
            for continuation in lines[index + 1:]:
                if continuation and not continuation[0].isspace():
                    break
                scalar.append(continuation)
            try:
                value = yaml.safe_load("\n".join(scalar) + "\n")
                if isinstance(value, dict):
                    return value
            except yaml.YAMLError:
                return {"description": line.partition(":")[2].strip().strip("\"'")}
    return {}


def user_dir() -> Path:
    return paths.user_skills_dir()


def test_dir(data_directory) -> Path:
    return Path(data_directory) / "skills-test"


def extra_dir(data_directory, target, custom=""):
    """The engine's extra skills folder: the test folder or a chosen one, when selected."""
    if target == "test":
        return test_dir(data_directory)
    if target == "custom" and str(custom).strip():
        return Path(custom).expanduser()
    return None


def sources(engine, data_directory, target, custom=""):
    """(source, folder) from lowest to highest priority, as the engine searches them."""
    rows = [("engine", Path(engine) / "skills")]
    extra = extra_dir(data_directory, target, custom)
    if extra is not None:
        rows.append((target, extra))
    rows.append(("user", user_dir()))
    return rows


def target_dir(engine, data_directory, target, custom="") -> Path:
    if target == "custom":
        folder = extra_dir(data_directory, target, custom)
        if folder is None:
            raise Wrong("Choose the folder to install skills into", "wrongSkillFolder")
        return folder
    return {"engine": Path(engine) / "skills", "user": user_dir(), "test": test_dir(data_directory)}[target]


def describe(folder: Path):
    text = (folder / "SKILL.md").read_text(encoding="utf-8", errors="replace")
    meta = skill_metadata(text)
    description = meta.get("description", "")
    return meta, description.strip() if isinstance(description, str) else ""


def list_skills(engine, data_directory, target, custom=""):
    """Every installed skill with its source; a hidden one is marked overridden."""
    found = []
    for source, root in sources(engine, data_directory, target, custom):
        if not root.is_dir():
            continue
        for path in sorted(root.glob("*/SKILL.md")):
            folder = path.parent
            try:
                meta, description = describe(folder)
            except OSError:
                continue
            found.append({"name": folder.name, "description": description[:300], "source": source,
                          "path": str(folder), "invocable": not bool(meta.get("disable-model-invocation"))})
    winners = {row["name"]: index for index, row in enumerate(found)}
    for index, row in enumerate(found):
        row["overridden"] = winners[row["name"]] != index
    return sorted(found, key=lambda row: (row["name"], row["overridden"]))


# Slash commands of the app and the engine: a skill of the same name is called as /skill use NAME.
RESERVED = {"goal", "compact", "stats", "cost", "plan", "rewind", "vision", "mcp", "permissions", "recall-session",
            "recall", "subagents", "skills", "skill", "clear", "help", "dump", "exit", "quit", "cmd-allow", "cmd-allow-all"}
BODY_LIMIT = 60_000
INVOKE = re.compile(r"\A/(?:skill\s+use\s+)?([a-z0-9][a-z0-9-]{0,63})(?:\s+(.*))?\Z", re.S)


def invocation(text: str):
    """(name, task, explicit) for "/name task" or "/skill use name task"; None for anything else."""
    value = str(text or "").strip()
    match = INVOKE.match(value)
    if not match:
        return None
    explicit = value.startswith("/skill ") or value.startswith("/skill\t")
    name, task = match.group(1), (match.group(2) or "").strip()
    if not explicit and name in RESERVED:
        return None
    return name, task, explicit


def find_skill(name, engine, data_directory, target, custom=""):
    """The installed skill of that name that wins over the others, or None."""
    return next((row for row in list_skills(engine, data_directory, target, custom)
                 if row["name"] == name and not row["overridden"]), None)


def skill_body(folder) -> str:
    """SKILL.md without its frontmatter."""
    text = (Path(folder) / "SKILL.md").read_text(encoding="utf-8", errors="replace")
    match = _HEADER.match(text)
    return (text[match.end():] if match else text).strip()


def skill_prompt(skill: dict, task: str) -> str:
    """The message the agent gets when the user calls a skill with /name: its instructions, where
    its files are, and the user's own words."""
    body = skill_body(skill["path"])
    if len(body) > BODY_LIMIT:
        body = body[:BODY_LIMIT] + f"\n\n… (the rest of the instructions: read {Path(skill['path']) / 'SKILL.md'})"
    return (f"[SKILL: {skill['name']}] The user called this skill with /{skill['name']}. Follow its instructions "
            f"for this message. Its files (scripts, references it names) are in {skill['path']}.\n\n"
            f"<skill name=\"{skill['name']}\">\n{body}\n</skill>\n\n---\n\nUser message:\n"
            + (task or f"Run the {skill['name']} skill."))


def validate(folder: Path):
    """The skill's name, or ValueError saying what is wrong with it."""
    if not (folder / "SKILL.md").is_file():
        raise ValueError(f"{folder.name}: no SKILL.md")
    meta, description = describe(folder)
    name = str(meta.get("name") or folder.name).strip()
    if not NAME.fullmatch(name):
        raise ValueError(f"{name}: the name must be lowercase letters, digits and hyphens")
    if not description:
        raise ValueError(f"{name}: SKILL.md needs a description")
    files = total = 0
    for base, dirs, names in os.walk(folder):
        dirs[:] = [entry for entry in dirs if entry not in SKIP]
        for entry in names:
            files += 1
            total += (Path(base) / entry).lstat().st_size
    if files > MAX_FILES or total > MAX_BYTES:
        raise ValueError(f"{name}: larger than {MAX_FILES} files or {MAX_BYTES // 2 ** 20} MB")
    return name


def find(root: Path, depth=6):
    """Folders with SKILL.md under root, not looking inside a skill that was already found."""
    if (root / "SKILL.md").is_file():
        return [root]
    if depth == 0:
        return []
    found = []
    for child in sorted(root.iterdir()):
        if child.is_dir() and not child.is_symlink() and child.name not in SKIP:
            found.extend(find(child, depth - 1))
    return found


def copy_skill(folder: Path, destination: Path):
    def ignore(base, names):
        return {name for name in names if name in SKIP or os.path.islink(os.path.join(base, name))}
    shutil.copytree(folder, destination, ignore=ignore, symlinks=False)


def remove_tree(path: Path):
    def writable(function, target, _):
        os.chmod(target, stat.S_IWRITE)
        function(target)
    shutil.rmtree(path, onerror=writable)


def install_from(root: Path, target: Path, replace=False):
    """Install every skill found under root. Existing names are left alone unless replace is set."""
    report = {"installed": [], "conflicts": [], "skipped": []}
    candidates = find(root)
    if not candidates:
        raise Wrong("No SKILL.md was found there", "wrongSkillNone")
    ready = []
    for folder in candidates:
        try:
            ready.append((validate(folder), folder))
        except (ValueError, OSError) as exc:
            report["skipped"].append(str(exc))
    names = [name for name, _ in ready]
    if len(set(names)) != len(names):
        raise Wrong("Two skills there have the same name", "wrongSkillTwice")
    report["conflicts"] = [name for name in names if (target / name).exists()]
    if report["conflicts"] and not replace:
        return report
    target.mkdir(parents=True, exist_ok=True)
    for name, folder in ready:
        staging = target / f".installing-{uuid.uuid4().hex[:8]}"
        try:
            copy_skill(folder, staging)
            final = target / name
            if final.exists():
                remove_tree(final)
            staging.rename(final)
        finally:
            if staging.exists():
                remove_tree(staging)
        report["installed"].append(name)
    report["conflicts"] = []
    return report


def extract(archive: Path, destination: Path):
    """Unpack a ZIP without letting any entry escape the folder or exceed the limits."""
    root = destination.resolve()
    with zipfile.ZipFile(archive) as bundle:
        entries = bundle.infolist()
        if len(entries) > MAX_FILES * 4 or sum(entry.file_size for entry in entries) > MAX_BYTES * 4:
            raise Wrong("The archive is too large for a skill", "wrongSkillLarge")
        for entry in entries:
            if stat.S_ISLNK(entry.external_attr >> 16):
                continue
            path = (root / entry.filename).resolve()
            if not path.is_relative_to(root):
                raise ValueError(f"Unsafe path in the archive: {entry.filename}")
            if entry.is_dir():
                path.mkdir(parents=True, exist_ok=True)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(entry) as source, open(path, "wb") as output:
                shutil.copyfileobj(source, output)


def install_zip(archive: Path, target: Path, replace=False, subpath=""):
    with tempfile.TemporaryDirectory(prefix="agentsim-skill-") as folder:
        extract(archive, Path(folder))
        root = Path(folder)
        tops = [entry for entry in root.iterdir() if entry.is_dir()]
        if subpath:
            # GitHub archives hold one folder named <repo>-<ref>.
            base = tops[0] if len(tops) == 1 and not (root / "SKILL.md").exists() else root
            root = (base / subpath).resolve()
            if not root.is_relative_to(Path(folder).resolve()) or not root.is_dir():
                raise Wrong(f"The archive has no folder {subpath}", "wrongSkillPath", folder=subpath)
        return install_from(root, target, replace)


def parse_github(url: str):
    """(owner, repo, ref or "", folder or "") for a repository, /tree/ or /blob/ link."""
    match = GITHUB.match(url.strip())
    if not match:
        raise Wrong("Use a GitHub link like https://github.com/owner/repo or https://github.com/owner/repo/tree/main/skills/name", "wrongSkillLink")
    owner, repo, ref, subpath = match.groups()
    subpath = (subpath or "").strip("/")
    if subpath.endswith("SKILL.md"):
        subpath = subpath[:-len("SKILL.md")].rstrip("/")
    return owner, repo, ref or "", subpath


def skill_folders(paths, subpath=""):
    """Folders holding a SKILL.md, among repository file paths, under subpath if given."""
    prefix = subpath + "/" if subpath else ""
    folders = set()
    for path in paths:
        if path.startswith(prefix) and (path == "SKILL.md" or path.endswith("/SKILL.md")):
            folders.add(path[:-len("SKILL.md")].rstrip("/"))
    return sorted(folders)


def sparse_clone(git, remote, ref, subpath, folder: Path) -> Path:
    """Clone only the skill folders: no history, no file contents outside them."""
    import subprocess

    environment = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}

    def run(*arguments, cwd=None):
        try:
            # No console window flashes up when the app itself has none (pythonw.exe).
            return subprocess.run([git, *arguments], cwd=cwd, env=environment, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=300, check=True,
                                  creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0).stdout
        except subprocess.CalledProcessError as exc:
            text = (exc.stderr or exc.stdout or "failed").strip().splitlines()[-1]
            raise Wrong("git: " + text, "wrongSkillGit", text=text) from None
        except subprocess.TimeoutExpired:
            raise Wrong("git took longer than 5 minutes", "wrongSkillSlow") from None

    clone = folder / "repo"
    command = ["clone", "--depth", "1", "--filter=blob:none", "--sparse", "--no-tags", "--quiet"]
    run(*command, *(["--branch", ref] if ref else []), remote, str(clone))
    # The file list comes from the tree objects alone, before any file is downloaded.
    folders = skill_folders(run("ls-tree", "-r", "--name-only", "HEAD", cwd=clone).splitlines(), subpath)
    if not folders:
        raise Wrong(f"No SKILL.md in {subpath or 'the repository'}", "wrongSkillNone")
    if "" in folders:
        run("sparse-checkout", "disable", cwd=clone)
    else:
        run("sparse-checkout", "set", *folders, cwd=clone)
    return clone / subpath if subpath else clone


def api_download(owner, repo, ref, subpath, folder: Path) -> Path:
    """Without git: list the repository through the GitHub API, fetch only the skill files."""
    import httpx
    from urllib.parse import quote

    root = folder / "repo"
    headers = {"User-Agent": "workroom-agent", "Accept": "application/vnd.github+json"}
    with httpx.Client(timeout=60, follow_redirects=True, headers=headers) as client:
        def get(address, **params):
            response = client.get(address, params=params or None)
            if response.status_code == 403 and "rate limit" in response.text.lower():
                raise Wrong("GitHub's request limit is used up for now; install git or try again in an hour", "wrongSkillLimit")
            if response.status_code != 200:
                raise Wrong(f"GitHub answered {response.status_code} for {address}", "wrongSkillGithub", code=str(response.status_code))
            return response

        if not ref:
            ref = get(f"{GITHUB_API}/repos/{owner}/{repo}").json()["default_branch"]
        tree = get(f"{GITHUB_API}/repos/{owner}/{repo}/git/trees/{quote(ref, safe='')}", recursive="1").json()
        files = {entry["path"]: entry.get("size", 0) for entry in tree.get("tree", []) if entry.get("type") == "blob"}
        folders = skill_folders(files, subpath)
        if not folders:
            raise Wrong(f"No SKILL.md in {subpath or 'the repository'}"
                        + (" (GitHub cut the file list short; install git)" if tree.get("truncated") else ""),
                        "wrongSkillCut" if tree.get("truncated") else "wrongSkillNone")
        wanted = [path for path in files if any(not base or path.startswith(base + "/") for base in folders)]
        if len(wanted) > MAX_FILES * len(folders) or sum(files[path] for path in wanted) > MAX_BYTES * len(folders):
            raise Wrong("Those skills are too large", "wrongSkillLarge")
        for path in wanted:
            destination = (root / path).resolve()
            if not destination.is_relative_to(root.resolve()):
                raise ValueError(f"Unsafe path in the repository: {path}")
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(get(f"{GITHUB_RAW}/{owner}/{repo}/{quote(ref, safe='')}/{quote(path)}").content)
    return root / subpath if subpath else root


def install_github(url: str, target: Path, replace=False):
    """git when it is installed (a sparse, history-free clone), the GitHub API otherwise."""
    owner, repo, ref, subpath = parse_github(url)
    with tempfile.TemporaryDirectory(prefix="agentsim-skill-") as folder:
        git = shutil.which("git")
        root = (sparse_clone(git, f"https://github.com/{owner}/{repo}.git", ref, subpath, Path(folder)) if git
                else api_download(owner, repo, ref, subpath, Path(folder)))
        report = install_from(root, target, replace)
        report["method"] = "git" if git else "api"
        return report


def remove(path: str, engine, data_directory, target, custom=""):
    """Remove an installed skill folder; only folders that the list itself reports."""
    known = {row["path"] for row in list_skills(engine, data_directory, target, custom)}
    folder = Path(path)
    if str(folder) not in known:
        raise Wrong("That skill is not installed in a known folder", "wrongSkillGone")
    remove_tree(folder)
