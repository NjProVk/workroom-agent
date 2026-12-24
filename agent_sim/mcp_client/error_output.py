"""What an MCP server writes to its error output while it runs. It goes on to the engine's own, where it always went, and
its end is kept: when the server does not start, its last words say why, while the library knows only that the
connection was closed."""
from __future__ import annotations

from contextlib import suppress
from contextvars import ContextVar
import os
import re
import threading

from agent_sim.core.child_env import SECRET_NAME

KEPT = 16_384
_CURRENT: ContextVar = ContextVar("mcp_error_output", default=None)
_COLOURS = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_NAMED = re.compile(r"[\w.]*(Error|Exception|Exit|Interrupt)\b")


class ErrorOutput:
    def __init__(self):
        reading, writing = os.pipe()
        self.file = os.fdopen(writing, "wb", buffering=0)  # the server's
        self.end = b""
        self.listener = threading.Thread(target=self._listen, args=(reading,), name="mcp-errors", daemon=True)
        self.listener.start()

    def _listen(self, reading):
        with os.fdopen(reading, "rb", buffering=0) as pipe:
            while data := pipe.read(65_536):
                self.end = (self.end + data)[-KEPT:]
                with suppress(OSError):
                    os.write(2, data)

    def started(self):
        """The server has its own copy of the end it writes to: with ours closed, the output ends when the server does."""
        self.file.close()

    def last_words(self, config=None) -> str:
        """The error it ended with, or else its last line, without the keys it was given."""
        self.started()
        self.listener.join(0.5)  # what it wrote just before it ended may still be on its way
        lines = [line.strip(" \t|│+-") for line in _COLOURS.sub("", self.end.decode("utf-8", "replace")).splitlines()]
        lines = [line for line in lines if line]
        said = ([line for line in lines if _NAMED.match(line)] or lines or [""])[-1]
        for given in ("env", "headers"):
            for name, value in ((config or {}).get(given) or {}).items():
                if len(str(value)) > 3 and (given == "headers" or SECRET_NAME.search(str(name))):
                    said = said.replace(str(value), "…")
        return said[:300]


def listen(output: ErrorOutput) -> None:
    """The server this task starts next writes there."""
    from langchain_mcp_adapters import sessions
    plain = sessions.stdio_client
    if not hasattr(plain, "listened"):
        def stdio_client(server, *args, **kwargs):
            current = _CURRENT.get()
            return plain(server, *args, **({**kwargs, "errlog": current.file} if current is not None else kwargs))
        stdio_client.listened = plain
        sessions.stdio_client = stdio_client
    _CURRENT.set(output)
