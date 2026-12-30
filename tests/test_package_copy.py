"""A copy of the app that uv, pipx or pip has installed: two packages of code, with no main.py, docs/ or mcp-servers/ beside them."""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from agent_sim.core import own_files, server_packages

ROOT = Path(__file__).resolve().parents[1]


def test_what_lies_beside_the_code_is_found_in_a_checkout_and_in_a_package(tmp_path):
    assert own_files.beside("docs") == ROOT / "docs" and own_files.beside("mcp-servers") == ROOT / "mcp-servers"
    (tmp_path / "docs").mkdir()
    assert own_files.beside("docs", tmp_path) == tmp_path / "docs"
    (tmp_path / "sim_gui/beside/docs").mkdir(parents=True)
    assert own_files.beside("docs", tmp_path) == tmp_path / "sim_gui/beside/docs"


@pytest.mark.parametrize("mark, prefix, by, typed", [
    ("uv-receipt.toml", "uv/tools/workroom", "uv", "uv tool upgrade workroom"),
    ("uv-receipt.toml", "uv/tools/workroom-agent", "uv", "uv tool upgrade workroom-agent"),
    ("pipx_metadata.json", "pipx/venvs/workroom", "pipx", "pipx upgrade workroom"),
    ("", "uv/cache/archive-v0/a1b2", "uvx", "uvx workroom@latest"),
    ("", "somebody/.venv", "pip", "-m pip install --upgrade workroom")])
def test_who_has_installed_a_package_and_what_brings_it_up_to_date(tmp_path, mark, prefix, by, typed):
    place = tmp_path / prefix
    place.mkdir(parents=True)
    if mark:
        (place / mark).write_text("")
    assert own_files.installer(tmp_path, place) == by
    said = own_files.upgrade(tmp_path, place)
    assert said == typed if by != "pip" else said.endswith(typed) and Path(sys.executable).stem in said
    assert own_files.start(tmp_path) == ["-P", "-m", "sim_gui"]


def test_a_checkout_is_no_package():
    assert own_files.installer() == "" and own_files.upgrade() == "" and own_files.start() == [str(ROOT / "main.py")]


def test_the_module_starts_the_same_app(tmp_path):
    said = subprocess.run([sys.executable, "-m", "sim_gui", "--help"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert said.returncode == 0 and "--project" in said.stdout and "--server" in said.stdout, said.stderr


# The servers that come with the app ------------------------------------------------------------------------------------------
@pytest.fixture
def package(tmp_path, monkeypatch):
    """Such a copy: its servers in sim_gui/beside, its Python in a folder of the user's, and a pip that is played."""
    folder, prefix = tmp_path / "beside", tmp_path / "python"
    for name in server_packages.NAMES:
        (folder / name / "locks").mkdir(parents=True)
        (folder / name / "requirements.txt").write_text(name + ">=1\n")
        (folder / name / "locks" / f"{server_packages.system()}.txt").write_text(name + "==1.5 --hash=sha256:00\n")
    prefix.mkdir()
    asked = []

    def pip(command, **_more):
        asked.append(command)
        there = Path(command[command.index("--target") + 1])
        (there / "half").mkdir()
        refused = "--require-hashes" in command and pip.old or pip.offline
        if not refused:
            (there / "whole").mkdir()
        return SimpleNamespace(returncode=int(bool(refused)), stderr="WARNING: x\nERROR: No matching distribution\n")
    pip.old = pip.offline = False
    monkeypatch.setattr(server_packages.subprocess, "run", pip)
    monkeypatch.setattr(server_packages.sys, "prefix", str(prefix))
    monkeypatch.setattr(own_files, "installer", lambda *_: "uv")
    return SimpleNamespace(folder=folder, prefix=prefix, pip=pip, asked=asked)


def test_a_checkout_keeps_the_packages_of_its_servers_beside_them():
    assert server_packages.place(ROOT / "mcp-servers/network") == ROOT / "mcp-servers/network/packages" and server_packages.missing() == []


def test_the_packages_of_a_server_come_whole_and_lie_with_the_python(package):
    left = server_packages.missing(package.folder)
    assert left[0] == "network" and set(left) == set(server_packages.names())
    there = server_packages.bring("network", package.folder)
    assert there.parent == package.prefix / "workroom-servers" and (there / "whole").is_dir() and server_packages.place(package.folder / "network") == there
    assert "network" not in server_packages.missing(package.folder) and len(package.asked) == 1 and "--require-hashes" in package.asked[0]
    # Of another version of the app: new ones, and the old ones go.
    (package.folder / "network/requirements.txt").write_text("network>=2\n")
    assert "network" in server_packages.missing(package.folder)
    newer = server_packages.bring("network", package.folder)
    assert newer != there and not there.exists() and [one.name for one in newer.parent.iterdir()] == [newer.name]


def test_another_python_takes_the_versions_that_fit_it(package):
    package.pip.old = True  # no files of the locked versions for it
    assert (server_packages.bring("browser", package.folder) / "whole").is_dir()
    assert ["--require-hashes" in one for one in package.asked] == [True, False]


def test_what_did_not_come_leaves_nothing_behind_and_says_why(package):
    package.pip.offline = True
    with pytest.raises(OSError, match="No matching distribution"):
        server_packages.bring("network", package.folder)
    assert list((package.prefix / "workroom-servers").iterdir()) == [] and "network" in server_packages.missing(package.folder)


def test_a_python_of_the_system_is_left_alone(package, tmp_path, monkeypatch):
    monkeypatch.setattr(server_packages, "writable", lambda home: home.is_relative_to(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    (tmp_path / "cache/workroom-servers").mkdir(parents=True)
    assert server_packages.bring("network", package.folder).is_relative_to(tmp_path / "cache")
