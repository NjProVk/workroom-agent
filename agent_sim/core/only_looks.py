"""Which commands only look. They may run without a question when the user says so: "All commands that only look" on a card and in
Settings -> Permissions, kept as the rule run_command(<only looks>).

Whatever is not known to change nothing is asked about: a program that is not listed here, an unknown word after git, a key that writes a
file or runs another program, a redirect, a path out of the project, a quote in the middle of a word."""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Any, Iterable, List, Optional

from .command_split import allow_segments

RULE = "run_command(<only looks>)"
WINDOWS = os.name == "nt"

WORD = re.compile(r"""(-{1,2}[\w-]+[=:])?(?:"([^"]*)"|'([^']*)')|[^\s"']+""")
# A dash or a quote that a shell takes for its own though it is another sign, a sign that is not written, a variable of cmd.
# \uff02 is made a real quote on the way to an older program of Windows.
ODD = re.compile("[\\uff02\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\x7f-\\xa0\\u1680\\u2000-\\u200f\\u2010-\\u201f\\u2028-\\u202f\\u205f-\\u206f\\u2212\\u3000\\ufeff]|%\\w+%")

GOES = {"cd", "chdir", "sl", "set-location"}
MOVES = GOES | {"pushd", "popd", "push-location", "pop-location"}
# They read what comes to them, and what they are told of; any key is harmless.
FILTERS = {"head", "tail", "wc", "cut", "nl", "tac", "rev", "column", "true"}
SEARCHES = {"grep", "egrep", "fgrep"}
READERS = {"ls", "dir", "pwd", "cat", "type", "stat", "du", "df", "which", "where", "whoami", "uname", "basename", "dirname", "realpath", "readlink", "test",
           "cksum", "md5sum", "sha1sum", "sha256sum", "sha512sum", "diff", "cmp", "comm"}
CMDLETS = {"get-childitem", "gci", "get-content", "gc", "get-item", "gi", "get-location", "gl", "test-path", "resolve-path", "rvpa", "split-path", "get-filehash", "format-hex", "get-command", "gcm"}
SHAPES = {"measure-object", "measure", "select-object", "select", "sort-object", "where-object", "format-table", "ft", "format-list", "fl", "format-wide", "fw", "out-string", "out-host",
          "convertfrom-json", "convertto-json", "select-string", "sls", "get-date"}

FIND = set("name iname path ipath wholename type maxdepth mindepth size mtime mmin atime amin ctime cmin newer not o or a and empty print print0 prune regex iregex regextype perm user group "
           "printf ls xdev mount depth quit true false samefile links inum readable writable executable daystart noleaf L H P".split())
FIND_WORDS = {"-name", "-iname", "-path", "-ipath", "-wholename", "-regex", "-iregex", "-printf"}  # a pattern follows, not a file

GIT = {"status", "diff", "log", "show", "blame", "annotate", "shortlog", "ls-files", "ls-tree", "rev-parse", "rev-list", "describe", "name-rev", "merge-base", "cat-file", "grep", "whatchanged",
       "show-ref", "for-each-ref", "diff-tree", "diff-index", "diff-files", "count-objects", "check-ignore", "range-diff", "cherry", "version", "branch", "tag", "remote", "stash", "reflog", "worktree",
       "submodule"}
# Those of the words above that do more than look; what may stand after them for them to look alone.
GIT_ONLY = {"stash": {"list", "show"}, "worktree": {"list"}, "submodule": {"status"}, "remote": {"get-url"}, "reflog": {"show"}}
GIT_LISTS = {"branch": re.compile(r"-(?:[arv]+|-(?:all|remotes|verbose|show-current|column|no-column|color|no-color|sort=\S+|format=.+|ignore-case|no-abbrev|abbrev(?:=\d+)?))|" + (
                 lists := r"--(?:list|contains|no-contains|merged|no-merged|points-at)(?:=\S+)?")),  # "branch -l x" makes a branch in an older git
             "tag": re.compile(r"-(?:l|n\d*|-(?:column|no-column|color|no-color|sort=\S+|format=.+|ignore-case))|" + lists)}
