"""How the MCP servers of a chat are started: what they may take for their modules, what is told when one does not start."""
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from agent_sim.mcp_client.client import _prepare_mcp_servers


def prepared(**config):
    return _prepare_mcp_servers({"own": config})["own"]["env"]


def test_a_server_never_looks_for_modules_in_the_project(monkeypatch, tmp_path):
    """An empty or a relative entry means the folder the server runs in, which is the project."""
    kept = [str(tmp_path / "one"), str(tmp_path / "two")]
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([kept[0], "", ".", "src", kept[1], ""]))
    assert prepared(command="python", args=["server.py"])["PYTHONPATH"] == os.pathsep.join(kept)
    monkeypatch.setenv("PYTHONPATH", os.pathsep)
    assert "PYTHONPATH" not in prepared(command="python", args=["server.py"])
    # What the user wrote for the server itself is theirs.
    assert prepared(command="python", args=["server.py"], env={"PYTHONPATH": "src"})["PYTHONPATH"] == "src"


@pytest.mark.parametrize("command,args,safe", [
    ("python", ["-m", "own_server"], True),
    ("C:\\Python313\\python.exe", ["-u", "-m", "own_server", "server.py"], True),
    ("/usr/bin/python3.12", ["-X", "utf8", "-m", "own_server"], True),
    ("py", ["-3.12", "-m", "own_server"], True),
    ("python", ["-um", "own_server"], True),
    ("python", ["-mown_server"], True),
    ("python", ["server.py", "-m", "fast"], False),
    ("python", ["-u", "server.py"], False),
    ("uvx", ["-m", "own-server"], False),
])
def test_python_started_with_a_module_does_not_put_the_project_first(command, args, safe):
    assert (prepared(command=command, args=args).get("PYTHONSAFEPATH") == "1") is safe


def test_the_users_own_word_about_the_module_path_stays():
    assert prepared(command="python", args=["-m", "own_server"], env={"PYTHONSAFEPATH": ""})["PYTHONSAFEPATH"] == ""
