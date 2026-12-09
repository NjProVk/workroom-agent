"""A file change shown hunk by hunk before it is written (Settings -> Agent, off by default).

Before write_file, edit_file or multi_edit writes a file in the project, the user sees the
difference split into hunks, as an editor shows it, and accepts or rejects each one:
  all accepted   the call goes ahead as the agent made it (this review is its approval)
  none           the call is refused; the agent reads that, and the user's note if any
  some           the call writes the file with only the accepted hunks, and the agent is told
                 which hunks were left out (and the note), to go on from the file as it now is
The main agent's calls only: a subagent cannot wait for the user here. Files outside the
project keep the engine's own question about access first.
"""
from __future__ import annotations

import asyncio
import difflib
import json
from pathlib import Path

TOOLS = {"write_file", "edit_file", "multi_edit"}
LINES = 400  # lines of one hunk shown; longer ones are cut in the card, never in the file


def hunks_of(old, new, context=3):
    """The change as hunks of a unified diff: what each replaces, and its lines to show."""
    a, b = old.splitlines(keepends=True), new.splitlines(keepends=True)
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    hunks = []
    for group in matcher.get_grouped_opcodes(context):
        changes = [(tag, i1, i2, j1, j2) for tag, i1, i2, j1, j2 in group if tag != "equal"]
        if not changes:
            continue
        lines, added, removed = [], 0, 0
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                lines += [" " + line for line in a[i1:i2]]
            else:
                lines += ["-" + line for line in a[i1:i2]] + ["+" + line for line in b[j1:j2]]
                removed += i2 - i1
                added += j2 - j1
        first, last = group[0], group[-1]
        header = f"@@ -{first[1] + 1},{last[2] - first[1]} +{first[3] + 1},{last[4] - first[3]} @@"
        shown = [line.rstrip("\r\n") for line in lines]
        hunks.append({"changes": changes, "header": header, "added": added, "removed": removed,
                      "lines": shown[:LINES], "cut": max(0, len(shown) - LINES)})
    return a, b, hunks


def merged(a, b, hunks, accepted):
    """The old text with only the accepted hunks' changes in it."""
    out, position = [], 0
    for index, hunk in enumerate(hunks):
        for _tag, i1, i2, j1, j2 in hunk["changes"]:
            out += a[position:i1]
            out += b[j1:j2] if index in accepted else a[i1:i2]
            position = i2
    out += a[position:]
    return "".join(out)


def patch_hunks(patch, fuzzy=True):
    """A patch's changes as one list of hunks, file after file, each header naming its file."""
    from agent_sim.tools import file_tools
    plans, deletions = file_tools._plan_patch(patch, fuzzy)
    items = []
    for plan, _ in plans:
        if plan.old == plan.new:
            continue
        name = file_tools._rel(plan.p)
        for hunk in hunks_of(plan.old, plan.new)[2]:
            items.append({**{key: hunk[key] for key in ("lines", "added", "removed", "cut")},
                          "header": f"{name} {hunk['header']}"})
    for target in deletions:
        items.append({"header": f"{target}: deleted", "lines": [], "added": 0, "removed": 0, "cut": 0})
    return items


def answer_of(value, count):
    """The card's answer as (accepted hunk numbers, the user's note)."""
    if value in {True, "y", "yes"}:
        return set(range(count)), ""
    if value in {None, False, "", "n", "no"}:
        return set(), ""
    try:
        data = json.loads(value) if isinstance(value, str) else value
    except ValueError:
        return set(), ""
    if not isinstance(data, dict):
        return set(), ""
    accepted = {int(row) for row in data.get("accept") or [] if str(row).isdigit() and int(row) < count}
    return accepted, " ".join(str(data.get("note") or "").split())[:2000]


