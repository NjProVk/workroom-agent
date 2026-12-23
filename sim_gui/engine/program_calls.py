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

from agent_sim.core.command_split import nested_payloads as _nested_payloads, split_top_level as _split_top_level
from sim_gui.engine import program_code
from sim_gui.services.program_scope import NOWHERE, WEB

# Programs that reach the network with no word to a proxy, or only when an option of theirs says so.
AROUND = frozenset("""
nmap masscan zmap rustscan naabu unicornscan ping ping6 fping hping3 nping traceroute traceroute6 tracert tracepath mtr pathping arp-scan
arping netdiscover nbtscan nc ncat netcat socat telnet ssh scp sftp rsync mosh autossh ssh-copy-id ftp lftp tftp dig nslookup host whois
dnsrecon dnsenum fierce dnsx massdns shuffledns puredns smbclient smbmap enum4linux enum4linux-ng rpcclient crackmapexec cme netexec nxc
ldapsearch snmpwalk snmpget snmp-check onesixtyone showmount xfreerdp rdesktop mstsc evil-winrm winrs hydra medusa patator ncrack crowbar
openssl sslscan sslyze testssl testssl.sh nuclei httpx katana subfinder amass assetfinder ffuf gobuster feroxbuster dirsearch dirb wfuzz nikto
sqlmap wpscan whatweb wafw00f gau waybackurls hakrawler gospider arjun dalfox commix xsstrike msfconsole msfvenom responder
skipfish w3af wapiti joomscan droopescan ghauri jaeles kr kiterunner aquatone gowitness eyewitness httprobe meg x8 crlfuzz subjack subzy altdns tlsx
zap zap.sh zaproxy zap-cli finger mount sshfs send-mailmessage pscp psftp plink winscp cloudflared ngrok localtunnel bore chisel frpc gost
docker docker-compose podman nerdctl wsl vagrant certutil bitsadmin start-bitstransfer winget test-netconnection tnc test-connection resolve-dnsname
enter-pssession new-pssession invoke-command psexec mysql mysqldump mariadb psql pg_dump redis-cli mongo mongosh sqlcmd cqlsh
explorer xdg-open open chrome google-chrome google-chrome-stable chromium chromium-browser msedge microsoft-edge firefox brave opera vivaldi iexplore
mshta rundll32 invoke-item ii webbrowser wslview sensible-browser x-www-browser www-browser gio kde-open kde-open5 playwright cypress
""".split())
# Of those, the ones that try addresses, words or payloads by themselves: a program may forbid them.
SCANNERS = frozenset("""
nmap masscan zmap rustscan naabu unicornscan hydra medusa patator ncrack crowbar nuclei ffuf gobuster feroxbuster dirsearch dirb wfuzz nikto
sqlmap wpscan arjun dalfox commix xsstrike msfconsole sslscan sslyze testssl testssl.sh enum4linux enum4linux-ng crackmapexec cme netexec nxc
massdns shuffledns puredns dnsenum dnsrecon fierce onesixtyone skipfish w3af wapiti joomscan droopescan ghauri jaeles kr kiterunner x8 crlfuzz
zap zap.sh zaproxy zap-cli
""".split())
# What an MCP server's tool may be named after, and then runs on the server's side.
BEHIND = SCANNERS | {"ping", "traceroute", "ssh", "telnet", "nslookup", "dig", "whois", "subfinder", "amass", "httpx", "katana"}
# Work on this computer unless they name an address: a database's client, a page opened, a file fetched.
LOCAL_TOO = frozenset("""mysql mysqldump mariadb psql pg_dump redis-cli mongo mongosh sqlcmd cqlsh explorer xdg-open open chrome google-chrome
google-chrome-stable chromium chromium-browser msedge microsoft-edge firefox brave opera vivaldi iexplore mshta rundll32 invoke-item ii webbrowser wslview
sensible-browser x-www-browser www-browser gio kde-open kde-open5 playwright cypress mount certutil rsync invoke-command bitsadmin""".split())
LISTENERS = frozenset({"nc", "ncat", "netcat", "socat"})
SHELLS = frozenset({"bash", "sh", "zsh", "dash", "ksh", "fish", "cmd", "powershell", "pwsh", "iex", "invoke-expression", "eval"})
RUNS_ITS_INPUT = SHELLS | {"python", "python3", "py", "node", "nodejs", "perl", "ruby", "php", "xargs", "ssh", "deno", "bun", "at", "batch", "crontab"}
EVALS = {"eval", "iex", "invoke-expression"}  # they run the words they are given
HAND_ON = {"trap", "alias"}  # they keep a command to be run
# They keep one for another time or give it to another user: there it has none of the app's variables, and so no proxy.
LATER = {"at", "batch", "crontab", "schtasks", "register-scheduledtask", "systemd-run", "runas", "launchctl"}
TUNNELS = {"cloudflared", "ngrok", "localtunnel", "bore", "chisel", "frpc", "gost"}  # to servers that no option names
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
            "torsocks": "", "torify": "", "sshpass": "-p -f -e", "npx": "-p --package", "uvx": "--from", "pipx": "", "bunx": "", "pnpx": "",
            "busybox": "", "toybox": "", "winpty": "", "unbuffer": "", "script": "-c", "parallel": "-j -a"}
