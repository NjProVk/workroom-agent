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
            result[tool.name] = tool.get_input_schema().model_json_schema()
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
