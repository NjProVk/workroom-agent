"""What the chats of a security program found, each thing once.

A finding is told from another by its target, the place there and its class. Come upon again, by another
block of a scheme, in another round or another chat, the same finding gets what is new about it and a line
of its way (who, when, which round, from which machine), never a second entry. The agent finds, adds, and
says whether it could do it again; only the user calls a finding confirmed, sent or closed, and from then on
the agent changes no word of it.

findings.json in the program's folder, and beside it, in findings/, each piece of evidence under its print
(SHA-256): a text, a recording of requests (HAR), or a picture. Keys, tokens, passwords, cookies and logins are
replaced before anything is written; a picture is kept as it is, the user sees what is on it.
"""
from __future__ import annotations

import base64
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from .program_scope import Unreadable, read
from .quiet_text import HIDDEN, masked, quiet_value, sound
from .settings import atomic_json

STATES = ("draft", "confirmed", "sent", "closed")
TEXTS = {"title": 200, "target": 300, "place": 500, "kind": 120, "steps": 8000, "impact": 8000, "fix": 8000, "cvss": 300}
LINES = ("title", "target", "place", "kind", "cvss")  # those that are one line
NEEDED = ("title", "target", "kind")
EVIDENCE, EVIDENCE_TEXT, WAY, MOST = 40, 20000, 200, 5000
SHOWN, SHOWN_TEXT = 60, 4000  # lines of a list, and characters of one piece of evidence, as the agent reads them
NEWS = {"found", "added", "repeated"}
# A file as evidence: what each ending is, the first bytes of a picture, and how large it may be.
PICTURES = {".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".gif": b"GIF8", ".webp": b"RIFF"}
WRITINGS = {".txt", ".log", ".json", ".xml", ".html", ".htm", ".md", ".csv", ".http", ".yaml", ".yml", ".nmap", ".js", ".sh", ".py", ".ps1", ".curl"}
PICTURE_SIZE, RECORD_SIZE, WRITING_SIZE = 10_000_000, 4_000_000, 200_000
METHOD = re.compile(r"^(GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS|TRACE|CONNECT)\s+", re.I)
WHOLE_ADDRESS = re.compile(r"[a-z][a-z0-9+.-]{0,30}://", re.I)
NO_TEXT = re.compile(r"(?i)\s*(?:image|audio|video|font)/")
CWE = re.compile(r"\bCWE[-\s]?(\d{1,5})\b", re.I)
WSTG = re.compile(r"\bWSTG-[A-Z]{4}-\d{2}\b", re.I)
# A part of a path that names one thing of many: a number, a UUID, a long hash, or how a route writes it.
ONE_OF_MANY = re.compile(r"\d+|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|[0-9a-f]{16,}|\{[^/]*\}|<[^/]*>|:\w+", re.I)
# How the usual classes are called in words, by their CWE numbers.
CLASSES = {"idor": 639, "insecure direct object reference": 639, "bola": 639, "broken object level authorization": 639, "xss": 79, "cross-site scripting": 79,
           "sql injection": 89, "sqli": 89, "ssrf": 918, "server-side request forgery": 918, "csrf": 352, "cross-site request forgery": 352,
           "open redirect": 601, "path traversal": 22, "directory traversal": 22, "lfi": 22, "command injection": 78, "os command injection": 78,
           "ssti": 1336, "server-side template injection": 1336, "xxe": 611, "missing authorization": 862, "missing authentication": 306,
           "brute force": 307, "missing rate limit": 307, "information disclosure": 200, "cors misconfiguration": 942, "insecure deserialization": 502,
           "unrestricted file upload": 434, "hardcoded credentials": 798, "race condition": 362, "clickjacking": 1021, "session fixation": 384,
           "mass assignment": 915, "request smuggling": 444, "prototype pollution": 1321}


class Unusable(ValueError):
    """What was given cannot be kept, in words for the agent; key: the same for the page."""

    def __init__(self, words, key=""):
        super().__init__(words)
        self.key = key


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def hidden(text, limit) -> str:
    """The text without its secrets, no longer than that. A secret at the very end is looked at whole."""
    return masked(sound(str(text if text is not None else "").strip()[:limit + 4000]))[:limit]


def written(given: dict) -> dict:
    """The words of a finding as they are kept."""
    said = {key: hidden(given.get(key), limit) for key, limit in TEXTS.items() if key in given}
    return {key: " ".join(text.split()) if key in LINES else text for key, text in said.items()}


def quiet_record(text: str) -> str:
    """A HAR file with the values of its cookies, tokens and passwords taken out."""
    try:
        data = json.loads(text)
        if not isinstance(data["log"]["entries"], list):
            raise ValueError("no entries")
    except (ValueError, KeyError, TypeError):
        raise Unusable("This is not a HAR file: it has no log with entries.") from None

    def quiet(node, cookies=False):
        if isinstance(node, dict):
            if node.get("encoding") == "base64" and isinstance(node.get("text"), str) and not NO_TEXT.match(str(node.get("mimeType"))):
                try:  # an answer in base64: told as the text it is, unless it is none
                    node = {**{key: value for key, value in node.items() if key != "encoding"}, "text": base64.b64decode(node["text"]).decode("utf-8")}
                except ValueError:
                    pass
            named = isinstance(node.get("name"), str) and not isinstance(node.get("value", {}), (dict, list))
            told = {key: quiet(value, key == "cookies") for key, value in node.items() if not named or key != "value"}
            return {key: told[key] if key in told else HIDDEN if cookies and value else quiet_value(node["name"], value) for key, value in node.items()}
        if isinstance(node, list):
            return [quiet(value, cookies) for value in node]
        return masked(node) if isinstance(node, str) else node
    return json.dumps(quiet(data), ensure_ascii=False, indent=1)


def host_of(target) -> tuple[str, int | None]:
    """The host and the port a target is told by; the usual port of a site is none."""
    try:
        address = read(str(target or "").strip())
    except Unreadable:
        address = None
    if address is None:
        return " ".join(str(target or "").split()).casefold(), None
    return str(address.hosts[0]), None if address.port in {80, 443} else address.port


def place_of(place) -> tuple[str, str, frozenset]:
    """(the method or "", the path with its numbers and ids taken out, the names of its parameters)."""
    text = " ".join(str(place or "").split())
    method = METHOD.match(text)
    if method:
        text = text[method.end():]
    try:
        parts = urlsplit(text if WHOLE_ADDRESS.match(text) else "x://x/" + text.lstrip("/"))
    except ValueError:  # https://[target]/x: no address, and still the same words
        return method.group(1).upper() if method else "", text.casefold(), frozenset()
    path = "/".join("*" if ONE_OF_MANY.fullmatch(part) else part for part in unquote(parts.path).casefold().split("/") if part)
    names = frozenset(row.partition("=")[0].casefold() for row in parts.query.split("&") if row) - {"lang", "locale", "utm_source", "utm_medium", "utm_campaign"}
    return method.group(1).upper() if method else "", path, names


def class_of(kind) -> str:
    text = " ".join(str(kind or "").casefold().split())
    number = CWE.search(text)
    if number:
        return f"cwe-{int(number.group(1))}"
    if text in CLASSES:
        return f"cwe-{CLASSES[text]}"
    test = WSTG.search(text)
    return test.group(0).casefold() if test else text


def alike(one: dict, other: dict) -> bool:
    """The same thing at the same place: a method that only one of them names is no difference."""
    if host_of(one["target"]) != host_of(other["target"]) or class_of(one["kind"]) != class_of(other["kind"]):
        return False
    mine, theirs = place_of(one.get("place")), place_of(other.get("place"))
    return mine[1:] == theirs[1:] and (mine[0] == theirs[0] or not mine[0] or not theirs[0])


class Findings:
    def __init__(self, folder):
        self.path, self.texts = Path(folder) / "findings.json", Path(folder) / "findings"
        self.rows, self.next, self.problem = [], 1, ""
        if self.path.exists():
            try:
                kept = json.loads(self.path.read_text(encoding="utf-8"))
                self.rows, self.next = [dict(row) for row in kept["findings"]], int(kept["next"])
            except (OSError, ValueError, KeyError, TypeError) as exc:
                self.problem = f"{type(exc).__name__}: {exc}"

    def keep(self):
        atomic_json(self.path, {"version": 1, "next": self.next, "findings": self.rows}, keep_previous=True)

    def get(self, identifier) -> dict | None:
        wanted = str(identifier or "").strip().casefold()
        return next((row for row in self.rows if row["id"].casefold() == wanted), None)

    # The agent's part ---------------------------------------------------------------------------------
    def save(self, given: dict, by: dict) -> tuple[dict, str]:
        """given: {"id", "title", "target", "place", "kind", "steps", "impact", "fix", "cvss", "evidence",
        "evidence_title", "repeated" (True, False, or None: it was not tried), "note", "machine"}; by: {"chat",
        "title", "who", "run", "scheme", "round"}. The finding, and what this brought: "found", "added",
        "repeated", "not repeated", or "" for nothing new."""
        if self.problem:
            raise Unusable(f"The findings of this program cannot be read ({self.problem}), so nothing is written over them: tell the user.")
        said = {**dict.fromkeys(TEXTS, ""), **written(given)}
        row = None
        if str(given.get("id") or "").strip():
            row = self.get(given["id"])
            if row is None:
                raise Unusable(f"There is no finding {str(given['id']).strip()[:20]}: finding_list shows them.")
        else:
            for key in NEEDED:
                if not said[key]:
                    raise Unusable(f"A finding needs its {key}.")
            row = next((other for other in self.rows if alike(other, said)), None)
        if row is None:
            if len(self.rows) >= MOST:
                raise Unusable(f"This program has {MOST} findings already: tell the user.")
            row = {"id": f"F{self.next}", **said, "state": "draft", "repeated": None, "evidence": [], "way": [], "created": now(), "updated": now()}
            self.rows.append(row)
            self.next += 1
            self.evidence(row, given, by)
            return self.passed(row, "found", given, by)
        new = self.evidence(row, given, by)
        for key, text in said.items():
            # By its number the agent means this very finding and may say it better; come upon by chance, it
            # only fills what was left empty. What the user confirmed stands as it is.
            if text and text != row[key] and row["state"] == "draft" and (given.get("id") or not row[key]):
                row[key], new = text, True
        done = given.get("repeated")
        if done is not None and self.independent(row, by):
            row["repeated"] = bool(done)
            return self.passed(row, "repeated" if done else "not repeated", given, by)
        if new:
            return self.passed(row, "added", given, by)
        if by.get("run") and not any(line.get("run") == by["run"] for line in row["way"]):
            self.passed(row, "seen", given, by)  # this run has come upon it as well: it counts among its own
        return row, ""

    @staticmethod
    def independent(row, by) -> bool:
        """Whether this chat may say that it did it again: in a run of a scheme, not the one that found it there."""
        return not by.get("run") or not any(line["what"] == "found" and line.get("run") == by["run"] and line["chat"] == by["chat"] for line in row["way"])

    def evidence(self, row, given, by) -> bool:
        """The piece of evidence given with it, unless the finding has the same already."""
        text = hidden(given.get("evidence"), EVIDENCE_TEXT)
        return bool(text) and self.put(row, text.encode("utf-8", "surrogatepass"), "text", ".txt", given.get("evidence_title"), by, given.get("machine")) is not None

    def put(self, row, data: bytes, kind, ending, title, by, machine="") -> dict | None:
        """The piece of evidence written and added to the finding; None when it has the same already, or too many."""
        mark = hashlib.sha256(data).hexdigest()
        if len(row["evidence"]) >= EVIDENCE or any(entry["print"] == mark for entry in row["evidence"]):
            return None
        self.texts.mkdir(parents=True, exist_ok=True)
        (self.texts / (mark + ending)).write_bytes(data)
        entry = {"title": " ".join(hidden(title, 200).split()), "print": mark, "kind": kind, "ending": ending, "size": len(data), "at": now(), "who": by.get("who") or "",
                 "machine": str(machine or "")[:40]}
        row["evidence"].append(entry)
        return entry

    def attach(self, row, path, title, by, machine="") -> dict | None:
        """A file as evidence: a picture as it is, a HAR and a text without their secrets."""
        path = Path(path)
        ending, size = path.suffix.lower(), path.stat().st_size
        limit = PICTURE_SIZE if ending in PICTURES else RECORD_SIZE if ending == ".har" else WRITING_SIZE
        if not size or size > limit:
            raise Unusable("The file is empty.", "findingFileEmpty") if not size else Unusable(f"The file is too large: up to {limit // 1000} KB of this kind are kept.", "findingFileLarge")
        data, kind = path.read_bytes(), "image"
        if ending in PICTURES:
            if not data.startswith(PICTURES[ending]):
                raise Unusable("The file is called a picture and is none.")
        elif ending == ".har" or ending in WRITINGS:
            text, kind = data.decode("utf-8", "replace"), "har" if ending == ".har" else "text"
            data = (quiet_record(text) if kind == "har" else masked(text)).encode("utf-8", "surrogatepass")
        else:
            raise Unusable("Evidence is a picture (png, jpg, gif, webp), a HAR file or a text.")
        entry = self.put(row, data, kind, ending, title or path.name, by, machine)
        if entry is not None:
            row["updated"] = now()
            self.keep()
        return entry

    def file(self, evidence) -> Path:
        return self.texts / (evidence["print"] + evidence.get("ending", ".txt"))

    def data(self, evidence) -> bytes:
        """The piece of evidence as it was kept; nothing when its file is gone or was changed."""
        try:
            data = self.file(evidence).read_bytes()
        except OSError:
            return b""
        return data if hashlib.sha256(data).hexdigest() == evidence["print"] else b""

    def text(self, evidence) -> str:
        return "" if evidence.get("kind") == "image" else self.data(evidence).decode("utf-8", "surrogatepass")

    def passed(self, row, what, given, by) -> tuple[dict, str]:
        """A line of the finding's way, and the file written."""
        line = {"what": what, "at": now(), "chat": by.get("chat") or "", "title": sound(by.get("title") or ""), "who": sound(by.get("who") or ""),
                "run": by.get("run") or "", "scheme": by.get("scheme") or "", "round": int(by.get("round") or 1),
                "machine": str(given.get("machine") or "")[:40], "note": " ".join(hidden(given.get("note"), 500).split())}
        row["way"] = [*row["way"], line][-WAY:]
        row["updated"] = line["at"]
        self.keep()
        return row, what

    # The user's part ------------------------------------------------------------------------------------
    def known(self, identifier) -> dict:
        row = self.get(identifier)
        if row is None or self.problem:
            raise ValueError("findingsUnreadable" if self.problem else "findingUnknown")
        return row

    def mark(self, identifier, state) -> dict:
        row = self.known(identifier)
        if state not in STATES:
            raise ValueError("findingUnknown")
        if row["state"] != state:
            row["state"] = state
            self.passed(row, state, {}, {"who": "user"})
        return row

    def edit(self, identifier, given: dict) -> dict:
        """The user's own words in a finding, whatever its state; a new one without a number."""
        if self.problem:
            raise ValueError("findingsUnreadable")
        row = self.known(identifier) if identifier else {"id": f"F{self.next}", **dict.fromkeys(TEXTS, ""), "state": "draft", "repeated": None, "evidence": [], "way": [], "created": now()}
        said = written(given)
        if any(not {**row, **said}[key] for key in NEEDED):
            raise ValueError("findingEmpty")
        if not identifier:
            if len(self.rows) >= MOST:
                raise ValueError("findingsMany")
            self.rows.append(row)
            self.next += 1
        row.update(said, updated=now())
        if identifier:
            self.keep()
        else:
            self.passed(row, "found", {}, {"who": "user"})
        return row

    def drop(self, identifier, mark):
        """A piece of evidence taken out; its file goes when no other finding shows the same."""
        row = self.known(identifier)
        self.clear([entry for entry in row["evidence"] if entry["print"] == mark], [entry for entry in row["evidence"] if entry["print"] != mark], row)

    def remove(self, identifier):
        row = self.known(identifier)
        self.rows = [other for other in self.rows if other is not row]
        self.clear(row["evidence"], [], row)

    def clear(self, gone, left, row):
        row["evidence"] = left
        self.keep()
        shown = {entry["print"] for other in self.rows for entry in other["evidence"]}
        for entry in gone:
            if entry["print"] not in shown:
                self.file(entry).unlink(missing_ok=True)

    # What they say ----------------------------------------------------------------------------------------
    def progress(self, run) -> dict:
        """What a run of a scheme has brought so far: {"found", "repeated": how many findings it came upon
        and how many of those it did again, "news": {round: findings, additions and repeats in it}}."""
        found = repeated = 0
        news: dict[int, int] = {}
        for row in self.rows:
            lines = [line for line in row["way"] if line.get("run") == run]
            tries = [line["what"] for line in lines if line["what"] in {"repeated", "not repeated"}]
            found, repeated = found + bool(lines), repeated + (bool(tries) and tries[-1] == "repeated")
            for line in lines:
                if line["what"] in NEWS:
                    news[line["round"]] = news.get(line["round"], 0) + 1
        return {"found": found, "repeated": repeated, "news": news}

    def told(self, query="", which="", run="") -> str:
        """The findings as the agent reads them: a line for each, or one whole by its number. which: "run"
        (those this run came upon) or "to_repeat" (of these, or of all in a plain chat, those not done again)."""
        row = self.get(query)
        if row is not None:
            return self.whole(row)
        rows, words = self.rows, str(query or "").strip().casefold()
        if which in {"run", "to_repeat"} and run:
            rows = [row for row in rows if any(line.get("run") == run for line in row["way"])]
        if which == "to_repeat":
            rows = [row for row in rows if not self.done_again(row, run)]
        if words:
            rows = [row for row in rows if any(words in str(row[key]).casefold() for key in TEXTS)]
        if not rows:
            return "No finding" + (f" has \"{query}\" in it." if words else " is left to be done again." if which == "to_repeat" else " is kept yet.")
        lines = [f"Findings: {len(rows)}. finding_list(query=\"{rows[0]['id']}\") shows that one whole."]
        for row in rows[:SHOWN]:
            done = {True: ", reproduced", False: ", not reproduced at the last try"}.get(row["repeated"], ", not reproduced yet")
            lines.append(f"{row['id']} [{row['state']}{done}] {row['title']} — {row['target']} {row['place']} ({row['kind']}); evidence: {len(row['evidence'])}")
        return "\n".join(lines + ([f"and {len(rows) - SHOWN} more: name what you look for"] if len(rows) > SHOWN else []))

    @staticmethod
    def done_again(row, run) -> bool:
        tries = [line["what"] for line in row["way"] if line["what"] in {"repeated", "not repeated"} and (not run or line.get("run") == run)]
        return bool(tries) and tries[-1] == "repeated"

    def whole(self, row) -> str:
        lines = [f"{row['id']} [{row['state']}] {row['title']}", f"Where: {row['target']} {row['place']}", f"Class: {row['kind']}"]
        lines += [f"{name}: {row[key]}" for key, name in (("steps", "Steps"), ("impact", "Impact"), ("fix", "Fix"), ("cvss", "CVSS")) if row[key]]
        for number, evidence in enumerate(row["evidence"], 1):
            text = self.text(evidence)
            lines.append(f"Evidence {number}" + (f", {evidence['title']}" if evidence["title"] else "") + f" ({evidence['at']}, {evidence['print'][:12]}):\n"
                         + ("a picture, the user sees it" if evidence.get("kind") == "image" else text[:SHOWN_TEXT] + (" […]" if len(text) > SHOWN_TEXT else "") if text
                            else "its file is gone or was changed"))
        for line in row["way"][-20:]:
            lines.append(f"{line['at']} {line['what']}: {line['who']}" + (f", round {line['round']}" if line["scheme"] else "")
                         + (f", from {line['machine']}" if line["machine"] else "") + (f" — {line['note']}" if line["note"] else ""))
        lines.append("Only the user can confirm it." if row["state"] == "draft" else "The user has confirmed it: its words are not yours to change any more.")
        return "\n".join(lines)

    def public(self) -> list[dict]:
        return deepcopy(self.rows)
