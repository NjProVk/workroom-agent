"""Whether a command line reaches a closed file (sim_gui/services/locks.py), before it runs.

The command is read the way a shell would, roughly and for every shell at once: quotes, carets and
glued pieces (.e""nv, '.e'+'nv', a=.en; ${a}v) are put together, patterns are held against the closed
files there are, commands that take a folder whole (grep -r, tar, cp -r) against what the folder holds,
and code given on the line (python -c, -EncodedCommand, bash -c) is looked at as well.

A command can always be written so that this does not see it, and a program can read any file it likes.
That is why the last word is not here but where the text leaves for the model (lock_exit.py); a refusal
here only tells the agent early, and keeps closed files from being copied, moved or sent away.
"""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re

from sim_gui.services.locks import covered, elsewhere, fold, foreign, is_folder, plain, real, there

# Commands that say a file is there, how large it is, or name it without opening it.
LOOKING = {"ls", "dir", "gci", "get-childitem", "stat", "test", "[", "[[", "test-path", "get-item", "gi", "realpath", "readlink", "basename",
           "dirname", "resolve-path", "join-path", "split-path", "cd", "pushd", "popd", "set-location", "sl", "pwd", "echo", "write-host",
           "write-output", "printf", "true", "exit", "mkdir", "md", "tree", "get-acl", "whoami", "which", "where", "get-command"}
# What may stand after one of them in a pipe and still open nothing.
SIFTING = {"grep", "egrep", "head", "tail", "sort", "wc", "uniq", "measure-object", "measure", "select-object", "select", "where-object", "?",
           "format-table", "ft", "format-list", "fl", "sort-object", "out-string", "out-null", "tr", "cut", "column", "findstr", "find"}
GIT_LOOKING = {"status", "ls-files", "check-ignore", "check-attr", "rev-parse", "branch", "remote", "config", "ls-tree", "fetch", "pull"}
# Commands that read, copy or send a folder whole; the others are only asked about the files they name.
WHOLE = {"cp", "copy", "copy-item", "cpi", "mv", "move", "move-item", "mi", "ren", "rename", "rename-item", "rni", "xcopy", "robocopy",
         "rsync", "scp", "sftp", "tar", "bsdtar", "zip", "7z", "7za", "7zz", "rar", "compress-archive", "ln", "mklink", "junction", "subst",
         "mount", "docker", "podman", "nerdctl", "rg", "ag", "ack", "ugrep", "select-string", "sls", "diff", "makecab", "cpio", "dar", "zstd",
         "restic", "borg", "rclone", "aws", "gsutil", "az", "kubectl", "http-server", "serve", "ditto", "wsl"}
RECURSIVE = {"grep": r"(?:^|\s)-\w*[rR]|--(?:dereference-)?recursive|--include", "egrep": r"(?:^|\s)-\w*[rR]|--recursive",
             "fgrep": r"(?:^|\s)-\w*[rR]", "findstr": r"(?i)(?:^|\s)/\w*s", "find": r"-exec|-ok|-delete|xargs|-fprint",
             "get-childitem": r"(?i)-r", "gci": r"(?i)-r", "ls": r"(?i)-r\w", "dir": r"(?i)-r|/s"}
FROM_HERE = {"rg", "ag", "ack", "ugrep", "http-server", "serve"}  # no folder named: the current one
OPENING = re.compile(r"(?i)\b(?:cat|gc|get-content|type|xargs|foreach-object|foreach|%|copy-item|sls|select-string|readall\w*|"
                     r"open|read\w*|slurp|file_get_contents|fopen|io\.\w+)\b|<|%\s*\{")
WALKING = re.compile(r"(?i)\b(?:listdir|scandir|walk|iterdir|r?glob|readdir\w*|opendir|dir\.entries|get-childitem|gci|enumeratefiles|getfiles|"
                     r"find\.find|filepath\.walk)\b|os\.walk|\bls\b|\bfind\b|\bdir\b")