# Programs that run another one, named after a word of theirs; their options before it that take a word.
RUNNERS = {**dict.fromkeys(("uv", "poetry", "pipenv", "pdm", "hatch", "rye", "conda", "mamba", "micromamba"), {"run"}), "npm": {"exec", "x"},
           "pnpm": {"exec", "dlx"}, "yarn": {"exec", "dlx"}, "bundle": {"exec"}, "kubectl": {"exec"}, "oc": {"exec"}}
RUNNER_TAKES = frozenset("-n --name -p --prefix --with --with-requirements --extra --group --only-group --python --project --directory --env-file --package --cwd".split())
OPENS = {"start", "start-process", "saps"}
# What Start-Process is told besides the program and its arguments: the options that take a word, and the bare ones.
OPEN_TAKES = ("-workingdirectory", "-windowstyle", "-verb", "-credential", "-redirectstandardinput", "-redirectstandardoutput", "-redirectstandarderror", "-environment")
OPEN_BARE = ("-wait", "-nonewwindow", "-passthru", "-loaduserprofile", "-usenewenvironment", "-filepath", "-argumentlist", "-args")
# What PowerShell does with a text in quotes: such a line runs nothing.
WORKED_ON = frozenset("-replace -creplace -ireplace -split -csplit -isplit -join -eq -ne -match -notmatch -like -notlike -in -notin -contains -notcontains -is -as + * = ==".split())
HELP = {"--help", "-h", "-?", "/?", "--version", "-V", "-version", "version", "help"}

URL = re.compile(r"""(?i)\b(?:[a-z][a-z0-9+.-]{0,30}:(?://|\\\\|/\\|\\/)|(?:https?|wss?):[\\/]?(?=[^\s\\/'"]))[^\s'"`<>|]+""")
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
key pub sqlite sqlite3 db sql out tmp bak old bin dat java cpp hpp go rb lua har sarif ipynb nmap list req resp burp ndjson hash hashes""".split())
PROXY_NAMES = r"(?:https?|all|no|ftp|socks)_proxy"
PROXY_READ = re.compile(rf"(?i)(?:\$\{{?|\$env:|%|\bprintenv\s+|\bgrep\s+(?:-\w+\s+)*)['\"]?{PROXY_NAMES}\b['\"]?\}}?%?(?!\s*=[^=])")
PROXY_CHANGED = re.compile(rf"(?i)\b{PROXY_NAMES}\b|\bNODE_USE_ENV_PROXY\b")
OWN_WAY = re.compile(
    r"(?i)\bconfig\s+set\s+\S*proxy\b|\benv\s+(?:-\S+\s+)*(?:-i\b|-\s|--ignore-environment)|\bDefaultWebProxy\b|(?<![\w-])--?no-?proxy\b|\btrust_env\s*=\s*False\b"
    r"|\bProxyHandler\(\s*\{\s*\}\s*\)|\bhttps?\.proxy\b|\buse_proxy\s*=\s*(?:no|off)\b|\bproxychains4?\b|\btorsocks\b|\btorify\b"
    r"|\bUseProxy\s*=\s*(?:\$?false|0)\b|\.Proxy\s*=\s*(?:\$?null|None|\[)|\bunset\s+[\"']?\$|\bEnv:[^\n;]{0,200}\bproxy\b[^\n;]{0,200}\bRemove-Item\b"
    r"|\bproxies\s*=\s*(?:\{|dict\()|(?<![\w-])--?(?:proxy(?:-server|1\.0|-string)?|preproxy|socks[45]\w*(?:-hostname)?|all-proxy|https?-proxy)(?=[\s=:]|$)")
TCP_CLIENT = re.compile(r"""(?i)\b(?:Tcp|Udp|Smtp)Client['"]?\]?(?:::new)?(?:\s*\(|\s+-Arg\w*|(?=\s+['"$]))\s*[@(]*\s*['"]?([^'",)\s;|]+)['"]?(?:\s*,\s*(\d{1,5})\b)?""")
NET_CALL = re.compile(r"""(?i)(?:\.|::)(Connect|ConnectAsync|BeginConnect|GetHost(?:Addresses|Entry|ByName)(?:Async)?|Resolve|SendPingAsync|Send(?:Async)?)\s*\(\s*(?:(['"])([^'"]+)\2|(\$[\w:.]+))"""
                      r"""\s*(,\s*(?:(\d{1,5})\b|\$\w+))?""")
NET_KIND = re.compile(r"(?i)\b(TcpClient|UdpClient|SmtpClient|Sockets\.Socket|Net\.Dns|NetworkInformation\.Ping)\b")
COMPUTER = re.compile(r"""(?i)\s-(?:ComputerName|CN)(?:\s+|:)\s*@?\(?\s*(?:(['"])([^'"]+)\1|([^\s'",;|)]+))""")  # Get-CimInstance … -ComputerName shop
GIT_PAST = re.compile(r"(?i)(?:ssh|git|svn\+ssh)://")
GIT_RUNS = re.compile(r"""(?i)\b(?:core\.(?:sshCommand|gitProxy)|GIT_SSH(?:_COMMAND)?|GIT_PROXY_COMMAND)\s*=\s*(?:(['"])(.*?)\1|(\S+))""")
BLOCK = re.compile(r"(?i)(?:\bscriptblock\]::Create|\.InvokeScript|\.AddScript)\s*(?=\()")  # a text made into a command
PROCESS = re.compile(r"(?i)\bDiagnostics\.Process\]::Start\s*(?=\()")
DEV_TCP = re.compile(r"/dev/(?:tcp|udp)/([^/\s'\"]+)/(\d{1,5})")
# n=/usr/bin/nmap, $n = '…', export N=…, set N=…: what a variable is given in the line itself; and one that stands where a program would.
ASSIGNED = re.compile(r"""(?m)(?:^|[;&|({]|\b(?:export|declare|local|readonly|set)[ \t])[ \t]*(?:\[[\w.]+\][ \t]*)?\$?(?:(?:env|global|script|local):)?(\w+)[ \t]*=(?!=)[ \t]*(?:(["'])(.*?)\2|([^\n;&|]+))""")
EACH = re.compile(r"""(?i)\bfor(?:each)?[ \t]*\(?[ \t]*\$?(\w+)[ \t]+in[ \t]+([^\n;)$(]+)|((?:(["'])[^"'\n]+\4[ \t]*(?:,[ \t]*)?){1,200})\|[ \t]*(?:%|foreach-object)[ \t]*\{""")
NAMES = re.compile(r"\$\{?(?:(?:env|global|script|local):)?(\w+)\}?|%(\w+)%")
CALLED = re.compile(r"""\s*(["']?)(?:\$\{?(?:(?:env|global|script|local):)?(\w+)\}?|%(\w+)%)\1(?=\s*$|\s+(?![-+*/%]?=|[+*/%|<>).&-]\s))""")
ANSWERED = re.compile(r"""\s*(?:\$?\(([^()]*)\)(?:\.\w+)*|`([^`\n]*)`)\s+(?=[^\s|)}=+*<>-]|-\w)""")
VERSIONED = re.compile(r"(python|pypy|ipython|ruby|perl|php|node)w?(\d*)(?:\.\d+)*")  # python3.12, pythonw, node18
CRON = re.compile(r"[\d*/,-]+")
SOCAT = re.compile(r"(?i)(?:TCP|UDP|SCTP|OPENSSL|SSL|SOCKS4A?|PROXY)[46]?(?:-CONNECT)?:(\[[^\]]+\]|[^:,\s]+):(\d{1,5})")
SCRIPTS = {".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd"}
MOST_VALUES = 100  # of one variable that are looked at
AWKS = {"awk", "gawk", "mawk", "nawk"}
FIND_RUNS = {"-exec", "-execdir", "-ok", "-okdir", "-x", "-X", "--exec", "--exec-batch"}
LANGUAGE = {".php": "php", ".rb": "ruby", ".pl": "perl"}
CODE = {".py", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl", ".php"}
SCRIPT_BYTES = 200_000
HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_]\w*)\1([^\n]*)\n(.*?)\n[ \t]*\2[ \t]*(?=\n|$)", re.S)
HERE_STRING = re.compile(r"@(['\"])[ \t]*\n(.*?)\n\1@([^\n]*)", re.S)