class HunkReview:
    def __init__(self, worker):
        self.worker = worker

    def inside(self, path):
        """Only files of the project (and the workspace's folders) are reviewed."""
        from agent_sim.core import get_files_base_path
        base = get_files_base_path().resolve()
        target = Path(path)
        target = (target if target.is_absolute() else base / target).resolve()
        roots = [base, *(Path(folder).resolve() for folder in (self.worker.options or {}).get("workspace_folders", []) or [])]
        return any(target.is_relative_to(root) for root in roots)

    def review_patch(self, args):
        """A patch shown hunk by hunk like any other change. It goes in whole or not at all: a patch
        cannot be cut apart here, so leaving out any hunk refuses it, with what the user said."""
        try:
            items = patch_hunks(str(args.get("patch") or ""), bool(args.get("fuzzy", True)))
        except Exception:
            return None  # the tool itself says what is wrong with the patch
        if not items:
            return None

        def ask():
            value = self.worker.question("hunks", "Review the patch", None, None,
                                         {"hunks": {"path": "apply_patch", "tool": "apply_patch", "new_file": False, "items": items}})
            accepted, note = answer_of(value, len(items))
            said = f" The user's note: {note}" if note else ""
            if len(accepted) == len(items):
                return {"behavior": "allow", "reason": "The user accepted the whole patch."}
            return {"behavior": "deny", "reason": "The user did not accept the whole patch, so none of it was applied." + said}

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return ask()
        return asyncio.to_thread(ask)

    def plan(self, name, args):
        from agent_sim.tools import file_tools
        path = str(args.get("path") or "")
        if not path or not self.inside(path):
            return None
        try:
            if name == "write_file":
                return file_tools._plan_write(path, str(args.get("content") or ""))
            edits = args.get("edits") if name == "multi_edit" else [
                {"old_string": args.get("old_string", ""), "new_string": args.get("new_string", ""),
                 "replace_all": bool(args.get("replace_all", False))}]
            plan, error, _count = file_tools._plan_edits(path, edits or [])
            return None if error else plan
        except Exception:
            return None  # the tool itself says what is wrong

    def pre_tool_use(self, payload):
        name, args = str(payload.get("name") or ""), dict(payload.get("args") or {})
        from sim_gui.engine.subagents import CURRENT_SUBAGENT
        # dry_run as the tool itself reads it: the string "false" is no dry run, and that write
        # must not slip past the review.
        dry = args.get("dry_run")
        dry = dry is True or str(dry).strip().casefold() in {"true", "1", "yes", "on"}
        if dry or CURRENT_SUBAGENT.get() is not None:
            return None
        if name == "apply_patch":
            return self.review_patch(args)
        if name not in TOOLS:
            return None
        plan = self.plan(name, args)
        if plan is None or (not plan.is_new and plan.old == plan.new):
            return None
        a, b, hunks = hunks_of(plan.old, plan.new)
        if not hunks:
            return None
        path = str(args.get("path"))

        def ask():
            items = [{key: hunk[key] for key in ("header", "lines", "added", "removed", "cut")} for hunk in hunks]
            value = self.worker.question("hunks", f"Review the changes to {path}", None, None,
                                         {"hunks": {"path": path, "tool": name, "new_file": bool(plan.is_new), "items": items}})
            accepted, note = answer_of(value, len(hunks))
            said = f" The user's note: {note}" if note else ""
            if len(accepted) == len(hunks):
                if note:
                    self.worker.hook_feedback(f"[The user accepted your change to {path} and adds: {note}]", key="hunkNote")
                return {"behavior": "allow", "reason": "The user accepted every hunk."}
            if not accepted:
                return {"behavior": "deny", "reason": f"The user rejected every change to {path}.{said}"}
            text = merged(a, b, hunks, accepted)
            if name == "write_file":
                updated = {**args, "content": text}
            elif name == "edit_file":
                updated = {"path": path, "old_string": plan.old, "new_string": text, "replace_all": False}
            else:
                updated = {"path": path, "edits": [{"old_string": plan.old, "new_string": text, "replace_all": False}]}
            left = [index for index in range(len(hunks)) if index not in accepted]
            details = "\n".join(f"- hunk {index + 1} {hunks[index]['header']}" for index in left)
            self.worker.hook_feedback(f"[The user applied only part of your change to {path}: hunks "
                                      f"{', '.join(str(index + 1) for index in sorted(accepted))} were written, these were left out:\n"
                                      f"{details}\nRead the file again before changing it further.{said}]", key="hunkPartial")
            return {"behavior": "allow", "reason": "The user accepted some hunks.", "updated_input": updated}

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return ask()
        return asyncio.to_thread(ask)
