"""What a security program lets an agent reach (Settings -> Bug bounty): its rules, and whether an
address is inside them.

An address let through by mistake is somebody else's server, so one is read strictly. A host comes
down to one spelling: letters to their xn-- form, a final dot gone, every way to write an IPv4
address to that address. A spelling programs disagree on is refused (a backslash or a percent sign
in the host, a character nobody sees), or read every way there is (a letter one standard keeps and
another replaces, a number that is octal to one and decimal to another): to be inside it must be so
by each reading, while an exclusion holds by any.

Rules: example.com (only itself), *.example.com (anything under it, not itself), an address, a
network, a range, a page address (https://example.com/app/*); a port narrows any of them. A name
that no rule names is still inside when every address it leads to is in a network named here; one
that leads into the user's own network without that network being named is refused.

An exclusion is read the wide way: a name there closes everything under it as well. A refusal too
many harms nobody, an address too many is a system somebody asked to leave alone. The address of a
site or a page (https://...) closes that one, by its www name too, and on every port of the host
unless it names one.

Nothing here looks a name up: the caller gives the addresses it found (services/program_desk.py).
"""
from __future__ import annotations

from dataclasses import dataclass
import encodings.idna as idna2003
import ipaddress
import re
import unicodedata
from urllib.parse import unquote

WEB = {"http": 80, "https": 443, "ws": 80, "wss": 443}
FAMILY = {"http": "http", "ws": "http", "https": "https", "wss": "https"}
PORTS = {**WEB, "ftp": 21, "ftps": 990, "ssh": 22, "sftp": 22, "scp": 22, "telnet": 23, "smtp": 25, "tftp": 69, "gopher": 70,
         "pop3": 110, "imap": 143, "ldap": 389, "smb": 445, "cifs": 445, "smtps": 465, "rtsp": 554, "ldaps": 636, "rsync": 873,
         "imaps": 993, "pop3s": 995, "socks": 1080, "socks4": 1080, "socks4a": 1080, "socks5": 1080, "socks5h": 1080,
         "mssql": 1433, "mqtt": 1883, "mysql": 3306, "rdp": 3389, "svn": 3690, "postgres": 5432, "postgresql": 5432,
         "amqp": 5672, "vnc": 5900, "redis": 6379, "rediss": 6379, "git": 9418, "mongodb": 27017}
# Schemes that reach no other computer.
NOWHERE = {"about", "blob", "chrome", "cid", "data", "devtools", "edge", "javascript", "mailto", "sms", "tel", "urn"}
WRAPPED = ("view-source:", "feed:")

CLOSED_NAMES = {"metadata", "metadata.goog", "metadata.google.internal", "instance-data", "instance-data.ec2.internal"}
# Closed whatever a program names: a cloud's metadata services, link-local, multicast and reserved addresses.
CLOSED = tuple(ipaddress.ip_network(value) for value in (
    "169.254.0.0/16", "100.100.100.200/32", "192.0.0.192/32", "224.0.0.0/4", "240.0.0.0/4",
    "fe80::/10", "fd00:ec2::/32", "fd20:ce::254/128", "ff00::/8"))
OWN_NAMES = {"localhost", "ip6-localhost", "ip6-loopback"}
LOOPBACK = (ipaddress.ip_network("127.0.0.0/8"), ipaddress.ip_network("::1/128"))
NAT64 = ipaddress.ip_network("64:ff9b::/96")
COMPATIBLE = ipaddress.ip_network("::/96")

