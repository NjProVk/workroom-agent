"""Recover complete assistant tool envelopes emitted as text by local backends.

Complete standalone envelopes may follow an assistant preamble. Quoted examples,
code fences and incomplete calls stay text. Unknown names can reach the runtime
to receive an error result, never an invented implementation.
"""
from __future__ import annotations

import json
import re
import uuid

_OUTER = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.S)
_FUNCTION = re.compile(r"<function=([\w.-]+)>\s*(.*?)\s*</function>", re.S)
_PARAMETER = re.compile(r"<parameter=([\w.-]+)>(.*?)</parameter>", re.S)


def _schemas(tools):
    result = {}
    for tool in tools:
        if isinstance(tool, dict):
            function = tool.get("function", tool)
            result[function.get("name")] = function.get("parameters", {})
        else:
            own = getattr(tool, "args_schema", None)  # an MCP server's tool has its schema as it was sent
            result[tool.name] = own if isinstance(own, dict) else tool.get_input_schema().model_json_schema()
    return result


def _envelopes(text):
    start = text.find("<tool_call>")
    if start < 0:
        return None
    prefix, tail = text[:start], text[start:]
    if prefix.strip():
        # Only standalone action blocks; never inline markup or quoted examples.
        if not prefix.rstrip(" \t").endswith("\n") or prefix.rstrip().endswith(":"):
            return None
        if re.search(r"[`~]|(?m:^\s*>)|\b(?:example|examples|syntax|пример\w*)\b", prefix, re.I):
            return None
    blocks = list(_OUTER.finditer(tail))
    if not blocks or _OUTER.sub("", tail).strip():
        return None
    return prefix, blocks


def parse_text_tool_calls(text: str, tools, *, allow_unknown=False) -> list[dict]:
    parsed = _envelopes(text)
    if parsed is None:
        return []
    _, blocks = parsed
    schemas = _schemas(tools)
    calls = []
    for block in blocks:
        body = block.group(1).strip()
        function = _FUNCTION.fullmatch(body)
        if function:
            name, parameters = function.groups()
            schema = schemas.get(name)
            if schema is None and not allow_unknown:
                return []
            schema = schema or {}
            matches = list(_PARAMETER.finditer(parameters))
            if _PARAMETER.sub("", parameters).strip():
                return []
            arguments = {}
            for parameter in matches:
                key, raw = parameter.groups()
                if key in arguments:
                    return []
                value = raw.strip()
                prop = schema.get("properties", {}).get(key, {})
                if prop.get("type") == "string":
                    if key in {"content", "old_string", "new_string", "code", "script"}:
                        value = raw
                    elif value.startswith('"'):
                        try:
                            value = json.loads(value)
                        except ValueError:
                            return []
                else:
                    try:
                        value = json.loads(value)
                    except ValueError:
                        pass
                arguments[key] = value
        else:
            try:
                data = json.loads(body)
                if not isinstance(data, dict):
                    return []
                name = data["name"]
                arguments = data.get("arguments", data.get("args", {}))
                if isinstance(arguments, str):
                    arguments = json.loads(arguments)
            except (ValueError, TypeError, KeyError):
                return []
        if not isinstance(name, str) or not re.fullmatch(r"[\w.-]+", name) or not isinstance(arguments, dict):
            return []
        if name not in schemas and not allow_unknown:
            return []
        if name in schemas:
            schema = schemas[name]
            properties = schema.get("properties", {})
            if set(arguments) - set(properties) or set(schema.get("required", [])) - set(arguments):
                return []
        calls.append({"name": name, "args": arguments, "id": "recovered_" + uuid.uuid4().hex[:16], "type": "tool_call"})
    return calls


def recover_message_tool_calls(message, tools):
    if getattr(message, "tool_calls", None) or not isinstance(message.content, str):
        return message
    calls = parse_text_tool_calls(message.content, tools, allow_unknown=True)
    if not calls:
        return message
    return message.model_copy(update={"content": _envelopes(message.content)[0].rstrip(), "tool_calls": calls, "invalid_tool_calls": [],
                                      "additional_kwargs": {**message.additional_kwargs, "tool_call_recovered": True}})


