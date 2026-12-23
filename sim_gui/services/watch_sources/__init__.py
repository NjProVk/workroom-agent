"""What a watcher can look at: the kinds that come with the app, and your own.

Each kind is one function or class that looks once and gives a Reading (base.py), or raises Trouble. Everything of the
network goes through the app's own guarded reading of pages (services/research.py): the user's proxy, and no address of
the local network unless the user gave it to this very watcher.

Your own source is a .py file in the data folder's `watch_sources` folder holding a subclass of `Source` with its own
`kind`; the app reads it the next time the list is asked for (docs/WATCHERS.en.md)."""
from __future__ import annotations

from pathlib import Path

from ..channels.base import Field
from .base import Context, Reading, Source, Trouble

__all__ = ["Context", "FASTEST", "Field", "KINDS", "Reading", "Source", "Trouble", "own_kind", "own_kinds", "read", "state_kind"]

# Kind -> the minutes between two looks at the least. A folder says by itself when something changed in it.
FASTEST = {"page": 5, "feed": 5, "json": 5, "alive": 1, "folder": 1, "command": 1, "mcp": 5}
KINDS = tuple(FASTEST)
OWN = "own:"


def own_kind(kind) -> bool:
    return str(kind).startswith(OWN) and len(str(kind)) <= 60


def state_kind(kind) -> str:
    """What is compared: entries that come one by one, whether it answers, or a value."""
    return "items" if kind in {"feed", "folder"} else "alive" if kind == "alive" else "value"


def own_kinds(folder) -> tuple[dict[str, type[Source]], list[str]]:
    """The user's own sources, by their kind ("own:" before it), and an error line for each file that failed."""
    from ..channels import KIND, load_plugins
    classes, errors = load_plugins(Path(folder) if folder else None, Source, "source")
    found = {}
    for cls in classes:
        if KIND.fullmatch(str(cls.kind or "")) and OWN + cls.kind not in found:
            found[OWN + cls.kind] = cls
        else:
            errors.append(f"{cls.plugin}: kind must be one of its own, in lowercase letters, digits, - or _")
    return found, errors


def read(source: dict, address: str, context: Context) -> Reading:
    """One look. source: as it is saved (watchers.clean_source); address: its whole address."""
    kind = source["kind"]
    if own_kind(kind):
        cls = own_kinds(Path(context.data) / "watch_sources")[0].get(kind)
        if cls is None:
            raise Trouble("own", kind.removeprefix(OWN))
        try:
            reading = cls(source.get("config") or {}, context).read()
        except Trouble:
            raise
        except Exception as exc:  # another's file: whatever goes wrong in it is its trouble, not the app's
            raise Trouble("ownFailed", f"{type(exc).__name__}: {exc}") from None
        if not isinstance(reading, Reading):
            raise Trouble("ownFailed", "read() must return a Reading")
        return reading
    from . import mcp_tool, near, web
    work = {"page": web.page, "feed": web.feed, "json": web.json_value, "alive": near.alive, "folder": near.folder, "command": near.command, "mcp": mcp_tool.call}[kind]
    if kind in {"page", "feed", "json", "alive"} and not address:
        raise Trouble("address")
    return work(source, address, context)
