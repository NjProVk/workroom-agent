"""A chat whose model server does not answer waits for it, and goes on by itself when it does.

Two ways lead here: a message sent while nothing listens at the server's address (it is kept, and no engine is started for it), and an answer the server
fell away from. A server of the user's list (Settings -> Model servers) is started from the card in the chat, or by itself when the user said so once
("on_demand"); for one that is started elsewhere the address is looked at until somebody is there. Only the user's own addresses are waited for: a server
in the cloud has the retries of Bridge.after_network_failure. A key that is not accepted, or a model that is not there, is no matter of time: the card
says so at once, and the answer goes on when the user has changed it.

chat["server"]: {"state": "off" (in the list and not running), "silent" (not in the list), "starting", "failed" (it was started and did not come up), "key",
"model"; "name", "address", "id" of the profile, "since", "line": the last its program wrote, "held": how many messages wait (none: an answer that has
begun does), "itself": it was started without a press}."""
from __future__ import annotations

import ipaddress
import re
import time
import urllib.parse

from PySide6.QtCore import QTimer

from agent_sim.core.refusals import COMPANIES
from .server_said import said
from .services import model_servers, notifications
from .services.store import apply_event

LOOK = 1500  # ms between two looks at the servers that are waited for
WRONG_KEY = re.compile(r"\b401\b|AuthenticationError|invalid[ _]api[ _]key|incorrect api key|no auth credentials|invalid authentication|unauthorized", re.I)
NO_MODEL = re.compile(r"model_not_found|\b404\b.*\bmodel\b|\bmodel\b.{0,120}\b(?:not found|does not exist|is not a valid model)|no endpoints found|not a valid model id", re.I | re.S)


def place(url) -> tuple[str, int]:
    """(host, port) of an address; names of this computer are one."""
    try:
        said = urllib.parse.urlsplit(str(url or ""))
        host = (said.hostname or "").lower()
        return "127.0.0.1" if host in ("localhost", "::1", "0.0.0.0") or host.startswith("127.") else host, said.port or (443 if said.scheme == "https" else 80)
    except ValueError:
        return "", 0


def here(url) -> bool:
    """Whether a server is on this computer: a closed port there is told at once."""
    return place(url)[0] == "127.0.0.1"


def near(url) -> bool:
    """Whether it is the user's own: on this computer or in their network."""
    host = place(url)[0]
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return bool(host) and ("." not in host or host.endswith((".local", ".lan", ".home", ".internal")))


