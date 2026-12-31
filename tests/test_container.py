"""The app in a container (packaging/docker): what it listens at, where it looks for model servers, and how it ends."""
from __future__ import annotations

import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import pytest

from sim_gui.services import container

ROOT = Path(__file__).resolve().parents[1]
ROUTE = "Iface\tDestination\tGateway\n{0}\t00000000\t010011AC\n{0}\t000011AC\t00000000\n"


def network(folder, card, index, peer, mark=".dockerenv", **beside):
    """The card of the way out, its number and that of the card it leads to; mark: what Docker leaves in a container; beside: the other cards there
    are, by their numbers."""
    for name, number, other in ((card, index, peer), ("lo", 1, 1), *((name, number, number) for name, number in beside.items())):
        (folder / "net" / name / ("bridge" if name == "docker0" else ".")).mkdir(parents=True)
        (folder / "net" / name / "ifindex").write_text(f"{number}\n")
        (folder / "net" / name / "iflink").write_text(f"{other}\n")
    (folder / "net/bonding_masters").write_text("")  # no card, though it lies among them
    (folder / "route").write_text(ROUTE.format(card))
    (folder / mark).write_text("")
    forget()
    return container.own_network(folder / "route", folder / "net", folder / ".dockerenv")


forget = container.own_network.cache_clear


@pytest.fixture(autouse=True)
def forgotten():
    yield
    forget()


def test_a_port_is_open_to_all_only_in_a_network_of_the_containers_own(tmp_path, monkeypatch):
    assert network(tmp_path / "home", "eth0", 2, 41) is False  # no container at all, whatever its cards are
    monkeypatch.setenv("WORKROOM_CONTAINER", "1")
    assert network(tmp_path / "bridge", "eth0", 2, 41) is True
    # --network host: this is the user's own network, though its way out may be a VLAN, or the computer itself a container of LXC.
    assert network(tmp_path / "host", "enp3s0", 2, 2, docker0=3) is False
    assert network(tmp_path / "vlan", "eno1.20", 5, 2, eno1=2) is False
    assert network(tmp_path / "lxc", "eth0", 2, 23, docker0=3) is False
    # Podman gives a card that tells nothing, or one that LXC would give as well: whoever has opened a port says so.
    assert network(tmp_path / "rootless", "tap0", 2, 2, mark=".containerenv") is False
    assert network(tmp_path / "podman", "eth0", 2, 23, mark=".containerenv") is False
    monkeypatch.setenv(container.PUBLISHED, "1")
    assert network(tmp_path / "said", "tap0", 2, 2, mark=".containerenv") is True
    monkeypatch.delenv("WORKROOM_CONTAINER")
    assert network(tmp_path / "said at home", "eth0", 2, 41) is False
    monkeypatch.setenv("WORKROOM_CONTAINER", "1")
    monkeypatch.delenv(container.PUBLISHED)
    forget()
    assert container.own_network(tmp_path / "none", tmp_path / "none") is False


def test_the_model_servers_of_the_computer_are_looked_for_around_the_container(monkeypatch):
    assert container.outward("http://127.0.0.1:8080/v1") == "http://127.0.0.1:8080/v1"
    monkeypatch.setattr(container, "own_network", lambda *_: True)
    assert container.outward("http://127.0.0.1:8080/v1") == "http://host.docker.internal:8080/v1"
    from agent_sim.core import hosts
    assert hosts.is_local("http://host.docker.internal:8080/v1")  # still a server of the user's own


def begun(tmp_path, *words, **more):
    """What the container starts, with a workroom and a workroom-agent that write down what they were called with."""
    for name, body in (("workroom", 'echo "workroom $*" >> "$SAID"; [ "$1" = wait ] && sleep 30; exit 7'), ("workroom-agent", 'echo "workroom-agent $*" >> "$SAID"')):
        (tmp_path / name).write_text("#!/bin/sh\n" + body + "\n")
        (tmp_path / name).chmod(0o755)
    return subprocess.Popen(["sh", str(ROOT / "packaging/docker/workroom-container"), *words], start_new_session=True, stderr=subprocess.PIPE, text=True,
                            env={"PATH": f"{tmp_path}:{os.environ['PATH']}", "SAID": str(tmp_path / "said"), "WORKROOM_DATA_DIR": str(tmp_path / "data/app")}, **more)


@pytest.mark.skipif(os.name == "nt", reason="The container is Linux")
@pytest.mark.parametrize("words, told, ended", [(["run", "x"], None, 7), ([], None, 7), (["wait"], signal.SIGTERM, 143), (["wait"], signal.SIGINT, 130)])
def test_the_app_is_asked_to_go_before_the_container_ends(tmp_path, words, told, ended):
    """told: docker stop, or Ctrl+C where docker run has no terminal (-t). It goes to everybody in the container."""
    program, said = begun(tmp_path, *words), tmp_path / "said"
    if told:
        end = time.monotonic() + 10
        while not said.exists() and time.monotonic() < end:
            time.sleep(.05)
        os.killpg(program.pid, told)  # as tini -g does
    assert program.wait(timeout=20) == ended
    assert said.read_text().splitlines()[-1] == "workroom-agent --quit"


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="The container is Linux, and root may write anywhere")
def test_a_folder_of_somebody_else_is_told_of_with_what_mends_it(tmp_path):
    """The user of the image has a number of its own: a folder of root's, or of the second user of a computer, it can only read."""
    folder, chats = tmp_path / "project", tmp_path / "data/app"
    folder.mkdir()
    for mode in (0o755, 0o555):  # one's own, and one's own that is given to be read alone (-v ...:ro)
        folder.chmod(mode)
        assert begun(tmp_path, "chats", cwd=folder).communicate(timeout=20)[1] == ""
    program = begun(tmp_path, "chats", cwd="/usr")
    said = program.communicate(timeout=20)[1]
    assert "cannot write to this folder" in said and "--user 0:0" in said and program.returncode == 7  # to read it is a use as well
    chats.mkdir(parents=True)
    chats.chmod(0o555)  # with that --user, over the chats of a start without it
    (tmp_path / "said").unlink()
    program = begun(tmp_path, "chats", cwd=tmp_path)
    assert "-v workroom-" in program.communicate(timeout=20)[1] and program.returncode == 1 and not (tmp_path / "said").exists()


def test_the_image_is_told_what_it_is():
    text = (ROOT / "packaging/docker/Dockerfile").read_text(encoding="utf-8")
    for wanted in ("WORKROOM_CONTAINER=1", "WORKROOM_DATA_DIR=/data/app", "docker pull ghcr.io/njprovk/workroom-agent", "USER workroom", 'ENTRYPOINT ["tini", "-g", "--", "workroom-container"]'):
        assert wanted in text
    assert "\r" not in text and sys.version_info >= (3, 11)
