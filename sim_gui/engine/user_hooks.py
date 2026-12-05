"""The user's own scripts around the agent's tool calls (Settings -> Hooks, off by default).

A hook is a command the app runs before ("pre_tool_use") or after ("post_tool_use") each tool
call whose name matches its pattern. It gets the call as JSON on its standard input:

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
            except re.error:
                continue
            self.rows.append({**row, "pattern": pattern})

    def matching(self, event, name):
        return [row for row in self.rows if row.get("event") == event and (not row["pattern"].pattern or row["pattern"].fullmatch(name))]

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
        from agent_sim.tools.console_tools import without_secrets
        environment = {**without_secrets(os.environ), "AGENT_SIM_EVENT": payload["event"], "AGENT_SIM_TOOL": payload["tool"],
                       "AGENT_SIM_PROJECT": self.project}
        try:
            done = subprocess.run(row["command"], shell=True, cwd=self.project if os.path.isdir(self.project) else None,
                                  input=json.dumps(payload, ensure_ascii=False, default=str), capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=int(row.get("timeout") or 30),
                                  env=environment, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        except subprocess.TimeoutExpired:
            return None, "", f"ran longer than {row.get('timeout')} s"
        except OSError as exc:
            return None, "", str(exc)
        return done.returncode, done.stdout.strip(), done.stderr.strip()

    def tell(self, row, problem):
        self.worker.event("notice", {"key": "hookFailed", "detail": f"{row['command'][:120]}: {problem[:300]}"})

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
                    self.worker.hook_feedback(f"[A hook ran after your {name} call and says: {feedback[:4000]}]")
            return None
        return self.later(after)
