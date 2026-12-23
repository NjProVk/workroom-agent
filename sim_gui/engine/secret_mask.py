"""Secrets hidden from a model that runs on someone else's server (Settings -> Experimental).

A request to the model has its keys, tokens and passwords replaced by placeholders such as
[[SECRET_3f9a12cd]], and the answer has them put back before the engine reads it: a tool call the
model writes with a placeholder runs with the real value, and the chat shows the real value. The
engine's own history is never changed, so switching this off loses nothing.

What counts as a secret: the well-known token formats, the values of settings whose names say so
(PASSWORD=..., "api_key": "..."), the words the user listed, and the keys the app itself holds.
A placeholder's name is a keyed hash of the value: one secret is one placeholder in every request
of the chat, so the model server's cache holds, and the name tells nothing about the value.

By default only a model outside this computer and its local network is kept from the secrets; the
user may ask for the same with local models.

In the chats of a security program that asks for it (Settings -> Bug bounty) the names and addresses
under test are kept from such a model the same way, whether or not the secrets are.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import re
from urllib.parse import urlsplit

GENERATION_PATHS = ("/chat/completions", "/completions", "/responses", "/messages")
HEAD = "[[SECRET_"
PLACEHOLDER = re.compile(r"\[\[SECRET_([0-9a-f]{8})\]\]")
NOTE = ("\n\nSecrets in this conversation (keys, tokens, passwords) are replaced with placeholders such as "
        "[[SECRET_xxxxxxxx]] (eight characters in place of the x). Wherever a value is needed, in a command, a file or a tool call, write its placeholder "
        "exactly as it stands: the real value is put back before anything runs. Do not ask for the real value.")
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


def likely(value: str) -> bool:
    """A value given to a name such as PASSWORD that looks like a secret, not like code or a stand-in."""
    if value.isdigit() or NOT_A_SECRET.search(value) or value.startswith(("$", "{", "%")) or PLACEHOLDER.search(value):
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
        self.mode, self.salt = "off", b"workroom"
        self.words, self.patterns = [], []
        self.names, self.nets = frozenset(), ()  # the hosts under test: names, each with all under it, and networks
        self.longest = 0  # the words of the longest name
        self.inside = {}  # an address -> whether it is in one of the networks
        self.cache = {}  # a text's digest -> what it is with its secrets replaced; None: nothing to replace
        self.seen = set()  # the secrets hidden since the count was last taken

    def configure(self, mode="off", words="", known=(), salt=b"", hosts=None):
        """mode: "off", "cloud" (models outside the local network) or "all". words: the user's own
        list, a line each: the text itself, or /a pattern/. known: keys the app holds. hosts: what a
        security program keeps from a cloud model, whatever the mode ({"names", "nets"})."""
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
        literal += [str(key) for key in known if key and len(str(key)) >= 8]
        literal = sorted(set(literal), key=len, reverse=True)
        mode = mode if mode in ("cloud", "all") else "off"
        salt = bytes(salt or b"workroom")
        names = frozenset(str(name).lower() for name in (hosts or {}).get("names") or ())
        nets = tuple(ipaddress.ip_network(net) for net in (hosts or {}).get("nets") or ())
        if (mode, literal, [pattern.pattern for pattern in patterns], salt, names, nets) != (
                self.mode, self.words, [pattern.pattern for pattern in self.patterns], self.salt, self.names, self.nets):
            self.cache.clear()
            self.inside.clear()
            self.longest = max((len(RUN.findall(name)) for name in names), default=0)
        self.mode, self.words, self.patterns, self.salt, self.names, self.nets = mode, literal, patterns, salt, names, nets

    def kinds(self, url=None) -> tuple[bool, bool]:
        """What a model at this address is kept from: (the secrets, the hosts under test)."""
        away = url is None or not local(url)
        return self.mode == "all" or (self.mode == "cloud" and away), bool(self.names or self.nets) and away

    def applies(self, url) -> bool:
        return any(self.kinds(url))

    def name(self, secret: str) -> str:
        return hmac.new(self.salt, secret.encode("utf-8", "surrogatepass"), hashlib.sha256).hexdigest()[:8]

    def places(self, text: str) -> list[tuple[int, int]]:
        """Where a host under test stands: the name the program gives, without what is before it, or an address of
        its networks. A name of the program with more round it (my-shop.example, shop.example.org) is hidden too:
        better so than a file named after it left to be read."""
        found = []
        for match in DOTTED.finditer(text) if self.names else ():
            token, base = match.group(0), match.start()
            runs = [run.span() for run in RUN.finditer(token)]
            first = 0
            while first < len(runs):
                start = runs[first][0]
                glued = GLUED.match(text, base + start)
                starts = [start, *([glued.end() - base] if glued and glued.end() - base <= runs[first][1] else [])]
                last = next((last for last in range(min(len(runs), first + self.longest) - 1, first - 1, -1)
                             if (begin := next((one for one in starts if token[one:runs[last][1]].replace("\\", "").lower() in self.names), None)) is not None), -1)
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

    def spans(self, text: str, kinds=(True, True)) -> list[tuple[int, int]]:
        found = self.places(text) if kinds[1] else []
        if not kinds[0]:
            return sorted(found)
        for word in self.words:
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
        merged = []
        for start, end in sorted(found):
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            elif end > start:
                merged.append((start, end))
        return merged

    def text(self, text: str, found: dict, kinds=None) -> str:
        """text with its secrets replaced; found gathers placeholder name -> secret. kinds: what to replace
        (kinds()), by default all that is kept from a cloud model."""
        kinds = self.kinds() if kinds is None else kinds
        if len(text) < (3 if kinds[1] else 8) or PICTURE.match(text):
            return text
        digest = kinds, hashlib.blake2b(text.encode("utf-8", "surrogatepass"), digest_size=16).digest()
        if digest in self.cache:
            kept = self.cache[digest]
            if kept is None:
                return text
            found.update(kept[1])
            return kept[0]
        spans = self.spans(text, kinds)
        if not spans:
            self.remember(digest, None)
            return text
        parts, names, at = [], {}, 0
        for start, end in spans:
            secret = text[start:end]
            if PLACEHOLDER.fullmatch(secret):
                continue  # what the model wrote and nobody could put back stays as it is
            name = self.name(secret)
            names[name] = secret
            parts += [text[at:start], f"{HEAD}{name}]]"]
            at = end
        parts.append(text[at:])
        result = "".join(parts)
        self.remember(digest, (result, names))
        found.update(names)
        return result

    def remember(self, digest, value):
        if len(self.cache) > 20000:
            self.cache.clear()
        self.cache[digest] = value

    def walk(self, value, found, key="", kinds=None):
        if isinstance(value, str):
            return value if key in SKIP_KEYS else self.text(value, found, kinds)
        if isinstance(value, list):
            return [self.walk(item, found, key, kinds) for item in value]
        if isinstance(value, dict):
            return {name: self.walk(item, found, name, kinds) for name, item in value.items()}
        return value

    def body(self, body: dict, kinds=None) -> tuple[dict, dict]:
        """The request's body as the model gets it, and the secrets it no longer holds."""
        kinds, found = self.kinds() if kinds is None else kinds, {}
        masked = {**body, **{key: self.walk(body[key], found, "", kinds) for key in TEXT_KEYS if key in body}}
        masked = noted(masked, (NOTE if kinds[0] or not kinds[1] else "") + (PLACES if kinds[1] else ""))
        self.seen.update(name for name, value in found.items() if not kinds[1] or self.places(value) != [(0, len(value))])
        return masked, found

    def take(self) -> int:
        """How many different secrets were hidden since this was last asked."""
        count = len(self.seen)
        self.seen.clear()
        return count

    def request(self, httpx, request):
        """(the request to send, the secrets hidden in it). None in place of the secrets: the
        request is not one to a model, or its model may see everything."""
        if not (self.mode != "off" or self.names or self.nets) or request.method != "POST" or not request.url.path.rstrip("/").endswith(GENERATION_PATHS):
            return request, None
        kinds = self.kinds(request.url)
        if not any(kinds):
            return request, None
        try:
            body = json.loads(request.content) if request.content else None
        except (ValueError, httpx.RequestNotRead):
            return request, None
        if not isinstance(body, dict) or "model" not in body:
            return request, None  # another service that happens to have such a path
        masked, found = self.body(body, kinds)
        headers = {key: value for key, value in request.headers.items() if key.lower() not in ("content-length", "accept-encoding")}
        # The answer is read as it comes, so it must come uncompressed.
        headers["Accept-Encoding"] = "identity"
        return httpx.Request(request.method, request.url, headers=headers, json=masked, extensions=request.extensions), found

    def response(self, httpx, response, found, streamed):
        """The model's answer with the real values back in place of the placeholders."""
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