ADDRESS_KEYS = frozenset("""url urls uri uris href link links address addresses host hosts hostname hostnames domain domains subdomain subdomains target
targets ip ips ip_address server endpoint endpoints base_url site sites website rhost rhosts cidr network networks subnet
asset assets scope scopes seed seeds destination dest dst host_name domain_name""".split())
ADDRESS_ENDINGS = ("_url", "_uri", "_host", "_hostname", "_domain", "_ip", "_address")
URL_KEYS = frozenset({"url", "urls", "uri", "uris", "href", "endpoint", "base_url", "start_url", "website"})
PORT_KEYS = ("port", "rport", "target_port", "dest_port", "remote_port")
OTHER_PORTS = ("proxy", "local", "listen", "source", "src", "callback", "lport")
# Words a tool hands on to the program behind it, and the options there whose value is no destination.
HANDED_ON = frozenset({"args", "arguments", "additional_args", "extra_args", "command_args", "cli_args", "flags", "options", "parameters"})
GIVEN = frozenset("""-H --header --headers --data --data-raw --data-ascii --data-binary --data-urlencode --json --form --form-string --referer --user-agent
--cookie --body --post-data --body-data""".split())
OUTPUT = re.compile(r"-o[A-Z]?|-out|--out(?:put)?(?:-\w+)?")
LISTS_OF_TARGETS = ("list", "input", "input_file", "targets_file", "hosts_file", "file")
# A whole HTTP request given as text: where it goes is in its first line or its Host line.
WHOLE_REQUEST = re.compile(r"\s*(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|CONNECT|TRACE)[ \t]+(\S+)[ \t]+HTTP/\d(?:\.\d)?[ \t]*\r?\n(.*)", re.S | re.I)
HOST_LINE = re.compile(r"^host[ \t]*:[ \t]*(\S+)", re.I | re.M)
SAID = frozenset({"text", "note", "notes", "message", "messages", "description", "comment", "comments", "title", "summary", "answer", "markdown", "html"})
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
    folders: list = field(default_factory=list)    # the computers whose folders it names (\\\\server\\share); "" for one not read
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
        self.folders += [host for host in other.folders if host not in self.folders]
        self.blind, self.proxy = self.blind or other.blind, self.proxy or other.proxy

    def __bool__(self):
        return bool(self.addresses or self.around or self.proxy)


