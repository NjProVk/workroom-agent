"""The user's own scripts around the agent's tool calls (Settings -> Hooks, off by default).

A hook is a command the app runs before ("pre_tool_use") or after ("post_tool_use") each tool
call whose name matches its pattern; a tool of an MCP server is also known as mcp__<server>__<tool>.
It gets the call as JSON on its standard input:

    {"event": "pre_tool_use", "tool": "write_file", "args": {...}, "result": "...", "project": "...", "agent": "main"}

("result" only after the call). The project folder is its working directory; AGENT_SIM_EVENT,
AGENT_SIM_TOOL and AGENT_SIM_PROJECT are set too. What it answers:

  before the call
    exit 0                 go on; a JSON object on stdout may decide:
                           {"decision": "allow" | "deny" | "ask", "reason": "...", "updated_input": {...}}
    exit 2                 refuse the call; stderr (or stdout) is the reason the agent reads
  after the call
    exit 0                 nothing; {"message": "..."} on stdout is passed to the agent
    exit 2                 stderr (or stdout) is passed to the agent, to act on (a failing linter)
  any other exit, a hook that cannot start or runs past its time: the app says so and goes on.

"allow" never lifts a denial of the permission rules; "ask" shows the usual approval card.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import time

from agent_sim.core.child_env import without_secrets
from agent_sim.core.tool_control import stop_process_tree
from agent_sim.core.tool_meta import names_of

LIMIT = 20000  # characters of a tool's result a hook gets


class UserHooks:
    def __init__(self, worker, rows, project):
        self.worker = worker
        self.project = str(project)
        self.rows = []
        for row in rows or []:
            if not row.get("enabled", True) or not str(row.get("command") or "").strip():
                continue
            try:
                pattern = re.compile(str(row.get("match") or ""))
            except re.error as exc:
                self.tell(row, f"its rule for the tools cannot be read ({exc})")
                continue
            self.rows.append({**row, "pattern": pattern})

    def matching(self, event, name):
        names = names_of(name)
        return [row for row in self.rows if row.get("event") == event and (not row["pattern"].pattern or any(map(row["pattern"].fullmatch, names)))]

    @staticmethod
    def later(work):
        """Run now when no loop runs (the engine's synchronous path), else in a thread the loop awaits."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return work()
        return asyncio.to_thread(work)

    def run(self, row, payload):
        """(exit code, stdout, stderr); None for the code when it could not run or took too long."""
        environment = {**without_secrets(os.environ), "AGENT_SIM_EVENT": payload["event"], "AGENT_SIM_TOOL": payload["tool"],
                       "AGENT_SIM_PROJECT": self.project}
        limit = int(row.get("timeout") or 30)
        try:
            process = subprocess.Popen(row["command"], shell=True, cwd=self.project if os.path.isdir(self.project) else None,
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                       errors="replace", env=environment, start_new_session=os.name != "nt",
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        except OSError as exc:
            return None, "", str(exc)
        try:
            out, err = process.communicate(json.dumps(payload, ensure_ascii=False, default=str), timeout=limit)
        except subprocess.TimeoutExpired:
            # The shell and what it started: a program left running would hold the call, and the turn with it, to its end.
            try:
                stop_process_tree(process)
            except (RuntimeError, OSError, subprocess.SubprocessError):
                pass
            for pipe in (process.stdin, process.stdout, process.stderr):
                try:
                    pipe.close()
                except (OSError, ValueError):
                    pass
            return None, "", f"ran longer than {limit} s"
        return process.returncode, out.strip(), err.strip()

    def tell(self, row, problem):
        self.worker.event("notice", {"key": "hookFailed", "detail": f"{row['command'][:120]}: {problem[:300]}"})

    def feedback(self, name, text):
        self.worker.hook_feedback(f"[A hook ran after your {name} call and says: {text[:4000]}]")

    def agent_of(self):
        from sim_gui.engine.subagents import CURRENT_SUBAGENT
        agent = CURRENT_SUBAGENT.get()
        return str(agent.get("id")) if isinstance(agent, dict) else "main"

    # The engine's hook points ------------------------------------------------------------------
    def pre_tool_use(self, payload):
        name = str(payload.get("name") or "")
        rows = self.matching("pre_tool_use", name)
        if not rows:
            return None
        call = {"event": "pre_tool_use", "tool": name, "args": payload.get("args") or {}, "project": self.project,
                "agent": self.agent_of()}

        def decide():
            result = {}
            for row in rows:
                code, out, err = self.run(row, call)
                if code == 2:
                    return {"behavior": "deny", "reason": (err or out or "A hook refused this call.")[:2000]}
                if code is None or code != 0:
                    self.tell(row, err or f"exit code {code}")
                    continue
                try:
                    answer = json.loads(out) if out.startswith("{") else {}
                except ValueError:
                    answer = {}
                behavior = answer.get("decision", answer.get("behavior"))
                if behavior in {"allow", "deny", "ask"}:
                    priority = {None: -1, "allow": 0, "ask": 1, "deny": 2}
                    if priority[behavior] >= priority[result.get("behavior")]:
                        result.update(behavior=behavior, reason=str(answer.get("reason") or "")[:2000])
                updated = answer.get("updated_input", answer.get("updatedInput"))
                if isinstance(updated, dict):
                    result["updated_input"] = updated
                    call["args"] = updated  # the next hook sees the call as it now is
            return result or None
        return self.later(decide)

    def post_tool_use(self, payload):
        name = str(payload.get("name") or "")
        rows = self.matching("post_tool_use", name)
        if not rows:
            return None
        result = payload.get("result")
        text = getattr(result, "content", result)
        call = {"event": "post_tool_use", "tool": name, "args": payload.get("args") or {},
                "result": str(text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, default=str))[:LIMIT],
                "project": self.project, "agent": self.agent_of()}

        def after():
            for row in rows:
                code, out, err = self.run(row, call)
                feedback = ""
                if code == 2:
                    feedback = err or out
                elif code == 0 and out.startswith("{"):
                    try:
                        feedback = str(json.loads(out).get("message") or "")
                    except ValueError:
                        feedback = ""
                elif code != 0:
                    self.tell(row, err or f"exit code {code}")
                if feedback:
                    self.feedback(name, feedback)
            return None
        return self.later(after)


# What a made-up call has in it, by the tool a hook is tried with (Settings -> Hooks -> Try).
SAMPLES = {"write_file": {"path": "example.py", "content": "print('hello')\n"}, "read_file": {"path": "example.py"},
           "edit_file": {"path": "example.py", "old_string": "hello", "new_string": "hi"}, "run_command": {"command": "echo hello"}}


class Trial(UserHooks):
    """One hook run from Settings through the code a chat goes through, its answer kept instead of told."""
    def __init__(self, row, project):
        self.said = None
        super().__init__(None, [{**row, "enabled": True, "match": "", "timeout": min(int(row.get("timeout") or 30), 60)}], project)

    def tell(self, _row, problem):
        self.said = {"kind": "failed", "text": problem[:2000]}

    def feedback(self, _name, text):
        self.said = {"kind": "told", "text": text[:2000]}

    def agent_of(self):
        return "main"


def try_out(row, project, tool="") -> dict:
    """{"kind", "text", "seconds"}: what would come of a call of this tool with this hook on."""
    trial, name, began = Trial(row, project), tool or "write_file", time.monotonic()
    call = {"name": name, "args": dict(SAMPLES.get(name, {})), "result": "Done."}
    if row.get("event") == "post_tool_use":
        trial.post_tool_use(call)
        said = trial.said or {"kind": "quiet", "text": ""}
    else:
        answer = trial.pre_tool_use(call) or {}
        changed = json.dumps(answer["updated_input"], ensure_ascii=False)[:2000] if "updated_input" in answer else ""
        said = trial.said or {"deny": {"kind": "denied", "text": answer.get("reason", "")}, "ask": {"kind": "ask", "text": answer.get("reason", "")}}.get(
            answer.get("behavior"), {"kind": "changed", "text": changed} if changed else {"kind": "goes", "text": ""})
    return {**said, "tool": name, "seconds": round(time.monotonic() - began, 1)}