class ServerWait:
    def __init__(self, bridge):
        self.bridge = bridge
        self.said = {}  # chat -> the error its turn has just ended with
        self.gave_up = set()  # chats nobody watches whose server did not come up: they go on without waiting, and end as they would have
        self.held = {}  # chat -> {"begin": sends its message, "prompt": all that no engine has seen yet, "before": the chat as it was before it}
        self.timer = QTimer(bridge)
        self.timer.setInterval(LOOK)
        self.timer.timeout.connect(self.look)
        self.looking = False

    # What a chat works with ---------------------------------------------------------------------------------------------------------------------------
    def profile(self, url):
        where = place(url)
        return next((row for row in self.bridge.settings.values.get("model_servers") or [] if place(row["url"]) == where), None)

    def state_of(self, profile) -> str:
        return self.bridge.servers.state(profile["id"])["state"] if profile else ""

    def card(self, url, held=0) -> dict:
        profile, (host, port) = self.profile(url), place(url)
        return {"state": "off" if profile else "silent", "address": f"{host}:{port}", "url": str(url), "since": time.time(), **({"held": held} if held else {}),
                **({"id": profile["id"], "name": profile["name"]} if profile else {})}

    # A message to a server that is not there -------------------------------------------------------------------------------------------------------
    def must_wait(self, current, alone) -> bool:
        """Whether a message would find nobody. alone: nobody is there to press a button (a task of the schedule, a webhook): then only a server that may
        be started by itself is waited for. With a model to fall back on, that is what happens, as before."""
        url = current.get("ollama_host")
        if not alone:
            self.gave_up.discard(current.get("chat"))
        if not here(url) or current.get("chat") in self.gave_up:
            return False
        profile = self.profile(url)
        starts = profile is not None and (self.state_of(profile) == "starting" or profile.get("on_demand"))
        if model_servers.listens(url):
            return starts and self.state_of(profile) == "starting" and not model_servers.answers(url, 0.7)  # it is loading its model
        return starts or not alone and not self.bridge.fallback_profile()

    def hold(self, session, current, begin, prompt, before):
        """The message is kept until its server is there. A second one written meanwhile goes together with the first."""
        sid, first = session["id"], self.held.get(session["id"])
        self.held[sid] = kept = {"begin": begin, "prompt": prompt, "before": first["before"] if first else before}
        self.wait(session, self.card(current.get("ollama_host"), len(session["messages"]) - len(kept["before"]["chat"]["messages"])))

    @staticmethod
    def never_sent(session, card):
        """The app went while messages waited here. Nothing runs by itself after a start: they stand in the chat as one, with the word that it was not
        sent, and "Continue" sends it."""
        at = len(session["messages"]) - card["held"]
        rows = session["messages"][at:]
        session["messages"][at:] = [{**rows[0], "text": "\n\n".join(row["text"] for row in rows if row.get("text")),
                                     **{key: found for key in ("images", "attachments", "points") if (found := [one for row in rows for one in row.get(key) or []])}}]
        apply_event(session, {"type": "notice", "payload": {"key": "serverNotSent", "params": {"name": card.get("name") or card["address"]}}})

    def earlier(self, session) -> str:
        """What waits in this chat already, for the message that is being sent now; it waits no more."""
        session.pop("server", None)
        kept = self.held.get(session["id"])
        return kept["prompt"] + "\n\n" if kept else ""

    def fell(self, session, failure) -> bool:
        """An answer ended because the server went away: whether the chat waits for it."""
        url, _key = self.bridge.server_of(session)
        if not near(url) or model_servers.listens(url):
            return False
        profile, alone = self.profile(url), self.bridge.unattended(session["id"])
        if alone and session["id"] in self.gave_up:
            return False
        if (alone or self.bridge.fallback_profile()) and not (profile and (profile.get("on_demand") or self.state_of(profile) == "starting")):
            return False
        self.wait(session, {**self.card(url), "message": session["messages"][-1]["id"]})
        return True

    def refused(self, session, failure) -> bool:
        """The server answers, and not this key or not this model: trying again is of no use."""
        state = "key" if WRONG_KEY.search(failure) else "model" if NO_MODEL.search(failure) else ""
        if COMPANIES.search(failure):
            return False  # the model is there: the rule for its companies on OpenRouter leaves none, and the answer says so
        if not state or self.bridge.unattended(session["id"]) or not session["messages"]:
            return False
        url, key = self.bridge.server_of(session)
        session["server"] = {"state": state, "address": place(url)[0], "since": time.time(), "message": session["messages"][-1]["id"], "model": str((session.get("options") or {}).get("model") or "")}
        self.held[session["id"]] = {"begin": None, "prompt": "", "before": None, "with": (url, key, session["server"]["model"])}
        return True

    # Until it is there ----------------------------------------------------------------------------------------------------------------------------------
    def wait(self, session, card):
        session["server"] = card
        profile = self.profile(card["url"])
        if profile and (profile.get("on_demand") or self.state_of(profile) == "starting"):
            self.start(session, itself=self.state_of(profile) != "starting")
        self.bridge.mark(session, True)
        self.timer.start()
        if session["server"]["state"] != "starting":
            self.tell(session)

    def tell(self, session):
        """Nobody looks at the window: its notification says so, and the messengers that hear of approvals, with the button that starts the server."""
        bridge, card, sid = self.bridge, session["server"], session["id"]
        if bridge.window_focused or bridge.unattended(sid) or bridge.screen.shows(session):  # the card over the screen says it
            return
        text, title = bridge.settings.text, session.get("title") or bridge.settings.text("untitled")
        words = text("serverWaits").replace("{name}", card.get("name") or card["address"])
        bridge.notify("attention", {"kind": "approval", "id": sid, "title": title, "detail": words, "elapsed": None, "failed": False, "subagent": ""})
        if bridge.lock_desk.quiet(session, "server"):
            return
        choices = [(label, act) for act, label in said(text, card)["choices"]]
        if rows := bridge.channels.wanting("approval"):
            bridge.channels.offer("server:" + sid, rows, "approval", title, words, choices, lambda value: self.pressed(sid, value, choices), 86400)
        if bridge.settings.notifications_ready():
            token, chat = bridge.settings.telegram_token(), bridge.settings.values["telegram_chat_id"]
            bridge.telegram_task(lambda: notifications.send(token, chat, f"{title}\n\n{words}"))

    def pressed(self, sid, value, choices) -> str:
        session = self.bridge.sessions.get(sid)
        if session and session.get("server"):
            self.action({"id": sid, "action": value})
        return next(label for label, choice in choices if choice == value)

    def start(self, session, itself=False):
        card, profile = session["server"], self.profile(session["server"]["url"])
        if profile is None:
            raise ValueError("No such model server")
        try:
            self.bridge.servers.start(profile)
        except ValueError as error:
            card.update(state="failed", line=str(error)[:300])
        else:
            card.update(state="starting", since=self.bridge.servers.state(profile["id"]).get("since") or time.time(), line="")
        card.pop("itself", None)
        if itself:
            card["itself"] = True

    def waiting(self) -> list:
        return [session for session in self.bridge.sessions.values() if (session.get("server") or {}).get("url")]

    def look(self):
        """Who of them is there by now; what the ones that start are writing."""
        rows = self.waiting()
        if not rows:
            return self.timer.stop()
        for session in rows:
            self.follow(session)
        urls = {session["server"]["url"] for session in rows}
        if self.looking:
            return
        self.looking = True

        def told(found, error):
            self.looking = False
            for session in self.waiting():
                if found and found.get(session["server"]["url"]):
                    self.go_on(session)
        self.bridge.run_task(lambda: {url: model_servers.listens(url) and model_servers.answers(url) for url in urls}, told)

    def follow(self, session):
        card, before = session["server"], dict(session["server"])
        profile = self.profile(card["url"])
        if profile is None:
            if "id" in card:  # taken out of the list meanwhile
                card.pop("id"), card.pop("name", None)
                card["state"] = "silent"
        else:
            state = self.state_of(profile)
            card.update(id=profile["id"], name=profile["name"])
            if state == "starting":
                card.update(state="starting", since=self.bridge.servers.state(profile["id"])["since"], line=self.last_line(profile["id"]))
            elif card["state"] == "starting" and state in ("failed", "exited"):
                card.update(state="failed", line=self.last_line(profile["id"]))
                if self.bridge.unattended(session["id"]):  # nobody will press "start again": it fails as it would have without the server
                    self.gave_up.add(session["id"])
                    return self.go_on(session)
            elif card["state"] in ("starting", "silent") and state == "stopped":
                card.update(state="off", line="")
        if card != before:
            self.bridge.mark(session, True)

    def last_line(self, identifier) -> str:
        rows = [row.strip() for row in self.bridge.servers.log(identifier)[-4000:].splitlines() if row.strip()]
        return rows[-1][:300] if rows else ""

    def go_on(self, session):
        """It answers: the message leaves, or the answer goes on from where it stood."""
        sid, card, kept = session["id"], session.pop("server", None), self.held.pop(session["id"], None)
        last = session["messages"][-1] if session["messages"] else {}
        self.bridge.channels.forget("server:" + sid)
        try:
            if kept and kept["begin"]:
                now = self.bridge.options_now(session)
                # Written for a model of the user's own, with a closed file perhaps, and the chat has been given another one meanwhile.
                if why := self.bridge.help.exit.locks.closed(session, {"host": now.get("ollama_host"), "model": now.get("model")}):
                    return self.stands(session, why)
                kept["begin"](now)
            elif card and session["status"] == "idle" and last.get("id") == card.get("message") and last.get("interrupted"):
                self.bridge.continue_answer({"id": sid, "automatic": True})
            else:
                self.bridge.mark(session, True)
        except Exception as error:  # the project's folder is gone, the engine does not start, the chat may not work with this model
            self.stands(session, self.words(error), begun=not (kept and kept["begin"]))

    def stands(self, session, why, begun=False):
        """It could not go on: the reason stands under the message, and "Continue" is there for later."""
        apply_event(session, {"type": "error", "payload": why})
        apply_event(session, {"type": "worker_exit"})
        if not begun:
            self.bridge.lost_turn(session, begun=False)
        self.bridge.mark(session, True)
        self.bridge.turn_done(session["id"])  # the queue, a webhook, whoever began it

    def words(self, error) -> str:
        """An error in the user's language, where it has words there."""
        text, told = self.bridge.settings.text, getattr(error, "told", None)
        if told:
            said = text(told["key"])
            for name, value in told["values"].items():
                said = said.replace("{" + name + "}", str(value))
            return said
        return text(f"{error}Error") if str(error) in ("lockedChat", "lockedProject") else str(error)

    def changed(self):
        """Settings, or the model of a chat, are other than they were: a chat whose key or model was refused tries once more with the new ones, and one
        that waited for an address the user has left does so at once."""
        for session in [row for row in self.bridge.sessions.values() if row.get("server")]:
            sid, card, kept = session["id"], session["server"], self.held.get(session["id"]) or {}
            url, key = self.bridge.server_of(session)
            model = str(self.bridge.chosen_options(session, {}).get("model") or "")
            if card["state"] in ("key", "model"):
                if kept.get("with") and (url, key, model) != kept["with"]:
                    self.go_on(session)
            elif place(url) != place(card["url"]):
                if self.must_wait({"ollama_host": url, "chat": sid}, self.bridge.unattended(sid)):
                    self.wait(session, {**self.card(url, card.get("held")), **({"message": card["message"]} if card.get("message") else {})})
                else:
                    self.go_on(session)

    # The card's buttons ----------------------------------------------------------------------------------------------------------------------------------
    def action(self, args) -> dict:
        session = self.bridge.session(args["id"])
        card, act = session.get("server"), args.get("action")
        if not card:
            raise ValueError("The chat does not wait for a server any more")
        if act == "start":
            self.start(session)
        elif act == "stop" and card.get("id"):
            self.bridge.servers.stop(card["id"])
            card.update(state="off", line="")
        elif act == "on_demand" and card.get("id"):
            self.set_on_demand(card["id"], bool(args.get("on")))
            return {"ok": True}
        elif act == "drop":
            return self.drop(session)
        else:
            raise ValueError("Unknown action")
        self.bridge.mark(session, True)
        return {"ok": True}

    def set_on_demand(self, identifier, on):
        settings = self.bridge.settings
        settings.values["model_servers"] = [{**row, "on_demand": on} if row["id"] == identifier else row for row in settings.values["model_servers"]]
        settings.keep()
        self.bridge.servers_changed()

    def drop(self, session) -> dict:
        """The user does not wait: the message comes back to its field, an answer that was cut stays as it is."""
        sid, kept = session["id"], self.held.pop(session["id"], None)
        session.pop("server", None)
        self.bridge.channels.forget("server:" + sid)
        if kept and kept["before"]:
            return self.bridge.give_back(session, kept["before"])
        self.bridge.mark(session, True)
        self.bridge.turn_done(sid)
        QTimer.singleShot(0, self.bridge, lambda: self.bridge.goal_after_turn(sid))
        return {"ok": True}
