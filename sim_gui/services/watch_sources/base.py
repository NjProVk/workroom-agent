"""What every source of a watcher is made of: what it is lent, what it gives back, and how it says that it could not look.

Your own source is a .py file in the data folder's `watch_sources` folder with a subclass of `Source`
(docs/WATCHERS.en.md); the fields it asks for are the ones notification channels have."""
from __future__ import annotations

import asyncio
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
import threading
from typing import Callable

from ..channels.base import Field


class Trouble(Exception):
    """A source could not look. code: a word the page has a sentence for; detail: the rest of it (a status, a name);
    wait: the seconds a site asked to stay away for."""

    def __init__(self, code, detail="", wait=0.0):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail, self.wait = code, str(detail)[:300], wait


class Lookups(ThreadPoolExecutor):
    """Where names are looked up: the system may take half a minute over one, and nobody waits for that at the end."""

    def submit(self, function, /, *args, **more):
        done = Future()
        done.set_running_or_notify_cancel()

        def work():
            try:
                done.set_result(function(*args, **more))
            except BaseException as exc:
                done.set_exception(exc)
        threading.Thread(target=work, daemon=True, name="watch-name").start()
        return done

    def shutdown(self, wait=True, *, cancel_futures=False):
        pass


def run(work, stop: threading.Event | None = None):
    """What a coroutine gives; Trouble("closing") as soon as stop is set, whatever it waits for."""
    async def watched():
        asyncio.get_running_loop().set_default_executor(Lookups())
        task = asyncio.ensure_future(work)
        while not task.done():
            if stop is not None and stop.is_set():
                task.cancel()
                await asyncio.wait({task}, timeout=2)
                raise Trouble("closing")
            await asyncio.wait({task}, timeout=0.2)
        return task.result()
    return asyncio.run(watched())


@dataclass
class Reading:
    """What a source saw. text: words to compare; number: the number among them; items: entries that come one by one,
    each {"id", "title", "link", "text"}, newest first; up: whether it answered. leaves: an entry that is no longer
    here is gone (a file), not just old (news)."""
    text: str = ""
    number: float | None = None
    items: list | None = None
    up: bool | None = None
    leaves: bool = False
    title: str = ""
    # What the page shows of the first look and the source keeps: "found" goes into the source's own settings.
    found: dict = field(default_factory=dict)
    choices: list = field(default_factory=list)
    again: float = 0.0  # look again after so many seconds: a file is still being written


@dataclass
class Context:
    """What the app lends a source. kept: what the last answer of this source left for the next request (its ETag)."""
    data: str = ""
    proxy: str = ""
    kept: dict = field(default_factory=dict)
    render: Callable | None = None      # address -> the page as Chrome draws it; None: switched off
    closed: Callable = lambda path: False  # Settings -> Locks: whether a file or a folder is closed
    servers: dict = field(default_factory=dict)  # the user's MCP servers, by name, with their way out in their environment
    proxies: list = field(default_factory=list)  # the user's proxies, for what a command asks of the network
    stop: threading.Event = field(default_factory=threading.Event)  # set when the app closes


class Source:
    """Something to watch. Subclass it, set kind, title and fields, and write read()."""
    kind = ""
    title: str | dict = ""
    description: str | dict = ""
    fields: list[Field] = []

    def __init__(self, config: dict, context: Context | None = None):
        self.config, self.context = dict(config or {}), context or Context()

    def value(self, name: str, default=""):
        usual = next((row.default for row in self.fields if row.name == name), default)
        current = self.config.get(name)
        return usual if current in (None, "") else current

    def read(self) -> Reading:
        raise NotImplementedError
