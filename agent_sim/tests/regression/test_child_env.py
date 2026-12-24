"""The environment of what the engine starts by itself, and of what it starts for the user or the agent."""
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from agent_sim.core import child_env
from agent_sim.tools.console_tools import _build_env

NAME = "NoDefaultCurrentDirectoryInExePath"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(child_env, "_ours", set())
    monkeypatch.delenv(NAME, raising=False)


def has(environment):
    return NAME.upper() in {name.upper() for name in environment}


@pytest.mark.skipif(os.name != "nt", reason="Only Windows looks for a program in the current folder first")
def test_only_the_engines_own_calls_pass_over_the_project(monkeypatch):
    """gradlew typed in a project still finds gradlew.bat there, as in the user's own terminal."""
    child_env.programs_from_path_only()
    assert has(os.environ) and not has(_build_env(None)) and not has(child_env.without_secrets(os.environ))


def test_the_users_own_word_goes_on_to_the_commands(monkeypatch):
    monkeypatch.setenv(NAME, "1")
    child_env.programs_from_path_only()
    assert has(os.environ) and has(_build_env(None))
