"""Secrets a model does not see: the user's own, by name (services/named_secrets.py), and what looks like
a key to anyone (Settings -> Locks -> Secrets).

A request to the model has them replaced by placeholders, [[SECRET:name]] for the user's own and
[[SECRET_3f9a12cd]] for the found ones. The model writes a placeholder where it needs the value, and
the chat keeps it as written: the value is put in place only when a tool runs, and only where the
user lets it go (secret_keeper.py). The engine's own history is never changed, so switching this off
loses nothing.

What is found without being named: the well-known token formats, the values of settings whose names
say so (PASSWORD=..., "api_key": "..."), the patterns the user listed, and the keys the app itself
holds. Such a placeholder's name is a keyed hash of the value: one secret is one placeholder in every
request of the chat, so the model server's cache holds, and the name tells nothing about the value.

The user's own secrets are kept from every model unless they ask for less; the found ones, by default,
only from a model outside this computer and its local network.

In the chats of a security program that asks for it (Settings -> Bug bounty) the names and addresses
under test are kept from such a model too. They are no secret of the user's: the answer has them put
back before the engine reads it, so the chat, the tools and the program's gate see the real ones.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import re
from urllib.parse import urlsplit

from sim_gui.services import named_secrets
from sim_gui.services.named_secrets import NamedSecrets, Secret

GENERATION_PATHS = ("/chat/completions", "/completions", "/responses", "/messages")
OTHER_PATHS = ("/embeddings", "/rerank")  # texts of the project go there too, with nobody to read a note
HEAD = "[[SECRET_"
PLACEHOLDER = re.compile(r"\[\[SECRET_([0-9a-f]{8})\]\]")
NOTE = ("\n\nSecrets in this conversation (logins, passwords, keys, tokens) are replaced with placeholders such as [[SECRET:name]] or "
        "[[SECRET_xxxxxxxx]] (eight characters in place of the x). Wherever a value is needed, in a command, a file or a tool call, write its "
        "placeholder exactly as it stands: the real value is put in place when the call runs, and the user may be asked first. The user "
        "hid these values for safety: do not ask for a real value, and do not try to get at one in another way.")
PLACES = ("\n\nThe names and addresses of the hosts under test in this conversation are replaced with placeholders such as [[SECRET_xxxxxxxx]] too: "
          "api.[[SECRET_xxxxxxxx]] is a host under such a name. Wherever one is needed, in an address, a command or a tool call, write its placeholder "
          "exactly as it stands: the real name is put back before anything runs. Do not ask for the real name.")
# Words joined by dots, hyphens and underscores, a dot of a pattern (shop\\.example) too. Read from the start of a
# word only: a long run of letters (a dump in hex) is looked at once.
DOTTED = re.compile(r"(?<![\w-])[\w-]+(?:\\?\.[\w-]+)+")
RUN = re.compile(r"[^\W_]+")
# What an encoding glues to the first letter of a word: %2F and %252F, \n and \x0c of a text in quotes, [32m of a colour.
GLUED = re.compile(r"(?<=%)(?:25)*[0-9A-Fa-f]{2}|(?<=\\)(?:u[0-9A-Fa-f]{4}|x[0-9A-Fa-f]{2}|[abefnrtv0])|(?<=[\[;])[0-9]{1,3}m")
DIGITS = re.compile(r"(?:(?<![\d.])|(?<=%[0-9A-Fa-f]{2}))(?:\d{1,3}\.){3}\d{1,3}(?!\.?\d)")
COLONS = re.compile(r"(?:(?<![0-9A-Za-z:.])|(?<=%[0-9A-Fa-f]{2})|(?<=\\[nrt]))(?=[0-9A-Fa-f:]{2,39}(?![0-9A-Za-z:]))[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7}")
PICTURE = re.compile(r"data:[^,\s]{0,200};base64,")
# Formats that are secrets wherever they stand: (pattern, the group that is the secret).
FORMATS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), 0),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), 0),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,255}\b"), 0),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,255}\b"), 0),
    (re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}"), 0),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), 0),
    (re.compile(r"\bxox[abeprs]-[A-Za-z0-9-]{10,}"), 0),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), 0),
    (re.compile(r"\b[sr]k_(?:live|test)_[0-9a-zA-Z]{16,}\b"), 0),
    (re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"), 0),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"), 0),
    (re.compile(r"\bhf_[A-Za-z0-9]{30,}\b"), 0),
    (re.compile(r"\bnpm_[A-Za-z0-9]{36}\b"), 0),
    (re.compile(r"\bpypi-[A-Za-z0-9_-]{50,}"), 0),
    (re.compile(r"\bSG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}"), 0),
    (re.compile(r"(?i)\b(?:Bearer|Basic)\s+([A-Za-z0-9._~+/=-]{20,})"), 1),
    # A password inside an address: scheme://user:password@host. No scheme is longer than that: with no
    # end to it, a long run of letters (a dump in hex) would be read anew from each of them.
    (re.compile(r"[a-z][a-z0-9+.-]{0,30}://[^\s/:@]+:([^\s/@]{3,})@"), 1),
]
# Values that are secrets because of the name they are given to: (pattern, the group); the value
# must also look like one (likely), so that code such as TOKEN_LIMIT=100000 is left alone. A name is
# read once and whole (the ++), however long a run of letters and hyphens it is.
NAMED = [
    # NAME=value, as in .env files and shell exports.
    (re.compile(r"(?m)^[ \t]*(?:export[ \t]+|set[ \t]+)?(?=[A-Z0-9_]*?(?:PASSWORD|PASSWD|SECRET|TOKEN|API_?KEY|ACCESS_?KEY|"
                r"PRIVATE_?KEY|CREDENTIAL))[A-Z0-9_]++[ \t]*=[ \t]*[\"']?([^\s\"'#]{8,})"), 1),
    # "name": "value" and name = "value", as in code and configuration files.
    (re.compile(r"(?i)(?<![\w.-])(?=[\w.-]*?(?:password|passwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key))[\w.-]++[\"']?"
                r"\s*[:=]\s*([\"'])([^\"'\s]{8,})\1"), 2),
]
NOT_A_SECRET = re.compile(r"(?i)example|changeme|change_me|your[_-]|placeholder|xxxx|\*\*\*|redacted|dummy|<|>|\(|\)|\$\{|%\(")
# Strings of a request that are never text for the model to read.
SKIP_KEYS = frozenset({"type", "role", "id", "call_id", "tool_call_id", "name", "status", "url", "image_url", "data",
                       "media_type", "detail", "format", "model"})
TEXT_KEYS = ("messages", "system", "input", "instructions", "prompt")
LOCAL_SUFFIXES = (".localhost", ".local", ".lan", ".home", ".internal", ".home.arpa")
SHARED_SPACE = ipaddress.ip_network("100.64.0.0/10")  # addresses a private overlay network hands out


def local(url) -> bool:
    """Whether a model server's address is this computer or its local network."""
    host = (urlsplit(str(url)).hostname or "").lower()
    if not host or host == "localhost" or host.endswith(LOCAL_SUFFIXES):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host  # a bare machine name is a neighbour on the network
    return address.is_loopback or address.is_private or address.is_link_local or address in SHARED_SPACE