def plain_arguments(calls) -> None:
    """In place, the raw calls of a server's answer: arguments sent as an object become the JSON text
    the protocol has there."""
    for call in calls or []:
        function = call.get("function") if isinstance(call, dict) else None
        if isinstance(function, dict) and isinstance(function.get("arguments"), (dict, list)):
            function["arguments"] = json.dumps(function["arguments"], ensure_ascii=False)


class CallPieces:
    """The streamed pieces of calls as every server should send them: an id when the server gives
    none, and the name once when it comes with every piece."""

    def __init__(self):
        self.calls = {}  # index -> {"id", "name", "own": the id is ours}

    def feed(self, chunk):
        pieces = getattr(chunk.message, "tool_call_chunks", None)
        if not pieces:
            return chunk
        changed = []
        for piece in pieces:
            piece = dict(piece)
            index, name, given = piece.get("index"), piece.get("name") or "", piece.get("id") or ""
            call = self.calls.get(index)
            if call is None or index is None or (given and not call["own"] and given != call["id"]):
                call = {"id": given or "call_" + uuid.uuid4().hex[:24], "name": name, "own": not given}
                if index is not None:
                    self.calls[index] = call
                piece["id"] = call["id"]
            else:
                if call["own"]:
                    piece["id"] = None  # one id is enough, and ours is out already
                if name and name == call["name"]:
                    piece["name"] = None
                else:
                    call["name"] += name
            changed.append(piece)
        if changed == [dict(piece) for piece in pieces]:
            return chunk
        # The calls themselves are worked out from the pieces anew.
        message = type(chunk.message)(**{**{name: getattr(chunk.message, name) for name in type(chunk.message).model_fields
                                            if name not in {"tool_calls", "invalid_tool_calls", "type"}}, "tool_call_chunks": changed})
        return type(chunk)(message=message, generation_info=chunk.generation_info)


def broken_calls_as_calls(message):
    """A call whose arguments are not a JSON object, made one with none, so that it gets an answer like
    any other and the history holds nothing a server refuses. Returns the message and, by the call's id,
    what was wrong with it: the model is told, and makes the call again itself."""
    broken = getattr(message, "invalid_tool_calls", None)
    if not broken:
        return message, {}
    calls, wrong = list(message.tool_calls or []), {}
    for call in broken:
        identifier, raw = call.get("id") or "call_" + uuid.uuid4().hex[:24], str(call.get("args") or "")
        try:
            json.loads(raw)
            why = "it is JSON, but not an object with the arguments' names"
        except ValueError as error:
            why = str(error)
        shown = raw if len(raw) <= 600 else f"{raw[:400]} … {raw[-200:]}"
        wrong[identifier] = ("Error: the arguments of this call are not a valid JSON object "
                             f"({why}). No action was executed. They were:\n{shown}\n"
                             "Make the call again with the arguments as one JSON object: double quotes around names and texts, a "
                             'backslash inside a text written as \\\\, a quote as \\", a line break as \\n, no trailing comma and '
                             "nothing around the object.")
        calls.append({"name": call.get("name") or "unknown", "args": {}, "id": identifier, "type": "tool_call"})
    extra = {key: value for key, value in message.additional_kwargs.items() if key != "tool_calls"}
    return message.model_copy(update={"tool_calls": calls, "invalid_tool_calls": [], "additional_kwargs": extra}), wrong


JSON_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}


def _words(name) -> set:
    return set(re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(name)).lower().replace("-", "_").split("_")) - {""}


