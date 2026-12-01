"""Skill discovery registry with project / user / extra paths."""
from __future__ import annotations

from pathlib import Path

from agent_sim.core.paths import ENGINE_DIR
from agent_sim.core.skills.loader import discover_skills_in_dir, load_skill_from_dir
from agent_sim.core.skills.models import Skill

# Skill folders shipped with or installed into the engine: agent_sim/skills/. The code lives in
# agent_sim/core/skills/, so that folder holds only skills (and is not in git).
_PACKAGE_SKILLS_DIR = ENGINE_DIR / "skills"
_USER_SKILLS_DIR = Path.home() / ".agent_sim" / "skills"

_CACHE: dict[str, Skill] | None = None


def get_project_skills_dir() -> Path:
    """Project-bundled skills directory (agent_sim/skills/)."""
    return _PACKAGE_SKILLS_DIR


def get_user_skills_dir() -> Path:
    """User-global skills directory (~/.agent_sim/skills/)."""
    return _USER_SKILLS_DIR


def get_extra_skills_dir() -> Path | None:
    """Optional extra skills path from config."""
    try:
        from agent_sim.core.config import get_settings

        path = (get_settings().skills_path or "").strip()
        if path:
            p = Path(path).expanduser().resolve()
            if p.is_dir():
                return p
    except Exception:
        pass
    return None


def skills_search_paths() -> list[tuple[Path, str]]:
    """
    Ordered search paths. Later entries override earlier ones on name clash.
    Order: project → extra → user (user wins).
    """
    paths: list[tuple[Path, str]] = [
        (get_project_skills_dir(), "project"),
    ]
    extra = get_extra_skills_dir()
    if extra and extra != get_project_skills_dir():
        paths.append((extra, "extra"))
    user = get_user_skills_dir()
    if user != get_project_skills_dir():
        paths.append((user, "user"))
    return paths


def clear_skills_cache() -> None:
    """Invalidate discovery cache (after install/uninstall)."""
    global _CACHE
    _CACHE = None


def discover_skills(*, use_cache: bool = True) -> dict[str, Skill]:
    """Discover all skills. User/extra override project on same name."""
    global _CACHE
    if use_cache and _CACHE is not None:
        return _CACHE

    registry: dict[str, Skill] = {}
    for root, source in skills_search_paths():
        for skill in discover_skills_in_dir(root, source=source):
            # Skip non-skill package modules sitting next to SKILL folders
            if skill.path.name in {
                "__pycache__",
            }:
                continue
            registry[skill.name] = skill

    _CACHE = registry
    return registry


def list_skills(*, include_disabled: bool = True) -> list[Skill]:
    """Return skills sorted by name."""
    skills = list(discover_skills().values())
    if not include_disabled:
        skills = [s for s in skills if not s.disable_model_invocation]
    return sorted(skills, key=lambda s: s.name)


def get_skill(name: str) -> Skill | None:
    """Get skill by name (case-insensitive, hyphen-normalized)."""
    key = name.strip().lower().replace("_", "-")
    return discover_skills().get(key)


def load_skill_body(name: str) -> str:
    """
    Return full skill body for agent consumption, including path metadata.
    Reloads SKILL.md from disk so edits are picked up.
    """
    skill = get_skill(name)
    if skill is None:
        available = ", ".join(s.name for s in list_skills()) or "(none)"
        return f"Skill not found: {name!r}. Available: {available}"

    # Fresh read in case file changed
    fresh = load_skill_from_dir(skill.path, source=skill.source)
    if fresh is None:
        return f"Skill '{name}' exists but SKILL.md could not be read from {skill.path}"

    return (
        f"# Skill: {fresh.name}\n"
        f"Path: {fresh.path}\n"
        f"Source: {fresh.source}\n\n"
        f"{fresh.description}\n\n"
        f"---\n\n"
        f"{fresh.body}"
    )


SKILL_BUDGET_CONTEXT_PERCENT = .01
DEFAULT_CHAR_BUDGET = 8000
MAX_LISTING_DESC_CHARS = 250
MIN_DESC_LENGTH = 20


def build_skills_catalog(*, for_model: bool = True, context_tokens: int | None = None,
                         char_budget: int | None = None) -> str:
    """
    Build a short catalog block for system/planning prompts.

    If for_model=True, skills with disable_model_invocation are omitted
    (they are only available via explicit /skill use).
    """
    skills = list_skills(include_disabled=not for_model)
    if for_model:
        skills = [s for s in skills if not s.disable_model_invocation]
    if not skills:
        return ""

    lines = [
        "## Available Skills",
        "Skills provide specialized workflows. When a skill matches the task, "
        "call the `load_skill` tool with its name, then follow its instructions.",
        "",
    ]
    if not for_model:
        return "\n".join([*lines, *[f"- **{s.name}**: {s.description}" for s in skills]])

    from agent_sim.core.config import get_settings
    settings = get_settings()
    # Explicit caller budgets still work, while the default restores the full
    # connected catalogue (bodies remain available through load_skill).
    if char_budget is None and getattr(settings, "full_tools_and_skills", True):
        descriptions = [s.description + (" - " + s.when_to_use if s.when_to_use else "") for s in skills]
        return "\n".join([*lines, *[f"- **{s.name}**: {description}" for s, description in zip(skills, descriptions)]])

    if char_budget is None:
        context = context_tokens or int(getattr(settings, "skills_catalog_context_tokens", 200000))
        percent = float(getattr(settings, "skills_catalog_budget_percent", SKILL_BUDGET_CONTEXT_PERCENT))
        char_budget = max(0, int(context * 4 * max(0.0, percent)))
    budget = max(0, char_budget)
    header = "\n".join(lines)

    def description(skill: Skill) -> str:
        text = " ".join(skill.description.split())
        if skill.when_to_use:
            text += " - " + " ".join(skill.when_to_use.split())
        return text[:MAX_LISTING_DESC_CHARS]

    bundled = [skill for skill in skills if skill.source == "bundled"]
    other = [skill for skill in skills if skill.source != "bundled"]
    # "project" is user-installable in this package; only explicitly bundled
    # skills have an exemption from the shared description budget.
    protected = [f"- **{s.name}**: {description(s)}" for s in bundled]
    full = [f"- **{s.name}**: {description(s)}" for s in other]
    complete = "\n".join([header, *protected, *full])
    if len(complete) <= budget:
        return complete
    prefix = "\n".join([header, *protected])
    base_lines = [f"- **{s.name}**" for s in other]
    base_cost = len(prefix) + sum(len(line) + 1 for line in base_lines)
    per_desc = (budget - base_cost) // max(1, len(other)) - 2
    if per_desc >= MIN_DESC_LENGTH:
        trimmed = [f"{line}: {description(skill)[:per_desc]}" for line, skill in zip(base_lines, other)]
        return "\n".join([prefix, *trimmed])
    # A large catalogue can exceed the budget even as names. Retain every
    # discoverable name in a compact comma-separated list, without descriptions.
    names = ", ".join(skill.name for skill in other)
    compact = prefix + ("\nSkill names: " + names if names else "")
    return compact
