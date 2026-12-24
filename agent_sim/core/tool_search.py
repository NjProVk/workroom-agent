"""Discover deferred schemas and activate them for subsequent model requests."""
from __future__ import annotations

import json
import re

from langchain_core.tools import StructuredTool
from langchain_core.utils.function_calling import convert_to_openai_tool

from agent_sim.core.tool_meta import get_tool_meta, register_tools

# Deferred tools with a fixed tool list (a host turns it on): tool_search returns the schemas it
# finds as its result, and the agent calls those tools through USE_TOOL. The tools sent with each
# request and the list of deferred names never change, so loading a schema does not make a server
# with the conversation in its cache read it all again.
STABLE_TOOLS = {"enabled": False}
USE_TOOL = "use_tool"
FIXED = {"tool_search", USE_TOOL}
# What the host has and the user has not switched on here, "name (what it is for)": told when something of the kind is
# looked for, in a tool's answer, so that no request changes with it.
SWITCHED_OFF = []


def switched_off_note(query="", found=()) -> str:
    words = [word for word in re.findall(r"[\w-]+", query.lower()) if len(word) > 2]
    rows = [row for row in SWITCHED_OFF if not found or any(word in row.lower() for word in words)]
    return ("\nThe app has more, switched off by the user: " + "; ".join(rows) + ". If one of these is what is needed, say so, and where it is "
            "switched on: Settings -> MCP servers.") if rows else ""


def format_tool_catalog_for_prompt(tools) -> str:
    """Planning text must not reintroduce all descriptions hidden from API schemas."""
    from agent_sim.core.permissions import filter_denied_tools
    from agent_sim.core.config import use_full_tool_schemas
    available = filter_denied_tools(register_tools(tools))
    if use_full_tool_schemas():
        return "\n".join(f"- {tool.name}: {tool.description}" for tool in available)
    lines = [f"- {tool.name}: {tool.description}" for tool in available if get_tool_meta(tool.name).always_load]
    deferred = [tool.name for tool in available if not get_tool_meta(tool.name).always_load]
    if deferred:
        lines.append("Deferred tool names (discover full schemas with tool_search): " + ", ".join(deferred))
    return "\n".join(lines)


class ToolCatalog:
    def __init__(self, tools):
        self.tools = {tool.name: tool for tool in register_tools(tools)}
        self.active = {name for name in self.tools if get_tool_meta(name).always_load}

    def search(self, query: str, max_results: int = 5) -> str:
        from agent_sim.core.permissions import tool_is_denied

        max_results = max(1, min(int(max_results), 20))
        candidates = {name: tool for name, tool in self.tools.items() if not tool_is_denied(name)}
        if query.startswith("select:"):
            requested = [part.strip() for part in query[7:].split(",") if part.strip()]
            selected = []
            for name in requested:
                match = next((n for n in candidates if n == name or name in get_tool_meta(n).aliases), None)
                if match and match not in selected:
                    selected.append(match)
            selected = selected[:max_results]
        else:
            words = re.findall(r"\+?[\w-]+", query.lower())
            required = [word[1:] for word in words if word.startswith("+")]
            terms = [word.lstrip("+") for word in words]
            scored = []
            for name, tool in candidates.items():
                meta = get_tool_meta(name)
                if not all(word in name.lower() for word in required):
                    continue
                haystack = f"{name} {' '.join(meta.aliases)} {meta.search_hint} {tool.description}".lower()
                score = sum((4 if word in name.lower() else 1) for word in terms if word in haystack)
                if score:
                    scored.append((-score, name))
            selected = [name for _, name in sorted(scored)[:max_results]]
        schemas = [convert_to_openai_tool(candidates[name]) for name in selected]
        if STABLE_TOOLS["enabled"]:
            note = (f"\nCall these through {USE_TOOL}: name is the tool's name, arguments an object that matches "
                    "its parameters, e.g. " + USE_TOOL + '(name="' + (selected[0] if selected else "tool")
                    + '", arguments={...}).') if selected else "\nNo deferred tool matched."
            return "<functions>\n" + json.dumps(schemas, ensure_ascii=False) + "\n</functions>" + note + switched_off_note(query, selected)
        self.active.update(selected)
        return "<functions>\n" + json.dumps(schemas, ensure_ascii=False) + "\n</functions>" + switched_off_note(query, selected)

    def make_search_tool(self):
        return StructuredTool.from_function(
            self.search, name="tool_search",
            description=("Search deferred tools and activate their full schemas. Use keywords, +required_name words, "
                         "or select:exact_name,other_name. Call a discovered tool on the next turn."))

    def make_use_tool(self):
        def use_tool(name: str, arguments: dict | None = None) -> str:
            """Fallback when the runtime did not resolve the call: the name is unknown."""
            return (f"Error: no tool named '{name}'. No action was executed. Find the right name with "
                    f"tool_search, then call {USE_TOOL}(name, arguments) again.")

        return StructuredTool.from_function(
            use_tool, name=USE_TOOL,
            description=("Call a deferred tool whose schema tool_search returned. name: the tool's exact name; "
                         "arguments: its arguments as a JSON object matching that schema."))

    def fixed(self, name):
        return name in FIXED or get_tool_meta(name).always_load

    def exposed(self, messages=()):
        from agent_sim.core.permissions import tool_is_denied

        if STABLE_TOOLS["enabled"]:
            return [tool for name, tool in self.tools.items() if self.fixed(name) and not tool_is_denied(name)]
        # Previous invocations keep schemas available after a new graph is built for a chat turn.
        for message in messages:
            for call in getattr(message, "tool_calls", []) or []:
                if call.get("name") in self.tools:
                    self.active.add(call["name"])
        return [tool for name, tool in self.tools.items() if name in self.active and not tool_is_denied(name)]

    def deferred_names(self):
        from agent_sim.core.permissions import tool_is_denied

        if STABLE_TOOLS["enabled"]:
            return [name for name in self.tools if not self.fixed(name) and not tool_is_denied(name)]
        return [name for name in self.tools if name not in self.active and not tool_is_denied(name)]