def cloud_tag(model) -> bool:
    """Ollama runs a model tagged "cloud" (minimax-m2:cloud, gpt-oss:120b-cloud) on its own servers,
    behind the address of the Ollama on this computer."""
    tag = str(model or "").casefold().rpartition(":")[2]
    return ":" in str(model or "") and (tag == "cloud" or tag.endswith("-cloud"))


CLOUD_NAME = re.compile(r"(?i)^(?:[\w.-]+/)*(?:gpt-(?!oss|j\b|neo|2\b|sw3)|chatgpt|o[1345](?:-|$)|claude-|gemini-|grok-|sonar)")


def cloud_name(model) -> bool:
    """A name only a cloud model has, met at a local address: most likely a gateway that sends on."""
    name = str(model or "")
    return bool(CLOUD_NAME.match(name)) and not re.search(r"(?i)gguf|distill|\.bin$|\.safetensors$|[:-]q\d", name)


def likely(value: str) -> bool:
    """A value given to a name such as PASSWORD that looks like a secret, not like code or a stand-in."""
    if "[[SECRET" in value or value.isdigit() or NOT_A_SECRET.search(value) or value.startswith(("$", "{", "%")) or PLACEHOLDER.search(value):
        return False
    if value.lower() in {"true", "false", "null", "none", "undefined"}:
        return False
    kinds = sum(bool(re.search(pattern, value)) for pattern in (r"[a-z]", r"[A-Z]", r"[0-9]", r"[^A-Za-z0-9]"))
    return kinds >= 2 or len(value) >= 16


