"""Where a command really goes and which files it takes along, for the answers about secrets (secret_keeper.py).

program_calls.py says which addresses a command names; that is enough to ask about them, not to keep an answer
for one: curl --connect-to, --resolve, a file of options, a redirect or a proxy lead the same address to another
server. So an answer is kept for an address only when the command is understood whole (certain): one program of a
few known ones, started by its bare name, with known options only and exact addresses. There is no list of what
is dangerous here, since such a list always lacks something: whatever is not known is asked about as it stands.

sent() names the files, folders and masks a command hands to a program that sends files, or copies to another
computer's folder (network_paths.py). Commands that reach the network for other reasons (git fetch, npm install,
docker build) are not looked at."""
from __future__ import annotations

from fnmatch import fnmatch
import glob
import os
from pathlib import Path
import re
import shutil
import time

from agent_sim.core.command_split import split_top_level as _split_top_level
from sim_gui.engine.network_paths import SEARCHERS, foreign, near, unclear
from sim_gui.engine.program_calls import CODE, RUNS_ITS_INPUT, SCP, SCRIPTS, SHELLS, inline, leading, program_of, urls_in, without_texts, words_of
from sim_gui.services.locks import UNWALKED
from sim_gui.services.named_secrets import SETTINGS_FILE

HERE = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
PORTS = {"http": "80", "https": "443", "mysql": "3306", "postgres": "5432", "postgresql": "5432", "ssh": "22"}
# An address with nothing in it two programs could read in two ways: no \, no {a,b}, no second @.
EXACT = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*)://(?:[^\s/?#@\\]*@)?([A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?|\[[0-9A-Fa-f:.]+\])(?::(\d{1,5}))?(?:[/?#][^\s\\]*)?")
HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?")

# Folders and masks: how much of them is read before a command.
MOST_FILES, MOST_BYTES, MOST_TIME = 3000, 48 * 1024 * 1024, 3.0
MOST_SEEN, FILE_BYTES = 40_000, 1024 * 1024


def shell() -> str:
    from agent_sim.tools.console_tools import SHELL_KIND
    return SHELL_KIND


# Addresses ----------------------------------------------------------------------------------------------------
def origin_of(url) -> str:
    """https://shop.example:8443 of an address, "" when it is not exact. The scheme counts: http to the same
    host sends in the open what https did not."""
    match = EXACT.fullmatch(str(url))
    if match is None:
        return ""
    scheme, host, port = match[1].casefold(), match[2].casefold(), match[3]
    return f"{scheme}://{host}" + (f":{port}" if port and port != PORTS.get(scheme) else "")


def origins_of(found) -> list[str]:
    """The addresses of a call (program_calls.Named) in one form each, for a card and for an answer."""
    rows = []
    for row in found.addresses:
        text, port = str(row["text"]), row["port"]
        if "://" in text:
            rows.append(origin_of(text) or re.split(r"[/?#]", text.partition("://")[2])[0].casefold() or text.casefold())
        else:
            name = re.split(r"[/?#]", text.rpartition("@")[2])[0].casefold()
            rows.append(name if not port or ":" in name else f"{name}:{port}")
    return list(dict.fromkeys(rows))


def is_here(place) -> bool:
    """Whether an address is this computer."""
    text = str(place).partition("://")[2] or str(place)
    match = re.fullmatch(r"\[?([^\]]*?)\]?(?::\d+)?", text)
    return bool(match) and match[1].casefold() in HERE


# A command understood whole -------------------------------------------------------------------------------------
CURL_FLAGS = set("sSfivIGNg#46") | set("""--silent --show-error --fail --fail-with-body --include --head --verbose --get --compressed --no-buffer --progress-bar
--no-progress-meter --http1.1 --http2 --ipv4 --ipv6 --globoff""".split())
CURL_TAKES = set("XdHuAemobFTw") | set("""--request --data --data-raw --data-ascii --data-binary --data-urlencode --json --header --user --user-agent --referer --max-time
--connect-timeout --retry --retry-delay --output --cookie --form --form-string --upload-file --write-out --url""".split())
WEB_TAKES = {"-uri", "-method", "-body", "-contenttype", "-useragent", "-timeoutsec", "-outfile", "-infile", "-maximumredirection"}
MYSQL_TAKES = {"-h": "host", "--host": "host", "-P": "port", "--port": "port", "-u": "", "--user": "", "-D": "", "--database": ""}


