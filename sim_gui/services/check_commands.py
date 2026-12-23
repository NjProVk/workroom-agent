"""Which commands are checks (tests, linters, type checks, builds), and how a run of one ended.

    checks_in(command)      the checks a bash or PowerShell line runs, and whose its exit code is
    heard(output)           a command's exit code and what the known programs said, from its whole output
    outcome(check, heard)   passed, failed or unknown

The exit code counts only when it is the check's own: in `pytest | tail` or `npm test; echo ok` it is
another program's, and then the check's own last line decides. Neither: unknown, never passed.
"""
from __future__ import annotations

from fnmatch import fnmatch
import re

TESTS, LINT, TYPES, BUILD = "tests", "lint", "types", "build"
PASSED, FAILED, UNKNOWN, RUNNING = "passed", "failed", "unknown", "running"
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07")
FOOTER = re.compile(r"\[exit(?: code:)? (-?\d+|unknown)(?=[ |\]])")  # run_command's, and the chat's console's

# -- A command line taken apart ---------------------------------------------------------------------

OPERATORS = ("&&", "||", "|&", "|", ";", "\n", "&")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1")
REDIRECT = re.compile(r"(?:\d|&|\*)?>>?(?:&\d)?|<")
# Within these the shell decides what runs, and how often.
FLOW = {"if", "then", "else", "elif", "fi", "for", "foreach", "while", "until", "do", "done", "case", "esac", "function", "try",
        "catch", "switch", "!", "(", ")", "{", "}"}


def segments(command):
    """[(words, files written by redirects, operator before, operator after, text)] of a command line."""
    text, rows, words, targets = str(command or ""), [], [], []
    word, quoted, before, start, index, redirect = "", False, "", 0, 0, False

    def end_word():
        nonlocal word, quoted, redirect
        if word or quoted:
            (targets if redirect else words).append(word)
            redirect = False
        word, quoted = "", False

    def end_segment(operator, stop, next_start):
        nonlocal words, targets, before, start
        end_word()
        if words or targets:
            rows.append((words, targets, before, operator, text[start:stop].strip()))
            before = operator
        words, targets, start = [], [], next_start

    while index < len(text):
        char, rest = text[index], text[index:index + 3]
        if rest[:2] in {"@'", '@"'} and re.match(r"@['\"][ \t]*\r?\n", text[index:index + 80]):  # a PowerShell here-string
            close = text.find("\n" + rest[1] + "@", index)
            quoted, index = True, len(text) if close < 0 else close + 3
        elif char in "'\"":
            close = index + 1
            while close < len(text) and text[close] != char:
                close += 2 if char == '"' and text[close] in "\\`" and text[close + 1:close + 2] in {'"', "\\", "`", "$"} else 1
            word, quoted, index = word + text[index + 1:close], True, close + 1
        elif char in "\\`" and rest[1:2] in {"\n", "\r"}:  # the line goes on
            end_word()
            index += 3 if rest[1:] == "\r\n" else 2
        elif char in "\\`" and rest[1:2] and rest[1] in " '\";&|<>$()":
            word, index = word + rest[1], index + 2
        elif rest[:2] == "$(":  # what another command says: a part of the word
            depth, close = 1, index + 2
            while close < len(text) and depth:
                depth += {"(": 1, ")": -1}.get(text[close], 0)
                close += 1
            word, index = word + text[index:close], close
        elif char == "#" and not word and not quoted:
            line = text.find("\n", index)
            index = len(text) if line < 0 else line
        elif char == "<" and HEREDOC.match(text, index):
            here = HEREDOC.match(text, index)
            line = text.find("\n", here.end())
            close = re.compile(r"\n[ \t]*" + re.escape(here[2]) + r"[ \t]*(?=\r?\n|$)").search(text, line if line >= 0 else len(text))
            # The text goes; what stands on the first line after the mark still belongs to the command.
            text = text[:index] + ("" if line < 0 else text[here.end():line]) + (text[close.end():] if close else "")
        elif (char in "<>" or (not word and not quoted and re.match(r"[\d&*]>", rest))) and REDIRECT.match(text, index):
            mark = REDIRECT.match(text, index)
            end_word()
            index, redirect = mark.end(), mark[0] != "<" and not re.search(r"&\d$", mark[0])
        elif char == "&" and rest[:2] != "&&" and not words and not word:  # PowerShell: call the program named next
            index += 1
        elif any(text.startswith(operator, index) for operator in OPERATORS):
            operator = next(one for one in OPERATORS if text.startswith(one, index))
            end_segment(operator, index, index + len(operator))
            index += len(operator)
        elif char in "(){}" and not word:
            words.append(char)
            index += 1
        elif char == ")" and any(row[0][:1] == ["("] for row in [*rows, (words,)]):
            end_word()
            words.append(char)
            index += 1
        else:
            if char.isspace():
                end_word()
            else:
                word += char
            index += 1
    end_segment("", len(text), len(text))
    return rows


