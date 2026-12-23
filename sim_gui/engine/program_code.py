"""What a piece of code reaches past the app's relay, for the gate of a security program (program_calls.py).

An agent that is told to try something writes a few lines of Python, Node, PHP or Ruby as often as a command. Most of
what they ask of the web goes by the proxy they are given (requests, httpx, urllib, fetch); what speaks to a socket
itself, a browser they start and a command they run do not. Read here by the names of the modules and the calls, with
the first word each call is given as where it goes. A reader's best guess like all of program_calls.py: a name put
together at run time is not seen, and a call whose target is no plain word is blind."""
from __future__ import annotations

import re

STRING = r"[rRbBuUfF]{0,2}(?P<q>['\"`])(?P<text>(?:\\.|(?!(?P=q)).)*)(?P=q)"
FIRST = re.compile(rf"\s*[(\[]*\s*{STRING}(?:\s*,\s*(?P<port>\d{{1,5}})\b)?", re.S)
NAMED = re.compile(rf"\b(?:host|hostname|server|address|dsn|uri|url|conninfo)\s*[=:]\s*{STRING}", re.S)
PORT = re.compile(r"\bport\s*[=:]\s*(\d{1,5})")
LITERAL = re.compile(STRING, re.S)
# The host of a call given by a name of its own (host=where), or its first word that is no text, no number and no name=….
UNREAD = re.compile(r"\b(?:host|hostname|server|address|dsn|uri|url|conninfo)\s*[=:]\s*(?![rRbBuU]?['\"\s])|^\s*[(\[]*\s*(?!\w+\s*[=:](?!=))(?:[fF]['\"]|`|[A-Za-z_$*])(?![rRbBuU]?['\"])")
PAGE = re.compile(r"\(\s*[rRuU]?(['\"])((?:https?|wss?)://[^'\"\s]+)\1")  # .get('https://…'), .goto('https://…')
NODE = r"(?:require\(|\bfrom)\s*['\"](?:node:)?"
# (what it is called on the card, how the code names the module, the calls that go out). "": by the module's own name.
# Those of WEB open pages: where they go is in the pages the code names.
WAYS = tuple((name, re.compile(module), re.compile(call)) for name, module, call in (
    ("socket", rf"\bsocket\b|\bTCPSocket\b|IO::Socket|{NODE}(?:net|tls|dgram|http2)['\"]",
     r"\b(?:create_connection|gethostbyname(?:_ex)?|getaddrinfo|gethostbyaddr)\s*(?=\()|\.(?:connect|connect_ex|sendto|createConnection)\s*(?=\()"
     r"|\bTCPSocket\.(?:new|open)\b\s*(?=\()|IO::Socket::\w+\S*->new\s*(?=\()"),
    ("", r"\bhttp\.client\b|\bhttplib\b", r"\bHTTPS?Connection\s*(?=\()"),
    ("", r"\bftplib\b", r"\bFTP(?:_TLS)?\s*(?=\()"),
    ("", r"\bsmtplib\b", r"\b(?:SMTP(?:_SSL)?|LMTP)\s*(?=\()"),
    ("", r"\bimaplib\b", r"\bIMAP4(?:_SSL)?\s*(?=\()"),
    ("", r"\bpoplib\b", r"\bPOP3(?:_SSL)?\s*(?=\()"),
    ("", r"\btelnetlib\b", r"\bTelnet\s*(?=\()"),
    ("", r"\bssl\b", r"\bget_server_certificate\s*(?=\()"),
    ("", r"\basyncio\b", r"\bopen_connection\s*(?=\()|\bcreate_datagram_endpoint\s*(?=\()"),
    ("", r"\b(?:paramiko|asyncssh|netmiko|fabric)\b", r"\.connect\s*(?=\()|\b(?:ConnectHandler|Connection|Transport)\s*(?=\()"),
    ("", rf"\bdns\.(?:async)?resolver\b|\baiodns\b|{NODE}(?P<own>dns)(?:/promises)?['\"]", r"\b(?:resolve\w*|query|lookup|reverse)\s*(?=\()"),
    ("", r"\bwebsockets\b", r"\bconnect\s*(?=\()"),
    ("", r"\burllib3\b", r"\bHTTPS?ConnectionPool\s*(?=\()"),
    ("", r"\bscapy\b", r"\b(?:srp?1?|sendp?|srloop|traceroute|arping)\s*(?=\()"),
    ("", r"\bwebbrowser\b", r"\bopen(?:_new(?:_tab)?)?\s*(?=\()"),
))
WEB = tuple((re.compile(module), re.compile(call)) for module, call in (
    (r"\baiohttp\b", r"\bClientSession\s*(?=\()(?!\([^()]*trust_env\s*=\s*True)|\baiohttp\.request\s*(?=\()"),
    (r"\burllib3\b", r"\bPoolManager\s*(?=\()|\burllib3\.request\s*(?=\()"),
    (r"\b(?:playwright|selenium|pyppeteer|puppeteer|undetected_chromedriver|nodriver)\b", r"\.(?:goto|launch\w*|navigate\w*|get)\s*(?=\()|\bwebdriver\.\w+\s*(?=\()"),
))
# A database is on this computer unless another is named.
STORES = re.compile(r"\b(?:psycopg2?|asyncpg|pymysql|aiomysql|MySQLdb|mysql\.connector|pymssql|oracledb|pymongo|motor|a?ioredis|redis|ldap3|cassandra)\b"
                    rf"|{NODE}(?P<own>pg|mysql2?|mongodb|redis|ioredis)['\"]")
