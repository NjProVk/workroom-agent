"""The MCP servers that come with the app, in the console: a name in mcp_servers.json is enough for them."""
import json
import os
from pathlib import Path
import sys

import pytest

from agent_sim.core import bundled_servers as own
from agent_sim.mcp_client import client


@pytest.fixture
def servers(tmp_path):
    """mcp-servers/ with network ready to run and browser without its packages."""
    for name in ("network", "browser"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "server.py").write_text("", encoding="utf-8")
        (tmp_path / name / "requirements.txt").write_text("", encoding="utf-8")
    for package in ("curl_cffi", "bs4"):
        (tmp_path / "network" / "packages" / package).mkdir(parents=True)
    return tmp_path


def test_the_name_alone_is_enough(servers):
    made = own.completed("network", {}, servers)
    assert made == own.bundled_servers(servers)["network"] and made["command"] == sys.executable
    assert made["env"]["PYTHONPATH"] == str(servers / "network" / "packages")
    with_a_word = own.completed("network", {"env": {"HTTP_PROXY": "http://p"}, "timeout": 5}, servers)
    assert with_a_word == {**made, "env": {**made["env"], "HTTP_PROXY": "http://p"}, "timeout": 5}


@pytest.mark.parametrize("python,runs_on", [("python", sys.executable), ("python3.12", sys.executable), ("py.exe", sys.executable),
                                            ("/opt/own/bin/python", "/opt/own/bin/python")])
def test_so_is_the_path_of_its_script(servers, python, runs_on):
    entry = {"transport": "stdio", "command": python, "args": [str(servers / "network" / "server.py")]}
    made = own.completed("web", entry, servers)
    assert made["command"] == runs_on and made["args"] == entry["args"]
    assert made["env"]["PYTHONPATH"] == str(servers / "network" / "packages")


def test_every_other_server_is_left_as_it_is_written(servers):
    for entry in ({"command": "npx", "args": ["-y", "some-server"]}, {"transport": "streamable_http", "url": "https://h/mcp"},
                  {"command": "python", "args": [str(servers.parent / "network" / "server.py")]}):
        assert own.completed("mine", entry, servers) == entry
    assert own.completed("unknown", {}, servers) == {}


def test_a_server_without_its_packages_is_named_with_the_way_to_them(servers, monkeypatch, capsys):
    assert own.completed("browser", {}, servers) is None
    assert own.completed("b", {"command": "python", "args": [str(servers / "browser" / "server.py")]}, servers) is None
    monkeypatch.setattr(own.completed, "__defaults__", (servers,))
    prepared = client._prepare_mcp_servers({"network": {}, "browser": {}, "mine": {"command": "npx", "args": ["x"]}})
    assert set(prepared) == {"network", "mine"} and prepared["network"]["env"]["PYTHONPATH"] == str(servers / "network" / "packages")
    told = capsys.readouterr().out
    assert "browser" in told and ("setup.bat" if os.name == "nt" else "setup.sh") in told and "network" not in told


def test_a_name_that_starts_nothing_is_not_sent_to_the_setup(servers, monkeypatch, capsys):
    """machine-pilot comes with the app too, but the console cannot start it by its name: no setup changes that."""
    (servers / "machine-pilot").mkdir()
    (servers / "machine-pilot" / "requirements.txt").write_text("", encoding="utf-8")
    monkeypatch.setattr(own.completed, "__defaults__", (servers,))
    client._prepare_mcp_servers({"machine-pilot": {}})  # its start fails then: "'command' parameter is required"
    assert "setup" not in capsys.readouterr().out
    monkeypatch.setattr(own.sys, "platform", "darwin")  # setup.sh installs no desktop-pilot there
    assert own.completed("desktop-pilot", {}, servers) == {} and own.completed("browser", {}, servers) is None


def test_the_file_to_begin_with_can_be_copied(servers):
    text = json.loads(own.example(servers))
    assert text["network"] == {} and "browser" not in text and text["mine"]["command"]
    assert Path(own.BUNDLED).name == "mcp-servers"