# Domains under which everybody has a site: *.<one of them> is no program's. Not the whole public
# suffix list, only what is met in programs' scopes.
SHARED = frozenset("""
ac.uk co.uk gov.uk ltd.uk me.uk net.uk nhs.uk org.uk plc.uk sch.uk com.au edu.au gov.au id.au net.au org.au ac.nz co.nz govt.nz
net.nz org.nz ac.jp co.jp go.jp ne.jp or.jp com.br gov.br net.br org.br com.cn edu.cn gov.cn net.cn org.cn com.tr com.mx com.ar
com.co com.pe com.ve com.ua com.pl com.sg com.my com.hk com.tw com.vn com.ph com.pk com.bd com.sa com.eg com.ng com.es com.pt
com.gr co.in net.in org.in gov.in ac.in co.id co.th co.kr or.kr go.kr co.za org.za gov.za co.il org.il gov.il co.ke
github.io githubusercontent.com gitlab.io bitbucket.io herokuapp.com vercel.app now.sh netlify.app pages.dev workers.dev r2.dev
web.app firebaseapp.com firebaseio.com appspot.com run.app cloudfunctions.net googleapis.com googleusercontent.com blogspot.com
cloudfront.net elasticbeanstalk.com awsglobalaccelerator.com azurewebsites.net azurestaticapps.net azurefd.net azureedge.net
azure-api.net cloudapp.net cloudapp.azure.com trafficmanager.net windows.net core.windows.net blob.core.windows.net
digitaloceanspaces.com ondigitalocean.app fly.dev onrender.com railway.app up.railway.app akamaihd.net akamaized.net akamai.net
edgekey.net edgesuite.net fastly.net myshopify.com wordpress.com surge.sh ngrok.io ngrok.app ngrok-free.app trycloudflare.com
duckdns.org ddns.net hopto.org no-ip.org
""".split())
SHARED_AWS = re.compile(r"(?:(?:[a-z]{2}(?:-[a-z]+)+-\d|s3(?:-[a-z0-9-]+)?|elb|compute(?:-1)?|rds|cache|es|dualstack|execute-api)\.)*"
                        r"amazonaws\.com(?:\.cn)?|[a-z0-9]+\.cloudapp\.azure\.com")

SCHEME = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*):(.*)", re.S)
LABEL = re.compile(r"[a-z0-9_-]{1,63}")
STAR_LABEL = re.compile(r"[a-z0-9_*-]{1,63}")
PORT = re.compile(r"[0-9]{1,5}")
DOTS = "\u3002\uff0e\uff61"  # the dots of other scripts that stand for a dot in a name
# What may stand before the @ of an address. A sign of another alphabet there becomes a plain /, # or ?
# in a program that takes its words in the system's old encoding (curl on Windows), and ends the host.
LOGIN = re.compile(r"[A-Za-z0-9._~!$&'()*+,;=:%-]*")
NETWORK = re.compile(r"\[?([0-9A-Fa-f:.]+)\]?/([0-9]{1,3})")
RANGE = re.compile(r"([0-9A-Fa-f:.]+)\s*[-\u2013]\s*([0-9A-Fa-f:.]+)")
# Characters that show nothing yet are letters or marks to Unicode: Hangul fillers, variation selectors.
UNSEEN = re.compile("[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u3164\ufe00-\ufe0f\uffa0]")
Network = (ipaddress.IPv4Network, ipaddress.IPv6Network)


class Unreadable(ValueError):
    """An address that says no one place, or says different places to different programs."""


@dataclass(frozen=True)
class Address:
    """hosts: every reading of the host, each a name or an IP address (or a network, when a call
    names one). port, path: None when the call does not say."""
    hosts: tuple
    port: int | None = None
    scheme: str = ""
    path: str | None = None

    @property
    def shown(self) -> str:
        host = str(self.hosts[0])
        text = f"[{host}]" if ":" in host and "/" not in host else host
        if self.port is not None and self.port != PORTS.get(self.scheme):
            text += f":{self.port}"
        if self.scheme:
            text = f"{self.scheme}://{text}"
        return (text + (self.path if self.path not in (None, "", "/") else ""))[:300]


@dataclass(frozen=True)
class Verdict:
    """kind: target, helper or own (this computer) when allowed; else excluded, outside, inner (leads
    into the user's own network), blocked (never reached), unclear (the rule wants a port or a page
    the call does not say) or closed (no program to go by). rule: the line that decided, as written."""
    kind: str
    rule: str = ""
    shown: str = ""
    detail: str = ""

    @property
    def allowed(self) -> bool:
        return self.kind in {"target", "helper", "own"}