CODE = re.compile(r"(?i)(?:^|[\s;&|(/\\])(?:python[\d.]*|py|node|deno|bun|ruby|perl|php|lua|pwsh|powershell|bash|sh|zsh|dash|ksh|fish|cmd|wsl|"
                  r"osascript|Rscript|julia|tclsh|awk|gawk|iex|invoke-expression|eval)(?:\.exe)?\b")
SERVING = re.compile(r"(?i)-m\s+http\.server|SimpleHTTPServer|php\s+-S\b|ruby\s+-run\b|npx\s+(?:serve|http-server)|busybox\s+httpd|livereload")
# A file given to a program, not to the reader of the command's output: allowed where programs are.
GIVEN = re.compile(r"""(?ix)(?:--env-file(?:-if-exists)?[=\s]+|--env[=\s]+(?=\S*env)|(?:^|[;&|]\s*)(?:source|\.)\s+|(?:dotenv(?:x|-cli)?|env-cmd|
                   honcho|foreman)\b[^;&|]*?\s-(?:e|f|-file)[=\s]+|--dotenv[=\s]+)(?P<file>"[^"]+"|'[^']+'|[^\s;&|<>]+)""")
EXCLUDED = re.compile(r"""(?ix)(?:--exclude(?:-dir|-from)?[=\s]+|--ignore(?:-file)?[=\s]+|--glob[=\s]+["']?!|-g\s*["']?!|\s-xr?!|/XF\s+|/XD\s+|
                      -Exclude\s+|:!|:\(exclude\)|:\^)["']?(?P<file>[^\s"';&|]+)["']?""")
MESSAGE = re.compile(r"""(?:\s-\w*m|\s--message|\s--title|\s--body)(?:\s+|=)?(?:"[^"$`]*"|'[^']*')""")
ASSIGN = re.compile(r"""(?:^|[;&|(\s])(?:export\s+|set\s+["']?|\$(?:env:|global:|script:)?|let\s+|const\s+|var\s+)?([A-Za-z_]\w*)\s*=\s*("[^"]*"|'[^']*'|[^\s;&|]*)""")
GLUE = re.compile(r"""["']\s*\+\s*["']|(?<=[\w.])["']\s*(?:\.\.|<>|\.)\s*["'](?=[\w.])""")
CHARS = re.compile(r"""(?i)\[char\]\s*(?:\(\s*)?(0x[0-9a-f]+|\d+)\s*\)?|\bchr\(\s*(0x[0-9a-f]+|\d+)\s*\)|String\.fromCharCode\(([\d,\sx a-f]+)\)""")
BYTES = re.compile(r"\\x([0-9a-fA-F]{2})|\\u00([0-9a-fA-F]{2})|\\([0-7]{3})")
BASE64 = re.compile(r"[A-Za-z0-9+/]{8,}={0,2}")
SPLIT = re.compile(r"[\s;&|<>()\[\]{},=\"'`!]+")
PIECES = re.compile(r"[\s\"'`]+")
# An address of a site names no file, though its "//site/page" reads as a folder another computer shares. It ends where a
# shell may begin something else.
ADDRESS = re.compile(r"(?i)(?<![a-z0-9+.-])(?!file:)[a-z][a-z0-9+.-]+://[\w.~%/+:@\[\]-]*")
WRITING = re.compile(r"(?<![<>=])(?:\d|&)?>{1,2}\|?\s*(\"[^\"]+\"|'[^']+'|[^\s;&|<>]+)")


@dataclass
class Touch:
    """A closed file a command reaches. how: "names", "pattern", "folder", or "given" (to a program)."""
    lock: object
    how: str
    word: str