def _nearly(args, schema) -> dict:
    """{the name given: the right one}, for each required argument that is missing while just one unknown name has its
    words (oldString), or else shares one with it and with no other missing one."""
    known, required = schema.get("properties") or {}, schema.get("required") or []
    missing, strange = [name for name in required if name not in args], [name for name in args if name not in known]
    near = {name: [other for other in strange if _words(name) == _words(other)] or [other for other in strange if _words(name) & _words(other)]
            for name in missing}
    found = {}
    for name, others in near.items():
        if len(others) != 1 or sum(others[0] in rows for rows in near.values()) != 1:
            continue
        value, kind = args[others[0]], JSON_TYPES.get((known.get(name) or {}).get("type"))
        if kind is None or isinstance(value, kind) and (kind is bool or not isinstance(value, bool)):
            found[others[0]] = name
    return found


def _unwrapped(args, schema) -> dict:
    """The arguments themselves, when the model has put them one object deeper ({"arguments": {"path": …}})."""
    name = next(iter(args), None)
    if len(args) != 1 or name not in {"arguments", "args", "parameters", "input"} or name in (schema.get("properties") or {}):
        return args
    inner = args[name]
    if isinstance(inner, str):
        try:
            inner = json.loads(inner)
        except ValueError:
            return args
    return inner if inner and isinstance(inner, dict) else args


def rightly_named(message, tools):
    """The message with the arguments of its calls where the tool looks for them: under the right names (cmd for
    cmd_command), and not in an object of their own. Only of a call that lacks a required one: it would be refused, and
    the model would make it again a step later."""
    calls, changed = [], False
    for call in getattr(message, "tool_calls", None) or []:
        tool, args = next((one for one in tools if one.name == call.get("name")), None), call.get("args")
        if tool is not None and args and isinstance(args, dict):
            schema = _schemas([tool])[tool.name]
            if set(schema.get("required") or []) - set(args):
                right = _unwrapped(args, schema)
                names = _nearly(right, schema)
                right = {names.get(name, name): value for name, value in right.items()}
                if right != args:
                    call, changed = {**call, "args": right}, True
        calls.append(call)
    if not changed:
        return message
    extra = {key: value for key, value in message.additional_kwargs.items() if key != "tool_calls"}
    return message.model_copy(update={"tool_calls": calls, "additional_kwargs": extra})


class ToolCallStreamRepair:
    """Keep tool markup out of the prose stream, then emit native tool deltas."""
    def __init__(self, tools):
        self.tools = tools or []
        self.buffer = ""
        self.prose = not bool(self.tools)
        self.template = None
        self.emitted = 0

    def feed(self, chunk):
        text = getattr(chunk.message, "content", "")
        if self.prose or not isinstance(text, str):
            return [chunk]
        if getattr(chunk.message, "tool_call_chunks", None):
            self.prose = True
            self.buffer = ""  # Native calls take precedence; never execute a duplicate text envelope.
            return [chunk]
        if not text:
            return [chunk]
        self.buffer += text
        self.template = chunk
        start = self.buffer.find("<tool_call>")
        safe_end = start if start >= 0 else len(self.buffer)
        if start < 0:
            for size in range(1, len("<tool_call>")):
                if self.buffer.endswith("<tool_call>"[:size]):
                    safe_end = len(self.buffer) - size
        if len(self.buffer) > 2_000_000:
            self.prose = True
            safe_end = len(self.buffer)
        visible = self.buffer[self.emitted:safe_end]
        self.emitted = safe_end
        output = chunk.model_copy(update={"message": chunk.message.model_copy(update={"content": visible})})
        return [output]

    def finish(self):
        if not self.buffer or self.template is None:
            return []
        from langchain_core.messages import AIMessageChunk
        from langchain_core.outputs import ChatGenerationChunk
        calls = [] if self.prose else parse_text_tool_calls(self.buffer, self.tools, allow_unknown=True)
        if calls:
            message = AIMessageChunk(content="", tool_call_chunks=[
                {"name": call["name"], "args": json.dumps(call["args"], ensure_ascii=False),
                 "id": call["id"], "index": index, "type": "tool_call_chunk"}
                for index, call in enumerate(calls)], additional_kwargs={"tool_call_recovered": True})
        else:
            message = AIMessageChunk(content=self.buffer[self.emitted:])
        self.buffer = ""
        return [ChatGenerationChunk(message=message)]