# -- Which programs are checks -----------------------------------------------------------------------

DIRECT = {**dict.fromkeys(("pytest", "py.test", "unittest", "tox", "nox", "vitest", "jest", "mocha", "ava", "ctest", "rspec", "phpunit",
                           "pest", "bats"), TESTS),
          **dict.fromkeys(("flake8", "pylint", "eslint", "stylelint", "shellcheck", "hadolint", "rubocop", "py_compile", "compileall"), LINT),
          **dict.fromkeys(("mypy", "pyright", "basedpyright", "tsc", "vue-tsc", "phpstan", "psalm"), TYPES)}
# Programs whose first word says what they do.
VERBS = {"cargo": {"test": TESTS, "t": TESTS, "nextest": TESTS, "check": TYPES, "c": TYPES, "clippy": LINT, "build": BUILD, "b": BUILD},
         "go": {"test": TESTS, "vet": LINT, "build": BUILD}, "dotnet": {"test": TESTS, "build": BUILD}, "swift": {"test": TESTS, "build": BUILD},
         "flutter": {"test": TESTS, "analyze": LINT}, "dart": {"test": TESTS, "analyze": LINT}, "mix": {"test": TESTS, "compile": BUILD},
         "deno": {"test": TESTS, "check": TYPES, "lint": LINT}, "composer": {"test": TESTS, "check": TESTS},
         "playwright": {"test": TESTS}, "cypress": {"run": TESTS}, "ruff": {"check": LINT}, "biome": {"check": LINT, "lint": LINT, "ci": LINT},
         "golangci-lint": {"run": LINT}, "terraform": {"validate": LINT}, "zig": {"test": TESTS, "build": BUILD}, "bun": {"test": TESTS},
         "manage.py": {"test": TESTS, "check": LINT}, "artisan": {"test": TESTS}, "node": {"--test": TESTS, "--check": LINT, "-c": LINT},
         "php": {"-l": LINT}}
FORMATTERS = {"black", "isort", "prettier", "gofmt", "rustfmt", "clang-format", "dprint"}
ONLY_LOOKS = {"--check", "--check-only", "--list-different", "--verify-no-changes", "-l"}
SCRIPTS = {"npm", "pnpm", "yarn", "bun"}
TARGETS = {"make", "gmake", "just", "task", "rake", "invoke", "inv", "gradle", "gradlew", "mvn", "mvnw", "ninja"}
TARGET = re.compile(r"^:?(?:[\w-]+:)*(test|tests|spec|specs|unit|e2e|ci|check|checks|verify|validate|lint|typecheck|type-check|types|tsc|"
                    r"build|compile|assemble|package)(?:$|[:\-_.A-Z])")
KINDS = {"lint": LINT, "typecheck": TYPES, "type-check": TYPES, "types": TYPES, "tsc": TYPES, "build": BUILD, "compile": BUILD,
         "assemble": BUILD, "package": BUILD}
