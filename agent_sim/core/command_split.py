"""How a command line falls into its parts, for the tools that run it and the checks that read it. It loads nothing: the
app's own process reads commands too, and has no use for the tools."""
from __future__ import annotations

import base64
from fnmatch import fnmatchcase
import os
import re
from typing import List, Optional

from agent_sim.core.debug import ignored


def split_top_level(cmd: str, split_pipes: bool = True) -> List[str]:
    parts: List[str] = []
    buf: List[str] = []
    quote: Optional[str] = None
    depth, i, n = 0, 0, len(cmd)
    while i < n:
        ch = cmd[i]
        if quote:
            buf.append(ch)
            if quote == "'" and ch == "'" and i + 1 < n and cmd[i + 1] == "'":
                buf.append(cmd[i + 1]); i += 2; continue
            if quote == '"' and ch == "`" and i + 1 < n:
                buf.append(cmd[i + 1]); i += 2; continue
            if ch == quote:
                quote = None
            i += 1; continue
        if ch in "'\"":
            quote = ch; buf.append(ch); i += 1; continue
        if ch == "`" and i + 1 < n:
            buf.append(ch); buf.append(cmd[i + 1]); i += 2; continue
        if ch in "([{":
            depth += 1; buf.append(ch); i += 1; continue
        if ch in ")]}":
            depth = max(0, depth - 1); buf.append(ch); i += 1; continue
        if depth == 0:
            if ch in ";\n":
                parts.append("".join(buf)); buf = []; i += 1; continue
            if ch in "&|" and i + 1 < n and cmd[i + 1] == ch:      # && / ||
                parts.append("".join(buf)); buf = []; i += 2; continue
            if split_pipes and ch in "&|":
                parts.append("".join(buf)); buf = []; i += 1; continue
        buf.append(ch); i += 1
    parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()]


def nested_payloads(cmd: str) -> List[str]:
    """What will really run: -enc, FromBase64String, -c '...', iex '...'."""
    out: List[str] = []

    def _b64(value: str) -> None:
        try:
            raw = base64.b64decode(value + "=" * (-len(value) % 4))
        except Exception as error:
            ignored("core/command_split.py", error)
            return
        for enc in ("utf-16-le", "utf-8"):
            try:
                out.append(raw.decode(enc))
                return
            except UnicodeDecodeError:
                continue

    for match in re.finditer(r"-(?:e|en|enc|encodedcommand)\s+([A-Za-z0-9+/=]{16,})", cmd, re.I):
        _b64(match.group(1))
    for match in re.finditer(r"FromBase64String\(\s*['\"]([A-Za-z0-9+/=]{16,})['\"]", cmd, re.I):
        _b64(match.group(1))
    for match in re.finditer(r"(?:-c|-command|/c|invoke-expression)\s+(['\"])(.+?)\1", cmd, re.I | re.S):
        out.append(match.group(2))
    return out


# What a rule about a command is held against ---------------------------------------------------------------------
# Words before the command proper, and programs that run the one named after them (their own keys may stand between).
_BEFORE = {"&", ".", "!", "then", "do", "else", "elif", "if", "while", "until", "call"}
_CARRIES = {"sudo", "doas", "env", "command", "builtin", "exec", "nohup", "nice", "ionice", "time", "timeout", "busybox", "xargs", "start", "start-process", "saps",
            "winpty", "setsid", "stdbuf", "watch", "caffeinate", "runas", "then", "parallel"}
_SHELLS = {"cmd", "powershell", "pwsh", "bash", "sh", "zsh", "dash", "ksh", "fish", "wsl", "iex", "invoke-expression", "eval", "icm", "invoke-command"}
# git's own keys that take a word after them, before what it is told to do.
_GIT_TAKES = {"-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env", "--attr-source", "--exec-path"}


def _words(text: str) -> List[List[str]]:
    """The simple commands of a line as their words, quotes off; split at ; | & new lines and brackets."""
    found: List[List[str]] = [[]]
    word, quote, at = None, "", 0
    while at < len(text):
        sign = text[at]
        if quote:
            if sign == quote:
                quote = ""
            else:
                word = (word or "") + sign
        elif sign in "'\"":
            quote, word = sign, word or ""
        elif sign in "`^":
            at += 1  # an escape: gi`t, g^it
            if at == len(text):
                break
            word = (word or "") + ("" if text[at] in "\r\n" else text[at])
        elif sign.isspace() or sign in ";|&(){}":
            if word is not None:
                found[-1].append(word)
                word = None
            if sign in ";|&(){}\r\n":
                found.append([])
        else:
            word = (word or "") + sign
        at += 1
    if word is not None:
        found[-1].append(word)
    return [one for one in found if one]