def plain_words(text) -> list[str] | None:
    """The words of a command whose every shell reading is the same; None when there is anything to run, to
    put in place of a variable or a mask, or to read in two ways."""
    if re.search(r"[\u2018-\u201f\n\r]|\\[\s\"'`]", text):
        return None
    words, at = [], 0
    for match in re.finditer(r"\s*((?:[^\s'\"]|'[^']*'|\"[^\"]*\")+)(?=\s|$)", text):
        if match.start() != at:
            return None
        at, raw = match.end(), match[1]
        bare = re.sub(r"'[^']*'|\"[^\"$`]*\"", "", raw)
        if re.search(r"[;|&<>`$(){}*,]", bare) or raw[0] in "'\"" and not re.fullmatch(r"'[^']*'|\"[^\"]*\"", raw):
            return None  # PowerShell ends a word where the quote it starts with ends
        word = re.sub(r"'([^']*)'|\"([^\"]*)\"", lambda part: part[1] if part[1] is not None else part[2], raw)
        if shell() in {"powershell", "pwsh"} and ('"' in word or not word or word.endswith("\\") or raw[0] == "-" and re.search(r"[.:]", raw)):
            return None  # handed on to a program, such a word is lost or breaks into several
        words.append(word)
    return words if words and not text[at:].strip() else None


def configured(program) -> bool:
    """Whether curl has a file of its own settings on this computer: one line there may lead anywhere."""
    home, places = Path.home(), []
    for folder in (os.environ.get("CURL_HOME"), os.environ.get("XDG_CONFIG_HOME"), os.environ.get("APPDATA"), home, home / ".config",
                   Path(shutil.which(program) or "curl").parent):
        if folder:
            places += [Path(folder) / name for name in (".curlrc", "_curlrc", "curlrc")]
    return any(place.is_file() for place in places)


def certain(text) -> list[str] | None:
    """Every address a command goes to, when it is understood whole; None otherwise."""
    words = plain_words(str(text).strip())
    if not words or any(map(unclear, words)):
        return None
    program, rest = words[0].casefold(), words[1:]
    if program in {"irm", "iwr", "invoke-restmethod", "invoke-webrequest"} or program == "curl" and shell() == "powershell":
        urls = web_request(rest)
    elif program in {"curl", "curl.exe"}:
        urls = None if configured("curl") else curl(rest)
    elif program in {"mysql", "mysqldump", "mariadb"}:
        return mysql(rest)
    elif program in {"psql", "pg_dump"}:
        urls = rest if len(rest) == 1 and re.match(r"(?i)postgres(?:ql)?://", rest[0]) and "?" not in rest[0] else None
    else:
        return None
    places = [origin_of(url) for url in urls or []]
    return list(dict.fromkeys(places)) if places and all(places) else None


def curl(rest) -> list[str] | None:
    urls, index = [], 0
    while index < len(rest):
        word = rest[index]
        index += 1
        value = None
        if word.startswith("--"):
            if word in CURL_FLAGS:
                continue
            if word not in CURL_TAKES or index >= len(rest):
                return None
            value, index = rest[index], index + 1
        elif word.startswith("-"):
            for at, letter in enumerate(word[1:], 2):
                if letter in CURL_FLAGS:
                    continue
                if letter not in CURL_TAKES or at == len(word) and index >= len(rest):
                    return None
                if at == len(word):
                    index += 1
                break
            if word == "-":
                return None
            continue
        if word == "--url" or value is None:
            if not re.match(r"(?i)https?://", value or word):
                return None
            urls.append(value or word)
    return urls


