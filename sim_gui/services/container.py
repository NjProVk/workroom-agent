"""The app in a container (packaging/docker), which has a network of its own: 127.0.0.1 there is the container alone."""
from __future__ import annotations

import functools
import os
from pathlib import Path

OUTSIDE = "host.docker.internal"  # the computer around it, by the name Docker gives it
PUBLISHED = "WORKROOM_PUBLISHED"  # set by whoever has opened a port of the container, where that cannot be seen from inside


@functools.lru_cache(maxsize=1)
def own_network(route=Path("/proc/net/route"), cards=Path("/sys/class/net"), docker=Path("/.dockerenv")) -> bool:
    """Whether what the app listens at is heard in the container alone, until a port is opened to it (docker run -p). A container that was
    given the network of its computer (--network host) has none of its own: there the app stays at 127.0.0.1, as it does everywhere.

    The card that Docker gives leads to another one, outside. So may the card of the computer itself: a VLAN's leads to one that is seen
    beside it, and where the computer is a container too (LXC), Docker's bridge is seen there. Of other programs (Podman) nothing is sure."""
    if not os.environ.get("WORKROOM_CONTAINER"):
        return False
    if os.environ.get(PUBLISHED):
        return True
    try:
        rows = [line.split() for line in route.read_text().splitlines()[1:]]
        other = (cards / next(row[0] for row in rows if row[1] == "00000000") / "iflink").read_text()
        seen = [card for card in cards.iterdir() if card.is_dir()]
        return docker.exists() and not any((card / "ifindex").read_text() == other or (card / "bridge").is_dir() for card in seen)
    except (OSError, IndexError, StopIteration):
        return False


def outward(url: str) -> str:
    """An address at this computer, as a container reaches it."""
    return url.replace("//127.0.0.1:", f"//{OUTSIDE}:") if own_network() else url
