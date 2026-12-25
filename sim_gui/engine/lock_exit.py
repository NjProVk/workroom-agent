"""The last word of the locks (Settings -> Locks): what leaves for a model, or for anyone else outside.

Whatever way a closed file's content came into a chat (a command, a script, another tool, a copy), it
is taken out of the request here, right before it is sent: [[LOCKED: path]] stands in its place. The
engine's own history stays whole, and so does what the user sees.

A model on this computer or in the local network gets the content of the files the user let it read
and no other. A local address does not prove such a model: Ollama runs its ":cloud" models on its own
servers behind the same localhost, and a gateway sends on what it gets (secret_mask.own_name, and the
server is asked where its model runs).

When something here fails, the request does not go.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import re
import threading
from urllib.parse import unquote

from sim_gui.engine import secret_mask
from sim_gui.engine.lock_commands import mark
from sim_gui.services.lock_prints import squeeze

LOOK_AGAIN = 30.0  # seconds before the project is walked again for closed files that appeared
FIXED = {"type", "role", "id", "call_id", "tool_call_id", "model", "media_type", "detail", "format", "object", "status"}
PICTURE = re.compile(r"^data:[\w./+-]*;base64,")
NAMED = re.compile(r"\[\[SECRET:([^\W_][\w.-]{0,59})\]\]")


class LockedContent(PermissionError):
    """A request that may not leave as it is. final: asking again changes nothing (model_retry.py)."""
    final = True


class LockExit:
    def __init__(self):
        self.books = []            # ProjectPrints of the projects this process works for
        self.more = None           # () -> those of the other projects a chat has come to since
        self.kept = None           # the chat's file of what was cut: places only, never the content
        self.cuts = {}             # a text's digest -> [[from, to, name]]
        self.cache, self.version = {}, None
        self.extra = {}            # name -> Lock of what is closed and is no file: a note of a private chat
        self.granted = set()       # the names the user opened for this chat, for models of their own
        self.sent = set()          # the names the user sent in a message of theirs, for any model
        self.given = set()         # and those given in one to a model of their own, for such models alone
        self.written = set()       # the files the agent wrote in this chat: a program among them is not the project's own
        self.read = set()          # the closed files a model of the user's own has read here
        self.adds = set()          # the names the user lets lines be added to without a card (lock_adds.py)
        self.added = {}            # name -> the lines the agent added itself: no secret to it, whatever stands beside them
        self.model_hosts = set()   # host:port of the model servers this chat may use
        self.relays = {}           # host:port -> "own" or "cloud", the user's word
        self.asked = {}            # (host, model) -> whether the server says it runs the model itself
        self.last = {}             # which agent -> whether its model is the user's own
        self.report = lambda kind, payload: None
        self.lock = threading.RLock()

    @property
    def on(self) -> bool:
        return bool(self.extra or self.read) or any(book.locks.active() for book in self.books)

    @property
    def looks(self) -> bool:
        """Whether a request is to be looked at at all."""
        return self.on

    # A chat's state ---------------------------------------------------------------------------
    def open(self, runtime, books):
        self.books, self.kept = list(books), Path(runtime) / "locks-chat.json"
        try:
            state = json.loads(self.kept.read_text(encoding="utf-8"))
            self.cuts = {str(key): rows for key, rows in state.get("cuts", {}).items()}
            self.granted, self.sent, self.given, self.read, self.written = (
                set(state.get(name) or ()) for name in ("granted", "sent", "given", "read", "written"))
            self.adds = set(state.get("adds") or ())
            self.added.update({str(name): [str(line) for line in lines] for name, lines in (state.get("added") or {}).items()})
        except (OSError, ValueError, AttributeError):
            pass

    def save(self):
        if self.kept is None:
            return
        temporary = self.kept.with_suffix(".tmp")
        try:
            temporary.write_text(json.dumps({"cuts": self.cuts, "granted": sorted(self.granted), "sent": sorted(self.sent), "given": sorted(self.given),
                                             "read": sorted(self.read), "written": sorted(self.written)[-2000:],
                                             "adds": sorted(self.adds), "added": self.added}, ensure_ascii=False), encoding="utf-8")
            temporary.replace(self.kept)
        except OSError:
            pass

    # Whose model -------------------------------------------------------------------------------
    def own_model(self, url, model="") -> bool:
        """Whether a model runs on the user's own machines, as far as that can be known."""
        from sim_gui.engine.model_gate import host_key
        host = host_key(url)
        if self.relays.get(host) == "cloud" or not secret_mask.local(url) or secret_mask.cloud_tag(model):
            return False
        key = (host, str(model))
        if key not in self.asked:
            self.asked[key] = remote_host(url, model)
        if self.asked[key]:
            return False
        if secret_mask.cloud_name(model) and self.relays.get(host) != "own":
            self.report("lock_unsure", {"host": host, "model": str(model)})
            return False  # a cloud model's name on a local address: a gateway, until the user says otherwise
        return True

    # Looking -----------------------------------------------------------------------------------
    def refresh(self, age=LOOK_AGAIN):
        if self.more is not None:
            self.books += [book for book in self.more() if book not in self.books]
        version = tuple(book.refresh(age) for book in self.books)
        if version != self.version:
            self.version = version
            self.cache.clear()

    def spans(self, text: str) -> list:
        """[from, to, name] of the closed content in a text. What was found once stays found, also after
        the file changed or the engine started anew."""
        if len(text) < 4:
            return []
        digest = hashlib.blake2b(text.encode("utf-8", "surrogatepass"), digest_size=16).hexdigest()
        found = self.cache.get(digest)
        if found is None:
            found = [list(span) for book in self.books for span in book.prints.spans(text)]
            before = self.cuts.get(digest) or []
            joined = merged([*before, *found])
            if len(self.cache) > 20000:
                self.cache.clear()
            self.cache[digest] = found = joined
            if found and joined != before:
                self.cuts[digest] = joined
                self.save()
        return found

    def lock_of(self, name):
        if name in self.extra:
            return self.extra[name]
        for book in self.books:
            lock = book.locks.of(name)
            if lock is not None:
                return lock
        return None

    def may(self, lock, own: bool) -> bool:
        """What was read with the user's word stays in the chat: the same model gets it with each request."""
        return own and (lock.who == "own" or lock.who == "ask" and lock.name in self.read)

    def held(self, text: str, own=False, user=False) -> list:
        """The closed content a text may not carry: [from, to, lock]."""
        out = []
        for start, end, name in self.spans(text):
            lock = self.lock_of(name)
            if lock is not None and not self.may(lock, own) and not (user and (name in self.sent or own and name in self.given)):
                out.append((start, end, lock))
        return out

    def text(self, text: str, own: bool, user: bool, found: dict) -> str:
        held = self.held(text, own, user)
        if not held:
            return text
        parts, at = [], 0
        for start, end, lock in held:
            piece = self.by_name(lock.name, text[start:end])
            if piece is None:
                found[lock.name] = lock
            parts += [text[at:start], mark(lock) if piece is None else piece]
            at = end
        return "".join(parts) + text[at:]

    def by_name(self, name, piece) -> str | None:
        """A piece that is no more than lines the agent added to the closed file itself, with a secret by its name
        (lock_adds.py): the piece with that name in the value's place. So the model has read it in the code the value came
        from, and there it still has to change it. None for any other piece."""
        lines = [line for line in self.added.get(name, ()) if NAMED.search(line)]
        out = []
        for row in piece.split("\n") if lines else ():
            for line in lines:
                put, own = row, NAMED.sub(" ", line)
                for secret in NAMED.findall(line):
                    value = secret_mask.MASK.value(secret)
                    if value and value in put:
                        put = put.replace(value, f"[[SECRET:{secret}]]")
                if put != row and squeeze(re.sub(r"^\s*\d+\t", "", NAMED.sub(" ", put))) in squeeze(own):
                    out.append(put)
                    break
            else:
                return None
        return "\n".join(out) if out else None

    def walk(self, value, own, found, key="", user=False):
        if isinstance(value, str):
            if key in FIXED:
                return value
            picture = PICTURE.match(value[:100])
            if picture:
                return value if self.picture(value[picture.end():], own, found) is None else ""
            if key == "arguments" and value.lstrip()[:1] in "{[":
                try:
                    inner = json.loads(value)
                except ValueError:
                    return self.text(value, own, user, found)
                changed = self.walk(inner, own, found, "", user)
                return value if changed is inner else json.dumps(changed, ensure_ascii=False)
            return self.text(value, own, user, found)
        if isinstance(value, list):
            changed = [self.walk(item, own, found, key, user) for item in value]
            return value if all(new is old for new, old in zip(changed, value)) else changed
        if isinstance(value, dict):
            # What the user wrote while the agent worked comes as a tool's message of this name.
            user = value.get("role") == "user" or value.get("name") == "user_steering" if "role" in value else user
            source = value.get("source") if isinstance(value.get("source"), dict) else value
            data = source.get("data") or source.get("base64")
            if isinstance(data, str) and len(data) > 100 and ("media_type" in source or "mimeType" in source or "mime_type" in source or value.get("type") in {"image", "input_audio"}):
                lock = self.picture(data, own, found)
                return value if lock is None else {"type": "text", "text": mark(lock)}
            changed = {name: self.walk(item, own, found, name, user) for name, item in value.items()}
            if all(changed[name] is value[name] for name in value):
                return value
            if value.get("type") in {"image_url", "input_image"} and found:
                return {"type": "text" if value["type"] == "image_url" else "input_text", "text": mark(next(reversed(found.values())))}
            return changed
        return value

    def picture(self, data: str, own, found):
        """The lock on a closed file sent as it is (a picture, a sound), or None."""
        try:
            raw = base64.b64decode(data)
        except ValueError:
            return None
        for book in self.books:
            name = book.prints.file_of(raw)
            lock = self.lock_of(name) if name is not None else None
            if lock is not None and not self.may(lock, own):
                found[lock.name] = lock
                return lock
        return None

    def asks_own_server(self, url) -> bool:
        from sim_gui.engine.model_gate import host_key
        return secret_mask.local(url) and host_key(url) in self.model_hosts

    def closed_project(self):
        """The list of the chat's project when all of it is closed (sim_gui/home_desk.py), or None."""
        return next((book.locks for book in self.books if book.locks.home_lock["on"]), None)

    # A request on its way ----------------------------------------------------------------------
    def request(self, httpx, request, agent=None):
        """The request as it may leave. Raises LockedContent when it may not."""
        if not self.on:
            return request
        try:
            return self.checked(httpx, request, agent)
        except LockedContent:
            raise
        except Exception as exc:
            raise LockedContent(f"The request was not sent: it could not be checked for closed files ({type(exc).__name__}: {exc}).") from exc

    def checked(self, httpx, request, agent):
        from sim_gui.engine.model_gate import GENERATION_PATHS
        try:
            content = request.content
        except Exception:  # a form with files: its pieces are in memory or on this disk
            if not isinstance(request.stream, httpx.SyncByteStream):
                raise
            content = request.read()
        to_model = request.method == "POST" and request.url.path.rstrip("/").endswith((*GENERATION_PATHS, "/api/chat", "/api/generate"))
        body = None
        if content:
            try:
                body = json.loads(content)
            except ValueError:
                pass
        model = body.get("model") if isinstance(body, dict) else ""
        own = self.own_model(request.url, model if isinstance(model, str) else "")
        with self.lock:
            home = self.closed_project()
            # A model server of the user's own in the home network is also asked what models it has, how it counts.
            if home is not None and not (own if to_model else home.lets_out(str(request.url)) or self.asks_own_server(request.url)):
                self.report("lock_event", {"result": "refused", "lock": "", "rule": "", "tool": "request", "target": request.url.host, "own": own})
                raise LockedContent("The request was not sent: the user closed this project, and only models of their own work here. Tell them." if to_model
                                    else f"The request was not sent: {request.url.host} is not among the addresses this closed project may reach.")
            if home is not None and not secret_mask.local(request.url):
                self.report("lock_sent", {"host": request.url.host, "size": len(content or b"")})
            if to_model:
                self.last[agent] = own
                if self.read and not own:
                    raise LockedContent("This chat read files closed to cloud models (" + ", ".join(sorted(self.read)[:5]) + "), and what "
                                        "it says about them cannot be told from the rest. It goes on only with a model of the user's "
                                        "own; for a cloud model, start a new chat.")
            if own and not to_model:
                return request  # a server of the user's own, not a model: an MCP server, a page they work on
            self.refresh()
            if not any(book.prints for book in self.books):
                return request
            address = unquote(str(request.url))
            if not own and self.held(address):
                raise LockedContent("The request was not sent: its address carries the content of a closed file.")
            if not content:
                return request
            found = {}
            if body is None:
                if not own and self.held(content.decode("utf-8", "replace")):
                    raise LockedContent("The request was not sent: it carries the content of a closed file.")
                return request
            changed = self.walk(body, own, found)
        if changed is body:
            return request
        if found:
            self.report("lock_cut", {"names": [lock.shown for lock in found.values()], "host": request.url.host, "own": own})
        headers = {key: value for key, value in request.headers.items() if key.lower() not in ("content-length", "transfer-encoding")}
        return httpx.Request(request.method, request.url, headers=headers, json=changed, extensions=request.extensions)


