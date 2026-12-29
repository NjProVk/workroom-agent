"""Convert saved CLI and Desktop transcripts to the live block representation."""
import base64
from datetime import datetime
import json
import uuid
from pathlib import Path

from . import points
from .settings import atomic_json
from .store import apply_event


def text_content(value):
    if isinstance(value, list):
        return "\n".join(str(item.get("text", "")) for item in value
                         if isinstance(item, dict) and item.get("type") in {"text", "output_text"})
    return str(value or "")


def saved_rows(dump):
    rows = []
    for row in dump.get("messages", dump.get("history", [])):
        if isinstance(row, dict):
            value = {**row, **row["data"]} if isinstance(row.get("data"), dict) else dict(row)
            value["role"] = value.get("role") or value.get("type") or ""
            rows.append(value)
    return rows


def cli_transcript(dump, outputs):
    view = {"messages": [], "stats": {}}
    rows = saved_rows(dump)
    journals = [row for row in (dump.get("working_memory") or []) if isinstance(row, dict)]
    if not journals:
        journals = [{"tools": cycle} for cycle in (dump.get("tool_cycles") or []) if isinstance(cycle, list)]

    def emit(kind, payload=None):
        apply_event(view, {"type": kind, "payload": payload})

    def result(name, content, call_id="", failed=False):
        emit("tool_result", outputs.capture({"name": name, "content": content, "call_id": call_id, "failed": failed}))

    def journal(row):
        if row.get("thought"):
            emit("thinking", row["thought"])
        for call in row.get("tools") or []:
            if isinstance(call, dict):
                name = str(call.get("name") or "tool")
                emit("tool_call", {"name": name, "args": call.get("args", {})})
                result(name, call.get("content", ""))

    def role(row):
        return row.get("role", row.get("type"))

    structured = any(row.get("tool_calls") or role(row) == "tool" for row in rows)
    # Legacy journals omit turns without activity. Do not guess where sparse entries belong.
    aligned = not structured and bool(journals) and len(journals) == sum(role(row) in {"human", "user"} for row in rows)
    pending = None
    index = 0
    for row in rows:
        content = row.get("content", "")
        if role(row) in {"user", "human"}:
            emit("turn_finished")
            pending = journals[index] if aligned else None
            index += 1
            view["messages"].append({"id": uuid.uuid4().hex, "role": "user",
                                     "text": text_content(content), "attachments": []})
        elif role(row) in {"assistant", "ai"}:
            if pending is not None:
                journal(pending)
                pending = None
            extra = row.get("additional_kwargs")
            if isinstance(extra, dict):
                thought = extra.get("reasoning_content") or extra.get("reasoning")
                if thought:
                    emit("thinking", text_content(thought))
            if isinstance(content, list):
                for part in content:
                    if not isinstance(part, dict):
                        continue
                    kind = part.get("type")
                    if kind in {"reasoning", "thinking"}:
                        emit("thinking", part.get("reasoning") or part.get("thinking") or part.get("text") or "")
                    elif kind in {"text", "output_text"}:
                        emit("content", part.get("text", ""))
            elif text_content(content):
                emit("content", text_content(content))
            for call in row.get("tool_calls") or []:
                if isinstance(call, dict):
                    function = call.get("function") or {}
                    args = call.get("args", function.get("arguments", {}))
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except ValueError:
                            pass
                    emit("tool_call", {"name": call.get("name") or function.get("name") or "tool",
                                       "args": args, "call_id": call.get("id", "")})
        elif role(row) == "tool":
            result(row.get("name") or "tool", content, row.get("tool_call_id", ""), row.get("status") == "error")
    if pending is not None:
        journal(pending)
    emit("turn_finished")
    if not aligned:
        for row in journals:
            if structured and not row.get("thought"):
                continue
            emit("notice", "CLI · Journal")
            journal({"thought": row.get("thought")} if structured else row)
            emit("turn_finished")
    return view["messages"]