NOT_RUN = {"--help", "--version", "--collect-only", "--co", "--listTests", "--list", "--list-tests", "--dry-run", "--no-run", "--just-print",
           "--print-config", "--show-config", "--show-files", "--init", "--fixtures", "--markers", "--setup-plan", "--watch", "--watchAll"}
WRAPPERS = {"sudo", "time", "nice", "nohup", "env", "command", "exec", "winpty", "xvfb-run", "cross-env", "stdbuf", "call", "builtin"}
RUNNERS = {"npx": (), "bunx": (), "uvx": (), "uv": ("run",), "poetry": ("run",), "pipenv": ("run",), "pdm": ("run",), "hatch": ("run",),
           "rye": ("run",), "conda": ("run",), "micromamba": ("run",), "pixi": ("run",), "coverage": ("run",), "bundle": ("exec",),
           "pnpm": ("exec", "dlx"), "yarn": ("exec", "dlx"), "npm": ("exec", "x")}
SHELLS = {"bash", "sh", "zsh", "dash", "powershell", "pwsh", "cmd"}


def program(word):
    name = re.split(r"[\\/]", str(word or ""))[-1].lower()
    return name if name == "manage.py" else re.sub(r"\.(?:exe|cmd|bat|ps1|sh)$", "", name)


def _python(name):
    return bool(re.fullmatch(r"python[\d.]*w?|py|pypy\d*", name))


def bare(words):
    """The words from the program that really runs: past assignments, sudo, `uv run`, `python -m`."""
    words = list(words)
    for _ in range(8):
        while words and (re.match(r"[A-Za-z_]\w*=", words[0]) or words[0] in FLOW):
            words.pop(0)
        while words and words[-1] in {")", "}"}:
            words.pop()
        if not words:
            return []
        name, rest = program(words[0]), words[1:]
        if name in WRAPPERS or name == "timeout":
            while rest and (rest[0].startswith("-") or (name == "timeout" and re.fullmatch(r"[\d.]+[smhd]?", rest[0]))):
                rest = rest[1:]
            words = rest
        elif name in RUNNERS and (not RUNNERS[name] or rest[:1] and rest[0] in RUNNERS[name]):
            # Its own options come first, some with a value: the program is the first word known.
            at = next((i for i, word in enumerate(rest[:9]) if not word.startswith("-")
                       and (known(rest[i:]) or _python(program(word)) or program(word) in SHELLS)), None)
            if at is None:
                return words
            words = rest[at:]
        elif _python(name):
            while rest and rest[0].startswith("-") and rest[0] not in {"-m", "-c"}:
                rest = rest[2:] if rest[0] in {"-W", "-X"} else rest[1:]
            if rest[:1] == ["-m"] and len(rest) > 1:
                words = rest[1:]
            else:
                return rest if rest and program(rest[0]) == "manage.py" else [name, *rest]
        else:
            return words
    return words


def known(words):
    """The kind of check these words run (tests, lint, types, build), or ""."""
    if not words:
        return ""
    name, rest = program(words[0]), list(words[1:])
    plain = [word for word in rest if not word.startswith(("-", "+"))]
    if NOT_RUN & set(rest) or (name in TARGETS and "-n" in rest) or plain[:1] == ["watch"]:
        return ""
    if name in DIRECT:
        return DIRECT[name]
    if name in FORMATTERS or (name in {"ruff", "cargo", "biome", "dotnet"} and plain[:1] and plain[0] in {"format", "fmt"}):
        return LINT if ONLY_LOOKS & set(rest) or (name in {"prettier", "isort"} and "-c" in rest) else ""
    if name == "php" and plain[:1] == ["artisan"]:
        name, plain = "artisan", plain[1:]
    if name in VERBS:
        for word in (*rest[:1], *plain[:1]):
            if word in VERBS[name]:
                return VERBS[name][word]
    if name in SCRIPTS:
        if plain[:1] and plain[0] in {"run", "run-script"}:
            plain = plain[1:]
        elif name == "npm" and plain[:1] and plain[0] not in {"test", "t", "tst"}:
            return ""
        return _named_kind("test" if plain[:1] and plain[0] in {"t", "tst"} else (plain or [""])[0])
    if name in TARGETS:
        plain = [word for word in plain if "=" not in word and not word.isdigit()]
        found = [kind for kind in map(_named_kind, plain) if kind]
        return (TESTS if TESTS in found else found[0]) if found else BUILD if not plain and name in {"make", "gmake", "ninja"} else ""
    return ""


