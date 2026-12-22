"""The check before the answer (Settings -> Experimental, off until switched on).

A project has commands that say whether its work is sound: a linter, its tests, a build. When the
agent ends a turn in that project, the app runs them in order before it calls the turn finished.
All pass: the answer gets a mark saying so. One fails: its output goes to the agent as the next
message and the agent fixes it, as many times as the project allows; after that the answer stays
with the failed check on it. The commands are the user's own, run in the chat's folder with the
user's rights. They run the project's code, so in "Accept edits" (changes no one approved one by
one) a check does not start by itself: the user starts it from the chat's menu.

A line that is an http(s) address is a check of the user's own instead of a command: the app posts
{"project", "chat", "files", "attempt"} to it as JSON, and an answer with a status below 300 passes
unless its JSON says "ok": false; its "output" (or its text) is what the agent is shown.

A check is kept per project folder (answer_checks in the settings) and applies to every chat that
works in the folder or inside it, a chat on a branch of its own included.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import uuid

LIMIT = 100
COMMANDS = 12
WHEN = ("changed", "always", "manual")
OUTPUT = 6000  # characters of a failed check's output the agent is shown
ADDRESS = re.compile(r"https?://\S+", re.I)


def clean(rows) -> list[dict]:
    """The projects' checks as they are kept; raises ValueError saying what is wrong."""
    if not isinstance(rows, list) or len(rows) > LIMIT:
        raise ValueError(f"At most {LIMIT} projects with a check")
    result, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid project check")
        folder = str(row.get("folder") or "").strip()[:1000]
        if not folder:
            raise ValueError("A check belongs to a project folder")
        key = os.path.normcase(os.path.normpath(folder))
        if key in seen:
            raise ValueError("This folder has a check already: " + folder)
        seen.add(key)
        commands = row.get("commands") if isinstance(row.get("commands"), list) else str(row.get("commands") or "").splitlines()
        commands = [" ".join(str(line).split()) for line in commands]
        commands = [line[:2000] for line in commands if line][:COMMANDS]
        try:
            attempts = max(0, min(10, int(row.get("attempts", 3))))
            timeout = max(10, min(7200, int(row.get("timeout", 600))))
        except (TypeError, ValueError):
            raise ValueError("Check: the number of fixes and the time limit are numbers") from None
        result.append({"id": str(row.get("id") or "") if re.fullmatch(r"[a-z0-9-]{3,40}", str(row.get("id") or "")) else "check-" + uuid.uuid4().hex[:10],
                       "folder": folder, "commands": commands, "when": row.get("when") if row.get("when") in WHEN else "changed",
                       "attempts": attempts, "timeout": timeout, "enabled": bool(row.get("enabled", True))})
    return result


def home(session) -> str:
    """The project a chat works for: its own folder, or the project its branch was made from."""
    return str((session.get("worktree") or {}).get("project") or session.get("project") or "")


def for_folder(rows, folder: str) -> dict | None:
    """The check of the folder, or of the nearest folder above it that has one."""
    if not folder:
        return None
    try:
        target = Path(folder).resolve()
    except OSError:
        return None
    best = None
    for row in rows or []:
        try:
            base = Path(row["folder"]).resolve()
        except OSError:
            continue
        if (target == base or target.is_relative_to(base)) and (best is None or len(str(base)) > len(str(Path(best["folder"]).resolve()))):
            best = row
    return best


def quiet() -> dict:
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def stop_tree(process) -> None:
    from .services.model_servers import stop_tree as stop
    stop(process)


def run_command(folder: str, line: str, timeout: int, stop: threading.Event) -> dict:
    """One command in the project's folder, through the system's shell: how it ended and the end
    of what it printed."""
    started = time.time()
    try:
        process = subprocess.Popen(line, cwd=folder, shell=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, **quiet())
    except OSError as exc:
        return {"command": line, "ok": False, "output": f"The command could not be started: {exc}", "seconds": 0, "code": None}
    box = {"out": b""}

    def read():
        box["out"] = process.stdout.read()
    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    limit = ""
    while process.poll() is None:
        if stop.is_set():
            stop_tree(process)
            limit = "stopped"
            break
        if time.time() - started > timeout:
            stop_tree(process)
            limit = f"stopped after {timeout} seconds: the check's time limit"
            break
        time.sleep(0.1)
    reader.join(5)
    text = box["out"].decode("utf-8", errors="replace").replace("\r\n", "\n").strip()
    if limit:
        text = (text + "\n" if text else "") + f"[{limit}]"
    return {"command": line, "ok": process.returncode == 0 and not limit, "output": text[-OUTPUT:], "seconds": round(time.time() - started, 1),
            "code": process.returncode, **({"skipped": True} if limit == "stopped" else {})}


