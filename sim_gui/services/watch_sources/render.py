"""A page as Chrome draws it (Settings -> Research), for a watcher: the app's own network
server does it, with its guard on every address the page asks for. It runs here as a program of its own, for its
packages are not the app's; run as a script, this file is that program."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time

LIMIT, TIME = 5_000_000, 60


def drawn(address, local, options, key="", python=None, stop=None) -> str:
    """The page's HTML after its scripts ran. options: the app's settings (mcp.network_env); local: the user gave this
    address of the local network to the watcher; stop: set when the app closes."""
    from ..mcp import bundled_servers, network_env
    from .base import Trouble
    server = bundled_servers(python=python).get("network")
    if server is None:
        raise Trouble("scripts")
    from urllib.parse import urlsplit
    parts, env = urlsplit(address), {**os.environ, **server["env"], **network_env(options, key)}
    if local:
        port = parts.port or (443 if parts.scheme == "https" else 80)
        env["AGENT_WEB_ALLOW_HOSTS"] = ",".join(filter(None, (env.get("AGENT_WEB_ALLOW_HOSTS"), f"{parts.hostname}:{port}")))
    try:
        answer = json.loads(heard([server["command"], __file__, server["args"][0]], json.dumps({"url": address, "timeout": TIME}).encode(), env, stop).decode("utf-8").splitlines()[-1])
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError):
        raise Trouble("chrome") from None
    if answer.get("error"):
        raise Trouble("chrome", answer["error"])
    status = int(answer["status"])
    if status >= 400:
        raise Trouble("slow" if status in {429, 503} else "refused" if status in {401, 403} else "missing" if status in {404, 410} else "server", status)
    return answer["html"]


def heard(line, given, env, stop) -> bytes:
    """What the program prints; it and its Chrome end when the app does."""
    from .base import Trouble
    from ..model_servers import stop_tree
    own = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
    process, until = subprocess.Popen(line, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, **own), time.monotonic() + TIME + 40
    while True:
        try:
            return process.communicate(given, timeout=0.3)[0]
        except subprocess.TimeoutExpired:
            given = None  # it has been sent
            if stop is not None and stop.is_set() or time.monotonic() > until:
                stop_tree(process)
                if time.monotonic() > until:
                    raise
                raise Trouble("closing") from None


def main():
    sys.path.insert(0, str(Path(sys.argv[1]).parent))
    asked, out = json.loads(sys.stdin.buffer.read()), sys.stdout
    sys.stdout = sys.stderr  # whatever the server's packages print is no part of the answer
    import server
    server._format_body = lambda text, *_about: text  # the page itself, not its words
    told = server.http_request("GET", asked["url"], render=True, timeout=asked["timeout"], max_chars=LIMIT)
    head, _, body = told.partition("\nBody: ")
    answer = {"error": told[:300]} if not head.startswith("HTTP ") else {"status": head.split()[1], "html": body}
    out.write(json.dumps(answer) + "\n")
    with server._render_lock:
        server._render_stop_locked()  # the hidden Chrome, at once


if __name__ == "__main__":
    main()