def _named_kind(name):
    """The kind of a project's own script or target, by its name (`test:unit`, `type-check`)."""
    found = TARGET.match(name) if not re.search(r"watch|:fix$|format|update|dev|serve", name) else None
    return KINDS.get(found[1], TESTS) if found else ""


# -- What the programs say at their end --------------------------------------------------------------
# Each reader: (whether all is well, or None when it cannot be told; passed; failed; the line), or None.

def _sum(rows, word):
    return sum(int(number) for line in rows for number in re.findall(rf"\b(\d+) {word}\b", line))


def _pytest(text):
    rows = re.findall(r"^.*\b(?:\d+ (?:passed|failed|errors?|skipped|deselected|xfailed|xpassed|warnings?)\b.*|no tests ran.*) in [\d.]+s.*$", text, re.M)
    if not rows:
        return None
    passed, failed = _sum(rows, "passed"), _sum(rows, "failed") + _sum(rows, "errors?")
    return failed == 0 if failed or passed else None, passed, failed, rows[-1].strip(" =")


def _unittest(text):
    ran = [int(number) for number in re.findall(r"^Ran (\d+) tests? in", text, re.M)]
    if not ran:
        return None
    ends = re.findall(r"^(OK\b.*|FAILED\b.*)$", text, re.M)
    failed = sum(int(number) for line in ends for number in re.findall(r"(?:failures|errors)=(\d+)", line))
    ok = None if not ends or not sum(ran) else not any(line.startswith("FAILED") for line in ends)
    return ok, max(0, sum(ran) - failed), failed, f"Ran {sum(ran)} tests: {ends[-1] if ends else '?'}"


def _jest(text):
    """Jest and vitest: the tests' line alone does not tell of a file that did not even load."""
    tests = re.findall(r"^[ \t]*Tests:?\s+(.*)$", text, re.M)
    files = re.findall(r"^[ \t]*(?:Test Suites:|Test Files)\s+(.*)$", text, re.M)
    if not tests and not files:
        return None
    passed, failed = _sum(tests, "passed"), _sum(tests, "failed")
    return False if failed or _sum(files, "failed") else True if passed and files else None, passed, failed, (tests or files)[-1].strip()


def _counted(passing, failing, both=False):
    """Programs with a number of passed and one of failed, on lines of their own (both: each has to be seen)."""
    def read(text):
        good, bad = re.findall(passing, text, re.M), re.findall(failing, text, re.M)
        if not good and not bad:
            return None
        passed, failed = sum(map(int, good)), sum(map(int, bad))
        return False if failed else True if passed and (bad or not both) else None, passed, failed, f"{passed} passed, {failed} failed"
    return read


def _worded(good, bad):
    """Programs that end in words. Those that something is wrong win."""
    def read(text):
        wrong = re.search(bad, text, re.M)
        found = wrong or (re.search(good, text, re.M) if good else None)
        if not found:
            return None
        number = found[1] if wrong and found.groups() and (found[1] or "").isdigit() else 0
        return not wrong, 0, int(number), found[0].strip()[:200]
    return read


def _go(text):
    bad, good = re.findall(r"^(?:FAIL\b.*|--- FAIL.*|panic: .*)$", text, re.M), re.findall(r"^ok[ \t]+\S+[ \t]+(?:[\d.]+s|\(cached\)).*$", text, re.M)
    if not bad and not good:
        return None
    return not bad, 0, len(re.findall(r"^--- FAIL", text, re.M)), (bad or good)[-1].strip()[:200]