def run_address(url: str, payload: dict, timeout: int) -> dict:
    """A check of the user's own behind an address."""
    import httpx
    started = time.time()
    try:
        response = httpx.post(url, json=payload, timeout=timeout, follow_redirects=False)
    except httpx.HTTPError as exc:
        return {"command": url, "ok": False, "output": f"{type(exc).__name__}: the address did not answer", "seconds": round(time.time() - started, 1), "code": None}
    ok, said = response.status_code < 300, response.text
    try:
        data = response.json()
    except ValueError:
        data = None
    if isinstance(data, dict):
        ok = ok and data.get("ok", True) is not False
        said = str(data.get("output") or data.get("message") or data.get("error") or "") or ("" if ok else said)
    return {"command": url, "ok": ok, "output": said.strip()[-OUTPUT:], "seconds": round(time.time() - started, 1), "code": response.status_code}


def run(check: dict, folder: str, payload: dict, stop: threading.Event) -> list[dict]:
    """The check's commands in order, up to the first that fails."""
    steps = []
    for line in check["commands"]:
        step = run_address(line, payload, check["timeout"]) if ADDRESS.fullmatch(line) else run_command(folder, line, check["timeout"], stop)
        steps.append(step)
        if not step["ok"]:
            break
    return steps


def fix_prompt(step: dict, attempt: int, attempts: int) -> str:
    """What the agent is told when a check fails (model-facing: English)."""
    left = attempts - attempt
    return ("SYSTEM EVENT: The project's check ran after your last answer and did not pass "
            f"(fix {attempt} of {attempts}).\n\n"
            f"Check: {step['command']}\n"
            + (f"Exit code: {step['code']}\n" if step.get("code") is not None else "") +
            "Output (its end):\n<check_output>\n" + (step["output"] or "(nothing was printed)") + "\n</check_output>\n\n"
            "Fix what the check reports, then answer again. The check runs again by itself after your answer, so do not say "
            "it passes on your own word. If the failure is not caused by your changes, or cannot be fixed, say so plainly "
            "instead of working around the check or weakening it."
            + (" This is the last fix the check allows." if left <= 0 else ""))


