"""One's own model, as the app runs it (services/own_model/ is the work itself).

The page asks by one request, "own_model", with an action. What is downloaded is a plan made here and
shown first: the page starts it by its number, so nothing is fetched that was not on the screen. When a
job has its files, the server's profile joins the ones in Settings -> Model servers, the server is
started and asked a question and a tool call, and a server that answers becomes the chats' own, unless
the user has connected something else meanwhile.

A failure goes to the page as a key it has words for (services/own_model/downloads.py, Trouble)."""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from .services import model_servers
from .services.own_model import profile as profiles
from .services.own_model import store, trial
from .services.own_model.downloads import Control, Stopped, Trouble
from .services.own_model.setup import OwnModel, used

# Answered on a thread of the pool: they read the disk or ask a site.
SLOW = {"overview", "picks", "table", "search", "look", "versions", "plan", "shelf", "remove_engine", "remove_model", "move", "pause", "cancel"}
PLANS = 12  # plans kept for the page to start one of


def gb(size) -> float:
    return round((size or 0) / 2 ** 30, 1)


class OwnModelHub(QObject):
    # The job moved on, or the trial did (heard on their threads, told to the page on the window's).
    moved = Signal()
    asked = Signal(object)

    def __init__(self, bridge):
        super().__init__()
        self.bridge = bridge
        self.own = OwnModel(bridge.settings.directory, proxy=bridge.http_proxy, changed=self.moved.emit)
        self.plans: dict[str, dict] = {}
        self.trial: dict | None = None  # {"state", "step", "result", "profile"} of the server being tried
        self.control = Control()
        self.host = ""  # the chats' server when the job began
        self.moved.connect(self.follow)
        self.asked.connect(self.tried)
        bridge.servers_event.connect(self.server_moved)

    # -- The page's requests ---------------------------------------------------------------------------
    def request(self, identifier, args):
        action = str(args.get("action") or "")
        if action in SLOW:
            self.bridge.background(identifier, lambda: self.safely(action, args), lambda result: self.after(action, result))
        else:
            self.bridge.reply(identifier, self.after(action, self.safely(action, args)))

    def safely(self, action, args):
        try:
            handler = getattr(self, "do_" + action, None)
            if handler is None:
                raise ValueError(f"Unknown request: {action}")
            return handler(args)
        except Trouble as trouble:
            return {"trouble": {"key": trouble.key, "detail": trouble.detail}}

    def after(self, action, result):
        """What only the window's own thread may do: the profiles that name what moved or went."""
        if action == "move" and "pairs" in (result or {}):
            self.point(*result["pairs"])
            return self.safely("shelf", {})
        if action in ("remove_engine", "remove_model") and "gone" in (result or {}):
            self.left_without(result["gone"], result["instead"], result.get("ollama", ""))
            return self.safely("shelf", {})
        return result

    def left_without(self, gone: str, instead: str, ollama=""):
        """A file or an engine was deleted: the servers that ran it run the other version, or go from the
        list (the page said so before), and a finished job made of it is over."""
        if instead:
            self.point((gone, instead))
        else:
            lost = {row["id"] for row in self.servers_of(gone, ollama)}
            if lost:
                self.bridge.settings.values["model_servers"] = [row for row in self.profiles() if row["id"] not in lost]
                self.bridge.settings.keep()
                self.bridge.servers_changed()
        job = self.job()
        pulled = bool(ollama) and bool(job) and job["engine"]["engine"] == "ollama" and store.identity(job["model"]["file"]) == store.identity(ollama)
        if job and job["state"] == "ready" and (pulled or not all(Path(path).is_file() for path in (job["engine"]["program"], job["model"]["file"]) if Path(path).is_absolute())):
            self.do_forget({})
            self.tell()

    def servers_of(self, path: str, ollama="") -> list[dict]:
        """The profiles that run this file, or this model of Ollama's folder: one that is gone they would
        have Ollama fetch anew at their next start."""
        rows = [row for row in self.profiles() if used(path, [f"{row['command']}\n{row.get('env') or ''}"])]
        return [row for row in rows if not ollama or store.identity((row.get("fields") or {}).get("model") or "") == store.identity(ollama)]

    def do_overview(self, _args):
        folders = [str((row.get("fields") or {}).get("model") or "") for row in self.profiles()]
        return {**self.own.overview(folders), "job": self.view()}

    def do_picks(self, args):
        return {"models": self.own.picks(str(args.get("engine") or ""))}

    def do_table(self, _args):
        self.own.read_table()
        return self.do_picks(_args)

    def do_search(self, args):
        return {"models": self.own.search(str(args.get("query") or "").strip())}

    def do_look(self, args):
        return self.own.look(str(args.get("repo") or ""), str(args.get("build") or ""), str(args.get("table") or ""))

    def do_versions(self, args):
        return {"versions": self.own.versions(str(args.get("engine") or "llamacpp"))}

    def do_options(self, args):
        return self.own.options({key: args[key] for key in ("engines_dir", "models_dir", "mirror", "table", "token") if key in args})

    def do_plan(self, args):
        choice = args.get("choice") if isinstance(args.get("choice"), dict) else {}
        if choice.get("repo") and choice["repo"] not in self.own.looked:
            self.own.look(str(choice["repo"]), str(choice.get("model_build") or ""))  # chosen before the app was closed
        plan = self.own.plan(choice)
        self.plans[plan["id"]] = plan
        for old in list(self.plans)[:-PLANS]:
            del self.plans[old]
        return plan

    def do_start(self, args):
        plan = self.plans.get(str(args.get("plan") or ""))
        if plan is None:
            raise Trouble("plan", "")
        self.stop_trial()
        self.host = str(self.bridge.settings.values.get("ollama_host") or "")
        self.own.start(plan)
        return self.view()

    def do_state(self, _args):
        return self.view()

    def do_resume(self, _args):
        self.host = str(self.bridge.settings.values.get("ollama_host") or "")
        self.own.resume()
        return self.view()

    def do_pause(self, _args):
        self.own.pause()
        return self.view()

    def do_cancel(self, _args):
        self.own.cancel()
        return self.view()

    def do_forget(self, _args):
        self.stop_trial()
        self.own.forget()
        return self.view()

    def do_launch(self, args):
        """The finished job's server started again: as it was, on the processor alone ("cpu"), or beside the
        programs that hold the card's memory ("force")."""
        self.launch(cpu=bool(args.get("cpu")), force=bool(args.get("force")))
        return self.view()

    def do_autostart(self, args):
        """Whether the server starts with the app: the same switch as in its profile."""
        identifier = (self.job() or {}).get("profile")
        row = next((row for row in self.profiles() if row["id"] == identifier), None)
        if row is not None:
            self.bridge.server_save({"profile": {**row, "autostart": bool(args.get("value"))}})
            self.bridge.servers_changed()
        return self.view()

    def do_shelf(self, _args):
        shelf = self.own.shelf(self.running())
        for row in shelf["models"] + shelf["engines"]:
            # The servers that would be left without it: none, when another version of the engine is here.
            path = row.get("value") or row["folder"]
            row["servers"] = [] if row.get("engine") and self.other_version(shelf, path) else [server["name"] for server in self.servers_of(path, row.get("ollama", ""))]
        return shelf

    @staticmethod
    def other_version(shelf, folder) -> str:
        """The newest engine of the same kind beside this one."""
        kind = next((row["engine"] for row in shelf["engines"] if row["folder"] == folder), "")
        return next((row["folder"] for row in shelf["engines"] if row["engine"] == kind and row["folder"] != folder), "")

    def do_remove_engine(self, args):
        folder = str(args.get("folder") or "")
        instead = self.other_version(self.own.shelf(), folder)
        self.own.remove_engine(folder, self.running())
        return {"gone": folder, "instead": instead}

    def do_remove_model(self, args):
        path, ollama = str(args.get("path") or ""), str(args.get("ollama") or "")
        if ollama:
            self.own.remove_ollama(path, ollama, self.running())
        else:
            self.own.remove_model(path, self.running())
        return {"gone": path, "instead": "", "ollama": ollama}

    def do_show(self, args):
        """A downloaded model in the system's file manager."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from .services import workspace
        target = Path(str(args.get("path") or "")).resolve()
        if not self.own.owns(str(args.get("path") or "")):
            raise Trouble("gone", target.name)
        if not workspace.reveal(target):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.parent)))
        return True

    def do_move(self, args):
        kind = "engines" if args.get("kind") == "engines" else "models"
        return self.own.move(kind, str(args.get("folder") or ""), self.running())

    def do_use_engine(self, args):
        """The profiles that run one of the app's engines of this kind run this version from now on."""
        shelf = self.own.shelf()["engines"]
        chosen = next((row for row in shelf if row["folder"] == args.get("folder")), None)
        if chosen is None:
            raise Trouble("gone", str(args.get("folder") or ""))
        changed = sum(self.point((row["folder"], chosen["folder"])) for row in shelf if row["engine"] == chosen["engine"] and row is not chosen)
        return {**self.own.shelf(self.running()), "changed": changed}

    # -- The agent's tools (Settings -> Experimental) ----------------------------------------------------
    def agent(self, session, event):
        """own_models and own_model_download from a chat's engine: they read the disk, so a pool thread answers."""
        payload, process = event.get("payload") or {}, self.bridge.processes.get(session["id"])

        def answer(value, error=None):
            if process is not None and self.bridge.processes.get(session["id"]) is process:
                process.write({"type": "answer", "id": payload.get("id"), "value": value if error is None else {"error": str(error)}})
        if not session.get("own_model_tools"):
            answer({"error": "These tools are not switched on for this chat."})
        else:
            self.bridge.run_task(lambda: self.listing() if event["type"] == "own_models" else self.fetch(payload), answer)

    def listing(self) -> dict:
        """What suits this computer and what is here already, in the words of the tool's answer."""
        found = self.do_overview({})
        rows = []
        for row in found["models"]:
            plan = self.own.plan(self.choice(found, row["model"]["id"], row["build"]["name"]))
            rows.append({"model": row["model"]["id"], "build": row["build"]["name"], "name": row["model"]["name"], "role": row["role"],
                         "license": row["model"]["license"], "fits": row["fits"], "size_gb": gb(plan["download"]), "folder": plan["folders"]["models"],
                         "short": any(disk["short"] for disk in plan["disks"])})
        card = found["card"]
        return {"computer": {"card": card["name"] if card else "", "card_gb": gb(card["memory"]) if card else 0,
                             "memory_gb": gb(found["computer"]["memory"]["total"])}, "models": rows,
                "files": [{"name": row["name"], "path": row["value"], "size_gb": gb(row["size"])} for row in found["files"]][:20],
                "engines": [row["program"] for row in found["found"]], "job": self.brief()}

    @staticmethod
    def choice(found, model, build) -> dict:
        here = found["here"]
        return {"engine": (here or found["engine"])["engine"], "model": model, "model_build": build, **({"program": here["program"]} if here else {})}

    def fetch(self, asked) -> dict:
        """A download the user has allowed on the card: only with the size and the folder that stood on it."""
        found = self.do_overview({})
        plan = self.own.plan(self.choice(found, str(asked.get("model") or ""), str(asked.get("build") or "")))
        if abs(gb(plan["download"]) - float(asked.get("size_gb") or 0)) > 0.2 or Path(str(asked.get("folder") or "")) != Path(plan["folders"]["models"]):
            return {"error": f"size_gb and folder do not match what would be downloaded: {gb(plan['download'])} GB to {plan['folders']['models']}. "
                             "Take them from own_models and ask again."}
        try:
            self.plans[plan["id"]] = plan
            self.do_start({"plan": plan["id"]})
        except Trouble as trouble:
            return {"error": f"The download did not start ({trouble})"}
        return {"started": True, "job": self.brief()}

    def brief(self) -> dict | None:
        view = self.own.view()
        return view and {"name": view["model"]["name"], "state": view["state"], "done_gb": gb(view["done"]), "size_gb": gb(view["size"])}

    # -- The server of a finished job ------------------------------------------------------------------
    def job(self) -> dict | None:
        return self.own.state["job"]

    def profiles(self) -> list[dict]:
        return self.bridge.settings.values.get("model_servers") or []

    def running(self) -> list[str]:
        """What the servers that run now were started with: their files must stay."""
        return [f"{row['command']}\n{row.get('env') or ''}" for row in self.profiles()
                if self.bridge.servers.state(row["id"])["state"] in ("starting", "ready")]

    def point(self, *pairs) -> int:
        """The profiles that name these paths name the others: [(from, to)]. Returns how many changed."""
        rows = self.profiles()
        for old, new in pairs:
            rows = profiles.repoint(rows, old, new)
        changed = sum(before != after for before, after in zip(self.profiles(), rows))
        if changed:
            self.bridge.settings.values["model_servers"] = model_servers.clean(rows)
            self.bridge.settings.keep()
            self.bridge.servers_changed()
        return changed

    def view(self) -> dict | None:
        view = self.own.view()
        if view is None:
            return None
        row = next((row for row in self.profiles() if row["id"] == (self.job() or {}).get("profile")), None)
        return {**view, "only": view["choice"].get("only", ""), "launched": bool(row), "autostart": bool(row and row["autostart"]),
                "url": row["url"] if row else "", "trial": self.trial, "server": self.bridge.servers.state(row["id"])["state"] if row else ""}

    def follow(self):
        """The job moved on. One that has just got all its files goes on to its server."""
        job = self.job()
        if job and job["state"] == "ready" and not job.get("followed"):
            job["followed"] = True
            self.own.keep()
            if job["choice"].get("only") == "engine":
                self.do_use_engine({"folder": job["engine"]["folder"]})
            else:
                self.launch()
        self.tell()

    def server_moved(self):
        """A server answered or ended: the card of a finished job says so."""
        if self.job() and self.job().get("profile"):
            self.tell()

    def tell(self):
        self.bridge.notify("own_model", self.view())

    def launch(self, cpu=False, force=False):
        """The profile made (or, for the same job, made again), its server started and tried."""
        job = self.job()
        lost = ((self.trial or {}).get("result") or {}).get("key") == "port"  # another program has taken it
        self.stop_trial()
        old = next((row for row in self.profiles() if row["id"] == job.get("profile")), None)
        others = [row for row in self.profiles() if row is not old]
        # Made again, it answers where it did: the chats that use it have this address.
        port = 0 if old is None or lost else int(old["fields"].get("port") or 0)
        row = self.own.profile(others, port)
        if cpu:
            row = profiles.on_processor(row)
        row.update(id=old["id"] if old else "", autostart=old["autostart"] if old else True)
        job["profile"] = self.bridge.server_save({"profile": row})["id"]
        self.own.keep()
        kept = next(row for row in self.profiles() if row["id"] == job["profile"])
        self.control = control = Control()
        self.trial = {"state": "running", "step": "start", "result": None, "cpu": cpu, "was": old["url"] if old else row["url"]}
        threading.Thread(target=self.attempt, args=(kept, control, self.trial, cpu or force), daemon=True).start()
        self.bridge.servers_changed()
        self.tell()

    def stop_trial(self):
        self.control.stop.set()
        self.trial = None

    def attempt(self, row, control, mine, anyway=False):
        def step(name):
            mine["step"] = name
            self.moved.emit()
        try:
            self.bridge.servers.stop(row["id"])  # the same job's server, when it still runs
            crowd = None if anyway else self.own.crowded()
            for _again in range(3):  # a server stopped a moment ago gives its memory back in a second or two
                if crowd is None:
                    break
                control.wait(1)
                crowd = self.own.crowded()
            result = {"key": "crowded", "next": "smaller", **crowd} if crowd else trial.launch(self.bridge.servers, row, control, step)
        except Stopped:
            return
        except Exception as error:  # noqa: BLE001 - said on the page, with the engine's own words beside it
            result = {"key": "unknown", "next": "log", "line": str(error)[:300]}
        self.asked.emit((row, control, mine, result))

    def tried(self, outcome):
        row, control, mine, result = outcome
        if self.trial is not mine or control.stop.is_set():
            return
        # A model that answers but calls no tool still chats: it is used, and the page says what it cannot.
        works = bool(result.get("answer"))
        mine.update(state="done" if works else "failed", result=result)
        if works:
            from agent_sim.core.server_probe import detect_context
            mine["context"] = 0
            threading.Thread(target=self.context_of, args=(row, mine, detect_context), daemon=True).start()
            if str(self.bridge.settings.values.get("ollama_host") or "") in (self.host, row["url"], mine["was"]):
                self.bridge.server_use({"id": row["id"]})
                self.bridge.update_configuration({"model": result.get("model") or ""})
                mine["chosen"] = True
        elif result.get("next") == "smaller" or result.get("key") == "slow":
            smaller = self.own.smaller(result.get("free", 0))
            if smaller:
                mine["smaller"] = {"model": smaller["model"]["id"], "name": smaller["model"]["name"], "build": smaller["build"]["name"], "size": smaller["size"]}
        elif result.get("next") == "build":
            mine["builds"] = self.own.other_builds(self.job()["engine"])
        self.tell()

    def context_of(self, row, mine, detect):
        mine["context"] = detect(row["url"])
        self.moved.emit()

    def close(self):
        self.stop_trial()
        self.own.close()