def merged(spans) -> list:
    out = []
    for start, end, name in sorted(spans, key=lambda span: (span[0], span[1])):
        if out and start <= out[-1][1]:
            out[-1] = [out[-1][0], max(end, out[-1][1]), out[-1][2]]
        else:
            out.append([start, end, name])
    return out


def remote_host(url, model) -> str:
    """Where an Ollama server says it runs a model, when that is not on the server itself: a cloud
    model may have been given a plain name of its own. "" for its own models and for other servers."""
    if not model:
        return ""
    import urllib.request
    from urllib.parse import urlsplit
    parts = urlsplit(str(url))
    try:
        asked = urllib.request.Request(f"{parts.scheme}://{parts.netloc}/api/show", method="POST",
                                       data=json.dumps({"model": str(model)}).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(asked, timeout=3) as answer:
            told = json.loads(answer.read(2_000_000))
        return str(told.get("remote_host") or told.get("remote_model") or "") if isinstance(told, dict) else ""
    except (OSError, ValueError):
        return ""


EXIT = LockExit()


def install(module, leaving=EXIT):
    """The app's own process: what it sends out itself (channels, webhooks, a judge, speech, embeddings)
    is checked the same way. A chat's engine has this in model_gate, before everything else there."""
    if hasattr(module.Client.send, "_lock_exit"):
        module.Client.send._lock_exit[0] = leaving  # wrapped once; the newest app's lists count
        return
    holder = [leaving]
    plain_sync, plain_async = module.Client.send, module.AsyncClient.send

    def send(self, request, *args, **kwargs):
        return plain_sync(self, holder[0].request(module, request), *args, **kwargs)

    async def asend(self, request, *args, **kwargs):
        import asyncio
        if holder[0].looks:
            request = await asyncio.to_thread(holder[0].request, module, request)
        return await plain_async(self, request, *args, **kwargs)
    send._lock_exit = asend._lock_exit = holder
    module.Client.send, module.AsyncClient.send = send, asend


def outgoing(texts) -> list:
    """The locks whose content a call would carry out: to a site, a server, a console far away."""
    if not EXIT.on:
        return []
    with EXIT.lock:
        EXIT.refresh()
        return list({lock.name: lock for text in texts if len(text) >= 4 and squeeze(text)
                     for _start, _end, lock in EXIT.held(text)}.values())
