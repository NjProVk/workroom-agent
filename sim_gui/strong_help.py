"""Help of a stronger model when the chat's own is stuck (Settings -> Experimental).

The work runs on the chat's own model. When the app's record says that it is stuck (services/strong_model.py),
the user is offered to ask a stronger one of Settings -> Other models: whom, why, about what it costs, and the
exact text that would leave. What comes back is a message at the end of the chat, so the server of the chat's own
model keeps its cache; that model then goes on. With nobody to ask, or when the user chose so, it is asked by
itself within the ceilings (services/spending.py), which hold for the agent's call_model too.

Kept with the chat, session["help"]: "offer" (the card), "asking" (whom, since when), "from" (where the work was
when the last offer was answered: signs count from there), "asked" (advices this task got), "over" (they did not
help, and it was said), "muted" (no offers in this chat).
"""
from __future__ import annotations

import json
import time
import uuid

from . import answer_checks
from .engine.secret_mask import chat_salt
from .services import external_models, providers, research, strong_model, turn_facts
from .services.check_commands import shown
from .services.spending import Spending

ADVICES = 2  # for one task; then the agent says plainly that it is stuck
USUAL_ANSWER = 1500  # tokens, for the price on the card; the ceilings count the longest answer it may give
FAILING = {"check", "errors"}  # signs that a later call can take back