# Reading an address ------------------------------------------------------------------------------------
def spelled(text: str) -> list[str]:
    """A host as the current standard writes it in ASCII, then as the older one does where they differ
    (a browser takes fa\u00df.de to xn--fa-hia.de, Python and older programs to fass.de)."""
    if text.isascii():
        return [text.lower()]
    if UNSEEN.search(text) or any(unicodedata.category(ch) in {"Cc", "Cf", "Cn", "Co", "Cs", "Zl", "Zp", "Zs"} for ch in text):
        raise Unreadable("a character that does not show")
    if any(re.search(r"[^a-z0-9-]", unicodedata.normalize("NFKC", ch).lower(), re.A) and unicodedata.normalize("NFKC", ch).isascii()
           for ch in text if not ch.isascii() and ch not in DOTS):
        raise Unreadable("a sign that some programs take for a dot or a slash")
    new = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", text).lower())
    try:
        old = ".".join(idna2003.nameprep(label) for label in re.split(f"[.{DOTS}]", text))
    except UnicodeError:
        raise Unreadable("letters a name cannot have") from None
    found = []
    for form in (re.sub(f"[{DOTS}]", ".", new), old):
        labels = [label if label.isascii() else "xn--" + label.encode("punycode").decode("ascii") for label in form.split(".")]
        name = ".".join(labels).lower()
        if name not in found:
            found.append(name)
    return found


def number(part: str) -> tuple[int, ...]:
    """What one part of an IPv4 address may mean: 0x1f, 017 (octal to most, 17 to some) or 31."""
    if re.fullmatch(r"0[xX][0-9A-Fa-f]*", part):
        return (int(part[2:] or "0", 16),)
    if re.fullmatch(r"0[0-9]+", part):
        if not re.fullmatch(r"[0-7]+", part):
            raise Unreadable("a wrong number in the address")
        return tuple(dict.fromkeys((int(part, 8), int(part, 10))))
    if re.fullmatch(r"[0-9]+", part):
        return (int(part),)
    raise Unreadable("a wrong number in the address")


def ipv4(name: str) -> tuple:
    """An IPv4 address in any of its spellings: 1.2.3.4, 0x1020304, 16909060, 1.2.772, 01.02.03.04."""
    parts = name.split(".")
    if len(parts) > 4:
        raise Unreadable("a wrong address")
    readings = [number(part) for part in parts]
    found = []
    for pick in range(2 if any(len(reading) > 1 for reading in readings) else 1):  # all octal, or all decimal
        values = [reading[min(pick, len(reading) - 1)] for reading in readings]
        if any(value > 255 for value in values[:-1]) or values[-1] >= 256 ** (5 - len(values)):
            continue  # no address read so: to a program that reads it so, it leads nowhere
        whole = values[-1] + sum(value << (8 * (3 - index)) for index, value in enumerate(values[:-1]))
        address = ipaddress.IPv4Address(whole)
        if address not in found:
            found.append(address)
    if not found:
        raise Unreadable("a wrong address")
    return tuple(found)


def readings(address) -> tuple:
    """An address with the IPv4 one inside it: an IPv4 address in an IPv6 one's clothes is itself."""
    if address.version == 4:
        return (address,)
    if address.ipv4_mapped is not None:
        return (address.ipv4_mapped,)
    inside = address.sixtofour or (address.teredo or (None, None))[1]
    if inside is None and (address in NAT64 or (address in COMPATIBLE and int(address) > 0xFFFF)):
        inside = ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
    return (address,) if inside is None else (address, inside)


def ipv6(text: str) -> tuple:
    if "%" in text:
        raise Unreadable("an address of one network card")
    try:
        return readings(ipaddress.IPv6Address(text))
    except ValueError:
        raise Unreadable("a wrong address") from None


def read_host(text: str) -> tuple:
    if text.startswith("["):
        if not text.endswith("]"):
            raise Unreadable("a wrong address")
        return ipv6(text[1:-1])
    if not text or len(text) > 1000 or "%" in text:
        raise Unreadable("no host that can be read")
    found = []
    for name in spelled(text):
        name = name[:-1] if name.endswith(".") else name
        labels = name.split(".")
        if len(name) > 253 or not all(LABEL.fullmatch(label) for label in labels):
            raise Unreadable("a name no host can have")
        if re.fullmatch(r"[0-9]+|0x[0-9a-f]*", labels[-1]):  # what ends in a number is an address to every program
            found += ipv4(name)
        else:
            found.append(name)
    return tuple(dict.fromkeys(found))


def read_port(text: str) -> int | None:
    if not text:
        return None
    if not PORT.fullmatch(text) or not 0 < int(text) < 65536:
        raise Unreadable("a wrong port")
    return int(text)