# Words ---------------------------------------------------------------------------------------------------
def words_of(segment: str) -> list[str]:
    """The words of one command, their quotes taken off."""
    found, word, quote, begun, closed = [], [], "", False, False
    for at, ch in enumerate(segment):
        if quote == " ":  # after such an end, nothing more up to the next word
            quote = "" if ch.isspace() else quote
            if quote:
                continue
        if quote:
            if ch == quote:
                quote, closed = "", True
            else:
                word.append(ch)
        elif closed and ch == "," and segment[at + 1:at + 2] in ("'", '"'):  # '-sV','shop.example': two words of a list
            found.append("".join(word))
            word, begun, closed = [], False, False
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
    name = re.sub(r"\.(?:exe|com|bat|cmd)$", "", re.split(r"[\\/]", word.strip("()&;"))[-1].lower())
    kind = VERSIONED.fullmatch(name)
    if not kind:
        return name
    return "python3" if kind[1] in {"pypy", "ipython"} or kind[1] == "python" and kind[2] == "3" else kind[1]


def line_of(words) -> str:
    """The words as a line again, those with a space in quotes."""
    return " ".join(f"'{word}'" if not word or re.search(r"[\s;&|()]", word) and "'" not in word else f'"{word}"' if re.search(r"[\s;&|()]", word) else word for word in words)


def is_program(word: str) -> bool:
    """Whether a word is surely a program to run: one known here, or a path to one."""
    if not word or URL.match(word) or "\n" in word:
        return False
    name = program_of(word)
    if name in AROUND | CLIENTS | RUNS_ITS_INPUT | OPENS or name in STARTERS or name == "git":
        return True
    return bool(re.search(r"(?i)\.(?:exe|com|bat|cmd|ps1|sh)$", word) and re.fullmatch(r"[^|;<>\"']+", word) or re.fullmatch(r"(?:\.{0,2}/|~/)[\w.@/+-]+", word))


def known_in(text: str) -> str:
    """The first program that goes past the relay among the words of an expression: (Get-Command nmap).Source."""
    return next((name for name in map(program_of, re.findall(r"[\w./\\:$-]*\w", text)) if name in AROUND), "")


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
    return any(map(takes_lines, _split_top_level(line)[1:]))


def takes_lines(stage: str) -> bool:
    program, rest, _started = leading(words_of(stage))
    if program == "wsl":  # its own shell, or the one it is told to start
        inner = remote_parts(program, rest)[1]
        return not inner or leading(words_of(inner))[0] in RUNS_ITS_INPUT
    return program in RUNS_ITS_INPUT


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
    if len(words) > 5 and all(map(CRON.fullmatch, words[:5])):  # a line of a crontab
        index = 5
    while index < len(words):
        word = words[index]
        name = program_of(word)
        if name in KEYWORDS or word in KEYWORDS or re.fullmatch(r"[A-Za-z_]\w*=.*", word, re.S):
            index += 1
            continue
        if name in OPENS:
            program, rest = opened(name, words[index + 1:])
            return program, rest, started if program == name else [*started, name]
        after = next((at for at in range(index + 1, min(index + 4, len(words))) if words[at] in RUNNERS[name]), 0) if name in RUNNERS else 0
        if after:
            started.append(name)
            index = after + 1
            if name in {"kubectl", "oc", "npm"} and "--" in words[index:]:
                index = words.index("--", index) + 1
            while index < len(words) and words[index].startswith("-"):
                index += 2 if words[index] in RUNNER_TAKES else 1
            continue
        if name in STARTERS:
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


def opened(name, words) -> tuple[str, list[str]]:
    """What start and Start-Process start: a program with its arguments, or a page, which is opened by themselves."""
    kept, index = [], 0
    while index < len(words):
        word, option = words[index], words[index].lower().partition(":")[0]
        index += 1
        if len(option) > 2 and any(known.startswith(option) for known in OPEN_BARE):
            kept += [value] if (value := word.partition(":")[2]) else []
        elif len(option) > 2 and any(known.startswith(option) for known in OPEN_TAKES):
            index += ":" not in word
        elif re.fullmatch(r"/[A-Za-z]+", word) and not any(map(is_program, kept)):  # cmd: start "a title" /b /d C:\\x …
            index += word.lower() in {"/d", "/node", "/affinity"}
        elif word:
            kept.append(word)
    # start "a title" program …: the title is no program, and one follows.
    if len(kept) > 1 and not (is_program(kept[0]) or URL.match(kept[0])) and any(is_program(word) or URL.match(word) for word in kept[1:2]):
        kept.pop(0)
    if not kept or URL.match(kept[0]):
        return name, kept
    return program_of(kept[0]), [part for word in kept[1:] for part in (words_of(word) if " " in word else [word])]


def of_code(text: str, program="", project=None, depth=0) -> Named:
    """Code given to an interpreter in the command itself: the addresses it asks for (one in a header,
    a field or in the middle of a text is what it sends), and what it reaches with no word to a proxy."""
    found = reached(text, program, project, depth)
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


def reached(text: str, program="", project=None, depth=0) -> Named:
    """What code reaches with no word to a proxy (program_code.py): by itself, and by the commands it runs."""
    found, text = Named(), program_code.plainly(text)
    found.folders += program_code.shares(text)
    for name, places, blind in program_code.ways(text, php=program == "php" or "<?php" in text[:2000]):
        found.goes(name)
        found.blind = found.blind or blind
        for host, port in places:
            found.add(host, port)
    for line in program_code.commands(text, ticks=program in {"php", "ruby", "perl"}) if depth < 3 else ():
        inner = of_command(line, project, depth=depth + 1)
        if inner.around or inner.folders:
            found.take(inner)
    return found


