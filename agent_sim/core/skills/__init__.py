"""Skills: SKILL.md packs (the format Cursor and other agents use).

Skill folders live in agent_sim/skills/ (the engine's own, never in git) and ~/.agent_sim/skills/,
or come from a path or a GitHub URL through `/skill install`. This package is only the code.
"""
from agent_sim.core.skills.models import Skill
from agent_sim.core.skills.registry import (
    build_skills_catalog,
    clear_skills_cache,
    discover_skills,
    get_project_skills_dir,
    get_skill,
    get_user_skills_dir,
    list_skills,
    load_skill_body,
)
from agent_sim.core.skills.install import (
    SkillInstallError,
    install_github,
    install_local,
    install_skill,
    uninstall,
)
from agent_sim.core.skills.tools import make_load_skill_tool

__all__ = [
    "Skill",
    "SkillInstallError",
    "build_skills_catalog",
    "clear_skills_cache",
    "discover_skills",
    "get_project_skills_dir",
    "get_skill",
    "get_user_skills_dir",
    "install_github",
    "install_local",
    "install_skill",
    "list_skills",
    "load_skill_body",
    "make_load_skill_tool",
    "uninstall",
]
