"""Settings -> Devices on the app's side: the user's other machines, kept by the hub of machine-pilot
(services/machine_pilot.py), a process that the chats' tools, other MCP clients and a terminal share with the app.

While devices are on, the app is connected to the hub from a thread with a loop of its own and hears of every
change; the page is shown what was seen last, so it never waits for a machine. Off, nothing is started. The hub ends
with the app or with the switch, unless somebody else uses it; commands on the machines go on either way.

The app's own is one thing: which machines the user trusts with commands that a chat with full access need not ask
about (`device_trust`). All else, the list, the names, the labels and the journal, is the hub's.
"""
from __future__ import annotations

import asyncio
from concurrent.futures import TimeoutError as Late
import contextlib
import os
import re
import threading
import time

from PySide6.QtCore import QObject, Signal

from .services import machine_pilot, qr

APP = "Workroom Agent"
JOURNAL = 200  # entries at a time
QUICK = 90.0  # the longest that a request of the page waits for the hub; what takes longer is told by an event
SCREEN = ("off", "look", "control")  # what agents may do with a machine's screen
# What the page may ask that needs no hub.
OWN = {"state", "enable", "dismiss", "reveal"}


def spelled(name) -> str:
    """A name as the hub takes one, a single word of letters, digits, dots, hyphens and underscores, out of what was typed:
    "my laptop" is my-laptop, and nobody is sent back for a space."""
    return "-".join(re.findall(r"[\w.\-]+", str(name or "")))[:40].strip("-.")


def trouble(exc) -> dict:
    """Why something did not work: the hub's name for it, which the page has words for, its own text, and what a
    machine or ssh said."""
    if isinstance(exc, (Late, TimeoutError)):
        return {"reason": "late", "text": "", "words": ""}
    return {"reason": getattr(exc, "reason", ""), "text": str(exc), "words": getattr(exc, "words", "")}


class Following(threading.Thread):
    """The connection to the hub. It starts the hub, and starts it again when it has died."""

    def __init__(self, heard):
        super().__init__(name="devices", daemon=True)
        client, _device = machine_pilot.load()
        self.refused = client.HubError
        self.hub = client.HubClient(APP, agent=os.environ.get("SSH_AUTH_SOCK", ""), launch=machine_pilot.launch)
        self.heard, self.over = heard, False
        self.loop, self.ready = None, threading.Event()

    def run(self):
        asyncio.run(self.live())

    async def live(self):
        self.loop, self.main = asyncio.get_running_loop(), asyncio.current_task()
        self.ready.set()
        pause = 1.0
        try:
            while not self.over:
                try:
                    async for _what in self.hub.watch():
                        await self.look()
                        pause = 1.0
                except self.refused as exc:
                    self.heard({"state": "error", "trouble": trouble(exc)})
                    await asyncio.sleep(pause)
                    pause = min(pause * 2, 30.0)
        except asyncio.CancelledError:
            pass
        finally:
            await self.leave()

    async def look(self):
        ask = self.hub.call
        status, config, machines, requests = await asyncio.gather(ask("status"), ask("config"), ask("machines"), ask("requests"))
        self.heard({"state": "on", "trouble": None, "status": status, "config": config, "machines": machines["machines"],
                    "requests": requests["requests"]})

    async def leave(self):
        """A hub that only this app and its chats have used ends with it: it would listen on for ten minutes. One in
        the middle of a copy finishes that first."""
        with contextlib.suppress(self.refused, TimeoutError, OSError):
            async with asyncio.timeout(3):
                if await self.hub.running():
                    users = (await self.hub.call("status"))["clients"]
                    if all(one["pid"] == os.getpid() or one["name"] == APP for one in users):
                        await self.hub.call("retire")
        await self.hub.close()

    # From other threads ----------------------------------------------------------------------------------
    def do(self, work):
        self.ready.wait(5)
        return asyncio.run_coroutine_threadsafe(work, self.loop)

    def ask(self, method, **params) -> dict:
        return self.do(self.hub.call(method, **params)).result(QUICK)

    def finish(self, wait: float = 0.0):
        self.over = True
        if self.ready.wait(1):
            with contextlib.suppress(RuntimeError):  # it has ended by itself
                self.loop.call_soon_threadsafe(self.main.cancel)
        if wait:
            self.join(wait)