def host_and_port(text: str) -> tuple[tuple, int | None]:
    if text.startswith("["):
        host, bracket, rest = text.partition("]")
        if not bracket or (rest and not rest.startswith(":")):
            raise Unreadable("a wrong address")
        return read_host(host + "]"), read_port(rest[1:])
    if text.count(":") > 1:
        raise Unreadable("more than one port")
    host, _, port = text.partition(":")
    return read_host(host), read_port(port)


def authority(text: str) -> tuple[str, str]:
    """(who and where, the rest) of what follows the slashes of a URL. Refused is what programs cut
    in different places: a backslash, two logins, a sign that ends the host with a login after it."""
    end = min((at for at in (text.find(mark) for mark in "/?#") if at >= 0), default=len(text))
    where, rest = text[:end], text[end:]
    login, _, host = where.rpartition("@")
    if not host or not LOGIN.fullmatch(login) or "\\" in host or any(ch.isspace() for ch in host) or (rest[:1] in ("?", "#") and "@" in rest):
        raise Unreadable("no host that every program reads the same")
    return host, rest


def file_host(rest: str) -> Address | None:
    """A file: address of this computer reaches nothing; one of a share is a connection to its computer."""
    text = rest.replace("\\", "/")
    text = text[2:] if text.startswith("//") else text
    if text.startswith("//"):
        text = text.lstrip("/")
    host = text.split("/", 1)[0] if not text.startswith("/") else ""
    if not host or host.lower() == "localhost" or re.fullmatch(r"[A-Za-z][:|]", host):
        return None
    return Address(read_host(host), 445, "file", None)


def read(text, port: int | None = None) -> Address | None:
    """An address as a call gives it: a URL, host, host:port, host/page, an IP address or a network.
    None: it reaches nothing (about:blank, a file). port: the call names one beside the host."""
    text = str(text or "").strip()
    while text.lower().startswith(WRAPPED):
        text = text.partition(":")[2].strip()
    if not text:
        return None
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise Unreadable("a control character")
    match = SCHEME.fullmatch(text)
    scheme, rest = (match.group(1).lower(), match.group(2)) if match else ("", "")
    if scheme in NOWHERE:
        return None
    if scheme == "file":
        return file_host(rest)
    if rest.startswith("//"):
        where, tail = authority(rest[2:])
        hosts, named = host_and_port(where)
        return Address(hosts, named or port or PORTS.get(scheme), scheme, re.split("[?#]", tail, maxsplit=1)[0] or "/")
    if scheme in WEB or text.startswith(("//", "\\", "/")):
        raise Unreadable("no host that every program reads the same")
    network = NETWORK.fullmatch(text)
    if network:
        try:
            return Address((ipaddress.ip_network(f"{network.group(1)}/{network.group(2)}", strict=False),), port)
        except ValueError:
            raise Unreadable("a wrong network") from None
    if text.count(":") > 1 and not text.startswith("[") and "/" not in text:
        return Address(ipv6(text), port)
    where, tail = authority(text)
    hosts, named = host_and_port(where)
    return Address(hosts, named or port, "", re.split("[?#]", tail, maxsplit=1)[0] or None)


# Pages ----------------------------------------------------------------------------------------------------
def without_dots(path: str) -> str:
    out = []
    for part in path.split("/")[1:]:
        if part == "..":
            out[-1:] = []
        elif part != ".":
            out.append(part)
    if path.rsplit("/", 1)[-1] in {".", ".."}:
        out.append("")
    return "/" + "/".join(out)


def page_readings(path: str) -> tuple[str, str]:
    """A page as a browser asks for it, and as a server that decodes it again, drops ;parameters and
    joins double slashes may read it: /app/..%2fadmin is /admin to such a one."""
    path = "/" + path.replace("\\", "/").removeprefix("/")
    asked = without_dots(re.sub(r"%(2[dDeE]|3[0-9]|4[1-9A-Fa-f]|5[0-9AaFf]|6[1-9A-Fa-f]|7[0-9AaEe])",
                                lambda match: chr(int(match.group(1), 16)), path))
    for _ in range(4):
        decoded = unquote(path)
        if decoded == path:
            break
        path = decoded
    served = re.sub("/{2,}", "/", "/".join(part.split(";", 1)[0] for part in path.replace("\\", "/").split("/")))
    return asked, without_dots("/" + served.removeprefix("/"))