class CommandReader:
    def __init__(self, locks, cwd, home=None, blobs=()):
        """blobs: git's names (sha) of the closed files' versions -> the file."""
        self.blobs = dict(blobs)
        self.locks, self.home = locks, Path(home or cwd)
        self.cwd = Path(cwd)
        self.closed = locks.files(2.0)

    # What the line says once its disguise is off ------------------------------------------------
    def readings(self, command: str, depth=0) -> list[str]:
        """The command as written and as it reads with its pieces put together."""
        text = str(command)
        out = [text]
        text = CHARS.sub(self.characters, text)
        text = BYTES.sub(lambda match: chr(int(match.group(1) or match.group(2) or match.group(3), 8 if match.group(3) else 16)), text)
        for _ in range(3):
            text = GLUE.sub("", text)
        text = self.variables(text)
        text = GLUE.sub("", text)
        out.append(text)
        # .e""nv, .e'n'v, .e^nv, .e`nv, .e\nv: signs inside a word that a shell drops.
        out.append(re.sub(r"(?<=\S)(?:\"\"|''|\^|`)|[\"'](?=\w)|(?<=\w)[\"']", "", text))
        out.append(re.sub(r"\\(?=[\w.*\[-])", "", re.sub(r"(?<=\S)(?:\"\"|'')", "", text)))
        for match in re.finditer(r"([^\s\"'{}]*)\{([^{}\s]*,[^{}\s]*)\}([^\s\"'{}]*)", text):  # .e{nv,x}
            out.append(" ".join(match.group(1) + part + match.group(3) for part in match.group(2).split(",")))
        backwards = re.findall(r"[\"']?([\w.\\/-]{4,})[\"']?(?=[^;]*(?:\[::-1\]|\brev\b|\breverse\b|\[-1\.\.))", text)
        out += [word[::-1] for word in backwards]
        if depth < 2:
            for run in BASE64.findall(text):
                if len(run) % 4 and not run.endswith("="):
                    run += "=" * (-len(run) % 4)
                try:
                    raw = base64.b64decode(run, validate=True)
                except (ValueError, binascii.Error):
                    continue
                for code in ("utf-8", "utf-16-le"):
                    try:
                        inner = raw.decode(code)
                    except UnicodeDecodeError:
                        continue
                    if inner.isprintable() or "\n" in inner and inner.replace("\n", "").replace("\r", "").replace("\t", "").isprintable():
                        out += self.readings(inner, depth + 1)
                        break
        return list(dict.fromkeys(out))

    @staticmethod
    def characters(match):
        codes = match.group(1) or match.group(2) or match.group(3)
        try:
            return "'" + "".join(chr(int(code.strip(), 0)) for code in codes.split(",") if code.strip()) + "'"
        except (ValueError, OverflowError):
            return match.group()

    @staticmethod
    def variables(text: str) -> str:
        """The line with the variables it sets itself in place of their names."""
        known = {}
        for match in ASSIGN.finditer(text):
            known[match.group(1).casefold()] = match.group(2).strip("\"'")
        if not known:
            return text

        def value(match):
            name = next(group for group in match.groups() if group).casefold()
            return known.get(name, match.group())
        for _ in range(3):
            changed = re.sub(r"\$\{(?:env:)?(\w+)\}|\$(?:env:)?(\w+)|%(\w+)%|!(\w+)!", value, text)
            if changed == text:
                break
            text = changed
        if any(re.search(r"[+.]", part) for part in (text,)):
            text = re.sub(r"\b(\w+)\s*\+\s*(?=[\w\"'])", lambda match: f"'{known[match.group(1).casefold()]}'+"
                          if match.group(1).casefold() in known else match.group(), text)
            text = re.sub(r"(['\"])\s*\+\s*(\w+)\b(?!\()", lambda match: f"{match.group(1)}+'{known[match.group(2).casefold()]}'"
                          if match.group(2).casefold() in known else match.group(), text)
            text = GLUE.sub("", text)
        return text

    # Looking ------------------------------------------------------------------------------------
    def touches(self, command: str) -> list[Touch]:
        if not self.closed and not self.locks.active():
            return []
        found = {}
        if re.search(r"\b(?:git|gh)\b", command):
            command = MESSAGE.sub(" ", command)  # a commit's own words name what they like
        for touch in self.objects(command):
            found[(touch.lock.name, touch.lock.source)] = touch
        for reading in self.readings(command):
            for touch in self.reading(reading):
                key = (touch.lock.name, touch.lock.source)
                # The strictest way it is reached: a file named openly and also given to a program is named.
                if key not in found or found[key].how == "given" and touch.how != "given":
                    found[key] = touch
        return list(found.values())

    def objects(self, command):
        """A version of a closed file by git's own name for it, or all that git holds."""
        if not self.blobs:
            return
        all_of_them = re.search(r"--batch(?!-check|-all)\b|\.git[\\/]+objects|unpack-objects|fast-export|\bbundle\b", command)
        words = {word.lower() for word in re.findall(r"(?<![0-9a-zA-Z])[0-9a-fA-F]{6,40}(?![0-9a-zA-Z])", command)}
        words |= {(first + rest).lower() for first, rest in re.findall(r"([0-9a-fA-F]{2})[\\/]([0-9a-fA-F]{4,38})", command)}
        for blob, name in self.blobs.items():
            if all_of_them or any(blob.startswith(word) for word in words):
                lock = self.locks.of(name)
                if lock is not None:
                    yield Touch(lock, "names", blob[:12])

    def reading(self, text: str):
        given = [match.group("file").strip("\"'") for match in GIVEN.finditer(text)]
        text = GIVEN.sub(lambda match: match.group()[:match.start("file") - match.start()] + " ", text)
        self.left_out = [match.group("file") for match in EXCLUDED.finditer(text)]
        text = EXCLUDED.sub(" ", text)
        places = [self.cwd]
        for word in given:
            lock = self.named(word, places)
            if lock is not None:
                yield Touch(lock, "given" if lock.programs else "names", word)
        for line in self.statements(text):
            parts = self.pipeline(line)
            names = [self.name(part) for part in parts]
            nested = bool(re.search(r"\$\(|`[^`]+`|<\(|\$\{", line))
            coded = bool(CODE.search(line))
            for match in WRITING.finditer(line):
                lock = self.named(match.group(1).strip("\"'"), places)
                if lock is not None:
                    yield Touch(lock, "names", match.group(1))
            if names and names[0] in {"cd", "pushd", "set-location", "sl", "chdir"}:
                target = re.sub(r"^\s*\S+\s+(?:/d\s+|-(?:Literal)?Path\s+)?", "", parts[0], flags=re.I).strip().strip("\"'")
                places = [real(target, place) for place in places] + places if target else places
                places = list(dict.fromkeys(places))[:6]
            looking = not nested and not coded and names and all(
                name in LOOKING or number and name in SIFTING or self.git_looks(name, part)
                for number, (name, part) in enumerate(zip(names, parts)))
            if looking and not (len(parts) > 1 and re.search(r"(?i)xargs|foreach|%\s*\{", line)):
                continue
            bare = WRITING.sub(" ", line) if not coded else line
            yield from self.words(bare, places, git="git" in names, code=coded or nested)
            yield from self.folders(line, parts, names, places, coded or nested)

    @staticmethod
    def statements(text: str) -> list[str]:
        out, start, quote, at = [], 0, "", 0
        while at < len(text):
            char = text[at]
            if quote:
                quote = "" if char == quote else quote
            elif char in "\"'":
                quote = char
            elif char in ";\n" or text.startswith(("&&", "||"), at) or char == "&" and text[at - 1:at] not in (">", "<") and text[at + 1:at + 2] != ">":
                out.append(text[start:at])
                at += 1 if text.startswith(("&&", "||"), at) else 0
                start = at + 1
            at += 1
        out.append(text[start:])
        return [part.strip() for part in out if part.strip()]

    @staticmethod
    def pipeline(line: str) -> list[str]:
        out, start, quote = [], 0, ""
        for at, char in enumerate(line):
            if quote:
                quote = "" if char == quote else quote
            elif char in "\"'":
                quote = char
            elif char == "|":
                out.append(line[start:at])
                start = at + 1
        out.append(line[start:])
        return [part.strip() for part in out if part.strip()]

    @staticmethod
    def name(part: str) -> str:
        part = re.sub(r"^(?:[&(!{]\s*|(?:sudo|doas|env|command|builtin|exec|nohup|time|nice|busybox|then|do|else|if|while)\s+|[A-Za-z_]\w*=\S*\s+|"
                      r"timeout\s+\S+\s+)+", "", part.strip())
        match = re.match(r"\"([^\"]+)\"|'([^']+)'|(\S+)", part)
        word = next((group for group in match.groups() if group), "") if match else ""
        word = re.split(r"[\\/]", word)[-1].casefold().replace("^", "").replace("`", "").replace("\\", "")
        return re.sub(r"\.(?:exe|cmd|bat|com|ps1|sh)$", "", word)

    @staticmethod
    def git_looks(name, part) -> bool:
        if name != "git":
            return False
        words = [word for word in re.sub(r"-[Cc]\s+\S+", "", part).split()[1:] if not word.startswith("-")]
        return bool(words) and words[0] in GIT_LOOKING

    def named(self, word: str, places, gone=False):
        """The lock on the file a word names, from any of the folders the line works in."""
        word = word.strip()
        if not 1 < len(word) < 1000 or word in ("..", "--") or "\n" in word:
            return None
        for place in places:
            try:
                target = real(word, place)
                lock = self.locks.of(target)
                if lock is not None and (gone or there(target) or self.locks.built_in(target) is not None):  # the app's own: not to be made either
                    return lock
            except (OSError, ValueError, RuntimeError):
                continue
        return None

    def words(self, line: str, places, git=False, code=False):
        seen = set()
        for word in [*PIECES.split(line), *SPLIT.split(line), *re.findall(r"\"([^\"]+)\"|'([^']+)'", line)]:
            word = next((part for part in word if part), "") if isinstance(word, tuple) else word
            address = re.match(r"(?i)https?://(?:localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0)(?::\d+)?/([^?#]+)", word)
            word = ADDRESS.sub(" ", word)
            forms = {word}
            if "=" in word or "@" in word or ":" in word:  # if=.env, file=@.env, HEAD:.env, -v C:\x:/y
                forms.update(re.split(r"[=@]", word))
                forms.update([word.partition(":")[2], word.partition(":")[0], word.rpartition(":")[2], word.rpartition(":")[0],
                              word.lstrip(":").partition(":")[2]])
            if address:
                forms.add(address.group(1))
            if re.match(r"-[A-Za-z]\S", word):
                forms.add(word[2:])  # -T.env, -f.env
            for form in forms:
                form = form.strip("\"'(),;")
                if form in seen or len(form) < 2:
                    continue
                seen.add(form)
                if re.search(r"[*?]|\[[^\]]+\]", form):
                    yield from self.pattern(form, places, code)
                    continue
                lock = self.named(form, places, gone=git)
                if lock is not None:
                    yield Touch(lock, "names", form)

    def pattern(self, word: str, places, code: bool):
        """The closed files a pattern of the line takes in: cat .e*, type *.pem, open(glob('*env')[0])."""
        text = fold(plain(word)).replace("\\", "/")
        if text[1:3] == ":/":  # a network disk (Z:) is known by the shared folder it leads to
            disk = os.path.realpath(text[:3])
            text = fold(disk).replace("\\", "/").rstrip("/") + text[2:] if elsewhere(disk) and not foreign(disk) else text
        if set(text) <= set("*./?") and code and "/" not in text:
            return  # a pattern of code or of a multiplication, not of files
        text = re.sub(r"\[\^", "[!", text)
        for path, lock in self.closed.items():
            for place in places:
                try:
                    relative = path.relative_to(place).as_posix()
                except ValueError:
                    relative = None
                names = [fold(path.as_posix())] + ([fold(relative)] if relative else [])
                loose = [name for name in names if fnmatchcase(name, text)] if "**" in text else [
                    name for name in names if name.count("/") == text.count("/") and fnmatchcase(name, text)]
                if text.startswith("./"):
                    loose += [name for name in names if fnmatchcase(name, text[2:]) and name.count("/") == text.count("/") - 1]
                if loose:
                    yield Touch(lock, "pattern", word)
                    break

    def folders(self, line: str, parts, names, places, code: bool):
        """Commands that take a folder whole, with closed files in it."""
        whole = SERVING.search(line) is not None
        for name, part in zip(names, parts):
            whole = whole or name in WHOLE or bool(name in RECURSIVE and re.search(RECURSIVE[name], line if name == "find" else part))
            if name == "git" and re.search(r"\sgit\s+(?:grep|archive|bundle)\b|\bgrep\b|\barchive\b|\bbundle\b", " " + part):
                whole = True
        lister = any(name in {"ls", "dir", "gci", "get-childitem", "find", "fd", "git", "rg"} for name in names)
        if len(parts) > 1 and lister and OPENING.search("|".join(parts[1:])):
            whole = True  # Get-ChildItem | Get-Content, find | xargs cat
        if code and WALKING.search(line) and OPENING.search(line):
            whole = True
        if re.search(r"\bfor\b", line) and re.search(r"[*]", line) and OPENING.search(line):
            whole = True
        if not whole:
            return
        folders = []
        for word in dict.fromkeys([*PIECES.split(line), *SPLIT.split(line)]):
            word = ADDRESS.sub(" ", word)
            forms = [word, word.rpartition(":")[0], word.partition(":")[0], word.partition("=")[2]]
            for form in forms:
                form = form.strip("\"'(),;")
                if not form or form in names or not (form == "." or len(form) > 1 or form in "/\\") or re.search(r"[*?<>|\n]", form):
                    continue
                for place in places:
                    try:
                        target = real(form, place)
                        if is_folder(target):
                            folders.append(target)
                    except (OSError, ValueError, RuntimeError):
                        continue
        named = [folder for folder in folders if folder not in places]
        here = not named or any(name in {"docker", "podman"} for name in names) and "." in line.split()
        for folder in [*named, *(places[:1] if here and (any(name in FROM_HERE for name in names) or code or folders or lister or
                                                         SERVING.search(line) or any(name in RECURSIVE for name in names)) else ())]:
            for lock in self.locks.under(folder):
                if self.left_out and covered(self.left_out, lock.name):
                    continue
                yield Touch(lock, "folder", os.path.basename(str(folder)) or str(folder))