LISTS = re.compile("-l|" + lists)
GIT_O = {"--oneline", "--ours", "--others", "--or", "--only-matching", "--objects", "--object-only"}  # any other long key that begins so may be --output, cut short

# Settings of a repository that name programs git starts while it looks. The user's own (global) ones are the user's word.
RUNS = re.compile(r"core\.(?:fsmonitor|sshcommand|gitproxy|askpass|alternaterefscommand)|diff\.(?:.+\.)?(?:external|command|textconv)|filter\..+\.(?:clean|smudge|process)"
                  r"|gpg\.(?:.+\.)?(?:program|defaultkeycommand)|hook\..+|remote\..+\.(?:vcs|uploadpack)|protocol\..+", re.I | re.S)
NO_PROGRAM = re.compile(r"|true|false|yes|no|on|off|[01]|git-lfs [\w% .-]+", re.I)

SORT = re.compile(r"-(?:[bdfgiMhnRrVuzcC]+|k?[\d.,]+[bdfgiMhnRrV]*|k|t.?|-(?:reverse|numeric-sort|general-numeric-sort|human-numeric-sort|version-sort|unique|ignore-case|ignore-leading-blanks|stable"
                  r"|key=[\w.,]+|field-separator=.)|(?:Descending|Unique|Property|CaseSensitive|Stable|Top|Bottom))", re.S)
UNIQ = re.compile(r"-(?:[cdDuiz]+|[fsw]\d*|\d+|-(?:count|repeated|unique|ignore-case|zero-terminated|(?:skip-fields|skip-chars|check-chars)=\d+))")
DATE = re.compile(r"\+.*|-(?:u|R|I\w*|-(?:utc|universal|iso-8601(?:=\w+)?|rfc-\d+(?:=\w+)?|date=.+)|(?:u?format))", re.I | re.S)
SED = re.compile(r"\d+(?:,\+?\d+)?p")
FILE = re.compile(r"-(?:[bikLNhsz]+|-(?:brief|mime|mime-type|mime-encoding|dereference))")
FINDSTR = re.compile(r"/(?:[bdefilmnoprsvx]{1,12}|c:.*|off(?:line)?)", re.I | re.S)
TREE = re.compile(r"-(?:[adfilpsughDFNqxJXC]+|[LIP]|-(?:dirsfirst|noreport|gitignore|prune|du|si|matchdirs|ignore-case|filelimit=\d+))|/[afAF]")
# Not yarn, pnpm, cargo, rustc, dotnet, mvn, gradle and pytest: a file of the project (.yarnrc.yml, rust-toolchain.toml, global.json) says which program answers there.
VERSION = {"--version": None, "-version": {"java", "javac"}, "version": {"go"}, "-V": {"python", "python3", "py", "ruby", "tsc"}, "-v": {"node", "npm", "tsc", "ruby", "php", "perl"}}
PROGRAMS = {"python", "python3", "py", "node", "npm", "npx", "bun", "deno", "go", "java", "javac", "gcc", "g++", "clang", "cmake", "make", "git", "php", "ruby", "perl", "tsc", "docker", "pip", "uv",
            "ruff", "mypy", "gh", "rg", "bash", "pwsh"}


def words_of(said: str) -> Optional[List[str]]:
    """The words of one command, without the quotes round them. None: a quote stands somewhere else, and shells read such a word each in its own way."""
    found, at, end = [], 0, len(said)
    while at < end:
        if said[at].isspace():
            at += 1
            continue
        match = WORD.match(said, at)
        if match is None or match.end() < end and not said[match.end()].isspace():
            return None
        found.append((match[1] or "") + (match[2] if match[2] is not None else match[3]) if match[2] is not None or match[3] is not None else match[0])
        at = match.end()
    return found