# family -> (its reader, whether its line speaks for the whole run). Where it does not (a line for each
# package, or passed and failed apart), an output that was cut may hide a failure.
SAYS = {
    "pytest": (_pytest, True), "unittest": (_unittest, True), "jest": (_jest, True), "go": (_go, False),
    "mocha": (_counted(r"^[ \t]*(\d+) passing\b", r"^[ \t]*(\d+) failing\b"), False),
    "cargo": (_counted(r"^test result: .*?(\d+) passed", r"^test result: .*?(\d+) failed"), False),
    "dotnet": (_counted(r"\bPassed:\s*(\d+)", r"\bFailed:\s*(\d+)"), False),
    "maven": (_worded(r"^(?:\[INFO\] )?BUILD SUCCESS\b", r"^(?:\[\w+\] )?BUILD FAILURE\b"), True),
    "gradle": (_worded(r"^BUILD SUCCESSFUL\b.*", r"^BUILD FAILED\b.*|^FAILURE: Build failed.*"), True),
    "ctest": (_worded(r"^100% tests passed.*", r"([1-9]\d*) tests failed out of \d+"), True),
    "ruff": (_worded(r"^All checks passed!", r"^Found (\d+) errors?(?!.*\b0 remaining).*"), True),
    "mypy": (_worded(r"^Success: no issues found.*", r"^Found (\d+) errors? in.*"), True),
    "pyright": (_worded(r"^0 errors, .*", r"^([1-9]\d*) errors?, .*"), True),
    "tsc": (_worded("", r"^.*\berror TS\d+:.*|^Found (\d+) errors?\b.*"), False),
    "eslint": (_worded("", r"^✖ \d+ problems? \(([1-9]\d*) errors?.*"), False),
    "playwright": (_counted(r"^[ \t]*(\d+) passed \(", r"^[ \t]*(\d+) failed$"), False),
    "rspec": (_worded(r"^[1-9]\d* examples?, 0 failures.*", r"^\d+ examples?, ([1-9]\d*) failures?.*"), True),
    "phpunit": (_worded(r"^OK \(\d+ tests?.*", r"^(?:FAILURES!|ERRORS!|Tests: \d+.*(?:Failures|Errors): \d+.*)"), True),
    "node": (_counted(r"^(?:#|ℹ) pass (\d+)", r"^(?:#|ℹ) fail (\d+)", both=True), True),
}
HEARD = 200_000  # characters of an output's end that are listened to
FAMILY = {"py.test": "pytest", "vitest": "jest", "mvn": "maven", "mvnw": "maven", "gradlew": "gradle", "vue-tsc": "tsc",
          "basedpyright": "pyright", "manage.py": "unittest", "pest": "phpunit", "artisan": "phpunit"}
# These run whatever the project says: any program's words may be theirs.
GENERIC = SCRIPTS | {"make", "gmake", "just", "task", "rake", "invoke", "inv", "tox", "nox", "composer", "ninja"}


def heard(text):
    """{"exit_code": the one in a command tool's own footer, or None; "said": {family: [ok, passed, failed,
    line]}; "timeout"; "short": the output was cut} of a command's whole output. Kept on its call
    (services/outputs.py): the chat itself keeps only the output's beginning."""
    whole = str(text or "")
    # The programs end with short lines: a long one is data, and it, or megabytes of them, would take the
    # patterns below minutes to go through.
    text = "\n".join(line for line in ANSI.sub("", whole[-HEARD:]).replace("\r\n", "\n").split("\n") if len(line) <= 1000)
    said = {family: list(found) for family, (read, _whole) in SAYS.items() if (found := read(text))}
    codes = FOOTER.findall(text[-400:])
    return {"exit_code": int(codes[-1]) if codes and codes[-1] != "unknown" else None, "said": said,
            "timeout": bool(re.search(r"^\[TIMEOUT after ", text, re.M)), "short": len(whole) > HEARD or "truncated" in text or "characters before this are left out" in text}


# -- The checks of one command -----------------------------------------------------------------------

