"""A chat's KV cache kept while another agent uses its slot on a llama.cpp server
(Settings -> Provider, "Keep the chat's cache on the server's disk").

A server with one slot holds one conversation's cache. When a subagent or another chat takes the
slot, the chat's next request reads its whole conversation again. llama.cpp can save a slot to a
file on its own disk and load it back (POST /slots/{id}?action=save|restore, with the server
started with --slot-save-path). So before a request goes to a slot that holds another chat's
cache, that cache is saved; before a chat's request goes to a slot that holds someone else's, the
chat's own copy is loaded back. Subagents' caches are short-lived and not saved.

Every request to the model waits at the gate (one at a time, across the app's engine processes),
and the keeper runs inside it, so the slot's owner, kept in a file in the data folder, is always
the one that used it last. A server that refuses (no --slot-save-path, not llama.cpp) is not asked
again in this engine; the user hears about it once.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

TIMEOUT = 300.0  # a large cache takes seconds to write; reading the conversation anew takes longer


def server_root(url):
    """http://host:8080/v1/chat/completions -> http://host:8080"""
    parts = urlsplit(str(url))
    path = parts.path
    for suffix in ("/chat/completions", "/completions", "/responses", "/messages"):
        if path.rstrip("/").endswith(suffix):
            path = path.rstrip("/")[: -len(suffix)]
            break
    if path.endswith("/v1"):
        path = path[:-3]
    return urlunsplit((parts.scheme, parts.netloc, path.rstrip("/"), "", ""))


def file_name(owner):
    """The file on the server's disk for one chat; the same name each time, so files do not pile up."""
    return "agentsim-" + re.sub(r"[^A-Za-z0-9_-]", "", str(owner))[:80] + ".bin"


class SlotKeeper:
    def __init__(self, state_path, chat, min_tokens=8000, notify=None):
        self.path = Path(state_path)
        self.chat = re.sub(r"[^A-Za-z0-9_-]", "", str(chat))[:80] or "chat"
        self.min_tokens = max(0, int(min_tokens or 0))
        self.notify = notify or (lambda key, detail="": None)
        self.enabled = False
        # The slot a request without id_slot lands in: slot 0 of a server with one slot.
        self.default_slot = None
        self.refused = set()

    # -- whose request, which slot ------------------------------------------------------------
    def owner(self):
        """The chat's own agent (and its compaction and goal checks) is the chat; a subagent is
        the chat and its id."""
        from sim_gui.engine.model_gate import agent_key
        key = agent_key()
        return self.chat if key is None else f"{self.chat}/{key}"

    def slot_of(self, body):
        slot = body.get("id_slot") if isinstance(body, dict) else None
        if isinstance(slot, int) and slot >= 0:
            return slot
        return self.default_slot

    # -- the shared record ---------------------------------------------------------------------
    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {"slots": dict(data.get("slots") or {}), "saved": dict(data.get("saved") or {})}
        except (OSError, ValueError):
            pass
        return {"slots": {}, "saved": {}}

    def store(self, state):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, self.path)
        except OSError:
            pass

    # -- the server ----------------------------------------------------------------------------
    @staticmethod
    def call(root, slot, action, name, headers):
        import httpx
        from agent_sim.core.hosts import tls
        try:
            response = httpx.post(f"{root}/slots/{slot}", params={"action": action}, json={"filename": name},
                                  headers=headers, timeout=TIMEOUT, verify=tls())
        except Exception as exc:  # the server is gone: its cache is gone with it
            return None, f"{type(exc).__name__}: {exc}"
        try:
            data = response.json()
        except ValueError:
            data = {}
        if response.status_code != 200 or not isinstance(data, dict) or "error" in data:
            error = data.get("error") if isinstance(data, dict) else None
            message = error.get("message") if isinstance(error, dict) else error or response.text[:200]
            return None, f"HTTP {response.status_code}: {message}"
        return data, ""

    # -- around one request ---------------------------------------------------------------------
    def before(self, url, body, headers):
        """Called at the gate, right before the request goes to the server. Returns what was done
        (for the turn's timeline and the cache badge) or None."""
        if not self.enabled:
            return None
        slot = self.slot_of(body)
        root = server_root(url)
        if slot is None or root in self.refused:
            return None
        auth = {key: value for key, value in (headers or {}).items() if key.lower() == "authorization"}
        me = self.owner()
        state = self.load()
        place = f"{root}#{slot}"
        here = state["slots"].get(place) or {}
        done = {"slot": slot, "place": place, "owner": me}
        if here.get("owner") == me:
            return done
        started = time.time()
        holder = str(here.get("owner") or "")
        # What the slot holds belongs to another chat: put it on the server's disk first.
        if holder and "/" not in holder and int(here.get("tokens") or 0) >= self.min_tokens:
            data, error = self.call(root, slot, "save", file_name(holder), auth)
            if data is None:
                self.refuse(root, error)
                return None
            state["saved"][f"{root}#{holder}"] = {"tokens": int(data.get("n_saved") or here.get("tokens") or 0),
                                                 "file": file_name(holder), "at": time.time()}
            done["saved"] = int(data.get("n_saved") or 0)
        # This chat's own cache, saved when something else took the slot: load it back.
        mine = state["saved"].get(f"{root}#{me}") if "/" not in me else None
        if mine:
            data, error = self.call(root, slot, "restore", mine.get("file") or file_name(me), auth)
            if data is None:
                state["saved"].pop(f"{root}#{me}", None)  # a lost file is not asked for again
                if "not supported" in error.lower() or "501" in error:
                    self.refuse(root, error)
            else:
                done["restored"] = int(data.get("n_restored") or mine.get("tokens") or 0)
        if "saved" in done or "restored" in done:
            done["ms"] = round((time.time() - started) * 1000)
        state["slots"][place] = {"owner": me, "tokens": done.get("restored", 0), "at": time.time()}
        self.store(state)
        return done

    def after(self, done, usage):
        """The request is answered: the slot now holds its prompt and answer."""
        if not done or not usage or not self.enabled:
            return
        state = self.load()
        place = done.get("place")
        row = state["slots"].get(place)
        if not isinstance(row, dict) or row.get("owner") != done.get("owner"):
            return
        row["tokens"] = int(usage.get("prompt") or 0) + int(usage.get("completion") or 0)
        self.store(state)

    def refuse(self, root, error):
        self.refused.add(root)
        self.notify("slotSaveRefused", error[:300])


KEEPER = SlotKeeper(Path(os.devnull), "chat")