# Rules ------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Rule:
    text: str
    name: str = ""                       # an exact name
    pattern: re.Pattern | None = None    # names with a star
    nets: tuple = ()                     # addresses
    port: int | None = None
    schemes: tuple = ()                  # of a page rule
    path: str | None = None              # its page: what is under it is inside
    glued: bool = False                  # /app*: anything that begins so, not only what is under /app
    host: str = ""                       # the name as it was written, with its star, "" for addresses
    top: str = ""                        # the name at or under which all the names it covers lie, as names are compared

    def names(self, host, touch=False) -> bool:
        if isinstance(host, str):
            return host == self.name or bool(self.pattern and self.pattern.fullmatch(host))
        if isinstance(host, Network):
            return any(host.version == net.version and (host.overlaps(net) if touch else host.subnet_of(net)) for net in self.nets)
        return any(host.version == net.version and host in net for net in self.nets)

    def closes(self, host) -> bool:
        """names(), as an exclusion reads it."""
        if not isinstance(host, str):
            return self.names(host, touch=True)
        if self.path is not None:
            return self.names(host) or (host.startswith("www.") and self.names(host[4:]))
        if self.pattern is None:
            return bool(self.name) and (host == self.name or host.endswith("." + self.name))
        return any(self.pattern.fullmatch(host, at) for at in (0, *(dot.end() for dot in re.finditer(r"\.", host))))

    def under(self, page: str) -> bool:
        if self.glued:
            return page.startswith(self.path)
        base = self.path.rstrip("/")
        return page == base or page.startswith(base + "/")

    def holds(self, host, address: Address, loose=False, out=False) -> bool | None:
        """Whether the rule covers this reading of the host. None: it wants a port or a page that the
        address does not say. loose: a tunnel, where a page rule counts by its host and port. out: an
        exclusion, which holds by any reading of the page, over http and https alike, and takes no
        page for "cannot tell"."""
        if not (self.closes(host) if out else self.names(host)):
            return False
        if self.path is None:
            return True if self.port is None else None if address.port is None else address.port == self.port
        if out and self.port is None:  # the site, or the page of it, wherever on the host it answers
            if self.path == "/":
                return True
            if address.path is None or address.scheme not in {"", *WEB}:
                return None if address.path is None else False
            return self.closes_page(address.path)
        schemes = ("http", "https") if out else self.schemes
        if address.scheme and FAMILY.get(address.scheme) not in schemes:
            return False
        ports = {self.port} if self.port else {WEB[scheme] for scheme in schemes}
        if address.port is not None and address.port not in ports:
            return False
        whole = self.path == "/"
        if address.port is None or (address.path is None and not whole):
            return True if loose and address.port is not None and not out else None
        if whole:
            return True
        return self.closes_page(address.path) if out else all(self.under(page) for page in page_readings(address.path))

    def closes_page(self, path: str) -> bool:
        low = Rule("", path=self.path.lower(), glued=self.glued)
        return any(low.under(page.lower()) for page in page_readings(path))

    def matches(self, address: Address) -> bool:
        return all(self.holds(host, address) for host in address.hosts)


def star_pattern(host: str, wide: bool) -> tuple[re.Pattern, str]:
    """*.example.com: anything under it, however deep; a star elsewhere stands for part of one label. With the
    name that follows the star."""
    labels = host.split(".")
    last = max(index for index, label in enumerate(labels) if "*" in label)
    fixed = labels[last + 1:]
    if len(fixed) < 2:
        raise ValueError("programRuleWide" if len(fixed) == 1 and labels[last] == "*" else "programRuleStar")
    names = spelled(".".join(fixed))[0].split(".")
    if not all(LABEL.fullmatch(label) for label in names) or not all(STAR_LABEL.fullmatch(label.lower()) for label in labels[:last + 1]):
        raise ValueError("programRuleBad")
    if re.fullmatch(r"[0-9]+|0x[0-9a-f]*", names[-1]):  # what ends in a number is an address, whatever stands before it
        raise ValueError("programRuleBad")
    everyone = ".".join(names)
    if not wide and (everyone in SHARED or SHARED_AWS.fullmatch(everyone)):
        raise ValueError("programRuleWide")
    parts = []
    for index, label in enumerate([*labels[:last + 1], *names]):
        if label == "*" and index == 0:
            parts.append(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)*")
        else:
            parts.append("[a-z0-9_-]+" if label == "*" else re.escape(label.lower()).replace(r"\*", "[a-z0-9_-]*"))
    return re.compile(r"\.".join(parts)), everyone


