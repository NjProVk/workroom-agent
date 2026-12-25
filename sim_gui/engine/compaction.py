"""Context compaction as a step in the chat: it starts, reports its progress, and ends with
the before and after sizes and the summary the agent will read. A subagent's compaction
shows in that subagent's own transcript. Afterwards the context meter starts again from the
compacted size."""
from __future__ import annotations

import uuid

METHODS = {"model": "summary written by the model", "cleared": "old tool results folded", "thoughts": "reasoning of earlier turns left out",
           "extractive": "summary built without the model", "cut": "an oversized fresh result cut to fit"}


class CompactionView:
    def __init__(self, worker, emit):
        self.worker, self.emit = worker, emit
        self.open = {}

    def install(self):
        from agent_sim.core.hooks import register_hook
        register_hook("pre_compact", self.started)
        register_hook("compact_progress", self.progress)
        register_hook("post_compact", self.finished)

    @staticmethod
    def owner():
        from sim_gui.engine.subagents import CURRENT_SUBAGENT
        agent = CURRENT_SUBAGENT.get()
        return agent["id"] if agent else ""

    def send(self, owner, kind, payload):
        if owner:
            self.emit("subagent_event", {"id": owner, "event": {"type": kind, "payload": payload}})
        else:
            self.worker.event(kind, payload)

    def started(self, payload):
        owner = self.owner()
        call = "compact-" + uuid.uuid4().hex[:12]
        self.open[owner] = call
        self.send(owner, "tool_call", {"name": "compact_context", "call_id": call,
                                       "args": {"trigger": payload.get("trigger") or ("manual" if payload.get("force") else "auto"),
                                                "before": payload.get("before_tokens"), "limit": payload.get("context_tokens")}})

    def progress(self, payload):
        owner = self.owner()
        stage = payload.get("stage")
        if stage == "skipped":
            self.close(owner, "Nothing to compact: the history is already as short as it can be.")
            return
        detail = f"{payload['part']}/{payload['parts']}" if payload.get("parts") else stage
        if not owner:
            # The run status line names what the agent is doing.
            self.emit("tool_args", {"name": f"compact_context · {detail}"})

    def finished(self, payload):
        owner = self.owner()
        before, after = payload.get("before_tokens") or 0, payload.get("after_tokens") or 0
        facts = [f"≈{before} → ≈{after} tokens", METHODS.get(payload.get("method"), payload.get("method") or "")]
        if payload.get("cleared"):
            facts.append(f"{payload['cleared']} tool results folded")
        if payload.get("seconds") is not None:
            facts.append(f"{payload['seconds']} s")
        if payload.get("pinned"):
            facts.append(f"{payload['pinned']} pinned messages kept word for word")
        if payload.get("archive"):
            facts.append(f"replaced messages saved to {payload['archive']}")
        # Settings -> Agent: whether the summary was asked in the chat's own conversation,
        # and how much of it the model server read anew; or why it was written the usual way.
        asked = self.worker.summary_writer.take() if not owner and getattr(self.worker, "summary_writer", None) else None
        if asked and asked.get("used"):
            read = (f": {asked['fresh']} of {asked['prompt']} tokens read anew"
                    if asked.get("fresh") is not None and asked.get("prompt") else "")
            facts.append("asked in the chat's own conversation" + read)
        elif asked and payload.get("method") in ("model", "extractive"):
            facts.append("not asked in the chat's own conversation: " + str(asked.get("reason") or ""))
        summary = str(payload.get("summary") or "").strip()
        self.close(owner, " · ".join(fact for fact in facts if fact) + ("\n\n" + summary if summary else ""))
        if not owner:
            self.worker.compacted(int(after))

    def close(self, owner, text):
        call = self.open.pop(owner, None)
        if call:
            self.send(owner, "tool_result", {"name": "compact_context", "call_id": call, "content": text})