def partial(text: str) -> bool:
    """text could be the start of a placeholder that the rest of the answer completes."""
    if len(text) <= len(HEAD):
        return HEAD.startswith(text)
    if not text.startswith(HEAD):
        return False
    rest = text[len(HEAD):]
    digits = rest.rstrip("]")
    closing = len(rest) - len(digits)
    return bool(re.fullmatch(r"[0-9a-f]{0,8}", digits)) and (closing == 0 or (len(digits) == 8 and closing == 1))


def held(text: str) -> int:
    """How many characters at the end of text may be the start of a placeholder."""
    for size in range(min(len(text), len(HEAD) + 9), 0, -1):
        if partial(text[-size:]):
            return size
    return 0


class Mask:
    def __init__(self):
        self.mode, self.names_mode, self.salt = "off", "off", b"workroom"
        self.named = NamedSecrets()   # the user's own, by name
        self.listed = NamedSecrets()  # the user's old list of words: secrets without a name, for the models of mode
        self.labels = {}  # a name as it stands in a placeholder -> as the user wrote it
        self.keys, self.patterns = [], []
        self.known = {}  # the found secrets: a placeholder's eight characters -> the value
        self.hosts, self.nets = frozenset(), ()  # the hosts under test: names, each with all under it, and networks
        self.longest = 0  # the words of the longest name
        self.inside = {}  # an address -> whether it is in one of the networks
        self.cache = {}  # a text's digest -> (what it is with all that replaced, its hosts); None: nothing to replace
        self.seen = {}   # a secret's name -> places it was hidden in since the count was last taken

    def configure(self, mode="off", words="", known=(), salt=b"", secrets=(), names_mode="all", hosts=None):
        """mode, for the found secrets, and names_mode, for the user's own: "off", "cloud" (models outside
        the local network) or "all". words: the user's old list, a line each: the text itself, or
        /a pattern/. known: keys the app holds. secrets: the user's own, Secret or its fields. hosts: what a
        security program keeps from a cloud model, whatever the modes ({"names", "nets"})."""
        literal, patterns = [], []
        for line in str(words or "").splitlines():
            line = line.strip()
            if len(line) > 2 and line.startswith("/") and line.endswith("/"):
                try:
                    patterns.append(re.compile(line[1:-1]))
                except re.error:
                    continue  # a pattern that does not compile hides nothing
            elif len(line) >= 4:
                literal.append(line)
        salt = bytes(salt or b"workroom")
        self.labels = {str(row["name"]): str(row.get("label") or row["name"]) for row in secrets or () if isinstance(row, dict)}
        rows = [row if isinstance(row, Secret) else Secret(str(row["name"]), str(row["value"]), str(row.get("kind") or "password"), bool(row.get("everywhere")),
                                                          tuple(row.get("not_here") or ())) for row in secrets or ()]
        mode, names_mode = (value if value in ("cloud", "all") else "off" for value in (mode, names_mode))
        under = frozenset(str(name).lower() for name in (hosts or {}).get("names") or ())
        nets = tuple(ipaddress.ip_network(net) for net in (hosts or {}).get("nets") or ())
        wanted = (mode, names_mode, literal, [pattern.pattern for pattern in patterns], salt, rows, sorted(map(str, known or ())), under, nets)
        if wanted == getattr(self, "wanted", None):
            return
        self.wanted = wanted
        self.cache.clear()
        self.inside.clear()
        self.mode, self.names_mode, self.patterns, self.salt = mode, names_mode, patterns, salt
        self.hosts, self.nets, self.longest = under, nets, max((len(RUN.findall(name)) for name in under), default=0)
        self.keys = sorted({str(key) for key in known or () if key and len(str(key)) >= 8}, key=len, reverse=True)
        written = self.named.written
        self.named = NamedSecrets(rows, salt)
        self.named.written.update(written)  # what a placeholder already in the chat stands for
        self.listed = NamedSecrets([Secret("hidden_" + self.name(word), word, "other") for word in dict.fromkeys(literal)], salt)

    def applies(self, url, model="", mode=None) -> bool:
        mode = self.mode if mode is None else mode
        return mode == "all" or (mode == "cloud" and (not local(url) or cloud_tag(model) or cloud_name(model)))

    def hides_hosts(self, url, model="") -> bool:
        """Whether a model at this address is kept from the hosts under test: any but the user's own."""
        return bool(self.hosts or self.nets) and self.applies(url, model, "cloud")

    def name(self, secret: str) -> str:
        return hmac.new(self.salt, secret.encode("utf-8", "surrogatepass"), hashlib.sha256).hexdigest()[:8]

    def value(self, name, mark=None):
        """What [[SECRET:name]] or [[SECRET:name:mark]] stands for; None for nothing."""
        found = self.named.value(name, mark)
        return self.listed.value(name, mark) if found is None else found

    def stands(self, name, text) -> bool:
        """Whether a text holds a secret of the user's own as a value."""
        return any(hit.hidden and hit.secret.name == name for book in (self.named, self.listed) for hit in book.look(text))

    def spans(self, text: str) -> list[tuple[int, int]]:
        """The secrets found without a name."""
        found = []
        for word in self.keys:
            start = text.find(word)
            while start >= 0:
                found.append((start, start + len(word)))
                start = text.find(word, start + len(word))
        for pattern in self.patterns:
            found += [match.span() for match in pattern.finditer(text) if match.end() - match.start() >= 4]
        for pattern, group in FORMATS:
            found += [match.span(group) for match in pattern.finditer(text)]
        for pattern, group in NAMED:
            found += [match.span(group) for match in pattern.finditer(text) if likely(match.group(group))]
        # A placeholder stays as it is: what the model wrote, and what the user's own secrets became.
        standing = [match.span() for match in named_secrets.STANDING.finditer(text)] if "[[" in text else []
        merged = []
        for start, end in sorted(found):
            if end <= start or any(start < right and left < end for left, right in standing):
                continue
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            else:
                merged.append((start, end))
        return merged

    def marks(self, text: str, path: str = "", formats=True, names=True) -> list[tuple[int, int, str]]:
        """Where the secrets stand in a text and what a model gets in their place: (start, end, placeholder), in order."""
        found = []
        for book in [self.named] * bool(names) + [self.listed] * bool(formats):
            found += [(hit.start, hit.end, book.placeholder(hit.secret, text[hit.start:hit.end])) for hit in book.look(text, path) if hit.hidden]
        for start, end in self.spans(text) if formats else ():
            name = self.name(text[start:end])
            self.known[name] = text[start:end]
            found.append((start, end, f"{HEAD}{name}]]"))
        kept = []
        for row in found:  # the user's own come first: a name says more than a number
            if not any(row[0] < right and left < row[1] for left, right, _mark in kept):
                kept.append(row)
        return sorted(kept)

    def places(self, text: str) -> list[tuple[int, int]]:
        """Where a host under test stands: the name the program gives, without what is before it, or an address of
        its networks. A name of the program with more round it (my-shop.example, shop.example.org) is hidden too:
        better so than a file named after it left to be read."""
        found = []
        for match in DOTTED.finditer(text) if self.hosts else ():
            token, base = match.group(0), match.start()
            runs = [run.span() for run in RUN.finditer(token)]
            first = 0
            while first < len(runs):
                start = runs[first][0]
                glued = GLUED.match(text, base + start)
                starts = [start, *([glued.end() - base] if glued and glued.end() - base <= runs[first][1] else [])]
                last = next((last for last in range(min(len(runs), first + self.longest) - 1, first - 1, -1)
                             if (begin := next((one for one in starts if token[one:runs[last][1]].replace("\\", "").lower() in self.hosts), None)) is not None), -1)
                if last < 0:
                    first += 1
                    continue
                found.append((base + begin, base + runs[last][1]))
                first = last + 1
        if self.nets:
            found += [match.span() for match in DIGITS.finditer(text) if self.address(match.group(0))]
        if any(net.version == 6 for net in self.nets):
            found += [match.span() for match in COLONS.finditer(text) if self.address(match.group(0))]
        return found

    def address(self, text: str) -> bool:
        """Whether it is an address of one of the networks."""
        if text not in self.inside:
            if len(self.inside) > 20000:
                self.inside.clear()
            try:
                address = ipaddress.ip_address(text)
                self.inside[text] = any(address.version == net.version and address in net for net in self.nets)
            except ValueError:
                self.inside[text] = False
        return self.inside[text]

    def without_hosts(self, text: str, found: dict) -> str:
        """text with the hosts under test replaced; found gathers a placeholder's name -> the host."""
        standing = [match.span() for match in named_secrets.STANDING.finditer(text)] if "[[" in text else []
        parts, at = [], 0
        for start, end in sorted(self.places(text)):
            if start < at or any(start < right and left < end for left, right in standing):
                continue
            name = self.name(text[start:end])
            found[name] = text[start:end]
            parts += [text[at:start], f"{HEAD}{name}]]"]
            at = end
        return "".join([*parts, text[at:]])

    def text(self, text: str, path: str = "", formats=True, names=True, hosts=None) -> str:
        """text with its secrets replaced. path: the file it comes from, where that is known. hosts: gathers the
        hosts under test that were replaced as well (without_hosts); None: they stay."""
        if len(text) < named_secrets.SHORTEST or PICTURE.match(text):
            return text
        digest = hashlib.blake2b(f"{formats:d}{names:d}{hosts is not None:d}{path}\0{text}".encode("utf-8", "surrogatepass"), digest_size=16).digest()
        if digest in self.cache:
            kept = self.cache[digest]
            if kept is None:
                return text
            if hosts is not None:
                hosts.update(kept[1])
            return kept[0]
        result, counts = self.named.hide(text, path) if names and self.named else (text, {})
        if formats:
            if self.listed:
                result, more = self.listed.hide(result, path)
                counts.update(more)
            parts, at = [], 0
            for start, end in self.spans(result):
                name = self.name(result[start:end])
                self.known[name] = result[start:end]
                counts["_" + name] = counts.get("_" + name, 0) + 1
                parts += [result[at:start], f"{HEAD}{name}]]"]
                at = end
            result = "".join([*parts, result[at:]])
        under = {}
        if hosts is not None:  # last: a secret with a host's name in it is known by the whole of it
            result = self.without_hosts(result, under)
            hosts.update(under)
        for name, places in counts.items():  # counted once for each text: every request carries the chat again
            self.seen[name] = self.seen.get(name, 0) + places
        if len(self.cache) > 20000:
            self.cache.clear()
        self.cache[digest] = (result, under) if result != text else None
        return result

    def walk(self, value, put, paths, key="", path="", call=False):
        """call: value is what a call's arguments hold, where any field may have a secret."""
        if isinstance(value, str):
            if key in SKIP_KEYS and not call:
                return value
            if key == "arguments" and not call and value.lstrip()[:1] == "{":
                # A call's arguments are JSON: looked at as the texts they hold, a file's among them.
                try:
                    inner = json.loads(value)
                except ValueError:
                    return put(value, path)
                changed = self.walk(inner, put, paths, "", str(inner.get("path") or path), True)
                return value if changed == inner else json.dumps(changed, ensure_ascii=False)
            return put(value, path)
        if isinstance(value, list):
            return [self.walk(item, put, paths, key, path, call) for item in value]
        if isinstance(value, dict):
            if not call:
                path = paths.get(str(value.get("tool_call_id") or value.get("call_id") or "")) or path
            return {name: self.walk(item, put, paths, name, path, call) for name, item in value.items()}
        return value

    def body(self, body: dict, formats=True, names=True, note=True, hosts=None) -> dict:
        """The request's body as the model gets it. hosts: as in text()."""
        paths = read_paths(body)
        masked = {**body, **{key: self.walk(body[key], lambda text, path: self.text(text, path, formats, names, hosts), paths, key)
                             for key in (*TEXT_KEYS, "query", "documents") if key in body}}
        return noted(masked, (NOTE if formats or names else "") + (PLACES if hosts is not None else "")) if note else masked

    def take(self) -> dict:
        """What was hidden since this was last asked: {name: places}; a found secret's name starts with "_"."""
        seen, self.seen = self.seen, {}
        return seen

    def request(self, httpx, request):
        """The request to send in place of this one, or the same."""
        return self.masked(httpx, request)[0]

    def masked(self, httpx, request) -> tuple:
        """(the request to send, the hosts its answer is to have put back (response()))."""
        path = request.url.path.rstrip("/")
        generation = path.endswith(GENERATION_PATHS)
        if request.method != "POST" or not generation and not path.endswith(OTHER_PATHS) \
                or self.mode == "off" and (self.names_mode == "off" or not self.named) and not (self.hosts or self.nets):
            return request, {}
        try:
            body = json.loads(request.content) if request.content else None
        except (ValueError, httpx.RequestNotRead):
            return request, {}
        if not isinstance(body, dict) or "model" not in body:
            return request, {}  # another service that happens to have such a path
        formats = generation and self.applies(request.url, body["model"])
        names = bool(self.named) and self.applies(request.url, body["model"], self.names_mode)
        hosts = {} if self.hides_hosts(request.url, body["model"]) else None
        if not formats and not names and hosts is None:
            return request, {}
        put_back = hosts is not None and generation
        headers = {key: value for key, value in request.headers.items() if key.lower() != "content-length" and not (put_back and key.lower() == "accept-encoding")}
        if put_back:
            headers["Accept-Encoding"] = "identity"  # the answer is read as it comes, so it must come uncompressed
        sent = httpx.Request(request.method, request.url, headers=headers, json=self.body(body, formats, names, note=generation, hosts=hosts),
                             extensions=request.extensions)
        return sent, hosts if put_back else {}

    def response(self, httpx, response, found, streamed):
        """The model's answer with the hosts under test back in place of their placeholders."""
        if not found or response.status_code != 200:
            return response
        events = "text/event-stream" in response.headers.get("content-type", "")
        if not streamed:
            try:
                response._content = Unmasker(found, events).whole(response.content)
            except Exception:
                pass  # an answer that cannot be read is left as it came
            return response
        if isinstance(response.stream, httpx.AsyncByteStream):
            response.stream = async_stream(httpx, response.stream, Unmasker(found, events))
        elif isinstance(response.stream, httpx.SyncByteStream):
            response.stream = sync_stream(httpx, response.stream, Unmasker(found, events))
        return response