def rule_nets(text: str) -> tuple | None:
    """The networks an address rule names (one address, a network, a range), None for anything else.
    Written plainly only: a leading zero means different addresses to different programs."""
    span = RANGE.fullmatch(text)
    try:
        if span:
            first, last = span.groups()
            if re.fullmatch(r"[0-9]{1,3}", last) and first.count(".") == 3:
                last = first.rsplit(".", 1)[0] + "." + last
            nets = tuple(ipaddress.summarize_address_range(ipaddress.ip_address(first), ipaddress.ip_address(last)))
        elif re.fullmatch(r"[0-9.]+(?:/[0-9]+)?|[0-9A-Fa-f:.]*:[0-9A-Fa-f:.]*:[0-9A-Fa-f:.]*(?:/[0-9]+)?", text):
            nets = (ipaddress.ip_network(text, strict=False),)
        else:
            return None
    except (ValueError, TypeError):
        raise ValueError("programRuleBad") from None
    if any(net.prefixlen < (8 if net.version == 4 else 16) for net in nets):
        raise ValueError("programRuleWide")
    return nets


def read_rule(text, wide=False) -> Rule:
    """A line of a program's lists, or ValueError with the key of what is wrong with it. wide: the
    rule may take in a domain where everybody has a site (a helper such as a CDN, an exclusion)."""
    kept = str(text or "").strip()
    if not kept:
        raise ValueError("programRuleEmpty")
    if len(kept) > 500 or "\\" in kept or any(ord(ch) < 32 or ord(ch) == 127 for ch in kept):
        raise ValueError("programRuleBad")
    if "?" in kept or "#" in kept:
        raise ValueError("programRuleQuery")
    match = SCHEME.fullmatch(kept)
    schemes, rest, path = ("http", "https"), kept, None
    if match and match.group(2).startswith("//"):
        if match.group(1).lower() not in WEB:
            raise ValueError("programRuleBad")
        schemes, rest = (FAMILY[match.group(1).lower()],), match.group(2)[2:]
        path = "/"
    nets = None if path else rule_nets(rest)
    if nets is None and "/" in rest and rule_is_page(rest):
        rest, _, page = rest.partition("/")
        path = "/" + page
    glued = False
    if path is not None:
        if path.endswith("*"):
            path, glued = path[:-1], not path.endswith("/*")
        if "*" in path:
            raise ValueError("programRuleStar")
        path = page_readings(path)[1]
    port = None
    if nets is None:
        host, port = rule_port(rest)
        nets = rule_nets(host.strip("[]")) if not host.startswith("[") or host.endswith("]") else None
        if nets is None:
            if "*" in host:
                if set(host) <= {"*", "."}:
                    raise ValueError("programRuleStar")
                pattern, top = star_pattern(host, wide)
                return Rule(kept, pattern=pattern, port=port, schemes=schemes if path else (), path=path, glued=glued, host=host.lower(), top=top)
            try:
                found = read_host(host)[0]
            except Unreadable:
                raise ValueError("programRuleBad") from None
            if not isinstance(found, str) or ("." not in found and found != "localhost"):
                raise ValueError("programRuleBad")
            return Rule(kept, name=found, port=port, schemes=schemes if path else (), path=path, glued=glued, host=host.lower().removesuffix("."), top=found)
    return Rule(kept, nets=nets, port=port, schemes=schemes if path else (), path=path, glued=glued)


def rule_is_page(rest: str) -> bool:
    """example.com/shop is a page; [2001:db8::/32]:443 is a network with a port."""
    return not (rest.startswith("[") and "]" in rest and "/" in rest[:rest.index("]")])


def rule_port(rest: str) -> tuple[str, int | None]:
    try:
        if rest.startswith("["):
            host, _, tail = rest.partition("]")
            if tail and not tail.startswith(":"):
                raise ValueError("programRuleBad")
            return host + "]", read_port(tail[1:])
        if rest.count(":") == 1:
            host, _, port = rest.partition(":")
            return host, read_port(port)
    except Unreadable:
        raise ValueError("programRuleBad") from None
    return rest, None


def one_of(line: str) -> str:
    """One of the addresses a line names: where it has a star, the name of a host nobody has."""
    return re.sub(r"(?<!/)/\*", "/", str(line).strip()).replace("*", "w0rkroom")