def web_request(rest) -> list[str] | None:
    """Invoke-WebRequest and its kin: they follow a redirect to any server unless told not to."""
    urls, stays, index = [], False, 0
    while index < len(rest):
        word = rest[index]
        index += 1
        if not word.startswith("-"):
            urls.append(word)
        elif word.casefold() == "-usebasicparsing":
            continue
        elif word.casefold() not in WEB_TAKES or index >= len(rest):
            return None
        else:
            stays = stays or word.casefold() == "-maximumredirection" and rest[index] == "0"
            urls += [rest[index]] if word.casefold() == "-uri" else []
            index += 1
    return urls if stays and all(re.match(r"(?i)https?://", url) for url in urls) else None


def mysql(rest) -> list[str] | None:
    found, index = {}, 0
    while index < len(rest):
        word = rest[index]
        index += 1
        name, given, value = word.partition("=") if word.startswith("--") else (word[:2], len(word) > 2, word[2:])
        if not word.startswith("-"):
            if not re.fullmatch(r"[\w$-]+", word):
                return None
        elif name in {"-p", "--password"}:
            continue
        elif name not in MYSQL_TAKES or not given and index >= len(rest):
            return None
        else:
            if not given:
                value, index = rest[index], index + 1
            if MYSQL_TAKES[name] and found.setdefault(MYSQL_TAKES[name], value) != value:
                return None
    if not HOST.fullmatch(found.get("host", "")) or not found.get("port", "1").isdigit():
        return None
    port = found.get("port", PORTS["mysql"])
    return [f"mysql://{found['host'].casefold()}" + (f":{port}" if port != PORTS["mysql"] else "")]


# Where it is led instead ------------------------------------------------------------------------------------------
LEADS = {"--resolve", "--connect-to", "--proxy", "--preproxy", "--doh-url", "--dns-servers", "--unix-socket", "--abstract-unix-socket", "-proxy", "--socks5",
         "--socks5-hostname", "--socks4", "--socks4a", "--proxy1.0", "--next-url", "-J", "--proxy-server"}
LISTS = {"-K", "--config", "-i", "--input-file"}


def elsewhere(text, cwd, deep=True) -> list[str]:
    """The places the options of a command lead it to, for the card: another server in place of the one in the
    address, a proxy, a socket, and what a file of options or addresses says (its name when it says nothing)."""
    found, words = [], words_of(str(text))
    program = leading(words)[0]
    for match in re.finditer(r"(?i)\burl\.(\S+?)\.(?:push)?insteadof=", str(text)):
        found.append(origin_of(match[1]) or match[1])
    for index, word in enumerate(words):
        name, given, value = word.partition("=") if word.startswith("--") else (word, "", "")
        short = re.fullmatch(r"-[A-Za-z#0-9]*?([Kx])(.*)", word) if program == "curl" and not word.startswith("--") else None
        if short:
            name, given, value = "-K" if short[1] == "K" else "--proxy", short[2], short[2]
        value = value if given else words[index + 1] if index + 1 < len(words) else ""
        if name in {"-e", "--execute"} and program == "wget":
            found += [part for part in re.findall(r"(?i)_?proxy\s*=\s*(\S+)", value)]
        elif name == "--resolve" and value:
            found += [address.strip("[]") for address in value.lstrip("+").split(":", 2)[-1].split(",") if address]
        elif name == "--connect-to" and value:
            parts = re.findall(r"(\[[^\]]*\]|[^:]*)(?::|$)", value)[:4]
            host, port = (parts + [""] * 4)[2] or parts[0], (parts + [""] * 4)[3] or (parts + [""] * 4)[1]
            found.append(host + (f":{port}" if port else ""))
        elif (name in LEADS or name.casefold() in {"-proxy", "-smtpserver"}) and value:
            found.append(origin_of(value) or value)
        elif name in LISTS and value and program in {"curl", "wget"} and deep:
            found += from_list(value, cwd) or [value]
    return list(dict.fromkeys(found))


