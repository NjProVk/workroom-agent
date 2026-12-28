"""What the agent did, one line for each step, in a person's words: a sign, what was done, and at the right edge how it went.

Steps that only look (files read, folders listed, searches) follow each other in crowds, and are one line together: "Read 3 files, found
2 places". An edit shows the lines it changed. A step's own name in the code, its arguments and what it brought back are for the key that
opens it (Ctrl+O), never for this line.
"""
from __future__ import annotations

import ntpath
import re

from .text import clean, exact, one_line

SIGN = "●"
WAITS = "◐"
SHOWN = 10  # changed lines of one edit; the rest is counted
READS, LISTS = {"read_file", "get_file_stats", "file_diff"}, {"list_directory"}
SEARCHES = {"grep_search", "find_files"}
EDITS = {"edit_file", "multi_edit", "write_file", "apply_patch"}
COMMANDS = {"run_command", "terminal_run", "machine_run", "ssh_run_command", "ssh_execute"}
DELEGATES = {"delegate_task", "continue_subagent", "call_model", "continue_model"}
OF_A_SUBAGENT = re.compile(r"\s*Subagent .{0,200}? \([0-9a-f]{6,}\) [a-z ]+:\n|\n\n\[This subagent keeps its conversation:.*\Z", re.S)  # words to the agent around a report
# The app's own steps, and those that say in another way what they are: the task list stands under the conversation, a question was asked.
UNSEEN = {"planning", "todo_write", "todo_list", "tool_search", "enter_plan_mode", "exit_plan_mode", "subagent_setup"}
HEARD = "user_steering"  # here the agent read what the user wrote while it worked
REFUSED = re.compile(r"\s*(?:\w*Error: )?(?:the user declined|the action was not carried out|tool call (?:denied|refused))", re.I)
REPLIED = re.compile(r"User replied:\s*(\S.*)", re.S)  # agent_sim/tools/ask_user_tool.py
NOT_THERE = re.compile(r"\s*(?:Not a file or not found|File not found|Not a directory)", re.I)
HUNK = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def seen(block: dict) -> bool:
    """Whether the block has a line of its own."""
    kind = block.get("type")
    if kind == "content":
        return bool(str(block.get("text") or "").strip())
    return kind not in ("thinking", "cut") and not (kind == "tool" and block.get("name") in UNSEEN)


def looks(block: dict) -> bool:
    """Whether the step only looks, and joins the others of its kind."""
    return block.get("type") == "tool" and block.get("name") in READS | LISTS | SEARCHES


