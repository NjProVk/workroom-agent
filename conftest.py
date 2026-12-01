"""Shared by the app's tests (tests/) and the engine's (agent_sim/tests/)."""
from __future__ import annotations

import pytest

# set_files_base_path writes these straight into os.environ; each test starts without them.
PROJECT_ENVIRONMENT = ("AGENT_SIM_PROJECT_FILE", "MCP_FILES_BASE_DIR", "AGENT_SIM_FILES_BASE_PATH")


@pytest.fixture(autouse=True)
def engine_data_in_tmp(tmp_path_factory, monkeypatch):
    """No test reads or writes the engine's real data: console sessions, the grants to work
    outside the project, the last project, chat dumps, the MCP allow list, SSH logs."""
    from agent_sim.core import i18n, paths, tool_results

    i18n.set_language("en")  # what the tests read does not depend on this computer's language

    home = tmp_path_factory.mktemp("engine-home")
    paths.configure(home=home, sessions=home / "sessions", external_access=home / "external-access.json",
                    runtime_project=home / "runtime-project.txt", chat_dumps=home / "chat_dumps",
                    mcp_allow_list=home / "mcp_allow_list.txt", ssh_logs=home / "ssh_logs")
    monkeypatch.setattr(tool_results, "_session_dir", None)
    for name in PROJECT_ENVIRONMENT:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AGENT_SIM_HOME", str(home))  # engine processes the tests start
    yield home
    paths.reset()
    i18n.set_language(None)