STORE_CALLS = re.compile(r"\b(?:connect|create_pool|createPool|createConnection|createClient|MongoClient|AsyncIOMotorClient|(?:Strict)?Redis|from_url|Server|Cluster|Client|Pool)\s*(?=\()")
# PHP reads a page like a file, with no word to a proxy.
PHP_READS = re.compile(r"\b(?:file_get_contents|fopen|get_headers|readfile|copy|file|simplexml_load_file|getimagesize|SoapClient)\s*(?=\()")
PHP_CONNECTS = re.compile(r"\b(?:p?fsockopen|stream_socket_client|gethostbynamel?|dns_get_record|checkdnsrr|ftp(?:_ssl)?_connect|ssh2_connect|mysqli_connect)\s*(?=\()")
# Commands started from code.
RUNS = re.compile(r"(?<![\w$])(?:subprocess\.\w+|os\.(?:system|popen|spawn\w*|exec\w*|posix_spawn\w*)|Popen|check_output|check_call|getoutput|getstatusoutput|system|shell_exec|passthru|popen|proc_open|pcntl_exec"
                  r"|exec(?:Sync|File|FileSync)?|spawn(?:Sync)?|execa(?:Sync)?|create_subprocess_(?:shell|exec)|\w+\.(?:run|call|exec|execSync|execFile|spawn|spawnSync|system|Popen|check_output|check_call|getoutput))\s*(?=\()")
TICKS = re.compile(r"`([^`\n]{2,2000})`|\bqx\s*([({\[/|])(.{2,2000}?)[)}\]/|]|%x([({\[])(.{2,2000}?)[)}\]]")
# A folder of another computer begins a text of its own: r'\\server\share', '\\\\server\\share', 'file://server/share'. A pattern
# ('\\d\\w') and a sign written by its number ('\\u2014') are not one.
SHARE = re.compile(r"""(?:[rR@][bBuUfF]?['"]\\\\([\w.-]{2,})\\[\w$][\w.$-]|['"`]\\{4}([\w.-]{2,})\\\\[\w$][\w.$-]|['"`]file:(?://|/{4,}|\\{4})([\w.-]{2,})[\\/])""")
IMPORTED = re.compile(r"\bfrom\s+([\w.]{1,60})\s+import\s+\(?([^\n;#()]{1,500})")
TAKEN = re.compile(r"\{([^{}]{1,300})\}\s*(?:=\s*(?:await\s+)?(?:require|import)\s*\(|from\s*['\"])\s*['\"]?(?:node:)?(\w{0,40})")
DGRAM = re.compile(r"\.send\s*\(\s*[^()\n]{0,200}?,\s*(\d{1,5})\s*,\s*['\"]([\w.:-]+)['\"]")  # .send('x', 53, 'host')
HOSTLIKE = re.compile(r"[\w.-]+|\[?[0-9A-Fa-f:.]*:[0-9A-Fa-f:.]+\]?")


def inside(text: str, at: int, most=3000) -> str:
    """What stands in the brackets that open at this place."""
    depth, quote, start = 0, "", at
    while at < min(len(text), start + most):
        letter = text[at]
        if quote:
            at += letter == "\\"
            quote = "" if letter == quote else quote
        elif letter in "'\"`":
            quote = letter
        elif letter in "([{":
            depth += 1
        elif letter in ")]}":
            depth -= 1
            if not depth:
                return text[start + 1:at]
        at += 1
    return text[start + 1:at]


def plainly(text: str) -> str:
    """The code with what it took under another name called by its own: from os import system as s; const { exec: go } =
    require('child_process'). What came from subprocess says so: a bare run() may be anything."""
    names = {}
    for module, taken in IMPORTED.findall(text)[:100] if "import" in text else ():
        for name, other in re.findall(r"(\w+)(?:\s+as\s+(\w+))?", taken):
            if other or module == "subprocess":
                names[other or name] = ("subprocess." if module == "subprocess" else "") + name
        if module == "subprocess" and "*" in taken:
            names.update({name: "subprocess." + name for name in ("run", "call", "Popen", "check_output", "check_call", "getoutput")})
    for taken, _module in TAKEN.findall(text)[:100] if "{" in text else ():
        names.update({other: name for name, other in re.findall(r"(\w+)\s*(?::|\sas\s)\s*(\w+)", taken)})
    if not names or len(names) > 300:
        return text
    return re.sub(r"(?<![\w.$])(" + "|".join(map(re.escape, names)) + r")(?=\s*\()", lambda match: names[match[1]], text)