def program_name(word: str) -> str:
    """git of C:\\Git\\cmd\\git.exe; a name with a wildcard in it stays as it is."""
    name = re.split(r"[\\/]", word)[-1] or word
    return word if re.search(r"[*?\[]", word) else re.sub(r"(?i)\.(?:exe|cmd|bat|com|ps1)$", "", name) or word


def simple_commands(command: str, depth: int = 0) -> List[str]:
    """Every command a line runs, each said plainly: the program by its name alone, one space between the words, no
    quotes, git without its own keys, and what cmd /c, powershell -c or bash -c is given read the same way. For a
    rule that refuses or asks: it takes in more than what is written, so nothing is ever allowed by it."""
    out: List[str] = []
    text = str(command)[:100_000]
    if depth > 3:
        return out
    readings = [text]
    if "`" in text:
        readings.append(text.replace("`", ";"))  # `git push` in a shell of Unix
    if "\\" in text:
        readings.append(re.sub(r"\\(?=\S)", "", text))  # g\it
    readings += re.findall(r"\$\(([^()]*)\)", text)  # also inside double quotes
    for reading in dict.fromkeys(readings):
        for words in _words(reading)[:400]:
            out += _said(words, depth)
    for inner in nested_payloads(text):
        out += simple_commands(inner, depth + 1)
    return list(dict.fromkeys(out))


def _said(words: List[str], depth: int) -> List[str]:
    at = 0
    while at < len(words) and (words[at].lower() in _BEFORE or re.match(r"[A-Za-z_]\w*=", words[at]) or not words[at]):
        at += 1
    words = words[at:]
    if not words:
        return []
    name = program_name(words[0])
    low, rest = name.lower(), words[1:]
    if low == "git":
        while rest and rest[0].startswith("-") and len(rest) > 1:
            rest = rest[2:] if rest[0].lower() in _GIT_TAKES else rest[1:]
    out = [" ".join(" ".join([name, *rest]).split())]
    if low in _CARRIES:
        plain = [word for word in rest if not re.match(r"-[A-Za-z]+$|/[A-Za-z]+$", word)]
        for given in (rest, plain):
            for start in range(min(len(given), 12)):
                out += _said(given[start:], depth) if depth < 3 else []
                if low in ("start-process", "saps"):  # -ArgumentList 'push --force'
                    out += _said(" ".join(given[start:]).split(), depth) if depth < 3 else []
    elif low in _SHELLS and depth < 3:
        for start in range(min(len(rest), 12)):
            out += simple_commands(" ".join(rest[start:]), depth + 1)
    return out


_QUIET = {"cd", "chdir", "pushd", "popd", "set-location", "sl", "echo", "set", "export", "source", "sleep", "cls", "clear"}


def _doing(command: str, depth: int = 0) -> List[str]:
    """The commands of a line as a person would name them: what the shell or sudo in front is given, not itself."""
    out: List[str] = []
    for words in _words(command):
        said = _said(words, 9)  # at this depth itself alone
        if not said:
            continue
        name, *rest = said[0].split()
        low = name.lower()
        if depth < 3 and low in _SHELLS | _CARRIES:
            given = words[1:]
            while given and re.match(r"(?:[-/][A-Za-z]+\d*|\d+[smhd]?|[A-Za-z_]\w*=.*)$", given[0]):
                given = given[1:]
            inner = _doing(" ".join(given), depth + 1)
            out += inner or said
        else:
            out += said
    coded = nested_payloads(command) if re.search(r"(?i)-e\w*\s|base64", command) else []
    for inner in [*coded, *re.findall(r"\$\(([^()]*)\)", command)] if depth < 3 else ():
        out += _doing(inner, depth + 1)
    return out


# What an allow rule is held against -------------------------------------------------------------------------------
# Output sent nowhere, or errors beside it: the same command. nul is a file's name where it is not Windows' own.
_NOWHERE = re.compile(r"(?<!\S)[\d*&]?>{1,2}\s*(?:&\d|/dev/null|\$null" + ("|nul" if os.name == "nt" else "") + r")(?!\S)", re.I)


def allow_segments(command: str) -> Optional[List[str]]:
    """The commands of a line, each of which needs a rule that allows it. None: no rule allows such a line, for an expression, a
    substitution, a redirect into a file or a script block is never an implicit consent."""
    command = _NOWHERE.sub(" ", str(command))
    if re.search(r"[$`<>(){}]", command):
        return None
    return [part.strip() for part in re.split(r"[;|&\r\n]+", command) if part.strip()]


