"""A build with Python inside (packaging/build_bundle.py) works with its own packages alone.

Python looks first in the folders PYTHONPATH names, then in the user's own packages (pip install --user) and only then in those that
came with it. A pydantic of somebody's other project, or the library of another Python, then took the place of the app's own, and it
did not start. The variable itself stays as it is: the agent's commands, the hooks and the user's MCP servers have it from here.

This comes before any other import, and needs nothing but what Python has loaded by then.
"""
import os
import site
import sys


def plain(folder) -> str:
    return os.path.normcase(os.path.abspath(folder))


def kept(path, named, users, home) -> list:
    """path without the folders PYTHONPATH names (named), and without the user's packages (users) and what their .pth files have added
    after them. What lies in home, this Python's own folder, stays wherever it is named."""
    named, home = {plain(entry) for entry in named if entry}, plain(home) + os.sep
    left = [entry for entry in path if not entry or plain(entry) not in named or (plain(entry) + os.sep).startswith(home)]
    start = next((at for at, entry in enumerate(left) if entry and users and plain(entry) == plain(users)), None)
    if start is not None:
        end = next((at for at in range(start, len(left)) if (plain(left[at]) + os.sep).startswith(home)), len(left))
        del left[start:end]
    return left


def alone(root=None) -> None:
    root = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if not os.path.isfile(os.path.join(root, "BUNDLE.json")):
        return  # a checkout: its packages may lie among the user's own
    named = [] if sys.flags.ignore_environment else os.environ.get("PYTHONPATH", "").split(os.pathsep)
    users = site.getusersitepackages() if site.ENABLE_USER_SITE else ""
    sys.path[:] = kept(sys.path, [entry for entry in named if entry and plain(entry) != plain(root)], users, sys.base_prefix)