def ways(text: str, php=False) -> list[tuple[str, list[tuple[str, int | None]], bool]]:
    """(what goes past the relay, where: [(a host or an address, a port)], whether some of it cannot be read)."""
    found = []

    def went(name, calls, local=False):
        told = [place_of(text, call.end()) for call in calls]
        places = list(dict.fromkeys(place for place, _unread in told if place))
        unread = any(unread for _place, unread in told)
        if places or unread or not local:  # a call that names nothing (SSHClient()) is a step on the way of another
            found.append((name, places, unread or not places))
    for name, module, call in WAYS:
        named = module.search(text)
        calls = list(call.finditer(text))[:200] if named else []
        if calls:
            went(name or (named.groupdict().get("own") or named.group(0)), calls)
    for module, call in WEB:
        named = module.search(text)
        if named and call.search(text):
            pages = list(dict.fromkeys((match[2], None) for match in PAGE.finditer(text)))
            found.append((named.group(0), pages, not pages))
    sent = [(match[2], int(match[1])) for match in DGRAM.finditer(text)] if "dgram" in text else []
    if sent:
        found.append(("socket", sent, False))
    store = STORES.search(text)
    calls = list(STORE_CALLS.finditer(text))[:200] if store else []
    if calls:
        went(store.group("own") or store.group(0), calls, local=True)
    if php:
        pages = [place for call in PHP_READS.finditer(text) if (place := place_of(text, call.end())[0]) and "://" in place[0]]
        if pages:
            found.append(("php", pages, False))
        calls = list(PHP_CONNECTS.finditer(text))
        if calls:
            went("php", calls)
    return found


def place_of(text: str, at: int) -> tuple[tuple[str, int | None] | None, bool]:
    """(where a call goes: the first word it is given, or the one it calls its host; whether what it names there cannot
    be read)."""
    given = inside(text, at)
    first, named = FIRST.match(given), NAMED.search(given)
    back = re.match(rf"\s*(\d{{1,5}})\s*,\s*{STRING}", given, re.S)  # net.connect(443, 'host')
    for match in (first, named, back):
        word = match["text"].strip() if match else ""
        if not word or ("{" in word and match.group(0).lstrip("([ \t\n")[:1] in "fF`") or "${" in word:
            continue
        if "://" in word:
            return (word, None), False
        host, _, port = word.rpartition(":") if re.fullmatch(r"[^:]+:\d{1,5}", word) else (word, "", "")
        if HOSTLIKE.fullmatch(host) and host.casefold() not in {"get", "post", "put", "patch", "delete", "head", "options", "http", "https", "tcp", "utf-8"}:
            other = PORT.search(given)
            number = port or (match["port"] if "port" in match.groupdict() else match[1] if match is back else None) or (other[1] if other else None)
            return (host, int(number) if number else None), False
    return None, bool(UNREAD.search(given))


def shares(text: str) -> list[str]:
    """The computers whose folders code opens by their path; on Windows, where that is a way to them."""
    from sim_gui.engine import network_paths  # it reads a command with program_calls.py, which reads code with this
    hosts = [next(filter(None, found)) for found in SHARE.findall(text)] if network_paths.windows() else []
    return [host for host in dict.fromkeys(hosts) if not network_paths.is_here(host)]


def commands(text: str, ticks=False) -> list[str]:
    """The command lines that code starts: os.system('…'), subprocess.run(['…', '…']), execSync('…'), `…` (ticks). A part
    that is no plain word stands as $x."""
    found = []
    for call in list(RUNS.finditer(text))[:200]:
        given = inside(text, call.end())
        words = [match["text"] for match in LITERAL.finditer(given)]
        if not words:
            continue
        # What is left without the texts and without shell=True, cwd=…: a name there is a part that cannot be read.
        rest = re.sub(r"\b\w+\s*[=:]\s*[^,()\[\]{}]*", " ", LITERAL.sub(" ", given))
        unknown = " $x" if re.search(r"[A-Za-z_$]\w*", rest) else ""
        line = words[0] if re.search(r"\s", words[0].strip()) else " ".join("'" + word + "'" if re.search(r"[\s;&|]", word) or not word else word for word in words)
        found.append(line + unknown)
    for match in TICKS.finditer(text) if ticks else ():
        found.append(match[1] or match[3] or match[5])
    return found