def of_script(program, word, rest, project, depth) -> Named:
    """What goes past the relay in a script of the project the command runs (an agent writes one and
    then runs it). What goes through the relay is left to it: a script may hold any number of links."""
    found = Named()
    if project is None:
        return found
    names = [word] if Path(program).suffix in SCRIPTS else [name for name in rest if not name.startswith("-")][:1]
    for name in names:
        if not near(project, name):
            continue  # on another computer: to look at it is to call there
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
        return reached(text, LANGUAGE.get(suffix, ""), project, depth)
    found = Named()
    lines = "\n".join(line for line in text.splitlines() if not re.match(r"\s*(?:#|::|rem\b)", line, re.I))
    values = assigned(lines)
    for statement in _split_top_level(lines, split_pipes=False):
        inner = of_command(statement, project, depth=depth + 1, values=values)
        if inner.around or inner.folders:
            found.take(inner)
    return found


# What a line says of itself -----------------------------------------------------------------------------------
def assigned(text: str) -> dict[str, list[tuple[str, bool]]]:
    """What the variables of a line are given in it: a name -> (the text, whether it is one whole text in quotes)."""
    found = {}

    def given(name, texts):
        rows = found.setdefault(name.casefold(), [])
        rows += texts[:MOST_VALUES - len(rows)]
    for name, _quote, whole, loose in ASSIGNED.findall(text) if "=" in text else ():
        given(name, [(whole, True) if whole else (loose.strip(), False)])
    for name, words, piped, _quote in EACH.findall(text) if "for" in text.lower() or "|" in text else ():  # for h in a b; 'a','b' | % { $_ }
        given(name or "_", [(word.strip(","), True) for word in words_of(words or piped)])
    return found


def filled(piece: str, values) -> list[str]:
    """A word with the variable in it put to each value it is given in the line."""
    names = {match[1] or match[2] for match in NAMES.finditer(piece)}
    given = values.get(next(iter(names)).casefold(), []) if len(names) == 1 else []
    return [NAMES.sub(lambda _match, text=text: text, piece) for text, _whole in given if not VARIABLE.search(text)]


def spelled(stage: str, values) -> str:
    """A stage whose program is a variable ($nmap, "$N") or the answer of another command ($(which nmap)), with that
    program in its place, when it is one of those that go past the relay."""
    match = CALLED.match(stage)
    if match:
        name = match[2] or match[3]
        for text, whole in values.get(name.casefold(), []):
            if is_program(text) and (whole or not re.search(r"\s", text)):
                return f"'{text}' {stage[match.end():]}"
            if leading(words_of(text))[0] in AROUND | SHELLS and not re.match(r"[$(@{\[]", text):
                return f"{text} {stage[match.end():]}"  # CMD="nmap -sV shop.example"; $CMD
            if not whole and (program := known_in(text)):
                return f"{program} {stage[match.end():]}"
        program = known_in(name.replace("_", " "))
        return f"{program} {stage[match.end():]}" if program else stage
    match = ANSWERED.match(stage)
    program = known_in(match[1] or match[2] or "") if match else ""
    return f"{program} {stage[match.end():]}" if program else stage


def is_value(stage: str) -> bool:
    """Whether a stage that begins with a quote is a text ('https://…' | Out-File a.txt) and not a program named in quotes."""
    match = re.match(r"""\s*(['"])(.*?)\1(\S*)\s*(\S*)""", stage, re.S)
    return bool(match) and (bool(match[3]) or not is_program(match[2]) or match[4].lower() in WORKED_ON)


def near(folder, name) -> bool:
    from sim_gui.engine.network_paths import near as looked_at  # it reads a command with without_texts()
    return looked_at(folder, name)


def folders_in(line, project=None) -> list[str]:
    """The other computers whose folders a line of shell names: \\\\server\\share is opened like any file, past the
    relay. A drive the user has made of one is theirs; the code in the line is read as code (reached())."""
    from sim_gui.engine.network_paths import foreign, host_of, shares
    if not re.search(r"[\\/]{2}", line):
        return []
    for stage in _split_top_level(line):
        program, rest, _started = leading(words_of(stage))
        for payload in inline(program, stage, rest) if program in RUNS_ITS_INPUT and program not in SHELLS else rest if program in AWKS else ():
            line = line.replace(payload, " ") if payload else line
    named = shares(line)
    return list(dict.fromkeys("" if VARIABLE.search(host_of(folder)) else host_of(folder) for folder in foreign(line, str(project or "")) if folder in named))


def of_net(found: Named, text: str, project, depth, values):
    """What PowerShell connects to by .NET's own classes, and what it starts by them."""
    kind = NET_KIND.search(text)
    for host, port in TCP_CLIENT.findall(text):
        found.blind |= bool(VARIABLE.search(host))
        found.add("" if VARIABLE.search(host) else host, int(port) if port else None)
        found.goes("tcpclient")
    for call, _quote, host, variable, second, port in NET_CALL.findall(text):
        if not kind and not (second and "connect" in call.lower()):
            continue
        found.goes(kind[1].rpartition(".")[2].lower() if kind else "socket")
        found.blind |= bool(variable or VARIABLE.search(host))
        found.add("" if VARIABLE.search(host) else host, int(port) if port else None)
    for match in list(BLOCK.finditer(text))[:50] if depth < 2 else ():
        given = program_code.inside(text, match.end()).strip()
        whole, name = program_code.LITERAL.fullmatch(given), CALLED.fullmatch(given)
        lines = [whole["text"]] if whole else [line for line, _whole in values.get((name[2] or name[3]).casefold(), [])[:5]] if name else []
        for line in lines:
            found.take(of_command(line, project, depth=depth + 1, values=values))
    for match in PROCESS.finditer(text):
        words = [word["text"] for word in program_code.LITERAL.finditer(program_code.inside(text, match.end()))]
        if words and URL.match(words[0]):
            found.goes("start")
            found.add(words[0])
        elif words and depth < 3:
            found.take(of_command(line_of(words[:1]) + " " + " ".join(words[1:]), project, depth=depth + 1))


