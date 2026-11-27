"""Installing skills from the GUI, on temporary folders only."""
import zipfile

import pytest

from sim_gui.services import skills


def make_skill(root, name, description="Does a thing. Use when asked.", body="# Body\n", folder=None):
    path = root / (folder or name)
    path.mkdir(parents=True)
    (path / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {description}\n---\n{body}", encoding="utf-8")
    return path


@pytest.fixture
def places(tmp_path, monkeypatch):
    monkeypatch.setattr(skills, "user_dir", lambda: tmp_path / "home" / ".agent_sim" / "skills")
    engine, data = tmp_path / "engine", tmp_path / "data"
    (engine / "skills").mkdir(parents=True)
    return engine, data


def test_folder_install_reports_conflicts_and_replaces_on_request(tmp_path, places):
    engine, data = places
    target = skills.target_dir(engine, data, "test")
    source = make_skill(tmp_path / "src", "demo-skill", folder="whatever")
    (source / "scripts").mkdir()
    (source / "scripts" / "run.py").write_text("print('hi')\n", encoding="utf-8")
    report = skills.install_from(source, target)
    assert report["installed"] == ["demo-skill"] and (target / "demo-skill" / "scripts" / "run.py").is_file()
    (source / "SKILL.md").write_text("---\nname: demo-skill\ndescription: Newer.\n---\n", encoding="utf-8")
    assert skills.install_from(source, target) == {"installed": [], "conflicts": ["demo-skill"], "skipped": []}
    assert "Newer." not in (target / "demo-skill" / "SKILL.md").read_text(encoding="utf-8")
    assert skills.install_from(source, target, replace=True)["installed"] == ["demo-skill"]
    assert "Newer." in (target / "demo-skill" / "SKILL.md").read_text(encoding="utf-8")
    assert not [entry for entry in target.iterdir() if entry.name.startswith(".installing")]


def test_a_collection_installs_valid_skills_and_skips_bad_ones(tmp_path, places):
    engine, data = places
    root = tmp_path / "repo" / "skills"
    make_skill(root, "good-one")
    make_skill(root, "Bad Name")
    make_skill(root, "no-description", description="''")
    report = skills.install_from(tmp_path / "repo", skills.user_dir())
    assert report["installed"] == ["good-one"] and len(report["skipped"]) == 2
    empty = tmp_path / "empty-place"
    empty.mkdir()
    with pytest.raises(ValueError, match="No SKILL.md"):
        skills.install_from(empty, skills.user_dir())


def test_zip_install_and_unsafe_archives(tmp_path, places):
    engine, data = places
    archive = tmp_path / "skill.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("repo-main/README.md", "readme")
        bundle.writestr("repo-main/skills/zipped/SKILL.md", "---\nname: zipped\ndescription: From a zip.\n---\n")
    target = skills.target_dir(engine, data, "user")
    assert skills.install_zip(archive, target)["installed"] == ["zipped"]
    assert skills.install_zip(archive, target, replace=True, subpath="skills/zipped")["installed"] == ["zipped"]
    with pytest.raises(ValueError):
        skills.install_zip(archive, target, subpath="skills/missing")
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as bundle:
        bundle.writestr("../../outside.txt", "nope")
    with pytest.raises(ValueError, match="Unsafe"):
        skills.install_zip(evil, target)
    assert not (tmp_path / "outside.txt").exists()


def test_listing_follows_the_engine_priority_and_removes_only_known(tmp_path, places):
    engine, data = places
    make_skill(engine / "skills", "shared", description="From the engine.")
    make_skill(skills.test_dir(data), "shared", description="From the test folder.")
    make_skill(skills.user_dir(), "only-user", description="Mine.")
    rows = skills.list_skills(engine, data, "test")
    shared = [row for row in rows if row["name"] == "shared"]
    assert [(row["source"], row["overridden"]) for row in shared] == [("test", False), ("engine", True)]
    # Without the test folder, the engine's copy is the one in use.
    assert [row["source"] for row in skills.list_skills(engine, data, "user") if row["name"] == "shared"] == ["engine"]
    with pytest.raises(ValueError):
        skills.remove(str(tmp_path), engine, data, "test")
    skills.remove(str(skills.user_dir() / "only-user"), engine, data, "test")
    assert not (skills.user_dir() / "only-user").exists()
