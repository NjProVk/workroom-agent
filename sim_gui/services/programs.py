"""The user's security programs (Settings -> Bug bounty): what may be tested, for which folders, how fast.

Kept in <data>/programs/programs.json, apart from settings.json: a large program has hundreds of
targets. Only the app writes the file, and only at the user's word; the agent has no tool for it, and
its file tools and commands are refused the folder (engine/program_gate.py).

An entry: {"id", "name", "platform", "link", "folders", "enabled", "confirmed", "targets",
"exclusions", "helpers" (each line {"rule", "note"}), "headers", "user_agent", "rate", "burst",
"parallel", "automation", "forbidden", "safe_harbor", "disclosure", "contacts", "hide_targets",
"proxy" ("" as Settings -> Proxies say, "direct", or a proxy's id), "machines" (the user's other
computers it may be worked from, each {"id", "name"}), "here" (whether targets may be reached from
this one), "addresses" (the user's own, which the tests come from, each {"rule", "note"}), "updated"}.

What cannot be read closes instead of opening: a broken file lets nothing through in any chat, a
program with a line that says nothing lets nothing through in its own folders.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import secrets
import shutil
from urllib.parse import urlsplit

from .program_scope import Scope, read_rule, rule_nets
from .quiet_text import sound
from .settings import atomic_json

LISTS = ("targets", "exclusions", "helpers")
PLATFORMS = ("hackerone", "bugcrowd", "intigriti", "yeswehack", "own", "contract")
CHOICES = {"platform": PLATFORMS, "automation": ("allowed", "forbidden", "unknown"),
           "safe_harbor": ("full", "partial", "none", "unknown"),
           "disclosure": ("coordinated", "discretionary", "forbidden", "unknown")}
DEFAULT_CHOICE = {"platform": "own", "automation": "unknown", "safe_harbor": "unknown", "disclosure": "unknown"}
NUMBERS = {"rate": (0.01, 1000, 5), "burst": (1, 1000, 10), "parallel": (1, 100, 4)}
TEXTS = {"forbidden": 20000, "contacts": 2000}
LINES, PROGRAMS, FOLDERS, HEADERS = 5000, 200, 32, 20
HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]{1,100}")
# Headers that say where a request goes or how it is cut: a program's own value would break it.
NOT_HEADERS = {"host", "content-length", "transfer-encoding", "connection", "proxy-authorization", "proxy-connection", "upgrade", "te"}
PROXY = re.compile(r"|direct|[0-9a-f]{12}")
# The tools a chat under a program has beside its own, whatever tools it was given.
PROGRAM_TOOLS = ("program_rules", "finding_save", "finding_list")
ADDRESSES = 100
MACHINES, MACHINE_ID, MACHINE_NAME = 100, re.compile(r"[\w-]{0,64}"), re.compile(r"[\w.-]{1,40}")

# What work needs besides the targets, ready for a new program; the user sees it and may change it.
HELPERS = [{"rule": rule, "note": "", "group": group} for group, rules in {
    "docs": "developer.mozilla.org docs.python.org nodejs.org learn.microsoft.com stackoverflow.com *.stackexchange.com *.wikipedia.org "
            "owasp.org *.owasp.org portswigger.net cwe.mitre.org www.cve.org nvd.nist.gov www.first.org www.rfc-editor.org datatracker.ietf.org",
    "platforms": "hackerone.com *.hackerone.com bugcrowd.com *.bugcrowd.com intigriti.com *.intigriti.com yeswehack.com *.yeswehack.com",
    "packages": "pypi.org files.pythonhosted.org registry.npmjs.org registry.yarnpkg.com crates.io static.crates.io index.crates.io "
                "static.rust-lang.org proxy.golang.org sum.golang.org go.dev repo1.maven.org repo.maven.apache.org plugins.gradle.org "
                "rubygems.org *.rubygems.org packagist.org repo.packagist.org api.nuget.org deb.debian.org security.debian.org "
                "archive.ubuntu.com security.ubuntu.com http.kali.org formulae.brew.sh ghcr.io registry-1.docker.io auth.docker.io",
    "code": "github.com api.github.com codeload.github.com raw.githubusercontent.com objects.githubusercontent.com "
            "release-assets.githubusercontent.com gist.github.com gist.githubusercontent.com gitlab.com",
    "cdn": "cdn.jsdelivr.net unpkg.com cdnjs.cloudflare.com challenges.cloudflare.com ajax.googleapis.com fonts.googleapis.com "
           "fonts.gstatic.com www.gstatic.com code.jquery.com maxcdn.bootstrapcdn.com use.fontawesome.com https://www.google.com/recaptcha/* "
           "www.recaptcha.net *.hcaptcha.com",
    "signin": "accounts.google.com appleid.apple.com login.microsoftonline.com login.live.com",
    "dns": "1.1.1.1 8.8.8.8 9.9.9.9",
}.items() for rule in rules.split()]
GROUPS = {row["group"] for row in HELPERS}
USUAL = ("docs", "platforms", "packages", "code", "cdn")  # those a new program begins with


class RuleProblem(ValueError):
    """A line of a program's list that cannot be taken: which list, which line, and its text."""

    def __init__(self, key: str, where: str, line: int, text: str):
        super().__init__(key)
        self.where, self.line, self.text = where, line, text