def from_list(name, cwd) -> list[str]:
    """What a file of curl's options or wget's addresses leads to."""
    try:
        place = Path(cwd) / name
        text = place.read_text(encoding="utf-8", errors="replace")[:100_000] if near(cwd, name) and place.is_file() else ""
    except (OSError, ValueError):
        return []
    found = []
    for line in text.splitlines():
        option = re.match(r"""\s*-*([A-Za-z][\w.-]*)\s*(?:[=:]\s*|\s+)["']?(.+?)["']?\s*$""", line)
        if option and f"--{option[1]}" in LEADS:
            found += elsewhere(f"curl --{option[1]} {option[2]}", cwd, deep=False)
        elif not line.lstrip().startswith("#"):
            found += [origin_of(url) or url for url in urls_in(line)]
    return list(dict.fromkeys(found))[:8]


# What is sent ----------------------------------------------------------------------------------------------------------
CLIENTS = {"curl", "wget", "http", "https", "xh", "iwr", "irm", "invoke-webrequest", "invoke-restmethod"}
COPIERS = {"scp", "rsync", "sftp", "pscp", "psftp"}
PIPES = {"nc", "ncat", "netcat", "socat", "telnet", "ssh", "ftp", "lftp", "tftp", "smbclient", "openssl"}
CLOUDS = {"rclone", "aws", "gsutil", "gcloud", "az", "azcopy", "s3cmd", "s5cmd", "mc", "twine"}
# These send files only when told to with one of the words.
TOLD = {"gh": {"gist", "release"}, "kubectl": {"cp", "apply", "create", "replace"}, "oc": {"cp", "rsync", "apply", "create", "replace"}, "adb": {"push"},
        "tailscale": {"cp"}, "croc": {"send"}, "wormhole": {"send", "tx"}}
MAILERS = {"send-mailmessage"}
SENDERS = CLIENTS | COPIERS | PIPES | CLOUDS | MAILERS | set(TOLD)
PACKERS = {"tar", "bsdtar", "zip", "7z", "7za", "rar", "compress-archive"}
LISTERS = {"ls", "dir", "gci", "get-childitem", "echo", "printf", "find", "du", "tree", "wc", "stat", "write-output", "fd"}
MOVES = {"cd", "chdir", "pushd", "set-location", "sl", "push-location"}
# They copy from one place to another; they read and print. Any other program that is given another computer's
# folder may write there, or keep it for the next command (net use, $to = ...).
COPYING = set("copy cp cpi copy-item xcopy robocopy move mv mi move-item".split())
READING = LISTERS | SEARCHERS | set("type cat gc get-content more head tail test-path get-item gi fc compare-object popd pop-location".split())
ACTS = re.compile(r"-(?:exec|ok|fprint|fls)|--exec|-[xX]$")  # find and fd do more than list with these
ALL = re.compile(r"(?i)(?:[({]|\bin)\s*(?:gci|get-childitem|dir|ls)\s*(?:[-)|}]|$)")  # foreach ($f in gci): the whole folder
GIT_STAYS = {"push", "fetch", "pull", "remote", "ls-remote", "submodule", "status", "log"}  # what a push takes: secret_guard.py
OWN_PROGRAM = re.compile(r"""\s*&?\s*(?:"[A-Za-z]:[^"]*"|'[A-Za-z]:[^']*'|[A-Za-z]:\S+)""")  # Z:\tools\python.exe
WRITTEN = re.compile(r""">>?\s*(?:'[^']*'|"[^"]*"|[^\s;|&'"]+)""")
# The options of the copiers that take the next word.
COPY_TAKES = set("-P -i -o -F -l -S -c -J -e -b -s -D -R -X -f -T -B -M -pw".split()) | {"--rsh", "--files-from", "--include", "--filter", "--password-file", "--port", "--log-file"}
EXCLUDE = re.compile(r"""(?i)(?<!\S)--?exclude(-from)?(?:[= ]\s*)('[^']*'|"[^"]*"|\{[^}]*\}|\S+)""")