# Programs that change nothing whatever they are given, and those that check the project: any of it is the same permission.
_ANY_WORDS = {"cd", "ls", "dir", "pwd", "cat", "type", "head", "tail", "wc", "grep", "findstr", "echo", "date", "which", "where", "tree", "stat", "du", "df", "ps", "whoami", "uname",
              "get-childitem", "gci", "get-content", "gc", "select-string", "measure-object", "select-object",
              "pytest", "ruff", "mypy", "flake8", "pylint", "black", "eslint", "tsc", "jest", "vitest", "prettier"}
# Those that take away, stop, or speak to another computer; and what the others may be told to do of that kind.
_WORD_FOR_WORD = {"rm", "rmdir", "rd", "del", "erase", "ri", "remove-item", "unlink", "shred", "truncate", "dd", "mkfs", "format", "diskpart", "reg", "mv", "move", "move-item",
                  "chmod", "chown", "icacls", "takeown", "kill", "pkill", "killall", "taskkill", "stop-process", "shutdown", "reboot", "systemctl", "service", "crontab", "schtasks",
                  "find", "curl", "wget", "ssh", "scp", "sftp", "rsync", "ftp", "nc", "ncat", "telnet", "invoke-webrequest", "iwr", "invoke-restmethod", "irm"}
_ACTS = {"push", "publish", "deploy", "delete", "destroy", "reset", "clean", "apply", "rm", "remove", "prune", "install", "uninstall", "i", "exec", "login", "config", "restore",
         "checkout", "switch", "rebase", "filter-branch", "down", "terminate", "kill", "stop"}
_RUNS_A_FILE = {"python", "py", "node", "deno", "bun", "ruby", "perl", "php", "rscript"}
_NAMED_THIRD = {"run", "compose", "-m"}  # npm run build, docker compose up, python -m pytest


def allow_patterns(command: str) -> List[str]:
    """What "Allow such until the end of the chat" on a card allows, as patterns for rules about commands: the program of each command in the
    line and what it is told to do, with anything after that ("python scripts/recount.py *"). One that runs whatever it is given (python -c,
    sudo, a shell), takes away or speaks to another computer is allowed as it stands, word for word. []: no rule can hold for this line."""
    return list(_patterns(command))


def lasting_patterns(command: str) -> List[str]:
    """What "Always" on a card allows: the same patterns. []: for good nothing is allowed that takes away, speaks to another computer or runs
    whatever it is given, not even word for word."""
    found = _patterns(command)
    return [] if any(found.values()) else list(found)


def _patterns(command: str) -> dict[str, bool]:
    """{pattern: whether it asks for care}"""
    found: dict[str, bool] = {}
    for said in allow_segments(command) or []:
        if said.count('"') % 2 or said.count("'") % 2:
            return {}  # split inside of a quoted word
        words = said.split()
        name, second = re.sub(r"^(python|pypy)[\d.]+$", "python", program_name(words[0]).lower()), words[1] if len(words) > 1 else ""
        size = 3 if second.lower() in _NAMED_THIRD and len(words) > 2 else 2
        care = bool(name in _SHELLS | _CARRIES | _WORD_FOR_WORD or "=" in words[0] or second.lower() in _ACTS
                    or re.match(r"-|/[A-Za-z?]{1,2}$", second) and not (second == "-m" and name in _RUNS_A_FILE) or size == 3 and words[2].startswith("-"))
        whole = care or re.search(r"[\"'*?\[]", " ".join(words[:size])) or len(words) == 1
        if name in _ANY_WORDS and not re.search(r"[\"'*?\[=]", words[0]):
            pattern, care = words[0] + " *", False
        elif whole:
            pattern = re.sub(r"([*?\[])", r"[\1]", said)
        else:
            pattern = " ".join(words[:size]) + " *"
        if len(pattern) > 280:
            return {}
        found[pattern] = found.get(pattern, False) or care
    return found


def deny_prefixes(command: str) -> List[str]:
    """What "Deny always" on a card offers to refuse from now on: the first two words of each command the line runs,
    said plainly. A rule run_command(<one of them>*) holds for this very line."""
    text = " ".join(str(command)[:20_000].replace("\n", ";").split())
    found = []
    for said in [*_doing(text), *simple_commands(text)]:
        prefix = " ".join(said.split()[:2])[:270].rstrip().replace("[", "?")  # a bracket in a rule is a choice of letters
        if prefix and prefix not in found:
            found.append(prefix)
    held = [one for one in found if any(fnmatchcase(said.casefold(), one.casefold() + "*") for said in simple_commands(text))]
    wanted = len(dict.fromkeys(_doing(text)))
    first = held[:max(1, wanted)]
    return ([one for one in first if one.split()[0].lower() not in _QUIET] or first or [text[:270].rstrip().replace("[", "?") or "*"])[:4]
