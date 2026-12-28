"""Settings come from the environment, then config.ini, then defaults; data goes where paths says."""
from __future__ import annotations

from pathlib import Path

import pytest

from agent_sim.core import config, paths


@pytest.fixture
def ini(tmp_path, monkeypatch):
    path = tmp_path / "config.ini"
    monkeypatch.setattr(config, "CONFIG_PATHS", [path])
    for name in ("AGENT_SIM_MODEL", "AGENT_SIM_USE_THINK", "AGENT_SIM_RAG_SEARCH_K"):
        monkeypatch.delenv(name, raising=False)
    config.get_settings.cache_clear()
    yield path
    config.get_settings.cache_clear()


def test_ini_values_are_read_and_typed(ini):
    ini.write_text("[agent_sim]\nmodel = qwen3\nuse_think = yes\nrag_search_k = 9\n", encoding="utf-8")
    settings = config.get_settings()
    assert (settings.model, settings.use_think, settings.rag_search_k) == ("qwen3", True, 9)
    assert config.get_config_path() == ini


def test_environment_wins_over_ini(ini, monkeypatch):
    ini.write_text("[agent_sim]\nmodel = from-ini\n", encoding="utf-8")
    monkeypatch.setenv("AGENT_SIM_MODEL", "from-env")
    assert config.get_settings().model == "from-env"


def test_no_ini_means_defaults(ini):
    assert config.get_config_path() is None
    assert config.get_settings().model == config.Settings.model_fields["model"].default


def test_without_a_project_the_agent_works_where_it_was_started(ini, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert config.get_files_base_path() == tmp_path.resolve()
    assert config.get_files_base_path() != paths.ENGINE_DIR


def test_set_project_moves_one_console_and_tells_its_mcp_servers(ini, tmp_path, monkeypatch):
    from agent_sim.core.project_path import get_runtime_project_file, resolve_project_dir, set_files_base_path

    here, project = tmp_path / "here", tmp_path / "work"
    here.mkdir(), (project / "inside").mkdir(parents=True)
    monkeypatch.chdir(here)
    paths.configure(own_project=tmp_path / "session" / "project.txt")
    set_files_base_path(project)
    assert config.get_files_base_path() == project.resolve()
    assert get_runtime_project_file().read_text(encoding="utf-8") == str(project.resolve())
    assert resolve_project_dir() == project.resolve()  # what an MCP server it started finds
    set_files_base_path("inside")  # goes on from there, as cd does
    assert config.get_files_base_path() == (project / "inside").resolve()

    # Another console, open already or opened later: it stays in the folder it was started from.
    for name in ("AGENT_SIM_PROJECT_FILE", "MCP_FILES_BASE_DIR", "AGENT_SIM_FILES_BASE_PATH"):
        monkeypatch.delenv(name)
    paths.configure(own_project=tmp_path / "another session" / "project.txt")
    config.get_settings.cache_clear()
    assert config.get_files_base_path() == here.resolve()


def test_the_folder_is_shown_short(ini, tmp_path, monkeypatch):
    from agent_sim.core.project_path import shown_folder

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / "work" / "a project with a long name").mkdir(parents=True)
    for folder, shown in ((tmp_path, "~"), (tmp_path / "work", str(Path("~") / "work"))):
        monkeypatch.chdir(folder)
        assert shown_folder() == shown
    monkeypatch.chdir(tmp_path / "work" / "a project with a long name")
    assert shown_folder(10) == "…long name"


def test_paths_follow_agent_sim_home(monkeypatch, tmp_path):
    paths.reset()
    monkeypatch.setenv("AGENT_SIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(paths, "ENGINE_DIR", tmp_path / "engine")
    assert paths.home() == tmp_path / "home"
    assert paths.sessions_dir() == tmp_path / "home" / "sessions"
    assert paths.external_access_file() == tmp_path / "home" / "external-access.json"
    assert paths.runtime_project_file() == tmp_path / "home" / "runtime-project.txt"


def test_a_used_checkout_keeps_its_data_where_it_is(monkeypatch, tmp_path):
    paths.reset()
    monkeypatch.delenv("AGENT_SIM_HOME", raising=False)
    engine = tmp_path / "engine"
    (engine / ".agent_sim").mkdir(parents=True)
    (engine / ".runtime_project").write_text("x", encoding="utf-8")
    monkeypatch.setattr(paths, "ENGINE_DIR", engine)
    assert paths.home() == engine / ".agent_sim"
    assert paths.runtime_project_file() == engine / ".runtime_project"


def test_configure_overrides_and_resets(tmp_path):
    paths.configure(sessions=tmp_path / "s")
    assert paths.sessions_dir() == tmp_path / "s"
    paths.configure(sessions=None)
    assert paths.sessions_dir() == paths.home() / "sessions"
    with pytest.raises(ValueError, match="Unknown engine path"):
        paths.configure(nowhere=tmp_path)