# The program's word --------------------------------------------------------------------------------------------
def closed(host) -> bool:
    if isinstance(host, str):
        return host in CLOSED_NAMES
    if isinstance(host, Network):
        return any(host.version == net.version and host.overlaps(net) for net in CLOSED)
    return any(host.version == net.version and host in net for net in CLOSED)


def own(host) -> bool:
    """This computer."""
    if isinstance(host, str):
        return host in OWN_NAMES or host.endswith(".localhost")
    if isinstance(host, Network):
        return any(host.version == net.version and host.subnet_of(net) for net in LOOPBACK)
    return host.is_loopback or host.is_unspecified


class Scope:
    """A program's three lists, read once; decide() says what they make of an address."""

    def __init__(self, targets, exclusions, helpers):
        self.targets = [read_rule(text) for text in targets]
        self.exclusions = [read_rule(text, wide=True) for text in exclusions]
        self.helpers = [read_rule(text, wide=True) for text in helpers]
        # A rule about addresses can take in a name no rule names: only then is such a name looked up.
        self.by_address = any(rule.nets for rule in (*self.targets, *self.helpers))

    def decide(self, address: Address, found=(), loose=False) -> Verdict:
        """found: the addresses a name leads to, as the caller looked them up (none: not known).
        loose: only the host and the port are to be seen (a tunnel through the relay)."""
        leads = tuple(dict.fromkeys(reading for ip in found for reading in readings(ip)))
        for host in (*address.hosts, *leads):
            if closed(host):
                return Verdict("blocked", "", address.shown, "" if host in address.hosts else str(host))
        for rule in self.exclusions:
            if any(rule.holds(host, address, loose, out=True) for host in address.hosts):
                return Verdict("excluded", rule.text, address.shown)
            lead = next((ip for ip in leads if rule.nets and rule.path is None and rule.holds(ip, address, loose, out=True)), None)
            if lead is not None:
                return Verdict("excluded", rule.text, address.shown, str(lead))
        unclear = None
        for kind, rules in (("target", self.targets), ("helper", self.helpers)):
            state, rule = self.covered(rules, address, loose)
            if state:
                inner = next((ip for ip in leads if not ip.is_global and not self.named(ip, address)), None)
                return Verdict(kind, rule.text, address.shown) if inner is None else Verdict("inner", rule.text, address.shown, str(inner))
            if state is None:
                unclear = unclear or rule
        if leads and all(isinstance(host, str) for host in address.hosts):  # named by no rule: by where it leads
            for kind, rules in (("target", self.targets), ("helper", self.helpers)):
                by = [next((rule for rule in rules if rule.nets and rule.holds(ip, address, loose)), None) for ip in leads]
                if all(by):
                    return Verdict(kind, by[0].text, address.shown, str(leads[0]))
        if all(own(host) for host in address.hosts):
            return Verdict("own", "", address.shown)
        if unclear is not None:
            return Verdict("unclear", unclear.text, address.shown)
        return Verdict("outside", "", address.shown)

    def has(self, line) -> bool:
        return bool(self.holder(line))

    def holder(self, line) -> str:
        """The target that a line given to somebody else (a scheme's block may have a part of the program) lies
        inside; "" for a line that does not. A star in it is tried with a name nobody has."""
        rule = read_rule(line)
        hosts = [str(net) for net in rule.nets] or [one_of(line)]
        given = [read(host, rule.port) if rule.nets else read(host) for host in hosts]
        verdicts = [None if address is None else self.decide(address) for address in given]
        return verdicts[0].rule if verdicts and all(verdict is not None and verdict.kind == "target" for verdict in verdicts) else ""

    @staticmethod
    def covered(rules, address, loose):
        """Whether every reading of the host has a rule: (True, False or None when it cannot be told; the rule)."""
        first = unsure = None
        for host in address.hosts:
            states = [(rule.holds(host, address, loose), rule) for rule in rules]
            rule = next((rule for state, rule in states if state), None)
            if rule is None:
                rule = next((rule for state, rule in states if state is None), None)
                if rule is None:
                    return False, None
                unsure = unsure or rule
            first = first or rule
        return (True, first) if unsure is None else (None, unsure)

    def named(self, ip, address) -> bool:
        """A private address counts as the program's when a rule about addresses names it."""
        return any(rule.nets and rule.holds(ip, address, True) for rule in (*self.targets, *self.helpers))