QUIET = {"cd", "pushd", "popd", "set-location", "sl", "chdir", "export", "set", "source", ".", "activate", "mkdir", "true"}
ONLY_SHOW = {"echo", "write-host", "write-output", "tail", "head", "grep", "select-object", "select-string", "cat", "exit", "ls", "wc", "out-string",
             "out-host", "sort", "uniq", "date", "pwd", "sleep"}


def unwrapped(command, depth=0):
    """segments() by the program each really runs, with `bash -c "…"`, `cmd /c …` and `powershell
    -Command …` opened: [(words, files written, operator before, operator after, text)]."""
    rows = []
    for words, targets, before, after, text in segments(command):
        inner, body = bare(words), None
        if inner and program(inner[0]) in SHELLS and depth < 3:
            for index, word in enumerate(inner[1:-1], 1):
                if word.lower() in {"-c", "-lc", "-ec", "-lic", "-command", "/c"}:
                    body = " ".join(inner[index + 1:])
                    break
        if body is None:
            rows.append((inner, targets, before, after, text))
            continue
        opened = unwrapped(body, depth + 1)
        for index, row in enumerate(opened):
            rows.append((row[0], row[1] + targets, before if not index else row[2], after if index == len(opened) - 1 else row[3], row[4]))
    return rows


def shown(text):
    text = " ".join(str(text).split())
    return text if len(text) <= 160 else text[:159] + "…"


# A program written with its whole path, `"C:/work/.venv/Scripts/python.exe" -m pytest`: its name says enough.
WHOLE_PATH = re.compile(r"""^(?:&\s*)?(?:(["'])(?:[A-Za-z]:|~)?[\\/](?:[^"']*[\\/])?([^"'\\/]+?)(?:\.exe)?\1|(?:[A-Za-z]:|~)?[\\/](?:[^\s"']*[\\/])?([^\s"'\\/]+?)(?:\.exe)?)(?=\s|$)""", re.I)


def short(text):
    return WHOLE_PATH.sub(lambda path: path[2] or path[3], text)


def checks_in(command, patterns=()):
    """The checks a command runs: {"key": the program and its words, "text": as it was written, "kind",
    "program", "zero" / "nonzero": whether that exit code of the whole line speaks of it, "piped": its
    output went through another program, "own": known by the user's pattern alone, "chain": the checks
    joined by && up to it, of which some failed when the code says so}."""
    rows, found = unwrapped(command), []
    flow = any(FLOW & set(words[:1]) for words, *_ in (*rows, *segments(command)))
    for index, (words, _targets, before, operator, text) in enumerate(rows):
        line = " ".join(words)
        mine = any(pattern and (fnmatch(text, pattern) or fnmatch(line, pattern)) for pattern in patterns)
        kind = known(words) or (TESTS if mine and words else "")
        if not kind:
            continue
        # The line's code is the last program's that ran. After `&&` 0 still speaks of this one too, and
        # anything else may be another's; after `|| exit 1` both do.
        zero = nonzero = not flow and operator != "&"
        chain, earlier, whole = before, index - 1, [short(text)]
        zero = zero and before != "||"  # `x || pytest`: 0 may be the first one's
        while chain in {"&&", "||"} and earlier >= 0:
            # What stood before it may have failed, and this one not have run. Checks before it: some
            # check failed then, and the line is named whole.
            if known(rows[earlier][0]) and chain == "&&":
                whole.insert(0, short(rows[earlier][4]))
            else:
                nonzero = nonzero and program((rows[earlier][0] or [""])[0]) in QUIET
            chain, earlier = rows[earlier][2], earlier - 1
        for next_words, _targets, joined, _after, _text in rows[index + 1:]:
            name = program(next_words[0]) if next_words else ""
            if joined == "&&":
                nonzero = nonzero and name in QUIET | ONLY_SHOW
            elif joined == "||" and (name == "false" or name in {"exit", "return"} and next_words[1:2] not in ([], ["0"])):
                pass
            elif not (joined in {"|", "|&"} and "pipefail" in str(command)):
                zero = nonzero = False
        found.append({"key": line, "text": shown(short(text)), "kind": kind,
                      "program": program(words[0]), "zero": zero, "nonzero": nonzero,
                      "piped": operator in {"|", "|&"}, "own": not known(words), "chain": shown(" && ".join(whole))})
    return found


