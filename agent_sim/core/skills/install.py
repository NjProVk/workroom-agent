"""Install / uninstall skills from local paths or GitHub."""
from __future__ import annotations

import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from agent_sim.core.skills.loader import find_skill_dirs_in_tree, load_skill_from_dir
from agent_sim.core.skills.models import Skill
from agent_sim.core.skills.registry import (
    clear_skills_cache,
    get_project_skills_dir,
    get_user_skills_dir,
)

_GITHUB_REPO_RE = re.compile(
    r"^https?://github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+?)(?:\.git)?(?:/|$)",
    re.IGNORECASE,
)
_GITHUB_TREE_RE = re.compile(
    r"^https?://github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+)/tree/(?P<ref>[^/]+)(?:/(?P<subpath>.*))?$",
    re.IGNORECASE,
)
_GITHUB_BLOB_RE = re.compile(
    r"^https?://github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+)/blob/(?P<ref>[^/]+)/(?P<subpath>.+)$",
    re.IGNORECASE,
)


class SkillInstallError(Exception):
    """Raised when skill install/uninstall fails."""


def _target_root(*, user: bool = False) -> Path:
    root = get_user_skills_dir() if user else get_project_skills_dir()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _copy_skill_dir(src: Path, dest: Path) -> Path:
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"))
    return dest


def install_local(
    path: str | Path,
    *,
    user: bool = False,
    name: str | None = None,
) -> Skill:
    """
    Install a skill from a local directory that contains SKILL.md.
    """
    src = Path(path).expanduser().resolve()
    if not src.is_dir():
        raise SkillInstallError(f"Not a directory: {src}")
    if not (src / "SKILL.md").is_file():
        raise SkillInstallError(f"No SKILL.md in {src}")

    skill = load_skill_from_dir(src, source="user" if user else "project")
    if skill is None:
        raise SkillInstallError(
            f"Invalid SKILL.md in {src} (need name + description in frontmatter)"
        )

    folder_name = name or skill.name
    dest = _target_root(user=user) / folder_name
    # Avoid copying package into itself
    if dest.resolve() == src.resolve():
        clear_skills_cache()
        return skill

    _copy_skill_dir(src, dest)
    installed = load_skill_from_dir(dest, source="user" if user else "project")
    if installed is None:
        raise SkillInstallError(f"Installed copy is invalid: {dest}")
    clear_skills_cache()
    return installed


def _parse_github_url(url: str) -> tuple[str, str, str, str | None]:
    """
    Return (owner, repo, ref, subpath).
    ref defaults to 'main' when not specified.
    """
    url = url.strip().rstrip("/")
    m = _GITHUB_TREE_RE.match(url) or _GITHUB_BLOB_RE.match(url)
    if m:
        return (
            m.group("owner"),
            m.group("repo"),
            m.group("ref"),
            (m.group("subpath") or "").strip("/") or None,
        )
    m = _GITHUB_REPO_RE.match(url)
    if m:
        return m.group("owner"), m.group("repo"), "main", None
    raise SkillInstallError(f"Not a recognized GitHub URL: {url}")


def _download_zipball(owner: str, repo: str, ref: str, dest_zip: Path) -> None:
    # Try codeload first (no API auth), then API zipball
    urls = [
        f"https://codeload.github.com/{owner}/{repo}/zip/refs/heads/{ref}",
        f"https://codeload.github.com/{owner}/{repo}/zip/refs/tags/{ref}",
        f"https://codeload.github.com/{owner}/{repo}/zip/{ref}",
        f"https://api.github.com/repos/{owner}/{repo}/zipball/{ref}",
    ]
    last_err: Exception | None = None
    for url in urls:
        try:
            req = Request(
                url,
                headers={
                    "User-Agent": "agent-sim-skills",
                    "Accept": "application/vnd.github+json",
                },
            )
            with urlopen(req, timeout=60) as resp, open(dest_zip, "wb") as out:
                shutil.copyfileobj(resp, out)
            return
        except (HTTPError, URLError, OSError) as e:
            last_err = e
            continue
    raise SkillInstallError(
        f"Failed to download {owner}/{repo}@{ref}: {last_err}"
    )