def clean_lines(rows, where: str) -> list[dict]:
    if not isinstance(rows, (list, tuple)) or len(rows) > LINES:
        raise ValueError("programTooLong")
    kept, seen = [], set()
    for number, row in enumerate(rows):
        row = row if isinstance(row, dict) else {"rule": row}
        text = str(row.get("rule") or "").strip()
        try:
            read_rule(text, wide=where != "targets")
        except ValueError as exc:
            raise RuleProblem(str(exc), where, number, text[:200]) from None
        if text.lower() in seen:
            continue
        seen.add(text.lower())
        kept.append({"rule": text, "note": " ".join(str(row.get("note") or "").split())[:300],
                     **({"group": row["group"]} if row.get("group") in GROUPS else {})})
    return kept


def one_line(value, limit: int) -> str:
    text = str(value or "").strip()
    if len(text) > limit or any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise ValueError("programBadHeader")
    return text


def clean_headers(rows) -> list[dict]:
    if not isinstance(rows, (list, tuple)) or len(rows) > HEADERS:
        raise ValueError("programBadHeader")
    kept = []
    for row in rows:
        name = str((row or {}).get("name") or "").strip()
        value = one_line(row.get("value"), 1000)
        if not HEADER_NAME.fullmatch(name) or name.lower() in NOT_HEADERS or not value:
            raise ValueError("programBadHeader")
        kept = [kept_row for kept_row in kept if kept_row["name"].lower() != name.lower()] + [{"name": name, "value": value}]
    return kept


def clean_machines(rows) -> list[dict]:
    """By id wherever one is known: another machine that takes over the name is not the one that was ticked."""
    if not isinstance(rows, (list, tuple)) or len(rows) > MACHINES:
        raise ValueError("programBadMachine")
    kept = []
    for row in rows:
        row = row if isinstance(row, dict) else {"name": row}
        identifier, name = str(row.get("id") or "").strip(), str(row.get("name") or "").strip()
        if not MACHINE_ID.fullmatch(identifier) or not MACHINE_NAME.fullmatch(name) or name.casefold() in {"all", "local"}:
            raise ValueError("programBadMachine")
        if not any(name.casefold() == other["name"].casefold() or (identifier and identifier == other["id"]) for other in kept):
            kept.append({"id": identifier, "name": name})
    return kept


def clean_part(part) -> dict | None:
    """What a block of a scheme gets of the program of its folder: {"targets": lines, or None for all
    of them, "machines": the same, "here": whether targets are reached from this computer}; None for the
    whole program. A line outside the program gives nothing: the program is asked first."""
    part = part if isinstance(part, dict) else {}
    targets, machines = part.get("targets"), part.get("machines")
    if targets is not None:
        targets = [row["rule"] for row in clean_lines([line for line in targets if str(line or "").strip()] if isinstance(targets, (list, tuple))
                                                      else targets, "targets")]
    kept = {"targets": targets, "machines": None if machines is None else clean_machines(machines), "here": bool(part.get("here", True))}
    return None if kept == {"targets": None, "machines": None, "here": True} else kept


def clean_addresses(rows) -> list[dict]:
    """The user's own addresses: what the tests come from. Addresses only, a name may lead anywhere."""
    if not isinstance(rows, (list, tuple)) or len(rows) > ADDRESSES:
        raise ValueError("programTooLong")
    kept = []
    for number, row in enumerate(rows):
        row = row if isinstance(row, dict) else {"rule": row}
        text = str(row.get("rule") or "").strip()
        try:
            nets = rule_nets(text)
        except ValueError:
            nets = None
        if nets is None:
            raise RuleProblem("programBadAddress", "addresses", number, text[:200])
        if text not in {other["rule"] for other in kept}:
            kept.append({"rule": text, "note": " ".join(str(row.get("note") or "").split())[:300]})
    return kept


def same_machine(one: dict, other: dict) -> bool:
    """By id where both have one, else by name."""
    return one["id"] == other["id"] if one["id"] and other["id"] else one["name"].casefold() == other["name"].casefold()