class Steps:
    def __init__(self, words, project: str = ""):
        self.words, self.project = words, project

    # What a step is about ---------------------------------------------------------------------------------------------
    def place(self, path) -> str:
        """A file as a person names it: from the project's folder. One of the app's own is told by its name alone."""
        path = one_line(path).replace("\\", "/")
        home = self.project.replace("\\", "/").rstrip("/")
        if home and path.casefold().startswith(home.casefold() + "/"):
            return path[len(home) + 1:]
        if path.startswith("/") or ntpath.splitdrive(path)[0]:
            return path if "/runtime/" not in path else path.rsplit("/", 1)[-1]
        return path.removeprefix("./") or "."

    def name(self, path) -> str:
        place = self.place(path)
        return place if place.count("/") < 3 else "…/" + "/".join(place.split("/")[-2:])

    def tool(self, name: str) -> str:
        """The name of a step there are no words for: as its maker wrote it, but in words."""
        if self.words.has("tool_" + name):
            return self.words("tool_" + name)
        server, _, tool = one_line(name, 80).removeprefix("mcp__").partition("__")
        said = re.sub(r"[_\-]+", " ", tool or server).strip()
        return f"{server}: {said}" if tool else said[:1].upper() + said[1:]

    # One line -----------------------------------------------------------------------------------------------------------
    def took(self, *blocks) -> list:
        """The time from the first beginning to the last end, from a second on: less than that is no news."""
        times = [(block.get("started"), block.get("ended")) for block in blocks if block.get("started") and block.get("ended")]
        seconds = max(end for _, end in times) - min(begin for begin, _ in times) if times else 0
        return [(self.words.took(seconds), "d")] if seconds >= 1 else []

    def going(self, block, now: float | None, agents: dict) -> list:
        """At the right edge of a step at work: for how long it goes on, and how many steps its subagent has made."""
        spent = now - block["started"] if now and block.get("started") else 0
        agent = of_block(block, agents.values()) if block.get("name") in DELEGATES else None
        calls = int(((agent or {}).get("stats") or {}).get("tool_calls") or 0)
        return self.join([(self.words.count("stepsCount", calls), "d")] if calls else [], [(self.words.took(spent), "d")] if spent >= 2 else [])

    @staticmethod
    def join(*parts) -> list:
        out = []
        for part in filter(None, parts):
            out += ([(", ", "d")] if out else []) + list(part)
        return out

    def together(self, blocks: list[dict], running: bool = False) -> tuple[list, list]:
        """(what was looked at, how long it took) of steps that only look."""
        t, live = self.words, next((block for block in reversed(blocks) if block.get("state") == "running"), None)
        if live is not None:
            return [(self.now(live), "")], []
        missing = [block for block in blocks if block.get("state") == "error" or NOT_THERE.match(str(block.get("result") or ""))]
        read = list(dict.fromkeys(self.name((block.get("args") or {}).get("path")) for block in blocks if block["name"] in READS and block not in missing))
        listed = list(dict.fromkeys(self.name((block.get("args") or {}).get("path") or ".") for block in blocks if block["name"] in LISTS and block not in missing))
        searches = [block for block in blocks if block["name"] in SEARCHES and block not in missing]
        parts = []
        if read:
            parts.append(self.begun(not parts, "stepRead", name=read[0]) if len(read) == 1 else self.begun(not parts, "stepReadMany", files=t.count("layerFiles", len(read))))
        if listed:
            parts.append(self.begun(not parts, "stepListed", name=listed[0]) if len(listed) == 1 and listed[0] != "." else self.begun(not parts, "stepListedHere") if len(listed) == 1
                         else self.begun(not parts, "stepListedMany", folders=t.count("folders", len(listed))))
        if searches:
            words = list(dict.fromkeys(one_line((block.get("args") or {}).get("query") or (block.get("args") or {}).get("pattern"), 40) for block in searches))
            found = self.found(searches)
            if len(words) == 1 and not read and not listed:
                parts.append(self.begun(not parts, "stepSearched", words=words[0]) + (f": {found}" if found else ""))
            elif found:
                parts.append(self.begun(not parts, "stepFound", what=found) if found != t("stepNothing") else self.begun(not parts, "stepNothing"))
        if missing and not parts:
            gone = missing[-1]
            return [(self.now(gone), "")], [(t("stepNotThere" if gone.get("state") != "error" else "stepWentWrong"), "r")]
        return [(", ".join(parts), "")], self.took(*blocks)

    def begun(self, large: bool, key: str, **values) -> str:
        """The words, their first letter large or small. A name they begin with stays as it is: "cart.py gelesen"."""
        said = self.words(key, **values)
        return said if self.words(key).startswith("{") else (said[:1].upper() if large else said[:1].lower()) + said[1:]

    def found(self, blocks) -> str:
        """"2 places", "5 files", "nothing": what the searches brought, when they say it."""
        places = files = told = 0
        for block in blocks:
            result = str(block.get("result") or "")
            if "held" in block or not result:
                continue
            told += 1
            if match := re.match(r"Found (\d+) matching line", result):
                places += int(match[1])
            elif match := re.match(r"Found (\d+) (?:matching )?file", result):
                files += int(match[1])
        t = self.words
        if not told:
            return ""
        return t.count("countPlaces", places) if places else t.count("layerFiles", files) if files else t("stepNothing")

    def now(self, block) -> str:
        """What a step is doing, while it is at it."""
        t, name, args = self.words, block["name"], block.get("args") or {}
        if name in READS:
            return t("stepReading", name=self.name(args.get("path")))
        if name in LISTS:
            return t("stepListing", name=self.name(args.get("path") or "."))
        return t("stepSearched", words=one_line(args.get("query") or args.get("pattern"), 40))

    def line(self, block: dict, most: int = SHOWN) -> tuple[str, list, list, list]:
        """(the style of the sign, what was done, how it went, the lines under it) of a step that has a line of its own. most: of the lines an
        edit has changed."""
        t, name, args, state = self.words, block["name"], block.get("args") or {}, block.get("state")
        result = str(block.get("result") or "")
        sign = {"running": "y", "error": "r", "interrupted": "d"}.get(state, "g")
        refused = state == "error" and bool(REFUSED.match(result))
        went = [(t("stepRefused" if refused else "stepWentWrong"), "r")] if state == "error" else [(t("stepStopped"), "d")] if state == "interrupted" else []
        if name in EDITS:
            return self.edit(block, sign, went, most)
        if name in COMMANDS or name.rsplit("__", 1)[-1] in COMMANDS:
            return self.command(block, sign, went)
        last = name.rsplit("__", 1)[-1]
        if name == "delete_file":
            said = [(t("stepDeleted", name=self.name(args.get("path"))), "")]
            sign = "r" if state != "running" else sign
        elif name == "create_directory":
            said = [(t("stepFolderMade", name=self.name(args.get("path"))), "")]
        elif last in ("web_search", "search_web"):
            said, sign = [(t("stepWeb", words=one_line(args.get("query"), 60)), "")], "d" if state not in ("running", "error") else sign
        elif args.get("url") or last == "http_request":
            address = re.sub(r"^https?://(?:www\.)?", "", one_line(args.get("url") or ""))
            said, sign = [(t("stepPage", name=address[:80]), "")], "d" if state not in ("running", "error") else sign
        elif name in DELEGATES:
            task, called = one_line(args.get("description") or args.get("task") or args.get("message") or args.get("title"), 80), one_line(args.get("name"), 40)
            said = [(t("askSubagent", name=called)[:1].upper() + t("askSubagent", name=called)[1:], ""), *([("  " + task, "d")] if task else [])] if called \
                else [(t("stepSubagent") + (f": {task}" if task else ""), "")]
        elif name == "ask_user":
            asked = one_line(args.get("question") or args.get("title"))
            answer = one_line(REPLIED.match(result)[1], 80) if state != "running" and "held" not in block and REPLIED.match(result) else ""
            said, went, sign = [(asked or t("agentQuestion"), "")], went, "g" if answer else sign
            return sign, said, went, [[("› ", "g"), (answer, "")]] if answer else []
        else:
            about = next((one_line(args[key], 60) for key in ("title", "name", "query", "path", "description") if isinstance(args.get(key), str) and args[key].strip()), "")
            said = [(self.tool(name), "")] + ([(f"  {about}", "d")] if about else [])
        return sign, said, went or self.took(block), []

    def command(self, block, sign, went):
        t, args = self.words, block.get("args") or {}
        command = str(args.get("cmd_command") or args.get("command") or "").strip()
        first, _, more = exact(command).partition("\n")
        purpose = one_line(args.get("description"), 70)
        said = [(purpose, ""), ("  ", ""), (one_line(first) + (" …" if more else ""), "d")] if purpose else [(one_line(first) + (" …" if more else ""), "")]
        heard = block.get("heard") or {}
        tests = [row for row in (heard.get("said") or {}).values() if isinstance(row, list) and len(row) >= 3]
        passed, failed = sum(int(row[1] or 0) for row in tests), sum(int(row[2] or 0) for row in tests)
        told = []
        if passed:
            told.append([(t.count("factsTestsPassed", passed), "g")])
        if failed:
            told.append([(t.count("factsTestsFailed", failed), "r")])
        if heard.get("timeout"):
            told = [[(t("stepTooLong"), "r")]]
        elif heard.get("exit_code") and not failed:
            told.append([(t("stepCode", code=heard["exit_code"]), "r")])
        if args.get("run_in_background") or args.get("background"):
            told = [[(t("stepInBackground"), "d")]] if block.get("state") == "done" else told
        if any(style == "r" for part in told for _words, style in part):
            sign = "r"
        return sign, said, went or self.join(*told, self.took(block)), []

    def edit(self, block, sign, went, most=SHOWN):
        t, args, result = self.words, block.get("args") or {}, str(block.get("result") or "")
        changes = files_of(result) if block.get("state") == "done" else []
        path = args.get("path") or args.get("file_path") or (changes[0][0] if changes else "")
        made = result.startswith("Created")
        if len(changes) > 1:
            name = t.count("layerFiles", len(changes))
        else:
            name = self.name(path) if path else ""
        added, removed = (sum(sum(row[1] == mark for row in rows) for _path, rows in changes) for mark in "+-")
        counts = [piece for piece in ((f"+{t.number(added)}", "g") if added else None, (f"−{t.number(removed)}", "r") if removed else None) if piece]
        right = [part for piece in counts for part in (piece, (" ", ""))][:-1]
        rows = [] if made and most == SHOWN else [row for _path, found in changes for row in found]
        wide = max((len(str(number)) for number, _mark, _words in rows), default=0)
        lines = [[(f"{number:>{wide + 3}} {'-' if mark == '-' else '+'}  {words}", "r" if mark == "-" else "g")] for number, mark, words in rows[:most]]
        if len(rows) > most:
            lines.append([(" " * (wide + 4) + t("stepMoreLines", lines=t.count("layerLines", len(rows) - most)), "d")])
        return sign, [(t("stepNewFile" if made else "stepEdit", name=name), "")], went or right, lines