def install_github(
    url: str,
    *,
    user: bool = False,
    name: str | None = None,
) -> list[Skill]:
    """
    Download a GitHub repo (or tree path) and install found SKILL.md folders.

    - If URL points to a specific skill folder, install that one.
    - If URL is a repo root, install all discovered skills (depth-limited).
    """
    if "github.com" not in url.lower():
        raise SkillInstallError("GitHub install requires a github.com URL")

    owner, repo, ref, subpath = _parse_github_url(url)

    with tempfile.TemporaryDirectory(prefix="agent_sim_skill_") as tmp:
        tmp_path = Path(tmp)
        zip_path = tmp_path / "repo.zip"
        _download_zipball(owner, repo, ref, zip_path)

        extract_dir = tmp_path / "extracted"
        extract_dir.mkdir()
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_dir)

        # Zipball root is usually owner-repo-<sha>
        roots = [p for p in extract_dir.iterdir() if p.is_dir()]
        repo_root = roots[0] if len(roots) == 1 else extract_dir

        search_root = repo_root
        if subpath:
            search_root = repo_root / subpath
            if not search_root.exists():
                raise SkillInstallError(
                    f"Path '{subpath}' not found in {owner}/{repo}@{ref}"
                )

        if (search_root / "SKILL.md").is_file():
            skill_dirs = [search_root]
        else:
            skill_dirs = find_skill_dirs_in_tree(search_root)

        if not skill_dirs:
            raise SkillInstallError(
                f"No SKILL.md found in {owner}/{repo}"
                + (f"/{subpath}" if subpath else "")
            )

        installed: list[Skill] = []
        for i, skill_dir in enumerate(skill_dirs):
            override = name if (name and len(skill_dirs) == 1) else None
            if name and len(skill_dirs) > 1 and i == 0:
                # only apply custom name when single skill; ignore otherwise
                override = None
            skill = install_local(skill_dir, user=user, name=override)
            installed.append(skill)

        clear_skills_cache()
        return installed


def install_skill(
    source: str,
    *,
    user: bool = False,
    name: str | None = None,
) -> list[Skill]:
    """Install from local path or GitHub URL."""
    source = source.strip()
    parsed = urlparse(source)
    if parsed.scheme in ("http", "https") or source.lower().startswith("github.com/"):
        if source.lower().startswith("github.com/"):
            source = "https://" + source
        return install_github(source, user=user, name=name)
    return [install_local(source, user=user, name=name)]


def uninstall(name: str, *, user: bool | None = None) -> Path:
    """
    Remove an installed skill folder.

    If user is None, remove the resolved skill path from the registry.
    If user is True/False, require the skill to live under that root.
    """
    from agent_sim.core.skills.registry import get_skill

    key = name.strip().lower().replace("_", "-")
    skill = get_skill(key)
    if skill is None:
        raise SkillInstallError(f"Skill not found: {name}")

    project_root = get_project_skills_dir().resolve()
    user_root = get_user_skills_dir().resolve()
    target = skill.path.resolve()

    if user is True:
        candidate = user_root / skill.name
        if candidate.is_dir() and (candidate / "SKILL.md").is_file():
            target = candidate.resolve()
        elif not _is_under(target, user_root):
            raise SkillInstallError(f"Skill '{name}' is not in user skills dir")
    elif user is False:
        candidate = project_root / skill.name
        if candidate.is_dir() and (candidate / "SKILL.md").is_file():
            target = candidate.resolve()
        elif not _is_under(target, project_root):
            raise SkillInstallError(f"Skill '{name}' is not in project skills dir")

    if target == project_root or target == user_root or target.name in {"__pycache__"}:
        raise SkillInstallError(f"Refusing to remove protected path: {target}")

    if not (target / "SKILL.md").is_file():
        raise SkillInstallError(f"Not a skill folder (missing SKILL.md): {target}")

    shutil.rmtree(target)
    clear_skills_cache()
    return target


def _is_under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False
