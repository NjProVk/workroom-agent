"""LangChain tools for skill loading."""
from __future__ import annotations

from langchain_core.tools import StructuredTool

from agent_sim.core.skills.registry import load_skill_body, list_skills


def make_load_skill_tool() -> StructuredTool:
    """Create the load_skill tool for agent tool lists."""

    def load_skill(skill_name: str) -> str:
        """
        Load the full instructions for an available skill by name.
        Call this when a skill from the Available Skills catalog matches the task,
        then follow the returned instructions carefully.
        """
        return load_skill_body(skill_name)

    names = ", ".join(s.name for s in list_skills()) or "none installed"
    return StructuredTool.from_function(
        func=load_skill,
        name="load_skill",
        description=(
            "Load full instructions for a named skill (from Available Skills catalog). "
            f"Currently installed: {names}. "
            "Returns the skill body and its folder path for optional scripts/reference files."
        ),
    )