class AnswerChecks:
    """Runs a chat's check when its turn ends, and sends the agent back to fix what failed."""

    def __init__(self, bridge):
        self.bridge = bridge
        self.running: dict[str, dict] = {}  # chat id -> {"stop": Event, "token": str}

    @property
    def values(self):
        return self.bridge.settings.values

    def enabled(self) -> bool:
        return bool(self.values.get("answer_check"))

    def check_of(self, session) -> dict | None:
        if not self.enabled() or session.get("scheme_block"):
            return None
        check = for_folder(self.values.get("answer_checks") or [], home(session))
        return check if check and check.get("enabled", True) and check["commands"] else None

    def view(self, session, folder="") -> dict:
        """What the chat's menu and the project's dialog show."""
        folder = home(session) if session and not session.get("temporary") else "" if session else folder
        return {"enabled": self.enabled(), "folder": folder, "check": for_folder(self.values.get("answer_checks") or [], folder),
                "running": bool(session and session["id"] in self.running)}

    def save(self, args) -> dict:
        """A project's check made, changed or (with no commands) removed, kept at once."""
        folder = str(args.get("folder") or "").strip()
        if not folder or not Path(folder).is_dir():
            raise ValueError("Choose an existing project folder first")
        folder = str(Path(folder).resolve())
        key = os.path.normcase(os.path.normpath(folder))
        rows = [row for row in self.values.get("answer_checks") or [] if os.path.normcase(os.path.normpath(row["folder"])) != key]
        row = clean([{**args, "folder": folder}])[0]
        if row["commands"]:
            rows.append(row)
        self.bridge.update_configuration({"answer_checks": rows})
        return {"enabled": self.enabled(), "folder": folder, "check": row if row["commands"] else None,
                "checks": self.values["answer_checks"]}

    # The turn's end --------------------------------------------------------------------------
    def begin(self, session, manual=False) -> bool:
        """True when a check started: the turn is not finished until it ends."""
        sid = session["id"]
        check = self.check_of(session)
        if check is None or sid in self.running:
            return False
        answer = next((row for row in reversed(session["messages"]) if row["role"] == "assistant"), None)
        if answer is None or not answer.get("complete") or answer.get("cancelled") or answer.get("interrupted"):
            return False
        fixing = int(session.get("check_fixes") or 0) > 0  # the agent was just sent back by a failed check
        if not manual and not fixing:
            if check["when"] == "manual" or (check["when"] == "changed" and not answer.get("turn_files")):
                return False
            if (session.get("options") or {}).get("permission_mode") == "acceptEdits" and answer.get("turn_files"):
                # Running the tests runs what the agent just wrote, unapproved: that would lift the
                # approval every command needs in this mode.
                # A note in the answer itself: a message after it would become the last answer.
                self.bridge.note_on_answer(session, "checkWaitsAcceptEdits", " · ".join(check["commands"])[:300])
                self.bridge.mark(session, True)
                return False
        if manual:
            session["check_fixes"] = 0
        folder = session["project"]
        if not Path(folder).is_dir():
            return False
        stop, token = threading.Event(), uuid.uuid4().hex[:10]
        self.running[sid] = {"stop": stop, "token": token}
        session["check"] = {"status": "running", "answer": answer["id"], "commands": check["commands"], "started": time.time(),
                            "fix": int(session.get("check_fixes") or 0), "fixes": check["attempts"]}
        self.bridge.mark(session, True)
        files = sorted({str(row.get("path") or "") for message in session["messages"] for row in message.get("turn_files") or []})[:500]
        payload = {"project": folder, "chat": session.get("title") or "", "files": files, "attempt": int(session.get("check_fixes") or 0) + 1}
        copy = dict(check)
        self.bridge.run_task(lambda: run(copy, folder, payload, stop),
                             lambda steps, error: self.finished(sid, token, copy, steps, error))
        return True

    def skip(self, sid):
        """The user does not want to wait for the check: it stops, and the answer says so."""
        running = self.running.get(sid)
        if running:
            running["stop"].set()

    def finished(self, sid, token, check, steps, error):
        running = self.running.get(sid)
        if running is None or running["token"] != token:
            return
        self.running.pop(sid, None)
        session = self.bridge.sessions.get(sid)
        if session is None:
            return
        state = session.get("check") or {}
        answer = next((row for row in session["messages"] if row["id"] == state.get("answer")), None)
        steps = steps or [{"command": check["commands"][0], "ok": False, "output": str(error or "The check did not run"), "seconds": 0, "code": None}]
        skipped = any(step.get("skipped") for step in steps)
        ok = all(step["ok"] for step in steps) and len(steps) == len(check["commands"])
        fixes = int(session.get("check_fixes") or 0)
        failed = next((step for step in steps if not step["ok"]), None)
        again = not ok and not skipped and fixes < check["attempts"] and session["status"] == "idle"
        block = {"type": "check", "ok": ok, "skipped": skipped, "steps": steps, "count": len(check["commands"]), "fix": fixes,
                 "fixes": check["attempts"], "sent": again, "seconds": round(sum(step["seconds"] for step in steps), 1),
                 # For anything that reads a block's text: the check in one line.
                 "text": ("check passed: " if ok else "check skipped: " if skipped else "check failed: ")
                 + ", ".join(step["command"] for step in steps)}
        if answer is not None:
            answer["blocks"].append(block)
            self.bridge.tell_facts(session, answer)
        session["check"] = {"status": "passed" if ok else "skipped" if skipped else "failed", "answer": state.get("answer"),
                            "command": failed["command"] if failed else "", "fix": fixes, "fixes": check["attempts"]}
        if again:
            session["check_fixes"] = fixes + 1
            self.bridge.mark(session, True)
            try:
                self.bridge.send_message({"id": sid, "text": fix_prompt(failed, fixes + 1, check["attempts"]), "automatic": True, "check": True})
                return
            except Exception as exc:  # the engine would not start: the turn ends with the check failed
                self.bridge.note_on_answer(session, "checkNotSent", str(exc)[:300])
        session["check_fixes"] = 0
        self.bridge.mark(session, True)
        if not ok and not skipped and self.bridge.help.check_failed(session, failed, check["attempts"]):
            return  # a stronger model is asked first (sim_gui/strong_help.py)
        self.bridge.turn_done(sid)

    def forget(self, sid):
        """The chat is gone, or the user wrote in it: a check under way is not waited for."""
        running = self.running.pop(sid, None)
        if running:
            running["stop"].set()
