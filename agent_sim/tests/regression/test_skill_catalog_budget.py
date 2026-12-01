"""Skill frontmatter and catalogue token/character budget regressions."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from agent_sim.core.skills.loader import load_skill_from_dir
from agent_sim.core.skills.models import Skill
from agent_sim.core.skills import registry


def skill(index, *, source="project", when=""):
    return Skill(name=f"skill-{index}", description="Description " * 45, body="body", path=Path("."), source=source, when_to_use=when)


def test_catalogue_340_skills_remains_within_one_percent_budget(monkeypatch):
    from agent_sim.core.config import get_settings
    monkeypatch.setattr(get_settings(), "full_tools_and_skills", False)
    skills = [skill(index) for index in range(340)]
    monkeypatch.setattr(registry, "list_skills", lambda **kwargs: skills)
    catalogue = registry.build_skills_catalog(context_tokens=200000)
    assert len(catalogue) <= 8000
    assert all(item.name in catalogue for item in skills)
    assert "Description " * 45 not in catalogue


def test_description_cap_and_when_to_use(monkeypatch):
    item = Skill("short", "Basic workflow", "body", Path("."), "project", when_to_use="Use when debugging parser errors")
    monkeypatch.setattr(registry, "list_skills", lambda **kwargs: [item])
    catalogue = registry.build_skills_catalog(char_budget=1000)
    assert "Basic workflow - Use when debugging parser errors" in catalogue


def test_bundled_description_kept_when_other_descriptions_become_names(monkeypatch):
    skills = [skill("protected", source="bundled"), *[skill(index) for index in range(100)]]
    monkeypatch.setattr(registry, "list_skills", lambda **kwargs: skills)
    catalogue = registry.build_skills_catalog(char_budget=2000)
    assert "- **skill-protected**: " + skills[0].description[:250] in catalogue
    assert "Skill names:" in catalogue
    assert all(item.name in catalogue for item in skills)


def test_frontmatter_supports_when_to_use_aliases(tmp_path):
    for field in ("when_to_use", "when-to-use", "whenToUse"):
        folder = tmp_path / field
        folder.mkdir()
        (folder / "SKILL.md").write_text(f"---\nname: sample\ndescription: Sample workflow\n{field}: Parser tasks\n---\nBody\n", encoding="utf-8")
        assert load_skill_from_dir(folder).when_to_use == "Parser tasks"
