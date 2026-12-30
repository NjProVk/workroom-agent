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


def network(folder, card, index, peer):
    (folder / "net" / card).mkdir(parents=True)
    (folder / "net" / card / "ifindex").write_text(f"{index}\n")
    (folder / "net" / card / "iflink").write_text(f"{peer}\n")
    (folder / "route").write_text(ROUTE.format(card))
    forget()
    return container.own_network(folder / "route", folder / "net")


forget = container.own_network.cache_clear


@pytest.fixture(autouse=True)
def forgotten():
    yield
    forget()


def test_a_port_is_open_to_all_only_in_a_network_of_the_containers_own(tmp_path, monkeypatch):
    assert network(tmp_path / "home", "eth0", 2, 41) is False  # no container at all, whatever its cards are
    monkeypatch.setenv("WORKROOM_CONTAINER", "1")
    assert network(tmp_path / "bridge", "eth0", 2, 41) is True
    assert network(tmp_path / "host", "enp3s0", 2, 2) is False  # --network host: this is the user's own network
    forget()
    assert container.own_network(tmp_path / "none", tmp_path / "none") is False


def test_the_model_servers_of_the_computer_are_looked_for_around_the_container(monkeypatch):
    assert container.outward("http://127.0.0.1:8080/v1") == "http://127.0.0.1:8080/v1"
    monkeypatch.setattr(container, "own_network", lambda *_: True)
    assert container.outward("http://127.0.0.1:8080/v1") == "http://host.docker.internal:8080/v1"
    from agent_sim.core import hosts
    assert hosts.is_local("http://host.docker.internal:8080/v1")  # still a server of the user's own


@pytest.mark.skipif(os.name == "nt", reason="The container is Linux")
@pytest.mark.parametrize("words, ended", [(["run", "x"], 7), ([], 7), (None, 143)])
def test_the_app_is_asked_to_go_before_the_container_ends(tmp_path, words, ended):
    """words None: docker stop, which tells everybody in it to end."""
    said = tmp_path / "said"
    for name, body in (("workroom", 'echo "workroom $*" >> "$SAID"; [ "$1" = wait ] && sleep 30; exit 7'), ("workroom-agent", 'echo "workroom-agent $*" >> "$SAID"')):
        (tmp_path / name).write_text("#!/bin/sh\n" + body + "\n")
        (tmp_path / name).chmod(0o755)
    program = subprocess.Popen(["sh", str(ROOT / "packaging/docker/workroom-container"), *(["wait"] if words is None else words)], start_new_session=True,
                               env={"PATH": f"{tmp_path}:{os.environ['PATH']}", "SAID": str(said)})
    if words is None:
        end = time.monotonic() + 10
        while not said.exists() and time.monotonic() < end:
            time.sleep(.05)
        os.killpg(program.pid, signal.SIGTERM)  # as tini -g does
    assert program.wait(timeout=20) == ended
    assert said.read_text().splitlines()[-1] == "workroom-agent --quit"


def test_the_image_is_told_what_it_is():
    text = (ROOT / "packaging/docker/Dockerfile").read_text(encoding="utf-8")
    for wanted in ("WORKROOM_CONTAINER=1", "WORKROOM_DATA_DIR=/data/app", "docker pull ghcr.io/njprovk/workroom-agent", "USER workroom", 'ENTRYPOINT ["tini", "-g", "--", "workroom-container"]'):
        assert wanted in text
    assert "\r" not in text and sys.version_info >= (3, 11)
