"""Folders of other computers in a command: \\\\server\\share, //server/share, file://server/share, \\\\?\\UNC\\server\\...,
and a drive letter that stands for one.

Windows opens such a path like any file. So a plain copy sends, with no address for program_calls.py to find and
nothing for the app's relay to hold; and a path made of a secret tells it to the server. On Linux and macOS
//x/y is a plain path: nothing is found there.

This reads a line of shell and errs towards finding. What only looks like such a path in everyday commands is
stepped over: a pattern ('\\\\src\\\\'), a drive (C:\\\\x), an address (https://), a text that is only kept."""
from __future__ import annotations

import os
import platform
import re

from sim_gui.engine.program_calls import without_texts

# Where one may begin: two slashes of any kind, \??\, or file://; not inside a word or after a folder's name, but
# right after a short option (-o\\server\x).
START = re.compile(r"(?i)\bfile:(?://|/{4,})(?=[^\\/])|(?:(?<![\w\\/.)}\]~])|(?<=[\s'\"]-\w))(?:[\\/]{2,}|\\\?\?\\)(?=[^\\/\s])")
REST = re.compile(r"[^\s'\"`|<>*]*")
OPTION = re.compile(r"(?:^|[\s'\"(,;])[-/][\w-]+:$|::$")  # -Destination:\\x, /LOG:\\x, FileSystem::\\x
HOST = re.compile(r"(?![.@])(?:[\w.@~-]|\$\([^()]*\)|\$\{?[\w:]+\}?|%\w+%|\{\w*\})+")
REDIRECTORS = {"mup", "lanmanredirector", "webdavredirector"}
HERE = {"localhost", "::1", "0.0.0.0", "wsl$", "wsl.localhost", "%computername%", "$env:computername", "$(hostname)"}
DRIVE = re.compile(r"(?:^|(?<=[\s'\"=(,:<>@]))([A-Za-z]):(?!//)")
PLACEHOLDER = re.compile(r"\[\[SECRET[^\]]*\]\]")

# Patterns: the first quoted word of a search, and what -match and its kin are given.
SEARCHERS = frozenset("grep egrep fgrep rg ag ack findstr select-string sls".split())
COMPARED = re.compile(r"""(?i)(\s-(?:[ic]?(?:not)?(?:match|split|replace)|pattern)\s+)(?:'[^']*'|"[^"$`]*")""")
SEARCHED = re.compile(rf"""(?i)((?:^|[\s;&|(])(?:{'|'.join(SEARCHERS)})(?:\.exe)?(?:\s+[-/][\w-]+(?::\S+)?)*)\s+(?:'[^']*'|"[^"$`]*")""")
FILES_NEXT = re.compile(r"(?i)-(?:path|literalpath|pspath|f|file)$")


def windows() -> bool:
    return os.name == "nt"


def mapped(letter) -> str:
    """The other computer's folder a drive letter stands for ("Z:" when Windows does not say which); "" for a disk
    of this computer. Asks Windows alone, not that computer."""
    if os.name != "nt":
        return ""
    import ctypes
    if ctypes.windll.kernel32.GetDriveTypeW(f"{letter}:\\") != 4:  # DRIVE_REMOTE
        return ""
    name, size = ctypes.create_unicode_buffer(1024), ctypes.c_ulong(1024)
    return name.value if ctypes.windll.mpr.WNetGetConnectionW(f"{letter}:", name, ctypes.byref(size)) == 0 else f"{letter.upper()}:"


def host_of(folder) -> str:
    return folder.lstrip("\\").split("\\")[0].split("@")[0].casefold()


def is_here(host) -> bool:
    name = host.split("@")[0].casefold().rstrip(".")
    return name in HERE or name == platform.node().casefold() or bool(re.fullmatch(r"127(?:\.\d{1,3}){3}", name))


def shares(text, code=False) -> list[str]:
    """The folders of other computers a text names by their paths, each as \\\\server\\share. code: a program's own
    text, where //x/y is an address or a comment, and '\\\\x\\\\y' is how \\x\\y is written."""
    found, text = [], PLACEHOLDER.sub("SECRET", str(text))
    for match in START.finditer(text) if windows() else ():
        sign, before = match[0], text[max(0, match.start() - 60):match.start()]
        if before.endswith(":") and not OPTION.search(before) or code and "\\" not in sign:
            continue
        rest = REST.match(text, match.end())[0]
        if code and "?" not in sign and len(sign) <= len((re.search(r"[\\/]+", rest) or [""])[0]):
            continue
        parts = [part for part in re.split(r"[\\/]+", rest) if part]
        if "?" in sign or parts and parts[0] in {"?", ".", "??"}:  # \\?\UNC\server, \\.\pipe\x, \\?\C:\x
            parts = parts[0 if "?" in sign else 1:]
            names = [part.casefold() for part in parts]
            at = next((index for index, name in enumerate(names) if name in REDIRECTORS), None)
            if names[:1] != ["unc"] and at is None:
                continue
            parts = [part for part in parts[1 if at is None else at + 1:] if part[0] != ";" and part.casefold() not in REDIRECTORS]
        host = parts[0].rstrip(",;") if parts else ""
        host = host.rstrip(")") if "(" not in host else host
        if not HOST.fullmatch(host) or not re.search(r"\w", host) or is_here(host):
            continue
        if len(parts) == 1 and "." not in host and ("\\" not in sign or len(host) < 3):
            continue  # cmd //c, '\\n'
        if len(parts) > 1 and "\\" not in sign and (len(host) == 1 or ":" in re.sub(r"\$\w+:", "", parts[1])):
            continue  # docker -v //c/Users, //registry.example/:_authToken, //src/app:all
        found.append("\\\\" + host + ("\\" + parts[1].rstrip("),;") if len(parts) > 1 else ""))
    return list(dict.fromkeys(found))


def named(text) -> list[str]:
    """shares(), and those a drive letter stands for."""
    if not windows():
        return []
    drives = [folder for letter in dict.fromkeys(map(str.upper, DRIVE.findall(str(text)))) if (folder := mapped(letter)) and not is_here(host_of(folder))]
    return list(dict.fromkeys([*shares(text), *drives]))


def foreign(command, home="") -> list[str]:
    """The folders of other computers a command names; the server the project itself (home) lies on is not another."""
    if not windows():
        return []
    text, code = without_texts(str(command))
    text = COMPARED.sub(r"\1", SEARCHED.sub(lambda match: match[0] if FILES_NEXT.search(match[1]) else match[1] + " ", text))
    own = {host_of(folder) for folder in named(str(home))}
    return [folder for folder in named("\n".join([text, *(piece for piece, _suffix in code)])) if host_of(folder) not in own]


def near(folder, word) -> bool:
    """Whether a path may be looked at: asking Windows about another computer's file tells its name to that
    computer and offers it the user's login."""
    return {host_of(row) for row in shares(word)} <= {host_of(row) for row in shares(str(folder))}


def unclear(word) -> bool:
    """Whether a word of a request may name such a folder: @//server/x, -T\\\\server\\x, %output{//server/x}, Z:\\x."""
    if not windows() or re.match(r"(?i)https?://", word):
        return False
    return bool(re.search(r"(?<![:\w])[\\/]{2}|\\\?\?\\", word) or word.startswith("-") and re.search(r"(?<!:)[\\/]{2}", word)
                or any(map(mapped, re.findall(r"(?:^-[A-Za-z]|^|(?<=[^A-Za-z0-9]))([A-Za-z]):(?!//)", word))))
