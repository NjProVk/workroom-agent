"""Parse and discover Cursor-compatible SKILL.md files."""
from __future__ import annotations

import re
from pathlib import Path

from agent_sim.core.skills.models import Skill

_FRONTMATTER_RE = re.compile(
    r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z",
    re.DOTALL,
)
_BOOL_TRUE = {"1", "true", "yes", "on"}


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """
    Parse simple YAML-like frontmatter without PyYAML.

    Supports:
      key: value
      key: >-
        multiline value continued on indented lines
    """
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}, text.strip()

    raw_meta, body = match.group(1), match.group(2)
    meta: dict[str, str] = {}
    current_key: str | None = None
    current_parts: list[str] = []

    def _flush() -> None:
        nonlocal current_key, current_parts
        if current_key is None:
            return
        value = " ".join(p.strip() for p in current_parts if p.strip()).strip()
        # Strip common YAML folded/literal markers
        if value.startswith(">-") or value.startswith("|-"):
            value = value[2:].strip()
        elif value.startswith(">") or value.startswith("|"):
            value = value[1:].strip()
        if (value.startswith('"') and value.endswith('"')) or (
            value.startswith("'") and value.endswith("'")
        ):
            value = value[1:-1]
        meta[current_key] = value
        current_key = None
        current_parts = []

    for line in raw_meta.splitlines():
        if not line.strip():
            continue
        # Continuation of folded description
        if current_key and (line.startswith(" ") or line.startswith("\t")):
            current_parts.append(line.strip())
            continue
        if ":" in line:
            _flush()
            key, _, rest = line.partition(":")
            current_key = key.strip()
            current_parts = [rest.strip()] if rest.strip() else []
        elif current_key:
            current_parts.append(line.strip())

    _flush()
    return meta, body.strip()


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    return str(value).strip().lower() in _BOOL_TRUE


def load_skill_from_dir(skill_dir: Path, source: str = "project") -> Skill | None:
    """Load a single skill from a directory containing SKILL.md."""
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return None
    try:
        text = skill_md.read_text(encoding="utf-8")
    except OSError:
        return None

    meta, body = parse_frontmatter(text)
    name = (meta.get("name") or skill_dir.name).strip()
    description = (meta.get("description") or "").strip()
    if not name or not description:
        return None

    # Normalize name: lowercase, hyphens
    name = re.sub(r"[^a-z0-9\-]+", "-", name.lower()).strip("-")
    if not name:
        return None

    return Skill(
        name=name,
        description=description,
        body=body,
        path=skill_dir.resolve(),
        source=source,
        disable_model_invocation=_parse_bool(
            meta.get("disable-model-invocation") or meta.get("disable_model_invocation")
        ),
        when_to_use=(meta.get("when_to_use") or meta.get("when-to-use") or meta.get("whenToUse") or "").strip(),
    )


def discover_skills_in_dir(root: Path, source: str) -> list[Skill]:
    """Discover all skill folders under root (direct children with SKILL.md)."""
    if not root.is_dir():
        return []
    found: list[Skill] = []
    try:
        children = sorted(root.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return []
    for item in children:
        if not item.is_dir() or item.name.startswith((".", "_")):
            continue
        skill = load_skill_from_dir(item, source=source)
        if skill:
            found.append(skill)
    return found


def find_skill_dirs_in_tree(root: Path, max_depth: int = 4) -> list[Path]:
    """Find directories that contain SKILL.md within max_depth (for GitHub installs)."""
    results: list[Path] = []
    if not root.is_dir():
        return results

    def _walk(current: Path, depth: int) -> None:
        if depth > max_depth:
            return
        skill_md = current / "SKILL.md"
        if skill_md.is_file():
            results.append(current)
            return  # don't recurse into skill internals
        try:
            children = list(current.iterdir())
        except OSError:
            return
        for child in children:
            if child.is_dir() and not child.name.startswith("."):
                _walk(child, depth + 1)

    _walk(root, 0)
    return results