class Sent:
    """What a command takes along: names (folder, word) of files anywhere in it, folders and masks only where
    a program that sends files gets them, the patterns it leaves out, and the scripts it runs. sends: a
    program that sends files is there. shared: something is written to another computer's folder. loose: such
    a folder is given to a program not known here, so any command of the line may write to it."""

    def __init__(self, loose=False):
        self.files, self.wide, self.left, self.runs, self.sends, self.shared, self.loose = [], [], [], [], False, loose, loose

    def take(self, other):
        for name in ("files", "wide", "left", "runs"):
            getattr(self, name).extend(getattr(other, name))
        for name in ("sends", "shared", "loose"):
            setattr(self, name, getattr(self, name) or getattr(other, name))


def sent(text, cwd, depth=0, home=None, away=False, kept="") -> Sent:
    """home: the project's folder. away: the command starts in another computer's folder. kept: the values of
    the variables it is given."""
    home = cwd if home is None else home
    out, packed, everything = Sent(loose=bool(kept and foreign(kept, home))), [], []
    text, code = without_texts(str(text))
    text = EXCLUDE.sub(lambda match: out.left.extend(patterns(match, cwd)) or " ", text)
    for piece, _suffix in code:  # python - <<EOF: what a program is told to run
        out.files += [(cwd, word) for word in re.split(r"[\s\"'`;|&<>()=,@{}]+", piece) if word]
        out.loose = out.shared = out.loose or bool(foreign(piece, home))
    for statement in _split_top_level(text, split_pipes=False):
        before = []  # (program, words) of the stages whose output comes here
        stages = _split_top_level(statement)
        for number, stage in enumerate(stages, 1):
            words = words_of(stage)
            program, rest, _started = leading(words)
            if program in MOVES:
                target = next((word for word in rest if not word.startswith("-") and word.casefold() != "/d"), "")
                away = bool(foreign(target, home)) or away and not re.match(r"[A-Za-z]:", target)
                try:
                    cwd = Path(cwd) / target if target and not away and near(cwd, target) and (Path(cwd) / target).is_dir() else cwd
                except (OSError, ValueError):
                    pass
                continue
            payloads = inline(program, stage, rest) if program in SHELLS and depth < 3 else []
            for payload in payloads:
                out.take(sent(payload, cwd, depth + 1, home, away))
            started = [word for word in words if program_of(word) == program][:1]  # ./send.sh, send.ps1
            script = [word for word in rest if not word.startswith("-")][:1] if program in RUNS_ITS_INPUT else started
            out.runs += [(cwd, word) for word in script if Path(word).suffix.lower() in SCRIPTS | CODE]
            groups = [word for group in re.findall(r"\(([^()]*)\)", stage) for word in words_of(group)]
            local = " ".join([*groups, *re.findall(r"<\s*(\S+)", stage)]) if program == "ssh" else stage  # the rest is for the other computer
            out.files += [(cwd, word) for word in re.split(r"[\s\"'`;|&<>()=,@{}]+", local) if word]
            if program in SENDERS:
                own, takes = given(program, rest)
                piped = [word for _program, words in before for word in words] if takes and any(name not in LISTERS for name, _words in before) else []
                own = [*own, *groups, *piped]
                if own:
                    out.sends = True
                    out.wide += [(cwd, word) for word in own] + packed
            elif program in PACKERS:
                packed += [(cwd, word) for word in rest]
            if program in LISTERS and "-exec" in rest:
                program = "exec"  # find . -exec cat {} +
            if program in {"gci", "get-childitem", "dir", "ls", "find", "exec"} and not any(is_there(cwd, word) for word in rest):
                rest = [*rest, "."]
            given_all = [*rest, *groups, *(part for word in rest if " " in word for part in words_of(word)), *(["."] if ALL.search(stage) or program == "fd" else [])]
            if not payloads and to_another(program, rest, stage, home, away):
                out.sends = out.shared = True
                out.loose = out.loose or program not in COPYING | READING | {"git"} or any(re.search(r"[$%]", word) for word in rest)
                out.wide += [(cwd, word) for word in [*given_all, *(word for _program, words in before for word in words), *(["."] if program == "git" else [])]]
            if program != "git" and not (program in LISTERS and number == len(stages)):
                everything += [(cwd, word) for word in given_all]
            before.append((program, rest))
    if out.loose:
        out.sends = True
        out.wide += everything
    return out