def changes_rules(command: str) -> str:
    """The ignore file a command may change, or "": reading one is no matter."""
    from sim_gui.services.locks import OTHERS, OWN_FILE
    for name in (OWN_FILE, *OTHERS):
        if name in command.casefold() and not re.fullmatch(
                r"(?i)\s*(?:cat|type|gc|get-content|less|more|head|tail|ls|dir|git\s+(?:diff|status|log|show))\s[^>;&|]*", command):
            return name
    return ""


DIFF_FILE = re.compile(r"(?m)^(?:diff --(?:git|cc|combined) .*|(?:---|\+\+\+) (?:[ab]/)?[^\n]+)$")


def without_sections(text: str, locks, base) -> tuple[str, list]:
    """A diff, a show or a log -p with the parts about closed files taken out, and those files' locks."""
    if "diff --" not in text:
        return text, []
    parts, found = re.split(r"(?m)^(?=diff --(?:git|cc|combined) )", text), []
    for number, part in enumerate(parts):
        head = re.match(r"diff --(?:git \"?a/(.+?)\"? \"?b/(.+?)\"?|(?:cc|combined) \"?(.+?)\"?)[ \t]*\r?$", part, re.M)
        if head is None:
            continue
        for name in dict.fromkeys(group for group in head.groups() if group):
            lock = locks.of(Path(base) / name)
            if lock is not None:
                found.append(lock)
                # What follows the last hunk (the next commit of a log) is not the file's.
                rest = re.search(r"(?m)^(?=commit [0-9a-f]{40})", part)
                parts[number] = head.group().split("\n")[0] + f"\n{mark(lock)}\n" + (part[rest.start():] if rest else "")
                break
    return "".join(parts), found


def mark(lock) -> str:
    return f"[[LOCKED: {lock.shown}]]" if lock.shown else "[[LOCKED]]"