def of_block(block: dict, agents) -> dict | None:
    """The subagent this step has started."""
    args = block.get("args") or {}
    return next((one for one in agents if one.get("status") == "running" and one.get("task") == args.get("task") and (not args.get("name") or one.get("name") == args["name"])), None)


def files_of(result: str) -> list[tuple[str, list]]:
    """The changes a tool tells of in its words (```diff): [(file, [(line's number, "+" or "-", the line)])]."""
    found = re.search(r"```diff\n(.*)", result, re.S)
    if not found:
        return []
    files, gone, old, new, left = [], "", 0, 0, [0, 0]
    for line in found[1].split("\n"):
        if hunk := HUNK.match(line):
            old, new = int(hunk[1]), int(hunk[3])
            left = [int(hunk[2] or 1), int(hunk[4] or 1)]
            files = files or [("", [])]
        elif not any(left):  # between the hunks: a file's name, or the end. A removed line may begin like one ("--- ")
            if line.startswith("--- "):
                gone = line[4:].strip()
            elif line.startswith("+++ "):
                path = line[4:].strip()
                files.append((re.sub(r"^[ab]/", "", gone if path == "/dev/null" else path), []))
        elif line.startswith("-"):
            files[-1][1].append((old, "-", clean(line[1:])))
            old, left[0] = old + 1, left[0] - 1
        elif line.startswith("+"):
            files[-1][1].append((new, "+", clean(line[1:])))
            new, left[1] = new + 1, left[1] - 1
        elif not line.startswith("\\"):  # "\ No newline at end of file"
            old, new, left = old + 1, new + 1, [left[0] - 1, left[1] - 1]
    return files