def desktop_transcript(data, outputs):
    source = data["session"]
    bundled = data.get("outputs") or {}

    def messages(rows):
        result = []
        for row in rows:
            role = row.get("role")
            message = {"id": uuid.uuid4().hex, "role": role}
            if role in {"user", "steering"}:
                message.update(text=text_content(row.get("text")), attachments=[])
                marks = points.read(row.get("points"))
                if marks:
                    message["points"] = marks
            elif role == "assistant":
                message.update(complete=True, interrupted=bool(row.get("interrupted")),
                               cancelled=bool(row.get("cancelled")), blocks=[])
                for block in row.get("blocks", []):
                    kind = block.get("type")
                    if kind == "tool":
                        identifier = block.get("output", {}).get("id")
                        content = block.get("result", "")
                        if identifier in bundled:
                            content = base64.b64decode(bundled[identifier], validate=True).decode("utf-8")
                        captured = outputs.capture({"content": content})
                        images = []
                        for image in block.get("media", []):
                            if image.get("id") in bundled:
                                raster = outputs.raster(base64.b64decode(bundled[image["id"]], validate=True))
                                if raster:
                                    images.append(raster)
                        value = {"type": kind, "name": str(block.get("name", "tool")), "args": block.get("args", {}),
                                 "state": block["state"] if block.get("state") in {"done", "error"} else "interrupted",
                                 "result": captured.pop("content"), **captured}
                        if images:
                            value["media"] = images
                        message["blocks"].append(value)
                    elif kind in {"content", "thinking", "notice", "error"}:
                        message["blocks"].append({"type": kind, "text": text_content(block.get("text"))})
            else:
                continue
            result.append(message)
        return result

    agents = {}
    for key, row in source.get("subagents", {}).items():
        agents[key] = {k: row[k] for k in ("id", "name", "task", "agent", "stats") if k in row}
        agents[key].update(status="interrupted" if row.get("status") == "running" else row.get("status", "completed"),
                           messages=messages(row.get("messages", [])))
    return {"messages": messages(source["messages"]), "subagents": agents,
            "title": str(source.get("title", ""))[:180], "description": str(source.get("description", ""))[:3000]}


def export_outputs(session, outputs, words=None):
    """words(text): what a text among them is written as."""
    bundled = {}
    total = 0
    for source in [session, *session.get("subagents", {}).values()]:
        for message in source.get("messages", []):
            for block in message.get("blocks", []):
                identifiers = [block.get("output", {}).get("id"), *(image.get("id") for image in block.get("media", []))]
                for identifier in identifiers:
                    if not identifier or identifier in bundled:
                        continue
                    path = outputs.path(identifier)
                    if path.is_file():
                        total += path.stat().st_size
                        if total > 48 * 1024 * 1024:
                            raise ValueError("Bundled outputs exceed 48 MiB")
                        raw = path.read_bytes()
                        if words is not None and path.suffix == ".txt":
                            raw = words(raw.decode("utf-8", "replace")).encode("utf-8")
                        bundled[identifier] = base64.b64encode(raw).decode("ascii")
    return bundled


MESSAGE_MARK = "\n\n---\n\nUser message:\n"


