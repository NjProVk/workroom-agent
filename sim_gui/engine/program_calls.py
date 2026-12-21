"""What a tool call names of the network, for the gate of a security program (program_gate.py).

A tool that asks the web names its address in an argument; a command names it somewhere in a line of
shell. Read here: the addresses, the programs that go out past the app's relay (nmap, ping, ssh: they
speak no proxy), the automated scanners, and whether the call takes a way out of its own or the app's
away (a proxy, --noproxy, HTTPS_PROXY emptied).

An address a request carries is not where it goes: Origin: https://evil.test in a header, a link in a
form are what a tester sends to the target. A shell line is not run to be read, so this is a reader's
best guess and no fence: what hides from it still meets the relay when it goes through a proxy. It errs
towards asking: a program known to go past the relay whose targets cannot be read is called blind, and
the user sees the command."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re

from agent_sim.tools.console_tools import _nested_payloads, _split_top_level
from sim_gui.services.program_scope import NOWHERE, WEB

# Programs that reach the network with no word to a proxy, or only when an option of theirs says so.
AROUND = frozenset("""
nmap masscan zmap rustscan naabu unicornscan ping ping6 fping hping3 nping traceroute traceroute6 tracert tracepath mtr pathping arp-scan
arping netdiscover nbtscan nc ncat netcat socat telnet ssh scp sftp rsync mosh autossh ssh-copy-id ftp lftp tftp dig nslookup host whois
dnsrecon dnsenum fierce dnsx massdns shuffledns puredns smbclient smbmap enum4linux enum4linux-ng rpcclient crackmapexec cme netexec nxc
ldapsearch snmpwalk snmpget snmp-check onesixtyone showmount xfreerdp rdesktop mstsc evil-winrm winrs hydra medusa patator ncrack crowbar
openssl sslscan sslyze testssl testssl.sh nuclei httpx katana subfinder amass assetfinder ffuf gobuster feroxbuster dirsearch dirb wfuzz nikto
sqlmap wpscan whatweb wafw00f gau waybackurls hakrawler gospider arjun dalfox commix xsstrike msfconsole msfvenom responder
docker docker-compose podman nerdctl wsl vagrant certutil bitsadmin start-bitstransfer winget test-netconnection tnc test-connection resolve-dnsname
enter-pssession new-pssession invoke-command psexec mysql mysqldump mariadb psql pg_dump redis-cli mongo mongosh sqlcmd cqlsh
explorer xdg-open open chrome google-chrome chromium msedge firefox brave
""".split())
# Of those, the ones that try addresses, words or payloads by themselves: a program may forbid them.
SCANNERS = frozenset("""
nmap masscan zmap rustscan naabu unicornscan hydra medusa patator ncrack crowbar nuclei ffuf gobuster feroxbuster dirsearch dirb wfuzz nikto
sqlmap wpscan arjun dalfox commix xsstrike msfconsole sslscan sslyze testssl testssl.sh enum4linux enum4linux-ng crackmapexec cme netexec nxc
massdns shuffledns puredns dnsenum dnsrecon fierce onesixtyone
""".split())
# Work on this computer unless they name an address: a database's client, a page opened, a file fetched.
LOCAL_TOO = frozenset("""mysql mysqldump mariadb psql pg_dump redis-cli mongo mongosh sqlcmd cqlsh explorer xdg-open open chrome google-chrome
chromium msedge firefox brave certutil rsync invoke-command bitsadmin""".split())
LISTENERS = frozenset({"nc", "ncat", "netcat", "socat"})
SHELLS = frozenset({"bash", "sh", "zsh", "dash", "ksh", "fish", "cmd", "powershell", "pwsh", "iex", "invoke-expression", "eval"})
RUNS_ITS_INPUT = SHELLS | {"python", "python3", "py", "node", "nodejs", "perl", "ruby", "php", "xargs", "ssh", "deno", "bun"}
# They print, search or keep the words they are given; an address there is text.
TEXT_ONLY = frozenset("""
echo printf cat type grep egrep fgrep rg ag ack findstr select-string sls sed awk gawk jq yq tee tee-object set-content add-content out-file
write-output write-host write-verbose sc ac gc get-content sort uniq cut tr wc head tail less more diff cmp find ls dir test [ [[ true false
convertto-json convertfrom-json compare-object measure-object where-object select-object format-list format-table man which where get-command
brew apt apt-get dnf yum pacman choco touch mkdir rm cp mv chmod
""".split())
# Clients of the web: only a word of its own is where they go, and not the word of these options.
CLIENTS = frozenset({"curl", "wget", "http", "https", "xh", "invoke-webrequest", "iwr", "invoke-restmethod", "irm"})
CARRIED = frozenset("""-H --header --proxy-header -d --data --data-raw --data-ascii --data-binary --data-urlencode --json -F --form --form-string
-e --referer -A --user-agent -b --cookie -u --user -o --output -w --write-out --post-data --body-data -U
-headers -body -useragent -contenttype -outfile -credential""".split())
CONTAINERS = frozenset({"docker", "docker-compose", "podman", "nerdctl"})
GIT_REACHES = {"clone", "fetch", "pull", "push", "ls-remote", "submodule", "archive"}
KEYWORDS = {"do", "then", "else", "elif", "if", "while", "until", "for", "foreach", "in", "!", "{", "}", "(", ")", "&", ".", "time", "nohup", "exec",
            "command", "builtin", "setsid", "return"}
# Programs that start another one: their own options, and what these take, are stepped over.
STARTERS = {"sudo": "-u -g -C -h -p -U -D", "doas": "-u -C", "env": "-u -C -S", "timeout": "-s -k --signal --kill-after", "stdbuf": "-i -o -e",
            "nice": "-n", "ionice": "-c -n", "watch": "-n", "xargs": "-a -I -n -P -d -L -E -s", "proxychains": "-f", "proxychains4": "-f",
            "torsocks": "", "torify": "", "sshpass": "-p -f -e", "npx": "-p --package", "uvx": "--from", "pipx": "", "start": "", "start-process": "",
            "winpty": "", "unbuffer": "", "script": "-c", "parallel": "-j -a"}
HELP = {"--help", "-h", "-?", "/?", "--version", "-V", "-version", "version", "help"}

URL = re.compile(r"""(?i)\b(?:[a-z][a-z0-9+.-]*:(?://|\\\\|/\\|\\/)|(?:https?|wss?):[\\/]?(?=[^\s\\/'"]))[^\s'"`<>|]+""")
VARIABLE = re.compile(r"[$`{}]|%\w+%|\*")
MANY = re.compile(r"\d{1,3}(?:[-,]\d{1,3})*(?:\.\d{1,3}(?:[-,]\d{1,3})*){3}")  # nmap's own way to say many addresses
IPV4 = re.compile(r"\d{1,3}(?:\.\d{1,3}){3}")
IPV4_WORD = re.compile(r"\d{1,3}(?:\.\d{1,3}){3}(?:/\d{1,2}|-\d{1,3}(?:\.\d{1,3}){0,3})?(?::\d{1,5})?")
IPV6_WORD = re.compile(r"\[?[0-9A-Fa-f]*:[0-9A-Fa-f:.]*:[0-9A-Fa-f:.]*\]?(?:/\d{1,3}|:\d{1,5})?")
NAME_WORD = re.compile(r"[\w-]+(?:\.[\w-]+)+\.?(?::\d{1,5})?(?:[/?#]\S*)?")
SCP = re.compile(r"(?:[^@/\s:]+@)?(\[[^\]\s]+\]|[^:/\\\s@]{2,}):(?!//)")
# Endings of files that are no country or any other last part of a host's name.
ENDINGS = frozenset("""txt json jsonl xml html htm csv tsv log js mjs cjs ts tsx jsx ps1 psm1 bat cmd yaml yml toml ini conf cfg env lock pcap pcapng
gnmap nse lst dic gz tgz bz2 xz tar rar png jpg jpeg gif svg webp pdf doc docx xls xlsx exe dll msi jar war class php asp aspx jsp pem crt cer
key pub sqlite sqlite3 db sql out tmp bak old bin dat java cpp hpp go rb lua har sarif ipynb""".split())
PROXY_NAMES = r"(?:https?|all|no|ftp|socks)_proxy"
PROXY_READ = re.compile(rf"(?i)(?:\$\{{?|\$env:|%|\bprintenv\s+|\bgrep\s+(?:-\w+\s+)*)['\"]?{PROXY_NAMES}\b['\"]?\}}?%?(?!\s*=[^=])")
PROXY_CHANGED = re.compile(rf"(?i)\b{PROXY_NAMES}\b|\bNODE_USE_ENV_PROXY\b")
OWN_WAY = re.compile(
    r"(?i)\bconfig\s+set\s+\S*proxy\b|\benv\s+(?:-\S+\s+)*(?:-i\b|-\s|--ignore-environment)|\bDefaultWebProxy\b|(?<![\w-])--?no-?proxy\b|\btrust_env\s*=\s*False\b"
    r"|\bProxyHandler\(\s*\{\s*\}\s*\)|\bhttps?\.proxy\b|\buse_proxy\s*=\s*(?:no|off)\b|\bproxychains4?\b|\btorsocks\b|\btorify\b"
    r"|\bproxies\s*=\s*\{|(?<![\w-])--?(?:proxy(?:-server|1\.0|-string)?|preproxy|socks[45]\w*(?:-hostname)?|all-proxy|https?-proxy)(?=[\s=:]|$)")
TCP_CLIENT = re.compile(r"(?i)\b(?:TcpClient|UdpClient)(?:\]?::new)?\s*\(\s*['\"]?([^'\",)\s]+)['\"]?\s*,\s*(\d{1,5})")
DEV_TCP = re.compile(r"/dev/(?:tcp|udp)/([^/\s'\"]+)/(\d{1,5})")
SOCKETS = re.compile(r"\bsocket\b|\bTCPSocket\b|IO::Socket|(?:require\(|from)\s*['\"](?:node:)?(?:net|tls|dgram)['\"]")
CONNECTS = re.compile(r"\bcreate_connection\s*\(|\.(?:connect|connect_ex|sendto)\s*\(|\bTCPSocket\.(?:new|open)\b|IO::Socket::INET\S*->new")
SOCKET_TARGET = re.compile(r"[(\[{]\s*['\"]([\w.:-]+)['\"]\s*,\s*(\d{1,5})\b|\(\s*(\d{1,5})\s*,\s*['\"]([\w.:-]+)['\"]")
SOCAT = re.compile(r"(?i)(?:TCP|UDP|SCTP|OPENSSL|SSL|SOCKS4A?|PROXY)[46]?(?:-CONNECT)?:(\[[^\]]+\]|[^:,\s]+):(\d{1,5})")
SCRIPTS = {".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd"}
CODE = {".py", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl", ".php"}
SCRIPT_BYTES = 200_000
HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_]\w*)\1([^\n]*)\n(.*?)\n[ \t]*\2[ \t]*(?=\n|$)", re.S)
HERE_STRING = re.compile(r"@(['\"])[ \t]*\n(.*?)\n\1@([^\n]*)", re.S)

ADDRESS_KEYS = frozenset("""url urls uri uris href link links address addresses host hosts hostname hostnames domain domains subdomain subdomains target
targets ip ips ip_address server endpoint endpoints base_url site sites website rhost rhosts cidr network networks subnet
asset assets""".split())
ADDRESS_ENDINGS = ("_url", "_uri", "_host", "_hostname", "_domain", "_ip", "_address")
URL_KEYS = frozenset({"url", "urls", "uri", "uris", "href", "endpoint", "base_url", "start_url", "website"})
PORT_KEYS = ("port", "rport", "target_port", "dest_port", "remote_port")
TEXT_KEYS = frozenset("""text content body message messages description comment comments note notes title query queries q prompt markdown html value
summary reason question answer subject data json_data raw_body headers cookies code expression selector""".split())
DATA_KEYS = frozenset("""headers header data json json_data body raw_body payload params query_params form form_data fields files variables cookies""".split())
COMMAND_KEYS = frozenset({"command", "cmd", "cmd_command", "shell_command", "command_line", "commandline"})
BLIND = object()


@dataclass
class Named:
    addresses: list = field(default_factory=list)  # {"text", "port"}: as they stand in the call
    around: list = field(default_factory=list)     # the programs that go past the relay
    scanners: list = field(default_factory=list)
    blind: bool = False                            # one of them, and where it goes cannot be read
    proxy: str = ""                                # what takes the app's way out away, or names another

    def add(self, text, port=None):
        if text and not any(row["text"] == text for row in self.addresses):
            self.addresses.append({"text": text, "port": port})

    def goes(self, program):
        if program not in self.around:
            self.around.append(program)

    def take(self, other: "Named"):
        for row in other.addresses:
            self.add(row["text"], row["port"])
        for program in other.around:
            self.goes(program)
        self.scanners += [name for name in other.scanners if name not in self.scanners]
        self.blind, self.proxy = self.blind or other.blind, self.proxy or other.proxy

    def __bool__(self):
        return bool(self.addresses or self.around or self.proxy)


# Words ---------------------------------------------------------------------------------------------------
def words_of(segment: str) -> list[str]:
    """The words of one command, their quotes taken off."""
    found, word, quote, begun, closed = [], [], "", False, False
    for ch in segment:
        if quote == " ":  # after such an end, nothing more up to the next word
            quote = "" if ch.isspace() else quote
            if quote:
                continue
        if quote:
            if ch == quote:
                quote, closed = "", True
            else:
                word.append(ch)
        elif closed and ch in ")],;":  # ('https://host/page').data: the word ended with its quote
            quote, closed = " ", False
        elif ch in "'\"":
            quote, begun, closed = ch, True, False
        elif ch.isspace():
            if word or begun:
                found.append("".join(word))
            word, begun, closed = [], False, False
        else:
            closed = False
            word.append(ch)
    if word or begun:
        found.append("".join(word))
    return found


def program_of(word: str) -> str:
    name = re.split(r"[\\/]", word.strip("()&;"))[-1].lower()
    return re.sub(r"\.(?:exe|com|bat|cmd)$", "", name)


def urls_in(text: str) -> list[str]:
    found = []
    for match in URL.finditer(text):
        url = match.group(0).rstrip(".,;:!?")
        while url.endswith((")", "]", "}")) and url.count(url[-1]) > url.count({")": "(", "]": "[", "}": "{"}[url[-1]]):
            url = url[:-1].rstrip(".,;:!?")
        if match.group(0).split(":", 1)[0].lower() not in NOWHERE | {"file"}:
            found.append(url)
    return found


def address(word: str, project=None, port=None):
    """The word when it can be an address; BLIND when a variable stands where one would; else None."""
    word = word.strip().strip("'\",;()")
    if URL.match(word):
        where = re.split(r"[/?#]", re.sub(r"^[^:]+:[\\/]*", "", word), maxsplit=1)[0]
        return BLIND if VARIABLE.search(where) else word
    if VARIABLE.search(word):
        return BLIND if not word.startswith("-") and word not in {"{", "}"} else None
    word = word.rpartition("@")[2] if re.fullmatch(r"[^@/\s]*@[^@\s]+", word) else word
    if IPV4_WORD.fullmatch(word) or (word.count(":") > 1 and IPV6_WORD.fullmatch(word)):
        return word
    if MANY.fullmatch(word):
        return BLIND
    if not NAME_WORD.fullmatch(word):
        return None
    last = re.split(r"[:/?#]", word, maxsplit=1)[0].rstrip(".").rpartition(".")[2].lower()
    if last.isdigit() or len(last) < 2 or last in ENDINGS:
        return None
    if project is not None:
        try:
            if (Path(project) / word).exists():
                return None
        except (OSError, ValueError):
            pass
    return word


# Commands --------------------------------------------------------------------------------------------------
def runs_input(line: str) -> bool:
    """Whether a pipeline hands what it is given to a program that runs it."""
    return any(leading(words_of(stage))[0] in RUNS_ITS_INPUT for stage in _split_top_level(line)[1:])


def without_texts(text: str) -> tuple[str, list[tuple[str, str]]]:
    """The command without the texts written into it whole (<<EOF, @'...'@), and those of them that
    are run and not only kept: given to an interpreter (""), or saved as a script the same command
    then runs (the script's ending)."""
    code = []

    def saved(line, after):
        """The ending of a script the line writes, when it is named again after it."""
        for word in words_of(line.replace(">", " ")):
            suffix = Path(word).suffix.lower()
            if suffix in SCRIPTS | CODE and re.search(rf"(?<![\w.-]){re.escape(program_of(word))}\b", after, re.I):
                return suffix
        return None

    def heredoc(match):
        line = text[text.rfind("\n", 0, match.start()) + 1:match.start()] + match.group(3)
        first = leading(words_of((_split_top_level(line) or [""])[0]))[0]
        kept = saved(line, text[match.end():])
        if first not in TEXT_ONLY or runs_input(line) or kept:
            code.append((match.group(4), kept or ""))
        return match.group(3)

    def here_string(match):
        rest = text[:match.start()] + match.group(3) + text[match.end():]
        kept = saved(text[text.rfind("\n", 0, match.start()) + 1:match.start()] + match.group(3), text[match.end():])
        if kept or any(program_of(word) in RUNS_ITS_INPUT for word in words_of(rest)):
            code.append((match.group(2), kept or ""))
        return "''" + match.group(3)
    return HERE_STRING.sub(here_string, HEREDOC.sub(heredoc, text)), code


def leading(words: list[str]) -> tuple[str, list[str], list[str]]:
    """(the program of a command, its arguments, what started it): sudo, env, xargs and the like stand
    before the one that matters."""
    started, index = [], 0
    while index < len(words):
        word = words[index]
        name = program_of(word)
        if name in KEYWORDS or word in KEYWORDS or re.fullmatch(r"[A-Za-z_]\w*=.*", word, re.S):
            index += 1
            continue
        if name in STARTERS and not (name in {"start", "start-process"} and any(URL.match(rest) for rest in words[index + 1:index + 2])):
            started.append(name)
            index += 1
            takes = STARTERS[name].split()
            while index < len(words) and (words[index].startswith("-") or re.fullmatch(r"\d+(?:\.\d+)?[smhd]?", words[index])
                                          or (name in {"pipx"} and words[index] == "run")):
                index += 2 if words[index] in takes else 1
            continue
        if name in {"python", "python3", "py", "ruby", "perl"}:
            # A tool that comes as a script is that tool: python -m sqlmap, python sqlmap.py.
            rest = [word for word in words[index + 1:index + 4] if not word.startswith("-")]
            inner = program_of(rest[0]).removesuffix(".py").removesuffix(".rb").removesuffix(".pl") if rest else ""
            if inner in AROUND:
                return inner, words[words.index(rest[0], index) + 1:], started
        return name, words[index + 1:], started
    return "", [], started


def of_code(text: str) -> Named:
    """Code given to an interpreter in the command itself: the addresses it asks for (one in a header,
    a field or in the middle of a text is what it sends), and the sockets it opens."""
    found = sockets_in(text)
    for match in URL.finditer(text):
        before = text[:match.start()]
        if before[-1:] in "'\"`" and not re.search(r"['\"]\s*:\s*\w?['\"`]$|\]\s*=\s*\w?['\"`]$", before):
            url = urls_in(match.group(0))[:1]
            if url and address(url[0]) is not BLIND:
                found.add(url[0])
        elif not before.strip() or before[-1:].isspace():  # a shell line inside it: os.system('curl https://...')
            line = re.split(r"['\"`\n]", before)[-1]
            if program_of((line.split() or [""])[0]) in CLIENTS | AROUND:
                found.add(urls_in(match.group(0))[0])
    return found


def sockets_in(text: str) -> Named:
    """Connections code makes with no word to a proxy."""
    found = Named()
    if SOCKETS.search(text) and CONNECTS.search(text):
        found.goes("socket")
        for host, port, first, second in SOCKET_TARGET.findall(text):
            found.add(host or second, int(port or first))
        found.blind = not found.addresses
    return found


def of_script(program, word, rest, project, depth) -> Named:
    """What goes past the relay in a script of the project the command runs (an agent writes one and
    then runs it). What goes through the relay is left to it: a script may hold any number of links."""
    found = Named()
    if project is None:
        return found
    names = [word] if Path(program).suffix in SCRIPTS else [name for name in rest if not name.startswith("-")][:1]
    for name in names:
        try:
            path = Path(project) / name
            suffix = path.suffix.lower()
            if suffix not in SCRIPTS | CODE or not path.is_file() or path.stat().st_size > SCRIPT_BYTES:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            continue
        return script(text, suffix, project, depth)
    return found


def script(text, suffix, project, depth) -> Named:
    if suffix in CODE:
        return sockets_in(text)
    found = Named()
    lines = "\n".join(line for line in text.splitlines() if not re.match(r"\s*(?:#|::|rem\b)", line, re.I))
    for statement in _split_top_level(lines, split_pipes=False):
        inner = of_command(statement, project, depth=depth + 1)
        if inner.around:
            found.take(inner)
    return found


def of_command(text, project=None, env=None, remote=False, depth=0) -> Named:
    """env: the variables the call gives the command. remote: it runs on another computer, where
    nothing goes through the app's relay."""
    found, text = Named(), str(text or "")
    changed = next((name for name in env or {} if PROXY_CHANGED.fullmatch(str(name))), "")
    match = PROXY_CHANGED.search(PROXY_READ.sub(" ", text)) or OWN_WAY.search(text)
    found.proxy = changed or (match.group(0).strip(" =") if match else "")
    text, code = without_texts(text)
    for piece, suffix in code:
        found.take(script(piece, suffix, project, depth) if suffix else of_code(piece))
    for host, port in TCP_CLIENT.findall(text):
        found.add(host, int(port))
        found.goes("tcpclient")
    for host, port in DEV_TCP.findall(text):
        found.blind |= bool(VARIABLE.search(host))
        found.add("" if VARIABLE.search(host) else host, int(port))
        found.goes("/dev/tcp")
    for statement in _split_top_level(text, split_pipes=False):
        stages = _split_top_level(statement)
        run = runs_input(statement)
        for stage in stages:
            of_stage(found, stage, project, remote, run, depth)
    if found.proxy and not found.around:
        found.goes(next((name for name in (leading(words_of(stage))[0] for stage in _split_top_level(text)) if name), "") or "shell")
    return found


def of_stage(found: Named, stage: str, project, remote, run, depth):
    """One command of a line, added to found."""
    words = words_of(stage)
    program, rest, started = leading(words)
    payloads = inline(program, stage, rest) if depth < 3 else []
    if program in SHELLS and payloads:
        for payload in payloads:
            found.take(of_command(payload, project, remote=remote, depth=depth + 1))
        return
    if depth < 3:  # $(...) and `...` are run whatever stands around them; (...) and { ... } may be
        bare = re.sub(r"'[^']*'", "''", stage)
        for group in (one or two for one, two in re.findall(r"\$\(([^()]*)\)|`([^`]*)`", bare)):
            found.take(of_command(group, project, remote=remote, depth=depth + 1))
        for group in re.findall(r"(?<!\$)[({]([^(){}]*)[)}]", bare):
            inner = of_command(group, project, remote=remote, depth=depth + 1) if group.strip() else Named()
            if inner.around and program not in AROUND:
                found.take(inner)
        if program in SHELLS or program in RUNS_ITS_INPUT or Path(program).suffix in SCRIPTS:
            found.take(of_script(program, next((word for word in words if program_of(word) == program), ""), rest, project, depth))
    if program in TEXT_ONLY or (not started and stage.lstrip()[:1] in "'\"") or (program == "git" and not set(rest) & GIT_REACHES):
        if run:
            found.take(of_command(" ".join(rest), project, remote=remote, depth=depth + 1) if depth < 3 else of_code(stage))
        return
    for payload in payloads:
        found.take(of_code(payload))
    if program in AROUND and not (rest and set(rest) <= HELP) and (rest or "xargs" in started):
        if past(found, program, rest, started, project, depth):
            return
    if program == "curl" and any(re.fullmatch(r"-[A-Za-z]*x", word) for word in rest):
        found.proxy = found.proxy or "-x"
    own = bool(found.proxy) or remote
    if program in CLIENTS:
        named = visited(rest, project, bare=own)
    elif program in RUNS_ITS_INPUT and payloads:
        named = []  # its code is read above
    else:
        named = [url for url in urls_in(stage) if address(url) is not BLIND]
        named += [word for word in rest if IPV4_WORD.fullmatch(word)]
    for url in named:
        found.add(url)
    secure = [match.group(1) for match in map(SCP.match, rest) if match] if program == "git" else []
    for host in secure:
        found.add(host, 22)
    if secure or any(re.match(r"(?i)(?:ssh|git|svn\+ssh)://", url) for url in named):
        found.goes("ssh")
    elif named and (own or program in {"start", "start-process"}):  # start opens the page in the user's own browser
        found.goes(program or "shell")


def inline(program, stage, rest) -> list[str]:
    """What an interpreter is told to run on its own line: bash -lc '...', cmd /c ..., node -e '...'."""
    if program in SHELLS:
        for index, word in enumerate(rest):
            if re.fullmatch(r"-[A-Za-z]*c", word) and program not in {"cmd", "powershell", "pwsh"}:
                return rest[index + 1:index + 2]
            if word.lower() in {"/c", "/k", "-c", "-command"}:
                return [" ".join(rest[index + 1:])]
        return _nested_payloads(stage)
    if program in RUNS_ITS_INPUT:
        return [rest[index + 1] for index, word in enumerate(rest[:-1]) if word in {"-c", "-e", "-E", "-r", "-p", "--eval", "--print", "eval"}]
    return []


def visited(rest, project, bare) -> list[str]:
    """Where a client of the web goes, not what it carries. bare: names without a scheme count too."""
    found, carried = [], False
    for word in rest:
        if carried or word in CARRIED or word.lower() in CARRIED:
            carried = not carried
        elif URL.match(word):
            found += [url for url in urls_in(word)[:1] if address(url) is not BLIND]
        elif bare and not word.startswith("-"):
            place = address(word, project)
            found += [place] if place not in (None, BLIND) else []
    return found


def past(found: Named, program, rest, started, project, depth) -> bool:
    """A program that goes past the relay: who it is and where it goes. False when this call of it
    reaches nothing (a listener, docker ps, a database on this computer)."""
    if program in LISTENERS and any(re.fullmatch(r"-[A-Za-z]*l[A-Za-z]*", word) or word == "--listen" for word in rest):
        return False
    if program == "socat" and rest and all("LISTEN" in word.upper() or word == "-" or word.startswith("-") for word in rest):
        return False
    if program == "openssl" and (rest[0] if rest else "") not in {"s_client", "s_time", "ocsp"}:
        return False
    if program in CONTAINERS and not {"run", "exec", "pull", "push", "up", "start"} & set(rest[:5]):
        return False
    remote_command = ""
    if program == "wsl" or program == "ssh":
        host, remote_command, rest = remote_parts(program, rest)
    names, blind = [], "xargs" in started
    if program in {"scp", "sftp", "rsync"}:
        for word in rest:
            match = SCP.match(word)
            if match and not re.fullmatch(r"[A-Za-z]", match.group(1)):
                place = address(match.group(1), None)
                if place in (None, BLIND):
                    blind = True
                else:
                    names.append((place, 22))
            elif URL.match(word) or (program == "sftp" and not word.startswith("-")):
                place = address(word, project)
                names += [(place, None)] if place not in (None, BLIND) else []
        if not names and not blind and program != "sftp":
            return False  # a copy on this computer
    else:
        ports = [int(word) for word in rest if word.isdigit() and 0 < int(word) < 65536]
        near = program in {"nc", "ncat", "netcat", "telnet"} and len(ports) == 1
        for word in rest:
            for piece in pieces_of(program, word):
                place = address(piece, project)
                if place is BLIND:
                    blind = True
                elif place:
                    names.append((place, ports[0] if near else 22 if program == "ssh" and ":" not in place and ":" not in word else None))
    inner = of_command(remote_command, project, remote=True, depth=depth + 1) if remote_command and depth < 3 else Named()
    for word in rest if program == "ssh" and depth < 3 else ():
        if word.lower().startswith("proxycommand"):
            inner.take(of_command(re.split(r"[= ]", word, maxsplit=1)[-1], project, depth=depth + 1))
    if not names and not blind and program in LOCAL_TOO:
        return False
    if program == "wsl" and not inner:
        return False
    if program == "docker-compose":
        program = "docker"
    found.goes(program)
    for place, port in names:
        found.add(place, port)
    if program in CONTAINERS:
        for word in rest:
            image = re.split(r"[:@]", program_of(word))[0]
            if image in AROUND:
                found.goes(image)
    found.take(inner)
    found.scanners += [name for name in found.around if name in SCANNERS and name not in found.scanners]
    found.blind = found.blind or blind or not (names or inner.addresses)
    return True


def pieces_of(program, word) -> list[str]:
    """Where in one word an address may stand: after an option's =, after dig's @, between ssh's colons."""
    if URL.match(word) or MANY.fullmatch(word):
        return [word]
    if program == "socat":
        match = SOCAT.match(word)
        return [match.group(1)] if match else []
    if program in SCANNERS and re.fullmatch(r"[\w.-]*[A-Za-z][\w.-]*/\d{1,3}", word):
        return ["*"]  # a name with /24 is the network around it: whose, only a lookup tells
    if program == "dig":
        return [word.lstrip("@")] if not word.startswith(("+", "-")) else []
    if word.startswith("-") or "=" in word:
        value = word.partition("=")[2]
        return [value] if value and not value.isdigit() and not VARIABLE.search(value) else []
    if program == "ssh" and re.fullmatch(r"[^\s/]*:[^\s/]+:\d+", word) and word.count(":") <= 3:  # -L 8080:db.example.com:3306
        return [piece for piece in word.split(":") if not piece.isdigit()]
    return word.split(",") if "," in word else [word]


SSH_TAKES = set("-b -c -D -E -e -F -I -i -l -m -O -o -p -Q -S -w".split())


def remote_parts(program, rest) -> tuple[str, str, list[str]]:
    """(the host, the command given to it, the words that name computers)."""
    if program == "wsl":
        words, index = rest, 0
        while index < len(words) and words[index].startswith("-"):
            index += 2 if words[index] in {"-d", "-u", "--distribution", "--user", "--cd"} else 1
        return "", " ".join(words[index:]), []
    kept, index = [], 0
    while index < len(rest):
        word = rest[index]
        if word in SSH_TAKES:
            kept += [rest[index + 1]] if word == "-o" and index + 1 < len(rest) else []
            index += 2
        elif word.startswith("-"):
            index += 1
        else:
            break
        continue
    taken = {position + 1 for position, word in enumerate(rest) if word in {"-J", "-L", "-R", "-W"}}
    index = next((position for position in range(index, len(rest)) if position not in taken and not rest[position].startswith("-")), len(rest))
    kept += [rest[position] for position in sorted(taken) if position < len(rest)]
    host = rest[index] if index < len(rest) else ""
    return host, " ".join(rest[index + 1:]), ([host] if host else []) + kept


# Other tools -------------------------------------------------------------------------------------------------
def of_tool(args, project=None, commands=True) -> Named:
    """The addresses in a tool's arguments, by the names of the arguments and by what they hold."""
    found = Named()

    def visit(value, key="", port=None, depth=0):
        if depth > 5:
            return
        if isinstance(value, dict):
            near = next((int(value[name]) for name in PORT_KEYS if str(value.get(name) or "").isdigit() and 0 < int(value[name]) < 65536), None)
            for name, inner in list(value.items())[:200]:
                name = str(name).lower().replace("-", "_")
                if name not in DATA_KEYS:  # sent to the address, not addresses to go to
                    visit(inner, name, near, depth + 1)
        elif isinstance(value, (list, tuple)):
            for inner in list(value)[:2000]:
                visit(inner, key, port, depth + 1)
        elif isinstance(value, str) and value.strip():
            judge(value.strip(), key, port)

    def judge(value, key, port):
        if "proxy" in key:
            found.proxy = found.proxy or key
            return
        if key in COMMAND_KEYS and commands:
            found.take(of_command(value, project))
            return
        named = key in ADDRESS_KEYS or key.endswith(ADDRESS_ENDINGS)
        if not named:
            if key not in TEXT_KEYS and re.fullmatch(r"(?i)[a-z][a-z0-9+.-]*://\S+", value) and value.split(":", 1)[0].lower() not in NOWHERE | {"file"}:
                found.add(value, port)
            return
        scheme = value.split(":", 1)[0].lower()
        if scheme in WEB or (key in URL_KEYS and "://" in value and scheme not in NOWHERE | {"file"}):
            found.add(value, port)
            return
        if key in URL_KEYS and scheme not in NOWHERE | {"file"} and value[0] not in "/#?." and "." in value and " " not in value:
            found.add(value, port)
            return
        for piece in re.split(r"[\s,;]+", value) if len(value) < 20000 else [value]:
            place = address(piece, project)
            if place not in (None, BLIND):
                found.add(place, port)
    visit(args if isinstance(args, dict) else {"arguments": args})
    return found