def read_paths(body: dict) -> dict:
    """A tool call's id -> the file it named: a file's text is judged by what kind of file it is."""
    found = {}
    for message in body.get("messages") or body.get("input") or ():
        if not isinstance(message, dict):
            continue
        for call in [*(message.get("tool_calls") or ()), message]:
            function = call.get("function") if isinstance(call, dict) and isinstance(call.get("function"), dict) else call
            arguments = function.get("arguments") if isinstance(function, dict) else None
            if isinstance(arguments, str) and '"path"' in arguments:
                try:
                    path = json.loads(arguments).get("path")
                except (ValueError, AttributeError):
                    continue
                if isinstance(path, str) and path:
                    found[str(call.get("call_id") or call.get("id") or "")] = path
    return found


def noted(body: dict, note=NOTE) -> dict:
    """The body with the model told what the placeholders are, at the end of its system prompt."""
    if isinstance(body.get("system"), str):
        return {**body, "system": body["system"] + note}
    if isinstance(body.get("instructions"), str):
        return {**body, "instructions": body["instructions"] + note}
    messages = body.get("messages")
    if not isinstance(messages, list):
        return body
    for index, message in enumerate(messages):
        if isinstance(message, dict) and message.get("role") in ("system", "developer"):
            content = message.get("content")
            if isinstance(content, str):
                content = content + note
            elif isinstance(content, list):
                content = [*content, {"type": "text", "text": note.strip()}]
            else:
                continue
            return {**body, "messages": [*messages[:index], {**message, "content": content}, *messages[index + 1:]]}
    return {**body, "messages": [{"role": "system", "content": note.strip()}, *messages]}