def of_command(text, project=None, env=None, remote=False, depth=0, values=None) -> Named:
    """env: the variables the call gives the command. remote: it runs on another computer, where
    nothing goes through the app's relay. values: what its variables were given before it (assigned())."""
    found, text = Named(), str(text or "")
    changed = next((name for name in env or {} if PROXY_CHANGED.fullmatch(str(name))), "")
    match = PROXY_CHANGED.search(PROXY_READ.sub(" ", text)) or OWN_WAY.search(text)
    found.proxy = changed or (match.group(0).strip(" =") if match else "")
    text, code = without_texts(text)
    found.folders += folders_in(text, project)
    takers = {leading(words_of(stage))[0] for stage in _split_top_level(text)} if code else set()
    for piece, suffix in code:
        found.take(script(piece, suffix, project, depth) if suffix else of_code(piece, next(iter(takers & {"php", "ruby", "perl"}), ""), project, depth))
        if not suffix and takers & SHELLS and depth < 3:
            found.take(script(piece, ".sh", project, depth))
        if not suffix and takers & {"ssh", "wsl", *LATER} and depth < 3:
            found.take(of_command(piece, project, remote=True, depth=depth + 1))
    values = {**(values or {}), **assigned(text)}
    of_net(found, text, project, depth, values)
    for host, port in DEV_TCP.findall(text):
        found.blind |= bool(VARIABLE.search(host))
        found.add("" if VARIABLE.search(host) else host, int(port))
        found.goes("/dev/tcp")
    for statement in _split_top_level(text, split_pipes=False):
        stages = _split_top_level(statement)
        run = runs_input(statement)
        # The lines a pipe hands to a shell elsewhere are run there; what makes them is run here.
        away = remote or any(leading(words_of(stage))[0] in LATER | {"ssh", "wsl"} for stage in stages[1:])
        for stage in stages:
            of_stage(found, spelled(stage, values), project, remote, run, away, depth, values)
    if found.proxy and not found.around:
        found.goes(next((name for name in (leading(words_of(stage))[0] for stage in _split_top_level(text)) if name), "") or "shell")
    return found


def of_stage(found: Named, stage: str, project, remote, run, away, depth, values):
    """One command of a line, added to found. run: a later one runs the text this one prints; away: on another computer."""
    words = words_of(stage)
    program, rest, started = leading(words)
    if program in LATER:
        kept_for_later(found, program, rest, run, project, depth, values)
        return
    if program in HAND_ON:
        for word in rest if depth < 3 else ():
            inner = of_command(word.partition("=")[2] if program == "alias" else word, project, remote=remote, depth=depth + 1, values=values) if " " in word else Named()
            if inner.around or inner.folders:
                found.take(inner)
        return
    payloads = inline(program, stage, rest) if depth < 3 else []
    for word in rest[:20] if program in SHELLS and depth < 2 else ():  # iex $cmd, bash -c "$CMD"
        name = CALLED.fullmatch(word)
        for text, _whole in values.get((name[2] or name[3]).casefold(), [])[:5] if name else ():
            inner = of_command(text, project, remote=remote, depth=depth + 1, values=values)
            found.take(inner)
            found.blind = found.blind or bool(inner.around)  # it may have been given more since
    if program in SHELLS and payloads:
        for payload in payloads:
            found.take(of_command(payload, project, remote=remote, depth=depth + 1, values=values))
        return
    if program in {"find", "fd", "fdfind"} and depth < 3:
        for index, word in enumerate(rest):
            if word in FIND_RUNS:
                line = line_of(rest[index + 1:]).split(" + ")[0].rstrip("\\ +")
                found.take(of_command(line, project, remote=remote, depth=depth + 1, values=values))
                break
    if program in AWKS:
        for word in rest:
            found.take(reached(word, program, project, depth))
    if depth < 3:  # $(...) and `...` are run whatever stands around them; (...) and { ... } may be
        bare = re.sub(r"'[^']*'", "''", stage)
        for group in (one or two for one, two in re.findall(r"\$\(([^()]*)\)|`([^`]*)`", bare)):
            found.take(of_command(group, project, remote=remote, depth=depth + 1, values=values))
        for group in re.findall(r"(?<!\$)[({]([^(){}]*)[)}]", bare):
            inner = of_command(group, project, remote=remote, depth=depth + 1, values=values) if group.strip() else Named()
            if inner.around and program not in AROUND:
                found.take(inner)
        if program in SHELLS or program in RUNS_ITS_INPUT or Path(program).suffix in SCRIPTS:
            found.take(of_script(program, next((word for word in words if program_of(word) == program), ""), rest, project, depth))
    for _quote, whole, bare in GIT_RUNS.findall(stage) if program == "git" and depth < 3 else ():
        found.take(of_command(whole or bare, project, remote=remote, depth=depth + 1, values=values))
    value = not started and stage.lstrip()[:1] in "'\"" and is_value(stage)
    named_remote = program == "git" and "remote" in rest[:3] and {"add", "set-url"} & set(rest)
    if program in TEXT_ONLY or value or (program == "git" and not set(rest) & GIT_REACHES and not named_remote):
        if run:
            line = " ".join(words if value else rest)
            found.take(of_command(line, project, remote=away, depth=depth + 1, values=values) if depth < 3 else of_code(stage))
        return
    if "-" in program and program not in AROUND:  # Get-CimInstance and its kin ask another computer, past any proxy
        for _quote, whole, bare in COMPUTER.findall(stage):
            host = whole or bare
            if host.casefold() not in {".", "localhost", "$env:computername"}:
                found.goes(program)
                found.blind |= bool(VARIABLE.search(host))
                found.add("" if VARIABLE.search(host) else host)
    for payload in payloads:
        found.take(of_code(payload, program, project, depth))
    if program in AROUND and not (rest and set(rest) <= HELP) and (rest or "xargs" in started):
        if past(found, program, rest, started, project, depth, values):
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
        if named_remote:  # over https git takes the app's proxy when it goes there, and the relay looks at the address then
            named = [url for url in named if GIT_PAST.match(url)]
    for url in named:
        found.add(url)
    secure = [match.group(1) for match in map(SCP.match, rest) if match] if program == "git" else []
    for host in secure:
        found.add(host, 22)
    if secure or any(map(GIT_PAST.match, named)):
        found.goes("ssh")
    elif named and (own or program in OPENS):  # start opens the page in the user's own browser
        found.goes(program or "shell")


