"""Unit tests for skills discovery, install, and catalog."""
from __future__ import annotations

from pathlib import Path

import pytest

from agent_sim.core.skills.loader import (
    find_skill_dirs_in_tree,
    load_skill_from_dir,
    parse_frontmatter,
)
from agent_sim.core.skills.install import SkillInstallError, install_local, uninstall
from agent_sim.core.skills.registry import (
    build_skills_catalog,
    clear_skills_cache,
    discover_skills,
    get_skill,
    list_skills,
    load_skill_body,
)
from agent_sim.core.skills.tools import make_load_skill_tool


SAMPLE_SKILL = """---
name: sample-skill
description: >-
  Does sample things. Use when testing skills.
disable-model-invocation: false
---

# Sample Skill

Follow these steps carefully.
"""


def _write_skill(dir_path: Path, text: str = SAMPLE_SKILL) -> Path:
    dir_path.mkdir(parents=True, exist_ok=True)
    (dir_path / "SKILL.md").write_text(text, encoding="utf-8")
    return dir_path


class TestFrontmatter:
    def test_parse_simple(self):
        meta, body = parse_frontmatter(
            "---\nname: foo\ndescription: bar baz\n---\n\n# Hello\n"
        )
        assert meta["name"] == "foo"
        assert meta["description"] == "bar baz"
        assert body.startswith("# Hello")

    def test_parse_folded_description(self):
        meta, body = parse_frontmatter(SAMPLE_SKILL)
        assert meta["name"] == "sample-skill"
        assert "sample things" in meta["description"]
        assert "Follow these steps" in body

    def test_no_frontmatter(self):
        meta, body = parse_frontmatter("# Just markdown\n")
        assert meta == {}
        assert "Just markdown" in body


class TestLoadSkill:
    def test_load_from_dir(self, tmp_path: Path):
        skill_dir = _write_skill(tmp_path / "sample-skill")
        skill = load_skill_from_dir(skill_dir, source="project")
        assert skill is not None
        assert skill.name == "sample-skill"
        assert "sample things" in skill.description
        assert skill.path == skill_dir.resolve()
        assert skill.disable_model_invocation is False

    def test_missing_description_rejected(self, tmp_path: Path):
        d = tmp_path / "bad"
        d.mkdir()
        (d / "SKILL.md").write_text("---\nname: bad\n---\nbody\n", encoding="utf-8")
        assert load_skill_from_dir(d) is None

    def test_disable_model_invocation(self, tmp_path: Path):
        text = (
            "---\nname: manual-only\ndescription: Manual skill\n"
            "disable-model-invocation: true\n---\n\n# Manual\n"
        )
        skill = load_skill_from_dir(_write_skill(tmp_path / "manual-only", text))
        assert skill is not None
        assert skill.disable_model_invocation is True


class TestInstallLocal:
    def test_install_and_uninstall(self, tmp_path: Path, monkeypatch):
        from agent_sim.core.skills import registry as reg
        from agent_sim.core.skills import install as install_mod

        project = tmp_path / "project_skills"
        project.mkdir()
        user = tmp_path / "user_skills"
        monkeypatch.setattr(reg, "_PACKAGE_SKILLS_DIR", project)
        monkeypatch.setattr(reg, "get_project_skills_dir", lambda: project)
        monkeypatch.setattr(reg, "get_user_skills_dir", lambda: user)
        monkeypatch.setattr(install_mod, "get_project_skills_dir", lambda: project)
        monkeypatch.setattr(install_mod, "get_user_skills_dir", lambda: user)
        clear_skills_cache()

        src = _write_skill(tmp_path / "src" / "sample-skill")
        installed = install_local(src, user=False)
        assert installed.name == "sample-skill"
        assert (project / "sample-skill" / "SKILL.md").is_file()

        clear_skills_cache()
        found = get_skill("sample-skill")
        assert found is not None
        assert found.source == "project"

        removed = uninstall("sample-skill")
        assert not removed.exists()
        clear_skills_cache()
        assert get_skill("sample-skill") is None

    def test_install_invalid_raises(self, tmp_path: Path):
        empty = tmp_path / "empty"
        empty.mkdir()
        with pytest.raises(SkillInstallError):
            install_local(empty)


class TestDiscoveryCatalog:
    def test_discover_and_catalog(self, tmp_path: Path, monkeypatch):
        from agent_sim.core.skills import registry as reg

        project = tmp_path / "skills"
        _write_skill(project / "alpha", SAMPLE_SKILL.replace("sample-skill", "alpha"))
        manual = (
            "---\nname: beta\ndescription: Manual only skill\n"
            "disable-model-invocation: true\n---\n\n# Beta\n"
        )
        _write_skill(project / "beta", manual)

        monkeypatch.setattr(reg, "_PACKAGE_SKILLS_DIR", project)
        monkeypatch.setattr(reg, "get_user_skills_dir", lambda: tmp_path / "nouser")
        monkeypatch.setattr(reg, "get_extra_skills_dir", lambda: None)
        clear_skills_cache()

        skills = discover_skills(use_cache=False)
        assert "alpha" in skills
        assert "beta" in skills

        catalog = build_skills_catalog(for_model=True)
        assert "alpha" in catalog
        assert "beta" not in catalog  # disabled for model
        assert "load_skill" in catalog

        body = load_skill_body("alpha")
        assert "Skill: alpha" in body
        assert "Follow these steps" in body
        assert str(skills["alpha"].path) in body

    def test_user_overrides_project(self, tmp_path: Path, monkeypatch):
        from agent_sim.core.skills import registry as reg

        project = tmp_path / "project"
        user = tmp_path / "user"
        _write_skill(
            project / "dup",
            "---\nname: dup\ndescription: From project\n---\n\n# P\n",
        )
        _write_skill(
            user / "dup",
            "---\nname: dup\ndescription: From user\n---\n\n# U\n",
        )

        monkeypatch.setattr(reg, "_PACKAGE_SKILLS_DIR", project)
        monkeypatch.setattr(reg, "get_user_skills_dir", lambda: user)
        monkeypatch.setattr(reg, "get_extra_skills_dir", lambda: None)
        clear_skills_cache()

        skill = get_skill("dup")
        assert skill is not None
        assert skill.description == "From user"
        assert skill.source == "user"


class TestFindInTree:
    def test_find_nested(self, tmp_path: Path):
        _write_skill(tmp_path / "repo" / "skills" / "nested")
        found = find_skill_dirs_in_tree(tmp_path / "repo")
        assert len(found) == 1
        assert found[0].name == "nested"


class TestLoadSkillTool:
    def test_tool_callable(self, tmp_path: Path, monkeypatch):
        from agent_sim.core.skills import registry as reg

        project = tmp_path / "skills"
        _write_skill(project / "sample-skill")
        monkeypatch.setattr(reg, "_PACKAGE_SKILLS_DIR", project)
        monkeypatch.setattr(reg, "get_user_skills_dir", lambda: tmp_path / "nouser")
        monkeypatch.setattr(reg, "get_extra_skills_dir", lambda: None)
        clear_skills_cache()

        tool = make_load_skill_tool()
        assert tool.name == "load_skill"
        result = tool.invoke({"skill_name": "sample-skill"})
        assert "sample-skill" in result
