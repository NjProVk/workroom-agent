"""What a tool of the user's own MCP server says: the server is started for the call and ended after it."""
from __future__ import annotations

import asyncio
from contextlib import AsyncExitStack
from datetime import timedelta
import json
import os

from .base import Context, Reading, Trouble, run

TIME = 60


def call(source, _address, context: Context) -> Reading:
    from ..watchers import number
    config = context.servers.get(source["server"])
    if not config:
        raise Trouble("noServer", source["server"])
    try:
        answer = run(asyncio.wait_for(asked(config, source["tool"], source.get("args") or {}, context.proxy), TIME), context.stop)
    except Trouble:
        raise
    except Exception as exc:
        while getattr(exc, "exceptions", None):  # the library's task groups wrap what went wrong
            exc = exc.exceptions[0]
        raise Trouble("tool", f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__) from None
    text = "\n".join(part.text for part in answer.content if getattr(part, "text", None)) or json.dumps(answer.structuredContent or {}, ensure_ascii=False)
    if answer.isError:
        raise Trouble("tool", text)
    return Reading(text=text, number=number(text) if len(text) < 200 else None, title=f"{source['server']} / {source['tool']}")


def client(proxy):
    """What a server behind an address is asked with: the app's own client, by the user's proxy."""
    def make(headers=None, timeout=None, auth=None):
        from .. import research
        made = research.web_client(proxy)
        made.headers.update(headers or {})
        made.auth, made.follow_redirects = auth, True
        if timeout is not None:
            made.timeout = timeout
        return made
    return make


async def asked(config, tool, arguments, proxy):
    from mcp import ClientSession
    async with AsyncExitStack() as stack:
        if config.get("url"):
            if config.get("transport") == "sse":
                from mcp.client.sse import sse_client as reach
            else:
                from mcp.client.streamable_http import streamablehttp_client as reach
            streams = await stack.enter_async_context(reach(config["url"], headers=config.get("headers") or None, httpx_client_factory=client(proxy)))
        else:
            from mcp import StdioServerParameters, stdio_client
            errors = stack.enter_context(open(os.devnull, "w", encoding="utf-8"))
            streams = await stack.enter_async_context(stdio_client(StdioServerParameters(
                command=config["command"], args=config.get("args") or [], env={**os.environ, **(config.get("env") or {})}, cwd=config.get("cwd")), errlog=errors))
        session = await stack.enter_async_context(ClientSession(streams[0], streams[1], read_timeout_seconds=timedelta(seconds=TIME)))
        await session.initialize()
        return await session.call_tool(tool, arguments)
