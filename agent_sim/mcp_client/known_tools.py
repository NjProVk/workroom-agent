"""What each MCP server offered when it last ran, so that a chat need not wait for it: its tools go to the model as they
were then, the server comes up meanwhile, and a call waits for it (manager.py).

One file in paths.mcp_known_dir() for a server and the configuration it ran with. Another command, another address or an
edited script is another server: that one is waited for. One that did not start is not waited for either: its tools stay
on offer after one failure, which may be the network's, and not after the next, until it is up again."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import stat

from langchain_core.tools import StructuredTool

from agent_sim.core import paths

FORGIVEN = 1    # starts that failed one after another and left the tools on offer
KEPT_FILES = 100

# What else a server's tools depend on, said by the host program: name -> anything JSON can hold.
DEPENDS: dict = {}

write = paths.write_whole

# Stands in a file for the folder its server was told of, which is another in each project, and which it may name to the model: with
# the folder of another chat there, the list of tools would change once the server is up. No text of a server has this sign.
FOLDER = "\\u0000"


def _quoted(folder, ascii_only=False) -> str:
    return json.dumps(str(folder), ensure_ascii=ascii_only)[1:-1]


def without(text: str, folder) -> str:
    """The JSON of what a server says, the same in every project; within() gives it one again."""
    return text.replace(_quoted(folder), FOLDER) if folder else text


def within(text: str, folder) -> str:
    return text.replace(FOLDER, _quoted(folder))


def told(config: dict, project) -> str:
    """The project's folder, if the server is told of it."""
    return str(project) if str(project) and _quoted(project) in json.dumps(config, ensure_ascii=False, default=repr) else ""


def mark(name: str, config: dict, project="") -> str:
    """The server as it is configured, with the size and the time of the files its command names. Its secrets are in
    here only as a part of the checksum. project: a server told which folder is open is the same one in each of them."""
    files = []
    for part in [config.get("command"), *(config.get("args") or [])]:
        try:
            found = os.stat(str(part)) if os.path.isabs(str(part or "")) else None
        except (OSError, ValueError):
            continue
        if found is not None and stat.S_ISREG(found.st_mode):
            files.append((found.st_size, found.st_mtime_ns))
    plain = json.dumps([config, files, DEPENDS.get(name)], sort_keys=True,
                       default=lambda value: getattr(value, "__qualname__", None) or repr(value))
    if str(project):
        plain = plain.replace(_quoted(project, ascii_only=True), FOLDER)
    return hashlib.sha256(plain.encode("utf-8", "surrogatepass")).hexdigest()


def shown(tool) -> list:
    """All that a tool is to the model and to the rules about it."""
    schema = tool.args_schema
    if not isinstance(schema, dict):
        schema = schema.model_json_schema() if hasattr(schema, "model_json_schema") else {}
    return [tool.name, tool.description or "", schema, tool.metadata]


def place(name: str, marked: str) -> Path:
    return paths.mcp_known_dir() / (hashlib.sha256(f"{name}\n{marked}".encode("utf-8", "surrogatepass")).hexdigest()[:24] + ".json")


def read(name: str, marked: str, folder="") -> dict | None:
    """{"tools": what to offer, "failed": how many times in a row it did not start}; None for a server not seen as it is now.
    folder: the one this chat's server is told of."""
    try:
        kept = json.loads(within(place(name, marked).read_text(encoding="utf-8"), folder))
        failed = int(kept["failed"])
        rows = kept["tools"] if failed <= FORGIVEN else []
        return {"tools": [as_tool(row) for row in rows], "failed": failed}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def as_tool(row: dict) -> StructuredTool:
    """What the model is shown of a tool; the manager's own proxy does the calling."""
    def call(**arguments):
        raise RuntimeError("called through the manager only")
    return StructuredTool(name=str(row["name"]), description=str(row["description"]), args_schema=dict(row["schema"]),
                          metadata=row["metadata"], func=call)


def came_up(name: str, marked: str, tools, folder="") -> None:
    rows = [dict(zip(("name", "description", "schema", "metadata"), shown(tool))) for tool in tools]
    _keep(place(name, marked), {"server": name, "failed": 0, "tools": rows}, folder)


def did_not_start(name: str, marked: str) -> None:
    try:
        kept = json.loads(place(name, marked).read_text(encoding="utf-8"))
        kept = {**kept, "failed": int(kept["failed"]) + 1}
    except (OSError, ValueError, KeyError, TypeError):
        kept = {"server": name, "failed": FORGIVEN + 1, "tools": []}
    _keep(place(name, marked), kept)


def _keep(path: Path, kept: dict, folder="") -> None:
    """Written only when something is new. It is a help, not a need: a server never fails over it."""
    try:
        text = without(json.dumps(kept, ensure_ascii=False), folder)
        try:
            if path.read_text(encoding="utf-8") == text:
                return
        except (OSError, ValueError):
            pass
        write(path, text)
        for old in sorted(path.parent.glob("*.json"), key=lambda file: file.stat().st_mtime)[:-KEPT_FILES]:
            old.unlink(missing_ok=True)
    except (OSError, ValueError, TypeError):
        pass