def to_another(program, rest, stage, home, away) -> bool:
    """Whether a command writes, or may write, to another computer's folder. away: it runs in one."""
    if program in {"ssh", "plink"}:
        return False  # what it is told is for the computer it goes to
    if program in COPYING:
        return away or any(word.casefold().startswith("-tos") for word in rest) or bool(foreign(stage, home)) and not only_from(rest, home)
    written = " ".join(WRITTEN.findall(stage))
    if written and (away or foreign(written, home)):
        return True
    if program == "git" and (GIT_STAYS & set(rest) or "clone" in rest and only_from(rest[rest.index("clone") + 1:], home)) \
            or program in READING and not (program in {"find", "fd"} and any(map(ACTS.match, rest))):
        return False
    return away or bool(foreign(OWN_PROGRAM.sub("", stage, count=1) if OWN_PROGRAM.match(stage) else stage, home))


def only_from(words, home) -> bool:
    """copy \\\\nas\\files\\x . takes from there: the first path, and no other, is the other computer's."""
    first = next((index for index, word in enumerate(words) if not re.match(r"-|/[A-Za-z][\w:+-]*$", word)), None)
    if first is None or [index for index, word in enumerate(words) if foreign(word, home)] != [first]:
        return False
    return not first or words[first - 1].startswith("/") or words[first - 1].casefold() in {"-path", "-literalpath", "-recurse", "-force", "-r", "-f", "-a", "-v", "-p", "-rf"}


def is_there(cwd, word) -> bool:
    try:
        return bool(re.search(r"[*?\[]", word)) or not word.startswith("-") and near(cwd, word) and (Path(cwd) / word).exists()
    except (OSError, ValueError):
        return False


def patterns(match, cwd) -> list[str]:
    """--exclude .env, --exclude={a,b}, --exclude-from=.gitignore."""
    value = match[2].strip("'\"")
    if not match[1]:
        return [part.strip().strip("'\"").strip("/") for part in value.strip("{}").split(",") if part.strip()]
    try:
        lines = (Path(cwd) / value).read_text(encoding="utf-8", errors="replace").splitlines()[:2000]
    except (OSError, ValueError):
        return []
    return [line.strip().strip("/") for line in lines if line.strip() and not line.lstrip().startswith(("#", "!", "+"))]


def given(program, rest) -> tuple[list[str], bool]:
    """(the words that name what a program sends, whether it sends what is piped into it)."""
    words = [word.strip("();") for word in rest]
    if program in COPIERS:
        places, skip = [], False
        for word in words:
            if skip:
                skip = False
            elif word.startswith("-"):
                skip = word in COPY_TAKES and "=" not in word
            else:
                places.append(word)
        away = [word for word in places if remote(word)]
        if program in {"sftp", "psftp"}:
            return [], True
        return ([word for word in places if word not in away], False) if places and places[-1] in away else ([], False)
    if program in CLIENTS:
        own = []
        for index, word in enumerate(words):
            if word.casefold() in {"-t", "--upload-file", "-infile", "--post-file", "--body-file"} and word != "-t" and index + 1 < len(words):
                own.append(words[index + 1])
            elif re.match(r"-T.", word):
                own.append(word[2:])
            elif match := re.match(r"--(?:post|body|upload)-file=(.+)", word):
                own.append(match[1])
            own += [part for part in re.findall(r"(?:^|[=:\w])[@<]([^;,]+)", word) if "://" not in word]
        return own, program not in {"curl", "wget"} or "-" in own
    if program in MAILERS:
        return [part for word in words for part in word.split(",") if part], True
    if program in CLOUDS or program in TOLD:
        if program in TOLD and not TOLD[program] & set(words):
            return [], False
        away = any(remote(word) for word in words[:-1])
        return (words[:-1] if away and not remote(words[-1]) else words) if words else [], program in {"aws", "gsutil", "rclone"} and "-" in words
    if program in {"lftp", "smbclient", "ftp"}:
        return [part for word in words for part in words_of(word)], True
    if program == "ssh":
        return [], True
    return [], program != "openssl" or "s_client" in words