def kept_for_later(found: Named, program, rest, run, project, depth, values):
    """A command given to be run at another time or by another user: what it reaches from there, or that it cannot be read."""
    first = rest[0].lower() if rest else ""
    idle = {"schtasks": not {"/create", "/change", "/run"} & set(map(str.lower, rest)), "crontab": first in {"-l", "-r"} or not rest and not run, "at": not rest or bool(re.fullmatch(r"-[lqcrdv]", first)),
            "launchctl": first not in {"submit", "load", "bootstrap", "start", "kickstart"}}
    if idle.get(program, not rest and program != "register-scheduledtask") or set(rest) <= HELP and rest:
        return
    found.goes(program)
    lines = [word for word in rest if " " in word]
    if program == "systemd-run":
        lines = [line_of(rest[next((at for at, word in enumerate(rest) if not word.startswith("-")), len(rest)):])]
    for line in lines if depth < 3 else ():
        found.take(of_command(line, project, remote=True, depth=depth + 1, values=values))
    found.blind = found.blind or not found.addresses


def inline(program, stage, rest) -> list[str]:
    """What an interpreter is told to run on its own line: bash -lc '...', cmd /c ..., node -e '...'."""
    if program in EVALS:
        return [line] if (line := " ".join(word for word in rest if word.lower() != "-command")) else []
    if program in SHELLS:
        for index, word in enumerate(rest):
            if re.fullmatch(r"-[A-Za-z]*c", word) and program not in {"cmd", "powershell", "pwsh"}:
                return rest[index + 1:index + 2]
            if program == "cmd" and word.lower() in {"/c", "/k"}:  # as it stands: cmd takes the quotes round the whole of it off
                line = re.split(r"(?i)(?:^|\s)/[ck](?=[\s\"])", stage, maxsplit=1)[-1].strip()
                return [line[1:-1] if line.startswith('""') and line.endswith('"') or re.fullmatch(r'"[^"]*"', line) else line]
            if word.lower() in {"/c", "/k", "-c", "-command"}:
                return [rest[index + 1] if len(rest) == index + 2 else line_of(rest[index + 1:])]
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


def past(found: Named, program, rest, started, project, depth, values) -> bool:
    """A program that goes past the relay: who it is and where it goes. False when this call of it
    reaches nothing (a listener, docker ps, a database on this computer). Where a variable stands for the
    target, what the line itself gives it is judged too; it stays blind, for more may be given to it."""
    if program in LISTENERS and any(re.fullmatch(r"-[A-Za-z]*l[A-Za-z]*", word) or word == "--listen" for word in rest):
        return False
    if program == "socat" and rest and all("LISTEN" in word.upper() or word == "-" or word.startswith("-") for word in rest):
        return False
    if program == "openssl" and (rest[0] if rest else "") not in {"s_client", "s_time", "ocsp"}:
        return False
    if program in CONTAINERS and not {"run", "exec", "pull", "push", "up", "start"} & set(rest[:5]):
        return False
    if program in TUNNELS:
        found.goes(program)
        found.blind = True
        return True
    remote_command = ""
    if program == "wsl" or program == "ssh":
        host, remote_command, rest = remote_parts(program, rest)
    names, blind = [], "xargs" in started
    if program == "send-mailmessage":  # the letter's own addresses are no computers
        servers = [address(rest[index + 1]) for index, word in enumerate(rest[:-1]) if re.fullmatch(r"(?i)-smtp\w*", word)]
        names, blind = [(place, 25) for place in servers if place not in (None, BLIND)], None in servers or BLIND in servers or not servers
    elif program in {"scp", "sftp", "rsync", "pscp", "psftp"}:
        for index, word in enumerate(rest):
            if index and rest[index - 1] == "-J":  # by way of another one
                names += [(place, 22) for hop in word.split(",") if (place := address(hop)) not in (None, BLIND)]
                continue
            match = SCP.match(word)
            if match and not re.fullmatch(r"[A-Za-z]", match.group(1)):
                place = address(match.group(1), None)
                if place in (None, BLIND):
                    blind = True
                else:
                    names.append((place, 22))
            elif URL.match(word) or (program in {"sftp", "psftp"} and not word.startswith("-")):
                place = address(word, project)
                names += [(place, None)] if place not in (None, BLIND) else []
        if not names and not blind and program not in {"sftp", "psftp"}:
            return False  # a copy on this computer
    else:
        ports = [int(word) for word in rest if word.isdigit() and 0 < int(word) < 65536]
        one_port = program in {"nc", "ncat", "netcat", "telnet"} and len(ports) == 1
        told = set()
        for index, word in enumerate(rest):
            if program != "ssh" and index and OUTPUT.fullmatch(rest[index - 1]):
                continue  # the file it writes to
            for piece in pieces_of(program, word):
                if piece in told:
                    continue
                told.add(piece)
                place = address(piece, project)
                blind = blind or place is BLIND
                for place in [place] if place not in (None, BLIND) else [one for text in filled(piece, values) if (one := address(text, project)) not in (None, BLIND)]:
                    names.append((place, ports[0] if one_port else 22 if program == "ssh" and ":" not in place and ":" not in word else None))
    inner = of_command(remote_command, project, remote=True, depth=depth + 1) if remote_command and depth < 3 else Named()
    for word in rest if program in {"ssh", "scp", "sftp"} and depth < 3 else ():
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
            if " " in word and depth < 3:  # sh -c 'nmap …'
                within = of_command(word, None, remote=True, depth=depth + 1)
                if within.around:
                    inner.take(within)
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
    share = re.match(r"(?:smb:)?//([^/\s]+)|([\w.-]+):/", word) if program in {"mount", "sshfs", "smbclient", "gio"} else None
    if share:  # //server/share, server:/export
        return [share[1] or share[2]]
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
        return "", given_whole(words[index:]), []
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
    return host, given_whole(rest[index + 1:]), ([host] if host else []) + kept