def clean(entry: dict) -> dict:
    """The entry as it is kept, or ValueError with the key of what is wrong (RuleProblem for a line).
    Its id, whether it is on and the user's word that it may be tested are not the page's to set."""
    entry = json.loads(sound(json.dumps(entry, ensure_ascii=False)))
    name = " ".join(str(entry.get("name") or "").split())[:120]
    if not name:
        raise ValueError("programNoName")
    folders = entry.get("folders")
    if not isinstance(folders, (list, tuple)) or not 0 < len(folders) <= FOLDERS or not all(
            isinstance(folder, str) and folder.strip() and Path(folder).is_absolute() for folder in folders):
        raise ValueError("programNoFolder")
    kept = {"name": name, "folders": list(dict.fromkeys(str(Path(folder).resolve()) for folder in folders))}
    for key, choices in CHOICES.items():
        kept[key] = str(entry.get(key) or DEFAULT_CHOICE[key])
        if kept[key] not in choices:
            raise ValueError("programBadField")
    link = str(entry.get("link") or "").strip()[:500]
    if link and (urlsplit(link).scheme not in {"http", "https"} or not urlsplit(link).netloc):
        raise ValueError("programBadLink")
    kept["link"] = link
    for where in LISTS:
        given = entry.get(where)
        kept[where] = clean_lines([row for row in HELPERS if row["group"] in USUAL] if given is None and where == "helpers" else given or [], where)
    kept["headers"] = clean_headers(entry.get("headers") or [])
    kept["user_agent"] = " ".join(str(entry.get("user_agent") or "").split())  # one line, however it was written
    if len(kept["user_agent"]) > 1000:
        raise RuleProblem("programTooLong", "user_agent", 0, "")
    one_line(kept["user_agent"], 1000)
    kept["machines"], kept["here"] = clean_machines(entry.get("machines") or []), bool(entry.get("here", True))
    if not kept["here"] and not kept["machines"]:
        raise ValueError("programNowhere")
    kept["addresses"] = clean_addresses(entry.get("addresses") or [])
    for key, (low, high, usual) in NUMBERS.items():
        value = entry.get(key, usual)
        try:
            value = round(float(value), 2) if key == "rate" else int(value)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("programBadNumber") from None
        if not low <= value <= high:
            raise ValueError("programBadNumber")
        kept[key] = value
    for key, limit in TEXTS.items():
        kept[key] = str(entry.get(key) or "").strip()[:limit]
    kept["hide_targets"] = bool(entry.get("hide_targets"))
    kept["proxy"] = str(entry.get("proxy") or "")
    if not PROXY.fullmatch(kept["proxy"]):
        raise ValueError("programBadField")
    return kept