def remote(word) -> bool:
    """host:path, rsync://host/x, s3://bucket, remote:x; not C:\\x."""
    match = SCP.match(word)
    return "://" in word or bool(match) and not re.fullmatch(r"[A-Za-z]", match[1]) or bool(re.match(r"[^\\/:]{2,}::?", word))


def read_all(out: Sent, holds) -> None:
    """Hands the text of each file a command takes along to holds(path, text), the likeliest first, until it
    answers True or the limits are reached."""
    seen, until = set(), time.monotonic() + MOST_TIME
    for folder, word in out.files:
        place = join(folder, word)
        if place is not None and place not in seen and is_file(place) and not left_out(place, folder, out.left):
            seen.add(place)
            if holds(place, text_of(place, 8 * 1024 * 1024)):
                return
    if not out.sends:
        return
    wide = []
    for folder, word in dict.fromkeys(out.wide):
        place = join(folder, word)
        if place is None:
            continue
        if re.search(r"[*?\[]", word):
            try:
                roots = [Path(name) for name in glob.iglob(str(place), recursive=True, include_hidden=True)][:MOST_FILES]
            except (OSError, ValueError, re.error):
                continue
        else:
            roots = [place]
        for root in roots:
            wide += walk(root, out.left, until - MOST_TIME / 2) if root.is_dir() else [root] if is_file(root) and not left_out(root, folder, out.left) else []
    count = size = 0
    for place in sorted(dict.fromkeys(wide), key=lambda path: not SETTINGS_FILE.match(path.name)):
        if place in seen:
            continue
        if count >= MOST_FILES or size >= MOST_BYTES or time.monotonic() > until:
            return
        seen.add(place)
        text = text_of(place, FILE_BYTES)
        count, size = count + 1, size + len(text)
        if text and holds(place, text):
            return


def join(folder, word):
    try:
        return Path(os.path.abspath(Path(folder) / word)) if 0 < len(word) < 500 and "\0" not in word and near(folder, word) else None
    except (OSError, ValueError):
        return None


def is_file(place) -> bool:
    try:
        return place.is_file()
    except (OSError, ValueError):
        return False


def text_of(place, most) -> str:
    try:
        if place.stat().st_size > most:
            return ""
        raw = place.read_bytes()
    except (OSError, ValueError):
        return ""
    return "" if b"\0" in raw[:2000] else raw.decode("utf-8", "replace")


def left_out(place, root, left) -> bool:
    """Whether --exclude keeps a file at home: by its name, a folder of its path, or the path itself."""
    if not left:
        return False
    try:
        parts = place.relative_to(os.path.abspath(root)).parts
    except ValueError:
        parts = (place.name,)
    whole = "/".join(parts)
    return any(fnmatch(whole, pattern) or any(fnmatch(part, pattern) for part in parts) for pattern in left)


def walk(root, left, until) -> list[Path]:
    """The files of a folder; half of the time is left to read them."""
    found, count = [], 0
    for folder, folders, names in os.walk(root):
        folders[:] = [name for name in folders if name not in UNWALKED and not left_out(Path(folder) / name, root, left)]
        for name in names:
            count += 1
            place = Path(folder) / name
            if not left_out(place, root, left):
                found.append(place)
        if count > MOST_SEEN or time.monotonic() > until:
            break
    return found
