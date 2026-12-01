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


def test_set_project_is_remembered_in_the_runtime_project_file(ini, tmp_path):
    from agent_sim.core.project_path import set_files_base_path

    project = tmp_path / "work"
    project.mkdir()
    set_files_base_path(project)
    assert paths.runtime_project_file().read_text(encoding="utf-8") == str(project.resolve())
    config.get_settings.cache_clear()
    assert config.get_files_base_path() == project.resolve()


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