def homes(folder) -> list[Path]:
    """The folder a chat works in and, when it is a linked git worktree (a chat on a branch of its
    own), the same place in the project the worktree was made from."""
    path = Path(folder).resolve()
    found = [path]
    for parent in (path, *path.parents):
        mark = parent / ".git"
        if mark.is_dir():
            break
        if mark.is_file():
            try:
                named = re.match(r"gitdir:\s*(.+)", mark.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                named = None
            inside = (parent / named.group(1).strip()).resolve() if named else None
            if inside is not None and inside.parent.name == "worktrees" and inside.parent.parent.name == ".git":
                found.append(inside.parent.parent.parent / path.relative_to(parent))
            break
    return found


def folded(path) -> tuple[str, ...]:
    return tuple(part.casefold() for part in Path(path).parts)


class Programs:
    def __init__(self, data):
        self.folder = Path(data) / "programs"
        self.path = self.folder / "programs.json"
        self.rows, self.problem = [], ""  # problem: why the file could not be read; everything is closed then
        self.troubles, self.scopes = {}, {}
        self.mistakes = {}  # the same troubles as the page shows them: {"key", "where", "line", "text"}
        self.load()

    # The file ----------------------------------------------------------------------------------
    def load(self):
        self.rows, self.problem, self.troubles, self.scopes, self.mistakes = [], "", {}, {}, {}
        if not self.path.exists():
            return
        try:
            rows = json.loads(self.path.read_text(encoding="utf-8"))["programs"]
            for row in rows:
                if not (isinstance(row["id"], str) and row["id"] and isinstance(row["folders"], list)
                        and all(isinstance(folder, str) for folder in row["folders"])):
                    raise ValueError("a program without its id or folders")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.problem = f"{type(exc).__name__}: {exc}"[:300]
            return
        for row in rows:
            row["enabled"], row["confirmed"] = row.get("enabled") is True, str(row.get("confirmed") or "")
            try:
                self.rows.append({**row, **clean(row)})
            except RuleProblem as exc:
                self.troubles[row["id"]] = f"{exc} ({exc.where}, line {exc.line + 1}): {exc.text}"
                self.mistakes[row["id"]] = {"key": str(exc), "where": exc.where, "line": exc.line + 1, "text": exc.text}
                self.rows.append(row)
            except ValueError as exc:
                self.troubles[row["id"]] = str(exc)
                self.rows.append(row)
        self.read_rules()

    def keep(self):
        atomic_json(self.path, {"version": 1, "programs": self.rows}, keep_previous=True)
        self.read_rules()

    def read_rules(self):
        """Every program's rules, read here and now: the relay's thread only looks them up, so it never
        goes by rules half changed or by ones it read before the change."""
        self.scopes = {row["id"]: Scope(*([line["rule"] for line in row[where]] for where in LISTS))
                       for row in self.rows if not self.trouble(row["id"])}

    def restore(self) -> list[dict]:
        """The copy from before the last change, in place of a file that cannot be read."""
        backup = self.path.with_suffix(".json.bak")
        if not backup.is_file():
            raise ValueError("programsNoCopy")
        if self.path.exists():
            shutil.copyfile(self.path, self.path.with_suffix(".json.damaged"))
        shutil.copyfile(backup, self.path)
        self.load()
        return self.rows

    # Programs ----------------------------------------------------------------------------------
    def get(self, identifier) -> dict | None:
        return next((row for row in self.rows if row["id"] == identifier), None)

    def save(self, entry: dict) -> dict:
        if self.problem:
            raise ValueError("programsUnreadable")
        previous = self.get(str(entry.get("id") or ""))
        if previous is None and len(self.rows) >= PROGRAMS:
            raise ValueError("programTooLong")
        kept = clean(entry)
        others = {folded(folder) for row in self.rows if row is not previous for folder in row["folders"]}
        if any(folded(folder) in others for folder in kept["folders"]):
            raise ValueError("programFolderTaken")
        kept = {"id": previous["id"] if previous else secrets.token_hex(6), "enabled": bool(previous and previous["enabled"]),
                "confirmed": previous["confirmed"] if previous else "", **kept, "updated": datetime.now(timezone.utc).isoformat()}
        if kept["enabled"] and not kept["targets"]:
            raise ValueError("programNoTargets")
        if previous:
            self.rows[self.rows.index(previous)] = kept
        else:
            self.rows.append(kept)
        self.troubles.pop(kept["id"], None)
        self.keep()
        return kept

    def remove(self, identifier):
        if self.problem:
            raise ValueError("programsUnreadable")
        self.rows = [row for row in self.rows if row["id"] != identifier]
        self.troubles.pop(identifier, None)
        self.keep()

    def switch(self, identifier, on: bool, confirmed=False) -> dict:
        """On only with something to test, and with the user's word that they may test it (asked once)."""
        row = self.get(identifier)
        if self.problem or row is None:
            raise ValueError("programsUnreadable" if self.problem else "programUnknown")
        if on:
            if identifier in self.troubles:
                raise ValueError(self.troubles[identifier].split(" ", 1)[0])
            if not row["targets"]:
                raise ValueError("programNoTargets")
            if not row["confirmed"]:
                if not confirmed:
                    raise ValueError("programConfirm")
                row["confirmed"] = datetime.now(timezone.utc).isoformat()
        row["enabled"] = bool(on)
        self.keep()
        return row

    # What holds where ---------------------------------------------------------------------------
    def of(self, folder) -> dict | None:
        """The program of a folder: the one tied to it, or to the nearest folder above it."""
        if not folder:
            return None
        best = None
        for home in homes(folder):
            here = folded(home)
            for row in self.rows:
                for bound in map(folded, row["folders"]):
                    if here[:len(bound)] == bound and (best is None or len(bound) > best[0]):
                        best = (len(bound), row)
        return best[1] if best else None

    def trouble(self, identifier) -> str:
        """Why a program lets nothing through whatever it names, "" when it is in order."""
        row = self.get(identifier)
        if row is None:
            return self.problem or "programUnknown"
        return self.troubles.get(identifier) or ("" if row["targets"] else "programNoTargets")

    def wrong(self, identifier) -> dict | None:
        """trouble() for the page, which says it in the reader's language."""
        trouble = self.trouble(identifier)
        return (self.mistakes.get(identifier) or {"key": trouble.split(" ", 1)[0]}) if trouble else None

    def beyond(self, identifier, part) -> str:
        """The first line or machine of a scheme's block's part (clean_part) that the program does not have."""
        row, scope = self.get(identifier), self.scope(identifier)
        if part is None or row is None or scope is None:
            return ""
        line = next((line for line in part["targets"] or [] if not scope.has(line)), "")
        return line or next((machine["name"] for machine in part["machines"] or []
                             if not any(same_machine(machine, mine) for mine in row["machines"])), "")

    def scope(self, identifier) -> Scope | None:
        return self.scopes.get(identifier)