class StrongHelp:
    def __init__(self, bridge):
        self.bridge = bridge
        self.exit = strong_model.Exit()
        self.book = Spending(bridge.settings.directory)
        self.ready = {}      # an offer's id -> what it would send: {"text", "hidden", "tokens", "price"}
        self.preparing = {}  # chat id -> {"token", "auto"}: its brief is being written
        self.held = {}       # chat id -> what happens when no advice comes: its turn waits for it
        self.wound_up = set()  # runs of a called model that went over a ceiling
        for session in bridge.sessions.values():
            for key in ("offer", "asking", "preparing"):
                (session.get("help") or {}).pop(key, None)

    # What is set ------------------------------------------------------------------------------
    @property
    def values(self):
        return self.bridge.settings.values

    def profile(self, identifier=None):
        """The model to ask; None when the experiment is off or no model is chosen."""
        chosen = identifier or self.values.get("strong_help_model")
        rows = self.values.get("external_agents") or [] if self.values.get("strong_help") and chosen else []
        return next((row for row in rows if row.get("id") == chosen), None)

    def limits(self) -> dict:
        return {**{name: float(self.values.get(f"strong_help_{name}_limit") or 0) for name in ("chat", "day", "month")},
                "calls": int(self.values.get("strong_help_calls") or 0)}

    def patterns(self, session):
        return turn_facts.patterns_for(self.values.get("turn_facts_checks"), answer_checks.home(session))

    def secrets(self) -> list:
        """The keys the app holds: never part of a brief, wherever they turn up."""
        settings, found = self.bridge.settings, []
        for read in (settings.api_key, settings.telegram_token, settings.web_render_key,
                     lambda: external_models.keys(self.values.get("external_agents")).values(),
                     lambda: research.service_keys(self.values.get("research_services")).values()):
            value = read()
            found += [value] if isinstance(value, str) else list(value)
        return [key for key in found if key]

    def alone(self, session) -> bool:
        """Nobody is there to ask: a webhook's or a scheme's run, a schedule, the queue."""
        messages = session.get("messages") or []
        begun = messages[strong_model.task_start(messages)] if messages else {}
        return bool(self.bridge.unattended(session["id"]) or begun.get("scheduled") or self.bridge.queue.of_chat(session["id"]))

    def itself(self, session, profile) -> bool:
        """The chat runs on the very model that would be asked: it is stuck with what it knows already."""
        from agent_sim.core.hosts import same_server
        options = session.get("options") or {}
        hosts = [external_models.chat_base(host) for host in (options.get("ollama_host") or self.values.get("ollama_host"), profile.get("host"))]
        names = [str(name or "").casefold().removesuffix(":latest") for name in (options.get("model") or self.values.get("model"), profile.get("model"))]
        return names[0] == names[1] and (hosts[0] == hosts[1] or same_server(*hosts))

    def busy(self, sid) -> bool:
        session = self.bridge.sessions.get(sid) or {}
        return bool((session.get("help") or {}).get("asking") or (self.preparing.get(sid) or {}).get("auto"))

    # Signs ------------------------------------------------------------------------------------
    def look(self, session):
        """Whether the work is stuck by now; an offer goes when what it was made for is over."""
        help_ = session.get("help") or {}
        offer = help_.get("offer")
        if self.profile() is None or (self.values.get("strong_help_mode") == "button" and not offer):
            return
        if offer and offer["sign"]["sign"] not in FAILING:
            return
        sign = strong_model.sign(session, help_.get("from"), self.patterns(session))
        if offer:
            if sign is None:
                self.drop(session)
        elif sign:
            self.found(session, sign)

    def tool_done(self, session, block):
        """A call of the agent's own ended. The record is read only when that can change something."""
        offer = (session.get("help") or {}).get("offer")
        if self.values.get("strong_help") and (strong_model.broke(block) or (offer and offer["sign"]["sign"] in FAILING)):
            self.look(session)

    def loop(self, session):
        """The loop guard asks the user (engine/turn_guard.py)."""
        block = next((block for message in reversed(session["messages"]) for block in reversed(message.get("blocks") or [])
                      if block.get("type") == "tool"), {})
        self.found(session, {"sign": "loop", "name": str(block.get("name") or "")})

    def check_failed(self, session, step, attempts) -> bool:
        """The project's check has no fixes left. True: the turn is not over, a stronger model is being asked."""
        self.found(session, {"sign": "attempts", "check": str(step["command"]), "count": attempts})
        return self.hold(session)

    def goal_missed(self, session, goal, reason, otherwise) -> bool:
        """The goal was judged not met. True: a stronger model is asked first; otherwise() when nothing comes."""
        answer = next((row for row in reversed(session["messages"]) if row["role"] == "assistant"), None)
        if answer is None or strong_model.moved(session, answer, self.patterns(session)):
            goal["stuck"] = 0
            return False
        goal["stuck"] = goal.get("stuck", 0) + 1
        if goal["stuck"] >= strong_model.GOAL_MISSES:
            count, goal["stuck"] = goal["stuck"], 0
            self.found(session, {"sign": "goal", "count": count, "reason": reason})
        return self.hold(session, otherwise)

    def turn_ends(self, session) -> bool:
        """True: the turn is not over yet, advice is on its way."""
        last = session["messages"][-1] if session["messages"] else {}
        if last.get("role") != "assistant" or last.get("cancelled") or last.get("interrupted"):
            return False
        self.look(session)
        return self.hold(session)

    def hold(self, session, otherwise=None) -> bool:
        sid = session["id"]
        if not self.busy(sid):
            return False
        self.held[sid] = otherwise or (lambda: self.bridge.turn_done(sid))
        return True

    def release(self, sid):
        """No advice comes: what waited for it goes on as it would have."""
        otherwise = self.held.pop(sid, None)
        session = self.bridge.sessions.get(sid)
        if otherwise is not None and session is not None and session["status"] == "idle":
            otherwise()

    def found(self, session, sign) -> str:
        """The work is stuck: "asking" (by itself), "offered" (a card for the user), or "" (nothing is done)."""
        sid, mode = session["id"], self.values.get("strong_help_mode")
        profile, help_ = self.profile(), session.get("help") or {}
        if self.busy(sid):
            return "asking"
        if help_.get("offer") or sid in self.preparing:
            return "offered"
        if profile is None or mode == "button" or help_.get("muted") or self.itself(session, profile) or self.exit.closed(session, profile):
            return ""
        if help_.get("asked", 0) >= ADVICES:
            self.give_up(session)
            return ""
        if mode != "auto" and self.alone(session):
            return ""
        self.prepare(session, profile, sign, mode == "auto")
        return "asking" if mode == "auto" else "offered"

    def give_up(self, session):
        """Advised as often as a task may be, and stuck again: no more attempts, an honest word to the user."""
        help_ = session["help"]
        if help_.get("over"):
            return
        help_["over"] = True
        self.bridge.note_on_answer(session, "helpOver", "")
        process = self.bridge.processes.get(session["id"])
        if session["status"] in {"running", "waiting"} and process is not None:
            process.write({"type": "inject", "text": strong_model.GIVE_UP, "wait": True, "id": uuid.uuid4().hex})
        self.bridge.mark(session, True)

    # The offer --------------------------------------------------------------------------------
    def prepare(self, session, profile, sign, auto):
        """The brief and its price, written away from the page; then the card, or the question itself."""
        sid, token = session["id"], uuid.uuid4().hex[:12]
        self.preparing[sid] = {"token": token, "auto": auto}
        messages = session["messages"][strong_model.task_start(session["messages"]):]
        copy = json.loads(json.dumps({"id": sid, "project": session["project"], "goal": session.get("goal"), "messages": messages,
                                      "background_tasks": session.get("background_tasks") or []}))
        runtime = self.bridge.settings.directory / "runtime" / sid
        runtime.mkdir(parents=True, exist_ok=True)
        more = {"words": str(self.values.get("secret_mask_words") or ""), "known": self.secrets(), "salt": chat_salt(runtime),
                "secrets": self.bridge.lock_desk.secret_desk.secrets(), "hosts": None if strong_model.own(profile) else self.bridge.program_hub.hidden(session),
                "patterns": self.patterns(session), "outputs": runtime / "outputs"}

        def work():
            made = strong_model.brief(copy, sign, **more)
            made["text"] = self.exit.clean(copy, profile, made["text"])
            return {**made, "tokens": strong_model.tokens(made["text"]), "price": strong_model.price(profile)}

        def done(made, error):
            if (self.preparing.get(sid) or {}).get("token") != token:
                return  # stopped, or the user wrote meanwhile
            self.preparing.pop(sid)
            if self.bridge.sessions.get(sid) is not session:
                return
            (session.get("help") or {}).pop("preparing", None)
            if error is not None:
                self.failed(session, str(error))
            else:
                self.prepared(session, profile, sign, auto, token, made)
        self.bridge.run_task(work, done)

    def prepared(self, session, profile, sign, auto, identifier, made):
        own, price, size = strong_model.own(profile), made["price"], made["tokens"]
        most = strong_model.cost(price, size, strong_model.ANSWER_TOKENS)
        over = "" if own else self.book.over(self.limits(), session["id"], most)
        self.ready[identifier] = made
        # The brief was made of the whole texts; the card and the chat keep them short.
        sign = {**sign, **({"check": shown(sign["check"])} if sign.get("check") else {}),
                **({"question": sign["question"][:1000] + ("…" if len(sign["question"]) > 1000 else "")} if sign.get("question") else {})}
        session.setdefault("help", {})["offer"] = {
            "id": identifier, "sign": sign, "at": time.time(), "tokens": size,
            "to": {"id": profile["id"], "name": profile["name"], "model": profile["model"], "own": own},
            "estimate": strong_model.cost(price, size, USUAL_ANSWER), "most": most, "over": over,
            "spent": self.book.spent(session["id"]), "limits": self.limits()}
        if auto and not over:
            self.ask(session, identifier)
        elif auto and self.alone(session):  # over a ceiling, and nobody there who could allow it
            self.drop(session)
            self.dealt_with(session)
            self.bridge.note_on_answer(session, "helpCeiling", self.bridge.settings.text("helpLimit_" + over))
            self.release(session["id"])
        else:
            self.release(session["id"])
        self.bridge.mark(session, True)

    def drop(self, session):
        offer = (session.get("help") or {}).pop("offer", None)
        if offer:
            self.ready.pop(offer["id"], None)
            self.bridge.mark(session, True)

    def kept(self, session):
        """What the card would send, kept while the user's message can still be cancelled (Bridge.hold_sent)."""
        return self.ready.get(((session.get("help") or {}).get("offer") or {}).get("id"))

    def returned(self, session, made=None):
        """The chat is as it was before a message: its card is back, or gone when nothing stands behind it."""
        offer = (session.get("help") or {}).get("offer")
        if offer and made is not None:
            self.ready[offer["id"]] = made
        elif offer and offer["id"] not in self.ready:
            session["help"].pop("offer")

    def dealt_with(self, session):
        """From here on the signs count anew."""
        last = next((row for row in reversed(session["messages"]) if row["role"] == "assistant"), None)
        if last is not None:
            session["help"]["from"] = {"message": last["id"], "block": len(last.get("blocks") or [])}

    def user_wrote(self, session):
        """A task of its own begins: no offer and no advice of the one before."""
        self.preparing.pop(session["id"], None)
        self.held.pop(session["id"], None)
        self.drop(session)
        if (session.pop("help", None) or {}).get("muted"):
            session["help"] = {"muted": True}

    def stopped(self, session):
        """Stop: nobody waits for an advice any more."""
        sid, help_ = session["id"], session.get("help") or {}
        self.preparing.pop(sid, None)
        if help_.pop("preparing", None):
            self.bridge.mark(session, True)
        if help_.pop("asking", None):
            self.dealt_with(session)
            self.bridge.mark(session, True)
        self.release(sid)

    def forget(self, sid):
        self.preparing.pop(sid, None)
        self.held.pop(sid, None)

    # Asking -----------------------------------------------------------------------------------
    def ask(self, session, identifier):
        offer = (session.get("help") or {}).get("offer") or {}
        made, profile = self.ready.get(identifier), self.profile((offer.get("to") or {}).get("id"))
        if offer.get("id") != identifier or made is None or profile is None:
            raise ValueError(self.bridge.settings.text("helpGone"))
        closed = self.exit.closed(session, profile)
        if closed:
            self.drop(session)
            raise ValueError(closed)
        self.ready.pop(identifier)
        session["help"].pop("offer")
        session["help"]["asking"] = {"id": identifier, "name": profile["name"], "since": time.time()}
        self.bridge.mark(session, True)
        key = external_models.keys([profile]).get(profile["id"], "")

        def work():
            try:
                return self.exit.send(profile, key, made["text"])
            except strong_model.NoAdvice as failed:
                return failed
        self.bridge.run_task(work, lambda got, error: self.came(session, profile, offer["sign"], made, identifier, got, error))

    def came(self, session, profile, sign, made, identifier, got, error):
        failed = got if isinstance(got, strong_model.NoAdvice) else strong_model.NoAdvice(str(error)) if error is not None else None
        used = failed.usage if failed else got
        cost = 0.0 if strong_model.own(profile) else used["cost"]
        if cost is None:
            cost = strong_model.cost(made["price"], used["read"] or made["tokens"], used["written"])
        if failed is None or failed.sent:  # paid for, whether anybody still waits for it or not
            self.paid(session["id"], "help", profile, cost, used["read"], used["written"])
        if self.bridge.sessions.get(session["id"]) is not session or ((session.get("help") or {}).get("asking") or {}).get("id") != identifier:
            return
        session["help"].pop("asking")
        self.dealt_with(session)
        if failed:
            self.failed(session, self.bridge.settings.text(failed.key) if failed.key else str(failed))
            return
        session["help"]["asked"] = session["help"].get("asked", 0) + 1
        text = strong_model.shown_again(got["text"], made["hidden"])
        self.deliver(session, {"name": profile["name"], "model": profile["model"], "text": text, "cost": cost, "read": used["read"],
                               "written": used["written"], "cut": got["cut"], "sign": sign,
                               # With the stand-ins it came with: the next brief tells of it so.
                               **({"as_sent": got["text"]} if text != got["text"] else {})})

    def failed(self, session, reason):
        self.bridge.note_on_answer(session, "helpFailed", reason[:300])
        self.bridge.mark(session, True)
        self.release(session["id"])

    def deliver(self, session, advice):
        """At the end of the chat: with the agent's next step while it works, else as the message that starts it."""
        goal, question = session.get("goal"), session.get("question") or {}
        if goal and goal.get("paused") == "stalled":
            goal.update(paused="", quiet=0, turns=0, unknown=0)
        try:
            self.bridge.send_message({"id": session["id"], "text": strong_model.told(advice), "automatic": True, "advice": advice,
                                      **({"goal": True} if goal and not goal.get("paused") else {})})
        except Exception as exc:  # the engine would not start
            self.failed(session, str(exc))
            return
        self.held.pop(session["id"], None)
        process = self.bridge.processes.get(session["id"])
        if question.get("source") == "loop_guard" and process is not None:
            # The guard asked what to do about the repeated call: this is the answer.
            process.write({"type": "answer", "id": question["id"], "value": self.bridge.settings.text("turnLimit_continue")})

    def paid(self, sid, kind, profile, cost, read, written, **more):
        """In the book, and in the chat's own sum of what its answers' prices do not have."""
        row = self.book.add(kind, sid, profile["name"], cost, read, written, **more)
        session = self.bridge.sessions.get(sid)
        if session is not None and cost and not row.get("counted"):
            session["others_cost"] = round(float(session.get("others_cost") or 0) + cost, 8)
            self.bridge.mark(session)

    # The page and the agent -------------------------------------------------------------------
    def view(self, session) -> dict:
        profile = self.profile()
        return {"on": profile is not None, "mode": self.values.get("strong_help_mode"), "limits": self.limits(),
                "closed": self.exit.closed(session, profile) if profile and session else "",
                "to": {"id": profile["id"], "name": profile["name"], "model": profile["model"], "own": strong_model.own(profile)} if profile else None,
                "spent": self.book.spent(session["id"] if session else "")}

    def action(self, args):
        """The page's requests: "view", "prepare" (the user's own button), "text", "ask", "no", "mute", "unmute", "stop"."""
        session = self.bridge.session(args["id"]) if args.get("id") else None
        action, identifier = args.get("action"), str(args.get("offer") or "")
        if action == "view" or session is None:
            return self.view(session)
        help_ = session.setdefault("help", {})
        if action == "prepare":
            profile = self.profile()
            if profile is None:
                raise ValueError(self.bridge.settings.text("helpNoModel"))
            closed = self.exit.closed(session, profile)
            if closed:
                raise ValueError(closed)
            if not self.busy(session["id"]):
                self.drop(session)
                question = str(args.get("question") or "").strip()[:20000]
                help_["preparing"] = True  # the user pressed the button: the page says what is going on
                self.bridge.mark(session, True)
                self.prepare(session, profile, {"sign": "user", **({"question": question} if question else {})}, False)
        elif action == "text":
            if identifier not in self.ready:
                raise ValueError(self.bridge.settings.text("helpGone"))
            return {"text": self.ready[identifier]["text"]}
        elif action == "ask":
            self.ask(session, identifier)
        elif action in {"no", "mute"}:
            self.drop(session)
            self.dealt_with(session)
            if action == "mute":
                help_["muted"] = True
            self.bridge.mark(session, True)
        elif action == "unmute":
            help_.pop("muted", None)
            self.bridge.mark(session, True)
        elif action == "stop":
            self.stopped(session)
        else:
            raise ValueError("Unknown action")
        return True

    def request(self, session, event):
        """The engine's side: the agent's own wish for advice, and what it spends on models it calls itself."""
        payload = event.get("payload") or {}
        if event["type"] == "model_spent":
            self.spent(session, payload)
            return
        if event["type"] == "strong_help":
            question = str(payload.get("question") or "").strip()[:20000]  # the brief cuts it, once its secrets are out
            value = {"state": self.found(session, {"sign": "asked", "question": question}) or "no"}
            self.bridge.mark(session)
        else:
            value = self.budget(session, str(payload.get("profile") or ""))
        process = self.bridge.processes.get(session["id"])
        if process is not None:
            process.write({"type": "answer", "id": payload.get("id"), "value": value})

    def budget(self, session, identifier) -> dict:
        """May the agent call this model now? {"ok"}, or the ceiling that is reached and the question to the user."""
        profile = self.profile(identifier)
        if profile is None or strong_model.own(profile):
            return {"ok": True}
        limits, spent = self.limits(), self.book.spent(session["id"])
        over = next((name for name in ("chat", "day", "month", "calls") if limits[name] and spent[name] >= limits[name]), "")
        if not over:
            return {"ok": True}
        if self.alone(session):
            return {"over": over}
        text = self.bridge.settings.text
        return {"over": over, "question": text("helpCeilingAsk").replace("{name}", profile["name"]).replace("{limit}", text("helpLimit_" + over)),
                "yes": text("helpCeilingYes"), "no": text("helpCeilingNo")}

    def spent(self, session, payload):
        """One request of a model the agent called (call_model): in the book, priced by its server or by the list."""
        profile = self.profile(str(payload.get("profile") or ""))
        if profile is None or strong_model.own(profile):
            return
        sid, run = session["id"], str(payload.get("run") or "")
        read, written, told = int(payload.get("read") or 0), int(payload.get("written") or 0), payload.get("cost")
        # On the chat's own server its price is in the answer's already (engine/model_gate.py counts that server).
        server = (session.get("options") or {}).get("ollama_host") or self.values.get("ollama_host") or ""
        counted = told is not None and providers.same_origin(external_models.chat_base(server), external_models.chat_base(profile["host"]))

        def put(cost):
            limits, before = self.limits(), self.book.spent(sid)
            self.paid(sid, "call_model", profile, cost, read, written, run=run, counted=counted)
            after = self.book.spent(sid)
            crossed = any(limits[name] and before[name] < limits[name] <= after[name] for name in ("chat", "day", "month"))
            process = self.bridge.processes.get(sid)
            if crossed and run and run not in self.wound_up and process is not None:
                self.wound_up.add(run)
                process.write({"type": "subagent_answer_now", "id": run})  # it reports what it has
        if isinstance(told, (int, float)) and not isinstance(told, bool):
            put(float(told))
        else:
            self.bridge.run_task(lambda: strong_model.price(profile), lambda price, error: put(strong_model.cost(price, read, written)))