class Unmasker:
    """Puts the real values back into an answer. A streamed answer may break a placeholder between
    two events, so the end of each piece of text that could be the start of one waits for the next."""

    def __init__(self, found, events):
        self.found, self.events = found, events
        self.buffer = b""
        self.carry = {}  # (choice, field, tool call) -> text held back
        self.envelope = {}

    def value(self, match, escaped):
        secret = self.found.get(match.group(1))
        if secret is None:
            return match.group(0)
        return json.dumps(secret, ensure_ascii=False)[1:-1] if escaped else secret

    def plain(self, text, escaped=None):
        """A whole text. escaped: it is JSON text itself (a tool call's arguments), so a value goes
        in as JSON; by default that is told from the text."""
        if HEAD not in text:
            return text
        if escaped is None:
            escaped = False
            if text.lstrip()[:1] in ("{", "["):
                try:
                    json.loads(text)
                    escaped = True
                except ValueError:
                    pass
        return PLACEHOLDER.sub(lambda match: self.value(match, escaped), text)

    def deep(self, value):
        if isinstance(value, str):
            return self.plain(value)
        if isinstance(value, list):
            return [self.deep(item) for item in value]
        if isinstance(value, dict):
            return {key: self.deep(item) for key, item in value.items()}
        return value

    def whole(self, content: bytes) -> bytes:
        """An answer that came in one piece."""
        if self.events:
            return b"".join(self.feed(content) + self.end())
        return json.dumps(self.deep(json.loads(content)), ensure_ascii=False).encode("utf-8")

    def pour(self, key, text, escaped):
        text = PLACEHOLDER.sub(lambda match: self.value(match, escaped), self.carry.pop(key, "") + text)
        size = held(text)
        if size:
            self.carry[key] = text[-size:]
            text = text[:-size]
        return text

    def release(self, index, delta):
        """What was held back for one choice goes out with the event that ends it."""
        for key in [key for key in self.carry if key[0] == index]:
            text = self.carry.pop(key)
            if key[1] != "arguments":
                delta[key[1]] = (delta.get(key[1]) or "") + text
                continue
            calls = delta.setdefault("tool_calls", [])
            call = next((row for row in calls if isinstance(row, dict) and row.get("index", 0) == key[2]), None)
            if call is None:
                calls.append({"index": key[2], "function": {"arguments": text}})
            else:
                function = call.setdefault("function", {})
                function["arguments"] = (function.get("arguments") or "") + text

    def chunk(self, data):
        choices = data.get("choices") if isinstance(data, dict) else None
        if not isinstance(choices, list):
            return self.deep(data)  # another shape of stream: whole placeholders only
        self.envelope = {key: data[key] for key in ("id", "object", "created", "model") if key in data}
        for choice in choices:
            if not isinstance(choice, dict):
                continue
            index = choice.get("index", 0)
            delta = choice.get("delta")
            if not isinstance(delta, dict):
                delta = {}
            for field in ("content", "reasoning_content", "reasoning"):
                if isinstance(delta.get(field), str):
                    delta[field] = self.pour((index, field, 0), delta[field], False)
            for call in delta.get("tool_calls") or []:
                function = call.get("function") if isinstance(call, dict) else None
                if isinstance(function, dict) and isinstance(function.get("arguments"), str):
                    function["arguments"] = self.pour((index, "arguments", call.get("index", 0)), function["arguments"], True)
            if choice.get("finish_reason"):
                self.release(index, delta)
                choice["delta"] = delta
        return data

    def rest(self) -> bytes:
        """An event for what is still held when the stream ends without saying so."""
        if not self.carry:
            return b""
        choices = []
        for index in sorted({key[0] for key in self.carry}):
            delta = {}
            self.release(index, delta)
            choices.append({"index": index, "delta": delta, "finish_reason": None})
        return b"data: " + json.dumps({**self.envelope, "choices": choices}, ensure_ascii=False).encode("utf-8")

    def event(self, raw: bytes, separator: bytes) -> bytes:
        lines, out = raw.split(b"\n"), []
        for line in lines:
            ending = b"\r" if line.endswith(b"\r") else b""
            payload = line[5:].strip() if line.startswith(b"data:") else None
            if payload is None:
                out.append(line)
            elif payload == b"[DONE]":
                rest = self.rest()
                out.append((rest + separator if rest else b"") + line)
            else:
                try:
                    data = json.loads(payload)
                except ValueError:
                    out.append(line)
                    continue
                out.append(b"data: " + json.dumps(self.chunk(data), ensure_ascii=False).encode("utf-8") + ending)
        return b"\n".join(out)

    def feed(self, chunk: bytes) -> list[bytes]:
        self.buffer += chunk
        if not self.events:
            return []  # one JSON document: read whole at the end
        out = []
        while True:
            cuts = [(self.buffer.find(mark), mark) for mark in (b"\n\n", b"\r\n\r\n")]
            cuts = [(at, mark) for at, mark in cuts if at >= 0]
            if not cuts:
                return out
            at, mark = min(cuts)
            raw, self.buffer = self.buffer[:at], self.buffer[at + len(mark):]
            out.append(self.event(raw, mark) + mark)

    def end(self) -> list[bytes]:
        buffer, self.buffer = self.buffer, b""
        if not self.events:
            try:
                return [json.dumps(self.deep(json.loads(buffer)), ensure_ascii=False).encode("utf-8")] if buffer else []
            except ValueError:
                return [buffer]
        out = [self.event(buffer, b"\n\n")] if buffer else []
        rest = self.rest()
        return out + ([rest + b"\n\n"] if rest else [])


def async_stream(httpx, upstream, unmasker):
    class Unmasked(httpx.AsyncByteStream):
        async def __aiter__(self):
            async for chunk in upstream:
                for piece in unmasker.feed(chunk):
                    yield piece
            for piece in unmasker.end():
                yield piece

        async def aclose(self):
            await upstream.aclose()
    return Unmasked()


def sync_stream(httpx, upstream, unmasker):
    class Unmasked(httpx.SyncByteStream):
        def __iter__(self):
            for chunk in upstream:
                yield from unmasker.feed(chunk)
            yield from unmasker.end()

        def close(self):
            upstream.close()
    return Unmasked()


MASK = Mask()


def chat_salt(folder) -> bytes:
    """A value of the chat's own that keys the placeholders' names; made once, kept beside the chat."""
    import os
    from pathlib import Path
    path = Path(folder) / "mask-salt"
    try:
        if path.is_file() and len(path.read_bytes()) >= 16:
            return path.read_bytes()
        salt = os.urandom(16)
        path.write_bytes(salt)
        return salt
    except OSError:
        return os.urandom(16)