class DeviceHost(QObject):
    moved = Signal(object)  # from the connection's thread: news for the page, if there are any
    settled = Signal(str, object)  # from there too: an answer for a chat's engine

    def __init__(self, bridge):
        super().__init__()
        self.bridge = bridge
        self.following: Following | None = None
        self.forget()
        self.moved.connect(self.tell)
        self.settled.connect(self.write)

    @property
    def values(self) -> dict:
        return self.bridge.settings.values

    def enabled(self) -> bool:
        return bool(self.values.get("devices_enabled")) and machine_pilot.available()

    def forget(self):
        self.seen = {"state": "off", "trouble": None}
        self.line: dict | None = None
        self.places: list[str] = []  # this computer's addresses, as the hub told them when it opened the port
        self.trying: dict | None = None  # a server that is being reached, or a code that is looked for
        self.answered: set[str] = set()  # requests that wait for the yes on the other side
        self.failed: dict | None = None  # the last machine that was not added, and why

    # Its life --------------------------------------------------------------------------------------------
    def apply(self):
        """Connected or not, as the settings say."""
        if self.enabled() and self.following is None:
            self.seen = {"state": "starting", "trouble": None}
            following = self.following = Following(lambda seen: self.hear(following, seen))
            following.start()
        elif not self.enabled() and self.following is not None:
            self.following.finish()
            self.following = None
            self.forget()

    def close(self):
        if self.following is not None:
            self.following.finish(4)
            self.following = None

    def hear(self, following, seen):
        if following is not self.following:
            return  # of a connection that is ending
        # Who has the line comes in by itself: nobody here has answered anything, so nobody here knows yet.
        came = next((one for one in seen.get("machines") or [] if one["how"] == "line" and one["id"] not in self.line["there"]), None) if self.line else None
        if came:
            self.line = None
        self.seen = seen
        self.moved.emit({"added": came["name"], "line": True} if came else None)

    def tell(self, news=None):
        self.bridge.notify("devices", {**self.view(), "news": news})

    # What the page shows ---------------------------------------------------------------------------------
    def view(self) -> dict:
        seen, now = self.seen, time.time()
        if self.line and self.line["until"] <= now:
            self.line = None
        status, config = seen.get("status") or {}, seen.get("config") or {}
        port = status.get("port") or 0
        place = machine_pilot.address(self.places[0], port) if self.places and port else ""
        return {
            "on": bool(self.values.get("devices_enabled")), "available": machine_pilot.available(), "state": seen["state"],
            "coming": machine_pilot.FOLDER.name in self.bridge.own_servers.due(), "coming_trouble": self.bridge.own_servers.trouble,
            "trouble": seen["trouble"], "failed": self.failed, "trying": self.trying,
            "hub": {**{key: status.get(key) for key in ("name", "port", "listening", "port_error", "folder", "bluetooth")},
                    "listen": config.get("listen", ""), "others": self.others(status)} if status else None,
            "window_until": status.get("window_until") or 0, "machines": [self.row(one) for one in seen.get("machines") or []],
            "requests": [self.request_row(one) for one in seen.get("requests") or []],
            "line": {key: self.line[key] for key in ("text", "until", "commands", "qr")} if self.line else None,
            "commands": machine_pilot.commands(place=place) if machine_pilot.available() else {},
            "program": str(machine_pilot.PROGRAM),
        }

    @staticmethod
    def others(status) -> list[str]:
        """Who else uses this list of machines now; the app's own chats do so under its name."""
        return sorted({one["name"] for one in status["clients"] if one["pid"] != os.getpid() and one["name"] not in ("", APP)})

    def row(self, one) -> dict:
        info = one.get("info") or {}
        if one.get("off"):
            state = "off"  # by the user: it stays in the list, and the hub lets nobody do a thing on it
        elif one["online"]:
            state = "online"
        elif one["problem"]:
            state = "trouble"
        elif one["kind"] == "ssh":
            state = "ready"  # it is called when somebody needs it
        else:
            state = "connecting" if one["expected"] else "away"
        return {**{key: one.get(key) for key in ("id", "name", "kind", "labels", "via", "how", "address", "added", "seen", "problem", "words", "reason")},
                "system": info.get("system", ""), "shell": info.get("shell", ""), "user": info.get("user", ""), "hostname": info.get("hostname", ""),
                "limited": "run" not in (one.get("allows") or []), "online": one["online"], "state": state,
                "trust": "full" if (self.values.get("device_trust") or {}).get(one["id"]) == "full" else "ask",
                "screen": one.get("screen") or "off", "live": {"kind": use["right"], "who": use["by"], "since": use["since"]} if (use := one.get("screen_use")) else None,
                "screen_trouble": {"reason": one["screen_reason"], "text": one.get("screen_text") or "", "words": one.get("screen_words") or ""} if one.get("screen_reason") not in (None, "", "unknown") else None}

    def request_row(self, one) -> dict:
        info = one["machine"]
        return {**{key: one[key] for key in ("id", "how", "address", "via", "until", "digits", "labels", "by")},
                "name": one["name"] or info.get("name") or one["address"], "system": info.get("system", ""), "user": info.get("user", ""),
                "answered": one["id"] in self.answered}

    def known(self) -> list[dict]:
        """The machines for other parts of the app: a security program says from which of them it may be worked."""
        return [{"id": one["id"], "name": one["name"], "system": (one.get("info") or {}).get("system", ""), "online": one["online"]}
                for one in self.seen.get("machines") or []]

    # What a chat's gate asks (engine/device_tools.py) -------------------------------------------------------
    def engine(self, chat, event) -> bool:
        """The machines as they are now, or the user's answer about a new one; False for any other event."""
        if event["type"] not in {"device_rows", "device_answer"}:
            return False
        payload = event.get("payload") or {}
        if self.following is None or self.seen["state"] != "on":
            why = (self.seen.get("trouble") or {}).get("text") or "The app is still connecting to the devices. Try again in a moment."
            self.write(chat, {"id": payload.get("id"), "value": {"error": why if self.following else "Settings -> Devices is switched off."}})
        else:
            work = self.rows_of if event["type"] == "device_rows" else self.answer_of
            self.following.do(work(chat, payload, self.following))
        return True

    async def rows_of(self, chat, payload, following):
        """Asked of the hub anew: what has just changed counts for the call that is about to run."""
        try:
            await following.look()
            value = self.for_engine()
        except following.refused as exc:
            value = {"error": str(exc)}
        self.settled.emit(chat, {"id": payload.get("id"), "value": value})

    def for_engine(self) -> dict:
        view = self.view()
        requests = [{**{key: one[key] for key in ("id", "how", "address", "digits", "name", "labels")},
                     **{key: str(one["machine"].get(name) or "") for key, name in (("machine", "name"), ("system", "system"), ("user", "user"))}}
                    for one in self.seen["requests"]]
        return {"machines": view["machines"], "requests": requests, "port": view["hub"]["port"],
                "window_until": view["window_until"] if view["window_until"] > time.time() else 0}

    async def answer_of(self, chat, payload, following):
        request, yes = str(payload.get("request") or ""), bool(payload.get("yes"))
        self.answered.update([request] if yes else [])
        try:
            told = await following.hub.call("pair/answer", request=request, yes=yes, name=spelled(payload.get("name")), labels=list(payload.get("labels") or []))
            machine = told["machine"]
            value = {"machine": machine and {"name": machine["name"], "labels": machine["labels"], "system": (machine.get("info") or {}).get("system", "")}}
        except following.refused as exc:
            value = {"machine": None, "error": str(exc), "words": getattr(exc, "words", "")}
        finally:
            self.answered.discard(request)
        self.settled.emit(chat, {"id": payload.get("id"), "value": value})
        if not following.over:
            with contextlib.suppress(following.refused):
                await following.look()

    def write(self, chat, answer):
        process = self.bridge.processes.get(chat)
        if process:
            process.write({"type": "answer", **answer})

    # What the page asks ----------------------------------------------------------------------------------
    def request(self, identifier, args):
        action = str(args.get("action") or "state")
        work = getattr(self, "do_" + action, None)
        if work is None:
            raise ValueError(f"Unknown request: {action}")
        if action in OWN:
            self.bridge.reply(identifier, self.told(work, args))
        elif self.following is None:
            self.bridge.reply(identifier, {**self.view(), "trouble": {"reason": "off", "text": "", "words": ""}})
        else:
            trust = args.pop("trust", None) if action == "change" else "ask" if action == "remove" else None
            self.bridge.background(identifier, lambda: self.told(work, args), lambda result: self.trust(args.get("id"), trust, result))

    def told(self, work, args) -> dict:
        try:
            return {**self.view(), **(work(args) or {})}
        except (Late, *((self.following.refused,) if self.following else ())) as exc:
            return {**self.view(), "trouble": trouble(exc)}

    def trust(self, machine, kind, result) -> dict | None:
        """On the window's own thread, as every change of the settings."""
        kept = dict(self.values.get("device_trust") or {})
        if kind is None or result.get("trouble") or (kept.get(machine) == "full") == (kind == "full"):
            return None
        kept.pop(machine, None)
        self.values["device_trust"] = {**kept, machine: "full"} if kind == "full" else kept
        self.bridge.settings.keep()
        return {**result, **self.view()}

    def trust_shown(self, machines):
        """"Don't ask again" on a card in a chat with full access: the same as in this device's own settings. Only the
        machines that the card names, and only from the app's own page (bridge: "answer")."""
        known = {row["id"] for row in self.view()["machines"]}
        self.values["device_trust"] = {**(self.values.get("device_trust") or {}), **{machine: "full" for machine in machines if machine in known}}
        self.bridge.settings.keep()

    def look(self):
        """What is shown next has the change in it."""
        self.following.do(self.following.look()).result(QUICK)

    def do_state(self, _args):
        return None

    def do_enable(self, args):
        self.bridge.lock_setting("devices_enabled", bool(args.get("on")))
        self.apply()
        return self.view()

    def do_dismiss(self, _args):
        self.failed = None
        return self.view()

    def do_reveal(self, _args):
        self.bridge.reveal(machine_pilot.PROGRAM)

    def do_open(self, _args):
        self.places = self.following.ask("pair/open")["addresses"]
        self.look()
        return self.view()

    def do_close(self, _args):
        self.following.ask("pair/close")
        self.look()
        return self.view()

    def do_line(self, _args):
        made = self.following.ask("pair/line")
        short = machine_pilot.short_line(made["line"])
        commands = machine_pilot.commands(made["line"])
        self.line = {"text": made["line"], "until": made["until"], "commands": commands, "there": {one["id"] for one in self.seen.get("machines") or []},
                     "qr": {system: ["".join("1" if cell else "0" for cell in row) for row in qr.matrix(machine_pilot.commands(short)[system])]
                            for system in ("android", "ios")}}
        self.look()
        return self.view()

    def do_change(self, args):
        machine, hub = str(args.get("id") or ""), self.following
        now = next((one for one in self.seen.get("machines") or [] if one["id"] == machine), None)
        if now is None:
            return {"trouble": {"reason": "removed", "text": "", "words": ""}}
        try:
            if (name := spelled(args.get("name"))) and name != now["name"]:
                hub.ask("machine/rename", machine=machine, name=name)
            if args.get("labels") is not None:
                wanted = [str(label).strip().lower() for label in args["labels"] if str(label).strip()]
                add, remove = [one for one in wanted if one not in now["labels"]], [one for one in now["labels"] if one not in wanted]
                if add or remove:
                    hub.ask("machine/label", on=[machine], add=add, remove=remove)
            if args.get("screen") in SCREEN and args["screen"] != (now.get("screen") or "off"):
                hub.ask("machine/screen", on=[machine], screen=args["screen"])
        finally:
            self.look()
        return self.view()

    def do_switch(self, args):
        self.following.ask("machine/switch", on=[str(args.get("id") or "")], off=not args.get("on"))
        self.look()
        return self.view()

    def do_screen_stop(self, args):
        """Whoever looks at that screen, or works on it, is stopped; the sign there goes away."""
        self.following.ask("screen/stop", on=[str(args.get("id") or "")])
        self.look()
        return self.view()

    def do_screen_look(self, args):
        """Whether that screen can be seen now, asked of the machine anew: it may be locked, or have none."""
        self.following.ask("screen/state", on=[str(args.get("id") or "")])
        self.look()
        return self.view()

    def do_remove(self, args):
        self.following.ask("machine/remove", machine=str(args.get("id") or ""), clean=bool(args.get("clean")))
        self.look()
        return self.view()

    def do_try(self, args):
        """Is it there now? Of a server that means to call it."""
        tried = self.following.ask("machine/try", machine=str(args.get("id") or ""))
        self.look()
        return {**self.view(), "tried": {"id": args.get("id"), "seconds": tried["seconds"], "trouble": {
            "reason": tried["reason"], "text": tried["problem"], "words": tried["words"]} if tried["problem"] else None}}

    def do_config(self, args):
        self.following.ask("config", set=dict(args.get("values") or {}))
        self.look()
        return self.view()

    def do_connection(self, _args):
        """The addresses of this computer, to choose the one to listen at."""
        _client, device = machine_pilot.load()
        return {"addresses": [address for address, _broadcast in device.own_addresses()]}

    def do_examine(self, _args):
        machine_pilot.load()
        from machine_pilot import doctor
        found = self.following.do(doctor.examine(self.following.hub)).result(QUICK)
        names = {doctor.OK: "ok", doctor.NOTE: "note", doctor.PROBLEM: "problem"}
        return {"report": [{"state": names[one.state], "text": one.text, "advice": one.advice} for one in found]}

    def do_journal(self, args):
        entries = self.following.ask("journal", count=int(args.get("count") or JOURNAL))["entries"]
        return {"entries": entries[::-1]}

    # What takes its time: told by an event ---------------------------------------------------------------
    def later(self, work, name, done=lambda: None):
        """In the connection's thread: work adds a machine, or says why not."""
        async def go(following=self.following):
            news = None
            try:
                machine = await work
                news = {"added": machine["name"]} if machine else None
            except following.refused as exc:
                self.failed = {**trouble(exc), "name": name}
            finally:
                done()
            if not following.over:
                await following.look()
                self.moved.emit(news)
        self.failed = None
        self.following.do(go())

    def do_answer(self, args):
        """A yes counts once the other side has said yes too, which may take minutes."""
        request = str(args.get("request") or "")
        row = next((one for one in self.view()["requests"] if one["id"] == request), None)
        if row is None:
            return {"trouble": {"reason": "late", "text": "", "words": ""}}
        yes, hub = bool(args.get("yes")), self.following.hub
        if yes:
            self.answered.add(request)

        async def answer():
            told = await hub.call("pair/answer", request=request, yes=yes, name=spelled(args.get("name")), labels=list(args.get("labels") or []))
            return told["machine"]
        self.later(answer(), row["name"], lambda: self.answered.discard(request))
        return self.view()

    def do_server(self, args):
        target, hub = str(args.get("target") or "").strip(), self.following.hub

        async def add():
            return (await hub.call("server/add", target=target, name=spelled(args.get("name")), labels=list(args.get("labels") or [])))["machine"]
        self.trying = {"kind": "server", "target": target}
        self.later(add(), target, self.tried)
        return self.view()

    def do_code(self, args):
        """The code that a machine shows. Typed here, it is the user's own yes."""
        code, hub = str(args.get("code") or "").strip(), self.following.hub

        async def add():
            request = (await hub.call("pair/code", code=code, name=spelled(args.get("name")), labels=list(args.get("labels") or [])))["request"]
            return (await hub.call("pair/answer", request=request["id"], yes=True))["machine"]
        self.trying = {"kind": "code", "target": code}
        self.later(add(), code, self.tried)
        return self.view()

    def tried(self):
        self.trying = None