def given_whole(words) -> str:
    """The command after ssh's host, or wsl's options: one word may be the whole of it."""
    return words[0] if len(words) == 1 else line_of(words)


# Other tools -------------------------------------------------------------------------------------------------
def key_of(name) -> str:
    """An argument's name in one style: target-host, targetHost and TargetHost are target_host."""
    plain = str(name).lower().replace("-", "_")
    return plain if plain in ADDRESS_KEYS else re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", str(name)).lower().replace("-", "_")


def port_of(args: dict) -> int | None:
    """The port a call names beside its host."""
    ports = {name: int(value) for name, value in args.items() if (name in PORT_KEYS or name.endswith("_port")) and not name.startswith(OTHER_PORTS)
             and str(value or "").isdigit() and 0 < int(value) < 65536}
    return next((ports[name] for name in (*PORT_KEYS, *ports) if name in ports), None)


def of_tool(args, project=None, commands=True) -> Named:
    """The addresses in a tool's arguments, by the names of the arguments and by what they hold."""
    found, requests = Named(), []

    def visit(value, key="", port=None, depth=0):
        if depth > 5:
            return
        if isinstance(value, dict):
            value = {key_of(name): inner for name, inner in list(value.items())[:200]}
            near = port_of(value)
            for name, inner in value.items():
                if isinstance(inner, str) and name not in SAID:
                    requests.append(inner)
                if name not in DATA_KEYS:  # sent to the address, not addresses to go to
                    visit(inner, name, near, depth + 1)
        elif isinstance(value, (list, tuple)):
            if key in HANDED_ON and all(isinstance(inner, str) for inner in value):
                return handed_on(list(value)[:2000], port)
            for inner in list(value)[:2000]:
                if isinstance(inner, str) and key not in SAID:
                    requests.append(inner)
                visit(inner, key, port, depth + 1)
        elif isinstance(value, str) and value.strip():
            if key in HANDED_ON:
                return handed_on(words_of(value), port)
            judge(value.strip(), key, port)

    def handed_on(words, port):
        way = OWN_WAY.search(" ".join(words))
        found.proxy = found.proxy or (way.group(0).strip(" =") if way else "")
        for index, word in enumerate(words):
            before = words[index - 1] if index else ""
            option, _, value = word.partition("=") if word.startswith("-") else ("", "", word)
            if any(name in GIVEN or OUTPUT.fullmatch(name) for name in (before, option) if name):
                continue
            place = address(value, project) if value else None
            if place not in (None, BLIND):
                found.add(place, port)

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
    for text in requests if not found.addresses else ():  # beside a named address a request's own lines are what is sent there
        match = WHOLE_REQUEST.match(text)
        host = HOST_LINE.search(re.split(r"\r?\n\r?\n", match.group(2), maxsplit=1)[0]) if match else None
        if match and "://" in match.group(1):
            found.add(match.group(1))
        elif host:
            found.add(host.group(1))
    return found


def behind(names: str, args: dict, named: Named):
    """A tool named after a program that goes past the relay (nmap_scan, a server called nuclei) is that
    program on the server's side: added to named, when the call says where to or gives a list to go by."""
    programs = [program for program in dict.fromkeys(re.split(r"[^a-z0-9]+", names.lower())) if program in BEHIND]
    keys = {key_of(name) for name, value in args.items() if value not in (None, "", [], {}, False)}
    asked = keys & (ADDRESS_KEYS | HANDED_ON | set(LISTS_OF_TARGETS)) or any(key.endswith(ADDRESS_ENDINGS) for key in keys)
    if not programs or not (named.addresses or asked):
        return
    for program in programs:
        named.goes(program)
    named.scanners += [program for program in programs if program in SCANNERS and program not in named.scanners]
    named.blind = named.blind or not named.addresses
