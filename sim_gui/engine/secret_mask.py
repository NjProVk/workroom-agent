"""Secrets a model does not see: the user's own, by name (services/named_secrets.py), and what looks like
a key to anyone (Settings -> Experimental).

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
    # A password inside an address: scheme://user:password@host
    (re.compile(r"[a-z][a-z0-9+.-]*://[^\s/:@]+:([^\s/@]{3,})@"), 1),
]
# Values that are secrets because of the name they are given to: (pattern, the group); the value
# must also look like one (likely), so that code such as TOKEN_LIMIT=100000 is left alone.
NAMED = [
    # NAME=value, as in .env files and shell exports.
    (re.compile(r"(?m)^[ \t]*(?:export[ \t]+|set[ \t]+)?[A-Z0-9_]*(?:PASSWORD|PASSWD|SECRET|TOKEN|API_?KEY|ACCESS_?KEY|"
                r"PRIVATE_?KEY|CREDENTIAL)[A-Z0-9_]*[ \t]*=[ \t]*[\"']?([^\s\"'#]{8,})"), 1),
    # "name": "value" and name = "value", as in code and configuration files.
    (re.compile(r"(?i)[\"']?\b[\w.-]*(?:password|passwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key)[\w.-]*[\"']?"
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


class Mask:
    def __init__(self):
        self.mode, self.names_mode, self.salt = "off", "off", b"workroom"
        self.named = NamedSecrets()   # the user's own, by name
        self.listed = NamedSecrets()  # the user's old list of words: secrets without a name, for the models of mode
        self.labels = {}  # a name as it stands in a placeholder -> as the user wrote it
        self.keys, self.patterns = [], []
        self.known = {}  # the found secrets: a placeholder's eight characters -> the value
        self.cache = {}  # a text's digest -> what it is with its secrets replaced; None: nothing to replace
        self.seen = {}   # a secret's name -> places it was hidden in since the count was last taken

    def configure(self, mode="off", words="", known=(), salt=b"", secrets=(), names_mode="all"):
        """mode, for the found secrets, and names_mode, for the user's own: "off", "cloud" (models outside
        the local network) or "all". words: the user's old list, a line each: the text itself, or
        /a pattern/. known: keys the app holds. secrets: the user's own, Secret or its fields."""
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
        wanted = (mode, names_mode, literal, [pattern.pattern for pattern in patterns], salt, rows, sorted(map(str, known or ())))
        if wanted == getattr(self, "wanted", None):
            return
        self.wanted = wanted
        self.cache.clear()
        self.mode, self.names_mode, self.patterns, self.salt = mode, names_mode, patterns, salt
        self.keys = sorted({str(key) for key in known or () if key and len(str(key)) >= 8}, key=len, reverse=True)
        written = self.named.written
        self.named = NamedSecrets(rows, salt)
        self.named.written.update(written)  # what a placeholder already in the chat stands for
        self.listed = NamedSecrets([Secret("hidden_" + self.name(word), word, "other") for word in dict.fromkeys(literal)], salt)

    def applies(self, url, model="", mode=None) -> bool:
        mode = self.mode if mode is None else mode
        return mode == "all" or (mode == "cloud" and (not local(url) or cloud_tag(model) or cloud_name(model)))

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

    def text(self, text: str, path: str = "", formats=True, names=True) -> str:
        """text with its secrets replaced. path: the file it comes from, where that is known."""
        if len(text) < named_secrets.SHORTEST or text.startswith("data:"):
            return text
        digest = hashlib.blake2b(f"{formats:d}{names:d}{path}\0{text}".encode("utf-8", "surrogatepass"), digest_size=16).digest()
        if digest in self.cache:
            kept = self.cache[digest]
            return text if kept is None else kept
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
        for name, places in counts.items():  # counted once for each text: every request carries the chat again
            self.seen[name] = self.seen.get(name, 0) + places
        if len(self.cache) > 20000:
            self.cache.clear()
        self.cache[digest] = result if result != text else None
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

    def body(self, body: dict, formats=True, names=True, note=True) -> dict:
        """The request's body as the model gets it."""
        paths = read_paths(body)
        masked = {**body, **{key: self.walk(body[key], lambda text, path: self.text(text, path, formats, names), paths, key)
                             for key in (*TEXT_KEYS, "query", "documents") if key in body}}
        return noted(masked) if note else masked

    def take(self) -> dict:
        """What was hidden since this was last asked: {name: places}; a found secret's name starts with "_"."""
        seen, self.seen = self.seen, {}
        return seen

    def request(self, httpx, request):
        """The request to send in place of this one, or the same."""
        path = request.url.path.rstrip("/")
        generation = path.endswith(GENERATION_PATHS)
        if request.method != "POST" or not generation and not path.endswith(OTHER_PATHS) \
                or self.mode == "off" and (self.names_mode == "off" or not self.named):
            return request
        try:
            body = json.loads(request.content) if request.content else None
        except (ValueError, httpx.RequestNotRead):
            return request
        if not isinstance(body, dict) or "model" not in body:
            return request  # another service that happens to have such a path
        formats = generation and self.applies(request.url, body["model"])
        names = bool(self.named) and self.applies(request.url, body["model"], self.names_mode)
        if not formats and not names:
            return request
        headers = {key: value for key, value in request.headers.items() if key.lower() != "content-length"}
        return httpx.Request(request.method, request.url, headers=headers, json=self.body(body, formats, names, note=generation),
                             extensions=request.extensions)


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


def noted(body: dict) -> dict:
    """The body with the model told what the placeholders are, at the end of its system prompt."""
    if isinstance(body.get("system"), str):
        return {**body, "system": body["system"] + NOTE}
    if isinstance(body.get("instructions"), str):
        return {**body, "instructions": body["instructions"] + NOTE}
    messages = body.get("messages")
    if not isinstance(messages, list):
        return body
    for index, message in enumerate(messages):
        if isinstance(message, dict) and message.get("role") in ("system", "developer"):
            content = message.get("content")
            if isinstance(content, str):
                content = content + NOTE
            elif isinstance(content, list):
                content = [*content, {"type": "text", "text": NOTE.strip()}]
            else:
                continue
            return {**body, "messages": [*messages[:index], {**message, "content": content}, *messages[index + 1:]]}
    return {**body, "messages": [{"role": "system", "content": NOTE.strip()}, *messages]}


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