def runs_nothing(folder: Path) -> bool:
    """Whether git, looking from this folder, starts no other program. To git any folder with the right plain files in it (HEAD, config) is a
    repository, and the settings of a repository name programs that "git status" and "git diff" run; so does a hook of "git status"."""
    place = Path(os.path.realpath(folder))
    for top in (place, *place.parents):
        if (top / ".git").is_file() or (top / ".git" / "HEAD").exists():
            break
        if (top / "HEAD").exists():
            return False
    else:
        return True  # no repository at all
    def git(*said): return subprocess.run(["git", *said], cwd=place, capture_output=True, timeout=10, stdin=subprocess.DEVNULL,  # noqa: E306
                                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.decode("utf-8", "replace")
    try:
        rows = git("config", "--list", "--show-scope", "-z").split("\0")
        found = list(zip(rows[::2], rows[1::2]))
        if not found:  # a git before 2.26 does not say whose they are
            found = [("local", row) for row in git("config", "--list", "-z").split("\0") if row]
        hooks = [os.path.join(git("rev-parse", "--git-common-dir").strip() or ".git", "hooks")]
    except (OSError, subprocess.SubprocessError):
        return False
    for scope, row in found:
        name, _, value = row.partition("\n")
        if scope in ("local", "worktree") and RUNS.fullmatch(name) and not NO_PROGRAM.fullmatch(value):
            return False
        if name == "core.hookspath":
            hooks.append(os.path.join(top, os.path.expanduser(value)))
    return bool(found) and not any(Path(place, one, "post-index-change" + tail).exists() for one in hooks for tail in ("", ".exe"))


class Looking:
    """One line of commands, read from left to right, and whether what it names is in the project."""

    def __init__(self, folder: Path, roots: Iterable[Path]):
        # Where the line may stand now. A cd adds a place and takes none away: it may fail, be skipped after &&, or go only for its own part of
        # a pipe. []: a command before may have gone anywhere.
        self.folders: List[Path] = [folder]
        self.roots = [Path(os.path.realpath(root)) for root in roots]

    def inside(self, word: str, revision: bool = False) -> bool:
        """Whether this word, as a path from here, stays in the project. A word that is no path does."""
        if not word or word == "--":
            return True
        if not self.folders or word.startswith("~") or "::" in word or re.match(r"[\\/]{2}", word) or not WINDOWS and "\\" in word:
            return False
        for piece in word.split(","):
            absolute = WINDOWS and re.fullmatch(r"[A-Za-z]:[\\/][^:]*", piece)
            if revision and ":" in piece and not absolute:  # git: a commit, or lines, and a file
                piece = piece.split(":", 1)[1]
            if WINDOWS and re.search("[\uff0e\uff0f\uff1a\uff3c\xa5\u20a9]", piece):
                return False  # . / : \\ to an older program, which is given the nearest sign it knows
            if ":" in piece and not absolute and (WINDOWS or re.match(r"[A-Za-z][\w+.-]*:", piece)):
                return False  # env:PATH, HKLM:\Software, c:file, http://...
            if re.match(r"[\\/]{2}", piece):
                return False
            if piece:
                # Up to the first sign that stands for any name: what it finds there is in that folder, unless it may mean ".." (.?/x).
                steps = re.split(r"[\\/]" if WINDOWS else "/", piece)
                wild = next((n for n, step in enumerate(steps) if re.search(r"[*?\[]", step)), len(steps))
                if any(step == ".." or re.match(r"\[|\.[.*?\[]", step) for step in steps[wild:]):
                    return False
                named = "/".join(steps[:wild]) + ("/" if wild == 1 and not steps[0] else "")
                if not all(self.holds(os.path.join(folder, named)) for folder in self.folders):
                    return False
        return True

    def holds(self, path: str) -> bool:
        target = Path(os.path.realpath(path))
        return any(target == root or target.is_relative_to(root) for root in self.roots)

    def key(self, word: str) -> bool:
        """A key: what is written together with it (-f../x, --file=../x, -Path:../x) is a path too."""
        rest = re.sub(r"^-{1,2}[A-Za-z0-9-]*[=:]?", "", word)
        return not re.search(r"^~|[\\/:]|\.\.", rest) or self.inside(rest)

    def plain(self, words: List[str], keys=None, pattern: bool = False) -> bool:
        """Every key is one of these (any, where there are none), every other word is in the project. pattern: the first word that is no key is
        what is looked for."""
        before = ""
        for word in words:
            if word.startswith("-") and len(word) > 1:
                if keys is not None and not keys.fullmatch(word) or not self.key(word):
                    return False
            elif pattern and not (before.startswith("--") and "=" not in before):  # "--base-directory /x": that is what the key takes
                pattern = False
            elif not self.inside(word):
                return False
            before = word
        return True

    def takes(self, said: str) -> bool:
        """One command of the line; it moves the folder when the command does."""
        words = words_of(said)
        if not words or ODD.search(said):
            return self.lost()
        name = words[0]
        if WINDOWS:
            name = re.sub(r"\.(?:exe|cmd)$", "", name.lower())
        rest = words[1:]
        if name in MOVES:
            if name not in GOES or len(rest) != 1 or rest[0].startswith("-") or not self.inside(rest[0]) or re.search(r"[*?\[]", rest[0]):
                return self.lost()
            self.folders += [Path(os.path.join(folder, rest[0])) for folder in self.folders]
            return len(self.folders) < 64 or self.lost()
        if not re.fullmatch(r"[\w+.-]+", name) or self.another(name) or not self.known(name, rest):
            return self.lost()
        return True

    def lost(self) -> bool:
        """This command is not one that only looks: another rule may allow it, and nobody knows where it leaves the line."""
        self.folders = []
        return False

    def another(self, name: str) -> bool:
        """A program that lies in the folder under the name of a usual one."""
        return name not in FILTERS | READERS and any((folder / (name + tail)).is_file() for folder in self.folders for tail in ("", ".exe", ".cmd", ".bat", ".com", ".ps1"))

    def known(self, name: str, rest: List[str]) -> bool:
        if len(rest) == 1 and rest[0] in VERSION and name in (VERSION[rest[0]] or PROGRAMS):
            return True
        if name in FILTERS:
            return self.plain(rest)
        if name in SEARCHES:
            return self.searches(rest)
        if name in READERS | CMDLETS:
            return bool(self.folders or name == "cat" and not rest) and self.plain(rest)
        if name in SHAPES:
            return self.shapes(rest)
        special = getattr(self, "by_" + name, None)
        return special is not None and special(rest)

    def searches(self, rest: List[str]) -> bool:
        """What is looked for may be anything (/api/users): it is the first word that is no key, unless a key names it."""
        named = any(re.match(r"-[A-Za-z]*[ef]|--(?!exclude|extended|fixed|files-with)[ef]|--re(?!cursive|place|d$)|--files$|--type-list", word) for word in rest)
        return bool(self.folders or not any(re.match(r"-[A-Za-z]*[rRd]|--(?:rec|deref|dir)", word) for word in rest)) and self.plain(rest, pattern=not named)

    def by_echo(self, rest):
        return not any(re.search(r"^~|[*?\[]", word) for word in rest)

    def shapes(self, rest: List[str]) -> bool:
        keep = [word for at, word in enumerate(rest) if not at or rest[at - 1].lower() not in ("-pattern", "-property", "-format", "-uformat")]
        return self.plain(keep, pattern="-pattern" not in map(str.lower, rest))

    def by_rg(self, rest):
        return bool(self.folders) and not any(re.match(r"--(?:pre(?!tty)|host|search-z)|-[A-Za-z]*z", word) for word in rest) and self.searches(rest)

    def by_fd(self, rest):
        return bool(self.folders) and not any(re.match(r"--ex(?!clude|tension)|-[A-Za-z]*[xX]", word) for word in rest) and self.plain(rest, pattern=True)

    def by_sort(self, rest):
        return self.plain(rest, SORT)

    def by_uniq(self, rest):
        return self.plain(rest, UNIQ) and sum(not word.startswith("-") for word in rest) < 2  # a second one is written into

    def by_date(self, rest):
        return all(DATE.fullmatch(word) or at and re.fullmatch(r"-u?format", rest[at - 1], re.I) for at, word in enumerate(rest))

    def by_hostname(self, rest):
        return not rest

    def by_file(self, rest):
        return self.plain(rest, FILE)

    def by_tree(self, rest):
        return bool(self.folders) and all(re.fullmatch(r"/[afAF]", word) for word in rest if WINDOWS and word.startswith("/")) and self.plain([word for word in rest if not (WINDOWS and word.startswith("/"))], TREE)

    def by_findstr(self, rest):
        keys = [word for word in rest if word.startswith("/")]
        return WINDOWS and bool(self.folders) and all(map(FINDSTR.fullmatch, keys)) and self.plain([word for word in rest if not word.startswith("/")], pattern=not any(word.lower().startswith("/c:") for word in keys))

    def by_sed(self, rest):
        """A few lines of a file by their numbers, as they are most often read, and nothing else."""
        return len(rest) > 1 and rest[0] == "-n" and SED.fullmatch(rest[1]) is not None and all(not word.startswith("-") and self.inside(word) for word in rest[2:])

    def by_find(self, rest):
        at = next((n for n, word in enumerate(rest) if word.startswith(("-", "!")) and word not in ("-L", "-H", "-P")), len(rest))
        if not self.folders or not all(word.startswith("-") or self.inside(word) for word in rest[:at]):
            return False
        previous = ""
        for word in rest[at:]:
            if previous in FIND_WORDS:
                previous = ""
                continue
            if word.startswith("-") and not re.fullmatch(r"-(?:\d+|newer[aBcm][aBcmt])", word) and word[1:] not in FIND or not word.startswith("-") and word != "!" and not self.inside(word):
                return False
            previous = word
        return True

    def by_git(self, rest):
        if not self.folders:
            return False
        came = self.folders
        try:
            while rest and rest[0].startswith("-"):
                if rest[0] == "-C" and len(rest) > 1 and self.inside(rest[1]):
                    self.folders, rest = [Path(os.path.join(folder, rest[1])) for folder in self.folders], rest[2:]
                elif rest[0] in ("--no-pager", "-P", "--no-optional-locks", "--literal-pathspecs"):
                    rest = rest[1:]
                else:
                    return False
            if not rest or rest[0] not in GIT:
                return False
            does, rest = rest[0], rest[1:]
            told = [word for word in rest if not word.startswith("-")]
            if does in GIT_ONLY and (told[:1] or [None])[0] not in GIT_ONLY[does] and not (does in ("remote", "reflog") and not told):
                return False
            if does in GIT_LISTS and (not all(GIT_LISTS[does].fullmatch(word) for word in rest if word.startswith("-")) or told and not any(LISTS.fullmatch(word) for word in rest)):
                return False
            looked_for = does == "grep" and not any(re.match(r"-[A-Za-z]*[ef]|--(?:and|or|not)$", word) for word in rest)
            for word in rest:
                if word.startswith("-") and len(word) > 1:
                    if word.startswith("--o") and word not in GIT_O or re.match(r"--(?:ext|textc|filt|exec|upload|no-index-)|-[A-Za-z]*O", word) or not self.key(word):
                        return False
                elif looked_for:
                    looked_for = False
                elif not self.inside(word, revision=True):
                    return False
            return all(map(runs_nothing, self.folders))
        finally:
            self.folders = came


def parts(arguments: dict[str, Any], folder: Path, roots: Iterable[Path]) -> List[bool]:
    """For each command of the line whether it only looks; [] for a line of which nothing can be said."""
    command = str(arguments.get("cmd_command", arguments.get("command", "")))
    if arguments.get("env") or arguments.get("background") or arguments.get("run_in_background") or arguments.get("wait_for") or len(command) > 4000:
        return []
    said = allow_segments(command)
    if not said:
        return []
    looking = Looking(Path(folder), roots)
    where = str(arguments.get("cwd") or "").strip()
    if where:
        if not looking.inside(where):
            return []
        looking.folders = [Path(os.path.join(folder, where))]
    return [looking.takes(one) for one in said]


def only_looks(arguments: dict[str, Any], folder: Path, roots: Iterable[Path]) -> bool:
    found = parts(arguments, folder, roots)
    return bool(found) and all(found)
