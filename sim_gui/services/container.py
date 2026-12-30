"""The app in a container (packaging/docker), which has a network of its own: 127.0.0.1 there is the container alone."""
from __future__ import annotations

import functools
import os
from pathlib import Path

OUTSIDE = "host.docker.internal"  # the computer around it, by the name Docker gives it


@functools.lru_cache(maxsize=1)
def own_network(route=Path("/proc/net/route"), cards=Path("/sys/class/net")) -> bool:
    """Whether what the app listens at is heard in the container alone, until a port is opened to it (docker run -p). A container that was
    given the network of its computer (--network host) has none of its own: there the app stays at 127.0.0.1, as it does everywhere. The
    card of a container is one end of a pair, whose other end is outside."""
    if not os.environ.get("WORKROOM_CONTAINER"):
        return False
    try:
        rows = [line.split() for line in route.read_text().splitlines()[1:]]
        card = cards / next(row[0] for row in rows if row[1] == "00000000")
        return (card / "ifindex").read_text().strip() != (card / "iflink").read_text().strip()
    except (OSError, IndexError, StopIteration):
        return False


def outward(url: str) -> str:
    """An address at this computer, as a container reaches it."""
    return url.replace("//127.0.0.1:", f"//{OUTSIDE}:") if own_network() else url