def cut_memory(path, text, later=0):
    """The engine's saved memory up to the user's message with this text: the last such message,
    or the one with `later` more of the same text after it. Everything before it stays exactly as
    the engine sent it, so a server with the conversation in its cache reads only what follows;
    rebuilt from the chat (edited_memory) the earlier messages lose what the app added to them,
    and the server reads the whole conversation again. None when there is no such message."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    rows, text = data.get("messages") if isinstance(data, dict) else None, str(text or "").strip()
    if not isinstance(rows, list) or not text:
        return None

    def typed(content):
        """The user's own words in a message the engine holds: without what the app put before
        them, or the attached files after them."""
        content = str(content or "")
        if content.startswith("Added by the desktop app") and MESSAGE_MARK in content:
            # After the last mark: a command of the user's own is marked by the app once, and what
            # the engine adds to the message marks it again.
            content = content.rsplit(MESSAGE_MARK, 1)[1]
        # What the engine put after them and keeps with them: the turn's plan, its working memory.
        for mark in ("\n\n<attached_", points.OPENS, "\n\n## EXECUTION PHASE\n", "\n\n[PERSISTENT WORKING MEMORY"):
            content = content.split(mark, 1)[0]
        return content.strip()

    for index in range(len(rows) - 1, -1, -1):
        row = rows[index]
        if isinstance(row, dict) and row.get("role") == "user" and isinstance(row.get("content"), str) \
                and typed(row["content"]) == text:
            if later <= 0:
                return {**data, "messages": rows[:index]}
            later -= 1
    return None


# Steps of an answer the app shows by itself: no tool of the agent's ran.
SHOWN_STEPS = {"planning", "compact_context", "subagent_setup", "subagent_question", "user_steering"}
ENGINE_DIED = ("[The engine stopped here, in the middle of the turn: it crashed or was closed. What is above may be "
               "incomplete: look at how things are before you go on.]")


NEVER_BEGUN = "[Nothing was done: the model server did not answer, and the app was closed before this message reached a model.]"


def request(message) -> str:
    """A message as a model is given it once more, when it may not have had it: the words, the marks, and where the pictures and files are that came with it."""
    paths = [*(row.get("copy") for row in message.get("images") or []), *(row.get("copy") or row.get("path") for row in message.get("attachments") or [])]
    listed = "\n".join(f"- {path}" for path in paths if path)
    return points.content(message) + (f"\n\n<attached_files>\nThe user attached these to this message. Open them with your file tools, pictures with view_image:\n{listed}\n</attached_files>" if listed else "")


def add_lost_turn(path, messages, started=None, begun=True) -> bool:
    """The turn whose engine died before it saved its memory joins that memory, from what the chat holds
    of it: the request, the calls with their results, the answer so far. Rebuilt only then: saving the
    memory after every step would write all of a long chat (megabytes) each time. started: when the turn
    began, in seconds; a memory saved since has it already. begun: no when the request never reached an engine."""
    path, asked = Path(path), next((i for i in range(len(messages) - 1, -1, -1) if messages[i].get("role") == "user"), None)
    if asked is None:
        return False
    if started is None:
        try:
            started = datetime.fromisoformat(str(messages[asked].get("at") or "")).timestamp()
        except ValueError:
            return False
    try:
        if path.stat().st_mtime > started:
            return False
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    kept = data.get("messages") if isinstance(data, dict) and isinstance(data.get("messages"), list) else edited_memory(messages[:asked])["messages"]
    answer = messages[-1] if messages[-1].get("role") == "assistant" else {}
    blocks, went_on = answer.get("blocks") or [], answer.get("continued")
    if went_on:  # the answer before the place it went on from is in the memory
        at = int(went_on.get("block") or 0)
        blocks = [{**block, "text": block["text"][int(went_on.get("length") or 0):]} if index == at and block.get("type") == "content" else block
                  for index, block in enumerate(blocks) if index >= at]
        rows = [{"role": "user", "content": "Go on with your previous answer."}]
    else:
        said = [request(messages[asked])]
        said += [f"[Sent while you worked:]\n{points.content(row)}" for row in messages[asked + 1:] if row.get("role") == "steering"]
        rows = [{"role": "user", "content": "\n\n".join(said)}]
    text = ""
    for block in blocks:
        if block.get("type") == "content":
            text = "\n\n".join(part for part in (text, str(block.get("text") or "").strip()) if part)
        elif block.get("type") == "tool" and block.get("name") not in SHOWN_STEPS:
            identifier = str(block.get("call_id") or "") or "call_" + uuid.uuid4().hex[:24]
            result = str(block.get("result") or "") if block.get("state") in {"done", "error"} else \
                "[No result: the engine stopped before this tool returned.]"
            rows.append({"role": "assistant", "content": text, "tool_calls": [
                {"name": str(block.get("name") or "tool"), "args": block.get("args") if isinstance(block.get("args"), dict) else {},
                 "id": identifier, "type": "tool_call"}]})
            rows.append({"role": "tool", "content": result if len(result) <= 8000 else result[:5000] + "\n…\n" + result[-3000:],
                         "name": str(block.get("name") or "tool"), "tool_call_id": identifier})
            text = ""
    rows.append({"role": "assistant", "content": "\n\n".join(part for part in (text, ENGINE_DIED if begun else NEVER_BEGUN) if part)})
    atomic_json(path, {**(data if isinstance(data, dict) else {}), "messages": [*kept, *rows]})
    return True


def attached_images(path, text) -> list:
    """The pictures the engine's saved memory names in the last user's message with this text."""
    try:
        rows = json.loads(Path(path).read_text(encoding="utf-8"))["messages"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    text = str(text or "").strip()
    for row in reversed(rows):
        content = str(row.get("content") or "") if isinstance(row, dict) and row.get("role") == "user" else ""
        if text and text in content and "<attached_images>" in content:
            listed = content.rsplit("<attached_images>", 1)[1].split("</attached_images>", 1)[0]
            return [line[2:].strip() for line in listed.splitlines() if line.startswith("- ")]
    return []


def edited_memory(messages):
    """Rebuild context after a history edit, excluding stale tool traces."""
    result = []
    for row in messages:
        if row["role"] in {"user", "steering"}:
            result.append({"role": "user", "content": points.content(row)})
        elif row["role"] == "assistant":
            content = "\n\n".join(block.get("text", "") for block in row["blocks"] if block["type"] == "content")
            if content:
                result.append({"role": "assistant", "content": content})
    return {"messages": result}