def outcome(check, told, state="done"):
    """How a check ended: {"result", "code", "passed", "failures", "line", "why"}, each when it is known.
    told: heard() of the command's output. state: the call's, "running" or "interrupted" when it is."""
    code, said, name = told.get("exit_code"), told.get("said") or {}, check["program"]
    family = "node" if name == "deno" else FAMILY.get(name, name)
    rows = [(row, SAYS[key][1]) for key, row in said.items() if key in SAYS and (key == family or name in GENERIC or check["own"])]
    cut = check["piped"] or told.get("short")
    verdicts = [None if ok and cut and not whole else ok for (ok, *_), whole in rows]
    numbers = {"passed": sum(row[1] for row, _ in rows), "failures": sum(row[2] for row, _ in rows),
               "line": next((row[3] for row, _ in sorted(rows, key=lambda one: one[0][0] is not False)), "")}
    found = {key: value for key, value in numbers.items() if value}

    def ended(result, **more):
        return {"result": result, **found, **more}
    if state == "running":
        return ended(RUNNING)
    if told.get("timeout") or state == "interrupted":
        return ended(UNKNOWN, why="timeout" if told.get("timeout") else "stopped")
    if False in verdicts:
        return ended(FAILED, **({"code": code} if code and check["nonzero"] else {}))
    if rows and check["kind"] == TESTS and not any(row[1] or row[0] for row, _ in rows):
        return ended(UNKNOWN, why="no_tests")  # it ran, and there was nothing to run
    if code and check["nonzero"]:
        return ended(FAILED, code=code, text=check["chain"])
    if code == 0 and check["zero"] or (True in verdicts and None not in verdicts):
        return ended(PASSED)
    return ended(UNKNOWN, why="code")


# -- What a command may have changed -----------------------------------------------------------------

NOWHERE = re.compile(r"^(?:/dev/\w+|nul|\$null|/tmp/.*|\$env:te?mp.*)$", re.I)
CHANGES = {"mv", "cp", "rm", "del", "erase", "move", "copy", "ren", "rename", "rename-item", "move-item", "copy-item", "remove-item", "new-item",
           "set-content", "add-content", "out-file", "clear-content", "patch", "touch", "truncate", "dd", "unzip", "tar", "ln", "rsync"}
GIT = {"checkout", "restore", "reset", "apply", "am", "merge", "rebase", "pull", "revert", "cherry-pick", "stash", "clean", "mv", "rm", "switch"}
WRITES = re.compile(r"^(?:--fix|--write|-w|--apply|--unsafe-fixes|--in-place)$|:fix$|^format")


def changes_files(part):
    """Whether a part of a command (unwrapped) may change the project's files, by what it is: for commands
    whose changes the app could not see."""
    words, targets, *_ = part
    if any(target and not NOWHERE.match(target) for target in targets):
        return True
    if not words:
        return False
    name, rest = program(words[0]), words[1:]
    if name in CHANGES or (name == "tee" and any(not NOWHERE.match(word) for word in rest if not word.startswith("-"))):
        return True
    if name in {"sed", "perl"}:
        return any(re.match(r"-[a-zA-Z]*i|--in-place", word) for word in rest)
    if name == "git":
        return bool(GIT & set(rest[:3]))
    if name in FORMATTERS or (rest[:1] and rest[0] in {"format", "fmt"}):
        return not known(words)
    return any(WRITES.search(word) for word in rest[:6])


def harmless(part):
    """A part of a command that surely changes nothing: a check, a print, a move between folders."""
    words, targets, *_ = part
    return not any(target and not NOWHERE.match(target) for target in targets) and (
        not words or bool(known(words)) or program(words[0]) in QUIET | ONLY_SHOW or bool(re.match(r"\$[\w:]+=", words[0])))
