"""The job behind "Download and start": the engine, tried at once, then the model; a pause, a break or
the app closed in the middle lose nothing but the seconds.

What the user chose, where it goes and how far it came is in own_model/state.json of the app's data
folder. It is about this computer alone, so it is no part of the settings that travel in a file."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import threading
import time
import uuid
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit

from .. import model_catalog
from ..proxy_relay import loopback
from ..secrets import forget_key, protect, unprotect
from . import engines, gguf, hardware, models, profile, trial
from .downloads import SPARE, Control, Stopped, Trouble, Web, download, inside, part_of, settle, unpack

TOKEN = "hugging-face-token"
UNPACKED = 2.5  # an unpacked engine, as many times its archives (b13368: 1.3 for CUDA to 2.6 for Vulkan)
EMPTY = {"engines_dir": "", "models_dir": "", "mirror": "", "table": "", "job": None}


class OwnModel:
    """changed() is called when the page has something new to show; proxy() gives the address of the
    proxy chosen for the app's requests, or ""."""

    def __init__(self, folder, proxy=None, changed=None, computer=None):
        self.path = Path(folder) / "own_model" / "state.json"
        self.proxy, self.changed = proxy or (lambda: ""), changed or (lambda: None)
        self._computer = computer
        self.lock = threading.RLock()
        self.control, self.thread = Control(), None
        self.pace: deque = deque()
        self.told = 0.0
        self.live = {"done": 0, "doing": ""}
        self.table: list[dict] | None = None  # the user's own, once read
        self.releases: dict = {}  # (engine, version) -> its files, as GitHub listed them
        self.looked: dict = {}  # repository -> its row, as models.repository() read it
        try:
            self.state = {**EMPTY, **json.loads(self.path.read_text(encoding="utf-8"))}
        except (OSError, ValueError, TypeError):
            self.state = dict(EMPTY)
        job = self.state["job"]
        if job and job["state"] == "running":
            job.update(state="paused", interrupted=True)  # the app was closed: nothing goes on without a press

    # -- What is kept ----------------------------------------------------------------------------------
    def keep(self):
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fresh = self.path.with_suffix(".new")
            fresh.write_text(json.dumps(self.state, ensure_ascii=False, indent=1), encoding="utf-8")
            if os.name != "nt":
                fresh.chmod(0o600)
            os.replace(fresh, self.path)

    def tell(self, now=False):
        if now or time.monotonic() - self.told > 0.5:
            self.told = time.monotonic()
            self.changed()

    def computer(self, fresh=False) -> dict:
        if self._computer is None or fresh:
            self._computer = hardware.detect()
        return self._computer

    def folders(self) -> dict:
        """Where engines and models go: the user's choice, else the roomiest disk."""
        base = Path(hardware.places()[0]["folder"])
        return {"engines": self.state["engines_dir"] or str(base / "engines"),
                "models": self.state["models_dir"] or str(base / "models")}

    def options(self, values: dict) -> dict:
        """Folders, the mirror of Hugging Face, one's own table and the key, as the page sends them; a
        name that is not sent stays as it was."""
        with self.lock:
            for name in ("engines_dir", "models_dir"):
                if name in values:
                    folder = str(values[name] or "").strip()
                    if folder and not Path(folder).is_absolute():
                        raise Trouble("folder", folder)
                    self.state[name] = folder
            if "mirror" in values:
                hub = models.hub_of(values["mirror"])
                self.state["mirror"] = "" if hub == models.HUB else hub
            if "table" in values:
                address = str(values["table"] or "").strip()
                if address and not re.match(r"https?://[^\s/]+", address):
                    raise Trouble("address", address)
                self.state["table"], self.table = address, None
            if "token" in values:
                if self.state.get("protected_token"):
                    forget_key(self.state.pop("protected_token"), TOKEN)
                if str(values["token"] or "").strip():
                    self.state["protected_token"] = protect(str(values["token"]).strip(), TOKEN)
            self.keep()
        return self.public()

    def public(self) -> dict:
        return {**{key: self.state[key] for key in ("engines_dir", "models_dir", "mirror", "table")},
                "token": bool(self.state.get("protected_token"))}

    def token(self) -> str:
        return unprotect(self.state["protected_token"], TOKEN) if self.state.get("protected_token") else ""

    def hub(self) -> str:
        return models.hub_of(self.state["mirror"])

    def web(self) -> Web:
        return Web(self.proxy())

    # -- What there is to choose from ------------------------------------------------------------------
    def models(self) -> list[dict]:
        return models.together(self.table or [], models.table())

    def read_table(self) -> list[dict]:
        """The user's own table, from its address."""
        with self.web() as web:
            self.table = models.own_table(web, self.state["table"]) if self.state["table"] else None
        return self.models()

    def overview(self, folders=()) -> dict:
        """All the first screen shows, asked of no site: the computer, the engines and models that are
        here, and what would be downloaded otherwise. folders: where the profiles' models are."""
        computer, places = self.computer(), self.folders()
        memory = models.budget(computer)
        installed = engines.installed(places["engines"])
        found = [{"engine": row["engine"], "program": row["program"]} for row in installed] + [
            {"engine": name, "program": path} for name in ("llamacpp", "koboldcpp", "ollama", "lmstudio", "strata")
                 for path in model_catalog.find_programs(name)["found"][:1]]
        roots = [Path(places["models"]), *model_catalog.model_roots(list(folders))]
        engine = self.engine_for(computer)
        # Ollama found is offered beside, not first: its library has fewer models to choose from.
        here = next((row for name in ("llamacpp", "koboldcpp") for row in found if row["engine"] == name), None)
        choice = self.picks((here or engine or {}).get("engine", ""))
        known = engines.table()
        offers = [{"engine": name, "license": known[name]["license"], "version": known[name]["version"], "label": known[name]["label"],
                   "published": known[name]["published"], "site": f"https://github.com/{known[name]['repo']}",
                   "builds": engines.builds(name, computer, known[name]["assets"])} for name in engines.PROGRAMS]
        files = models.at_hand(model_catalog.gguf_files(roots), self.models(), memory)
        for row in files:
            # A small file left from some trial is no reason to go without a good model.
            row["first"] = bool(row["known"]) or not choice or row["size"] >= 0.6 * models.weights(choice[0]["build"])
        return {"computer": computer, "card": hardware.main_card(computer), "memory": memory, "folders": places,
                "places": hardware.places(), "found": found, "here": here, "installed": installed, "engine": engine, "offers": offers,
                "sites": engines.SITES, "files": files,
                "models": choice, "options": self.public(), "job": self.view()}

    def picks(self, engine: str) -> list[dict]:
        """The models offered with this engine: Ollama has its own list of them."""
        return models.pick(self.computer(), models.for_ollama(self.models()) if engine == "ollama" else self.models())

    def crowded(self) -> dict | None:
        """Other programs in the card's memory, when they leave too little for the job's model: {"free",
        "need", "holders"}. An engine started so would not fail: it puts the model into ordinary memory,
        many times slower, and the user would never know why."""
        need = (self.state["job"] or {}).get("model", {}).get("need", 0)
        if not need:
            return None
        free = hardware.free_on(self.computer())
        if free >= 0.85 * need:
            return None
        found = [row for row in hardware.holders(2 ** 30) if row["name"].lower() != "dwm.exe"]  # Windows' own desktop
        return {"free": free, "need": need, "holders": found} if found else None

    def smaller(self, room: int = 0) -> dict | None:
        """The strongest model of the table that needs a good deal less memory than the job's own, and no
        more than room when it is given."""
        job, memory = self.state["job"], models.budget(self.computer())
        if not job or job["engine"]["engine"] == "ollama":
            return None
        choice = job["choice"]
        rows = [{"model": model, "build": build, "size": models.size_of(model, build), **models.judge(model, build, memory)}
                for model in self.models() for build in model["builds"]]
        now = next((row["need"] for row in rows if (row["model"]["id"], row["build"]["name"]) == (choice.get("model"), choice.get("model_build"))),
                   sum(item["size"] for item in job["items"] if item["kind"] == "model") or memory["fast"] or memory["slow"])
        fits = [row for row in rows if row["fits"] != "no" and row["need"] <= min(0.75 * now, room or now)]
        return max(fits, key=lambda row: (row["fits"] == "fast", row["model"]["rank"], row["need"]), default=None)

    @staticmethod
    def engine_for(computer) -> dict | None:
        """The engine to fetch when there is none: llama.cpp, or Ollama where llama.cpp has no build (a
        Mac with an Intel processor)."""
        known = engines.table()
        for name in ("llamacpp", "ollama"):
            rows = engines.builds(name, computer, known[name]["assets"])
            if rows:
                return {"engine": name, "version": known[name]["version"], "label": known[name]["label"], "builds": rows,
                        "license": known[name]["license"], "site": f"https://github.com/{known[name]['repo']}"}
        return None

    def search(self, query: str) -> list[dict]:
        with self.web() as web:
            return models.search(web, query, self.hub(), self.token())

    def look(self, repo: str, build: str = "", table: str = "") -> dict:
        """A repository on Hugging Face and one build of it (the best for this computer when none is named),
        read by the heads of its files: what the build is made of, down to the table it needs. The page
        gets sizes and names; the files themselves stay here for plan()."""
        with self.web() as web:
            if repo not in self.looked:
                self.looked[repo] = models.repository(web, repo, self.hub(), self.token())
            row, memory = self.looked[repo], models.budget(self.computer())
            if not row["builds"]:
                raise Trouble("no_models", repo)
            for _again in range(3):  # what a head says may make another build the best one
                name = build or next((entry["name"] for entry in models.judged(row, memory) if entry["best"]), row["builds"][0]["name"])
                chosen = next((entry for entry in row["builds"] if entry["name"] == name), None)
                if chosen is None:
                    raise Trouble("gone", f"{repo}: {name}")
                if chosen.get("seen") and (not table or table == chosen["table"]):
                    break
                seen = models.inspect(web, row, chosen, self.hub(), self.token(), table)
                row["builds"][row["builds"].index(chosen)] = seen
                row["tools"] = seen["tools"]
                models.learn(row, seen)
        keep = ("name", "size", "fits", "spill", "vision", "best", "table")
        return {**{key: row[key] for key in ("repo", "name", "license", "license_url", "tools", "gated", "architecture", "context")}, "build": name,
                "builds": [{key: entry.get(key, "") for key in keep} for entry in models.judged(row, memory)],
                "tables": [{"path": file["path"], "name": file["path"].split("/")[-1], "size": file["size"]} for file in row["tables"]],
                "vision": (row["vision"] or {}).get("size", 0)}

    # -- What will be downloaded -----------------------------------------------------------------------
    def plan(self, choice: dict) -> dict:
        """The files, their sizes and places for a choice, nothing asked and nothing changed.

        choice: "engine" and either "program" (one that is here) or "build" (with "version", one that
        versions() listed, or "archive" {"url", "sha256"} of the user's own); and either
        "file" (a model that is here, with "vision_file") or "model" (an id of the table, or
        "repo" for one that look() read) with "model_build" and "vision". "only": "engine" leaves the model
        out: another version of an engine that is in use."""
        computer, places = self.computer(), self.folders()
        places = {"engines": str(choice.get("engines_dir") or places["engines"]), "models": str(choice.get("models_dir") or places["models"])}
        engine = str(choice.get("engine") or "llamacpp")
        if engine not in engines.PROGRAMS:
            raise Trouble("engine", engine)
        items: list[dict] = []
        made = {"engine": engine, "program": str(choice.get("program") or ""), "build": "", "version": "", "folder": ""}
        if not made["program"]:
            items += self.engine_items(engine, choice, computer, places["engines"], made)
        elif not Path(made["program"]).is_file():
            raise Trouble("gone", made["program"])
        memory = models.budget(computer)
        card = {"name": "", "file": str(choice.get("file") or ""), "vision": str(choice.get("vision_file") or ""), "sees": "", "table": "", "need": 0,
                "memory": "processor" if made["build"] == "cpu" else memory["kind"]}
        if choice.get("only") == "engine":
            pass
        elif not card["file"]:
            items += self.model_items(engine, choice, memory, places["models"], card)
        elif not Path(card["file"]).is_file():
            raise Trouble("gone", card["file"])
        else:
            file = Path(card["file"])
            stem = models.SHARD.sub("", file.name)
            size = sum(part.stat().st_size for part in file.parent.glob("*.gguf") if models.SHARD.sub("", part.name) == stem)
            card.update(name=gguf.local(file).get("name") or file.stem, sees="gpu", need=size + models.OWN_KV * models.CONTEXT + models.BUFFERS)
        # What it would take of the card, when it runs there at all (crowded()).
        card["need"] = int(min(card["need"], memory["fast"])) if card["memory"] == "card" else 0
        for item in items:
            target = Path(item["target"])
            there = target if target.is_file() else part_of(target, item)
            item["there"] = min(there.stat().st_size, item["size"]) if item["kind"] != "pull" and there.is_file() else 0
        return {"id": uuid.uuid4().hex[:12], "choice": dict(choice), "engine": made,
                "model": card, "items": items, "download": sum(item["size"] - item["there"] for item in items), "folders": places,
                "disks": self.disks(items, places), "hosts": sorted({urlsplit(item["url"]).hostname for item in items})}

    def engine_items(self, engine, choice, computer, folder, made) -> list[dict]:
        archive = choice.get("archive") or {}
        if archive.get("url"):
            url, digest = str(archive["url"]).strip(), str(archive.get("sha256") or "").strip().lower().removeprefix("sha256:")
            parts = urlsplit(url)
            if parts.scheme != "https" and not (parts.scheme == "http" and loopback(parts.hostname or "")):
                raise Trouble("address", url)
            if digest and not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise Trouble("digest", digest)
            made.update(build="custom", version=hashlib.sha256(url.encode()).hexdigest()[:8], checked=bool(digest))
            files = [{"url": url, "name": inside(parts.path.split("/")[-1]).name or "engine", "size": 0, "sha256": digest}]
        else:
            release = engines.table()[engine]
            if choice.get("version") not in (None, "", release["version"]):
                release = self.releases.get((engine, choice["version"]))
                if release is None:
                    raise Trouble("gone", str(choice["version"]))
            rows = engines.builds(engine, computer, release["assets"])
            row = next((row for row in rows if not choice.get("build") or row["build"] == choice["build"]), None)
            if row is None:
                raise Trouble("no_build", engine)
            made.update(build=row["build"], version=release["version"], label=release.get("label", ""), checked=True)
            files = engines.release_files(engine, release["version"], row, release["assets"])
        home = Path(folder) / engines.folder_name(engine, made["version"], made["build"])
        made["folder"] = str(home)
        ready = next((row for row in engines.installed(folder) if Path(row["folder"]) == home), None)
        if ready:
            made["program"] = ready["program"]
            return []
        return [{"kind": "engine", "target": str(Path(folder) / ".downloads" / f"{home.name}-{file['name']}"), **file} for file in files]

    def model_items(self, engine, choice, memory, folder, card) -> list[dict]:
        repo = str(choice.get("repo") or "")
        model = self.looked.get(repo) if repo else next((row for row in self.models() if row["id"] == choice.get("model")), None)
        if model is None or not model["builds"]:
            raise Trouble("model", repo or str(choice.get("model"))[:80])
        build = next((row for row in model["builds"] if row["name"] == choice.get("model_build")), model["builds"][0])
        if repo and not build.get("seen"):
            raise Trouble("model", f"{repo}: {build['name']}")  # its parts are not known yet
        if engine == "ollama":
            own = next(iter(models.for_ollama([model])), None)
            name = own["builds"][0]["name"] if own else f"hf.co/{model['repo']}:{build['name']}" if len(build["files"]) == 1 else ""
            if not name:
                raise Trouble("ollama_model", model["name"])
            if build.get("table"):
                raise Trouble("ollama_model", model["name"])  # it cannot be given a table kept apart
            card.update(name=model["name"], file=name, license=model.get("license", ""), license_url=model.get("license_url", ""),
                        need=models.judge(own or model, (own or model)["builds"][0], memory)["need"])
            # Its registry packs the model anew: the size is near, not exact.
            size = models.size_of(own, own["builds"][0]) if own else models.size_of(model, build)
            return [{"kind": "pull", "url": "https://registry.ollama.ai" if own else "https://hf.co", "name": name,
                     "target": str(Path(folder) / "ollama"), "size": size, "sha256": ""}]
        if card["memory"] == "processor":
            memory = {**memory, "kind": "processor"}
        verdict = models.judge(model, build, memory)
        sees, card["need"] = verdict["vision"] if choice.get("vision", True) else "", verdict["need"]
        rows = models.files_of(model, build, self.hub(), vision=bool(sees))
        items = [{"kind": "model", "target": str(Path(folder) / inside(row["place"])), **{key: row[key] for key in ("url", "name", "size", "sha256")}}
                 for row in rows]
        card.update(table=next((item["target"] for item, row in zip(items, rows) if row["ple"]), ""),
                    name=f"{model['name']} {build['name']}", file=items[0]["target"], sees=sees, vision=items[-1]["target"] if sees else "",
                    license=model.get("license", ""), license_url=model.get("license_url", ""))
        return items

    @staticmethod
    def disks(items, places) -> list[dict]:
        """What each disk must hold at most, and what will be left free there; "short": not enough."""
        needs: dict = {}
        for kind, folder in (("engine", places["engines"]), ("model", places["models"])):
            size = sum(item["size"] - item["there"] for item in items if (item["kind"] == "engine") == (kind == "engine"))
            path = Path(folder).absolute()
            while not path.exists() and path != path.parent:
                path = path.parent
            row = needs.setdefault(path.stat().st_dev if path.exists() else str(path),
                                   {"folder": folder, "free": hardware.free_space(folder), "need": 0, "stays": 0})
            row["need"] += int(size * (UNPACKED + 1 if kind == "engine" else 1))
            row["stays"] += int(size * (UNPACKED if kind == "engine" else 1))
        return [{"folder": row["folder"], "free": row["free"], "need": row["need"], "left": row["free"] - row["stays"],
                 "short": bool(row["need"]) and row["free"] < row["need"] + SPARE} for row in needs.values()]

    # -- The job ---------------------------------------------------------------------------------------
    def view(self) -> dict | None:
        """The job for the page: its state ("running", "paused", "failed", "ready"), what it does now, how
        much is there of how much, the speed and the seconds left."""
        with self.lock:
            job = self.state["job"]
            if not job:
                return None
            runs = job["state"] == "running"
            whole = sum(item["size"] for item in job["items"])
            finished = sum(item["size"] for item in job["items"] if item.get("done"))
            now = self.live if runs else {"done": self.lying(job), "doing": ""}
            done = min(finished + now["done"], whole) if whole else now["done"]
            speed = 0.0
            if runs and len(self.pace) > 1 and time.monotonic() - self.pace[-1][0] < 5:
                (first, start), (last, end) = self.pace[0], self.pace[-1]
                speed = (end - start) / (last - first) if last > first else 0.0
            return {**{key: copy.deepcopy(job[key]) for key in ("id", "state", "engine", "model", "folders", "choice")},
                    "error": job.get("error"), "interrupted": bool(job.get("interrupted")), "doing": now["doing"], "item": job.get("at", ""),
                    "done": done, "size": whole, "speed": int(speed), "left": int((whole - done) / speed) if speed and whole else None,
                    "items": [{**{key: item[key] for key in ("kind", "name", "size")}, "done": bool(item.get("done"))} for item in job["items"]]}

    @staticmethod
    def lying(job) -> int:
        """What a stopped job left of the file it was at."""
        for item in job["items"]:
            if not item.get("done"):
                part = part_of(Path(item["target"]), item)
                return part.stat().st_size if item["kind"] != "pull" and part.is_file() else 0
        return 0

    def start(self, plan: dict) -> dict:
        """The plan as it was shown, set going. One job at a time."""
        with self.lock:
            if self.busy():
                raise Trouble("busy", (self.state["job"] or {}).get("model", {}).get("name", ""))
            short = next((row for row in self.disks(plan["items"], plan["folders"]) if row["short"]), None)
            if short:
                raise Trouble("space", f"{short['folder']}|{short['need'] + SPARE - short['free']}")
            old = self.state["job"]
            if old and old["state"] != "ready":
                # What the job given up had fetched goes, but for what this one needs too.
                self.clear(old, keep={path for item in plan["items"] for path in (Path(item["target"]), part_of(Path(item["target"]), item))})
            items = [{**item, "mine": not Path(item["target"]).exists()} for item in plan["items"]]
            # Kept from now on: the roomiest disk may be another one tomorrow, and what is downloaded stays here.
            for kind in ("engines", "models"):
                self.state[f"{kind}_dir"] = plan["folders"][kind]
            self.state["job"] = {**{key: copy.deepcopy(plan[key]) for key in ("id", "choice", "engine", "model", "folders")},
                                 "items": items, "state": "paused"}
            return self.resume()

    def resume(self) -> dict | None:
        with self.lock:
            job = self.state["job"]
            if not job or job["state"] in ("running", "ready"):
                return self.view()
            if self.busy():
                raise Trouble("busy", job["model"]["name"])  # paused, and its last request has not ended yet
            job.update(state="running", error=None, interrupted=False)
            self.control = Control()
            self.pace.clear()
            self.live = {"done": self.lying(job), "doing": "load"}
            self.keep()
            self.thread = threading.Thread(target=self.work, args=(job, self.control), daemon=True)
            self.thread.start()
        self.tell(True)
        return self.view()

    def busy(self) -> bool:
        return self.thread is not None and self.thread.is_alive() and self.thread is not threading.current_thread()

    def halt(self, wait):
        self.control.stop.set()
        if self.busy():
            self.thread.join(wait)

    def pause(self, wait=8.0) -> dict | None:
        self.halt(wait)
        with self.lock:
            job = self.state["job"]
            if job and job["state"] == "running":  # a request hangs: it ends by itself, the page need not wait
                job["state"] = "paused"
                self.keep()
        self.tell(True)
        return self.view()

    def cancel(self) -> None:
        """Stopped, and what it had downloaded is deleted; a file that was there before stays."""
        with self.lock:
            job, self.state["job"] = self.state["job"], None
            self.keep()
        self.halt(40)
        if job and job["state"] != "ready":
            self.clear(job)
        self.tell(True)

    @staticmethod
    def clear(job, keep=frozenset()):
        for item in job["items"]:
            if item["kind"] == "pull":
                continue  # Ollama tidies its own folder
            target = Path(item["target"])
            for path in [part_of(target, item)] + ([target] if item.get("mine") else []):
                if path not in keep:
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        pass

    def forget(self) -> None:
        """A finished job off the page; what it brought stays."""
        with self.lock:
            if self.state["job"] and self.state["job"]["state"] == "ready":
                self.state["job"] = None
                self.keep()

    def close(self):
        """The app is closing: the download stops where it is and is offered to go on next time."""
        self.changed = lambda: None
        job = self.state["job"]
        if job and job["state"] == "running":
            self.halt(5)
            with self.lock:
                if job["state"] != "ready":
                    job.update(state="paused", interrupted=True)
                self.keep()

    def progress(self, doing, done):
        self.live = {"done": done, "doing": doing}
        now = time.monotonic()
        if doing != "load" or (self.pace and done < self.pace[-1][1]):
            self.pace.clear()
        else:
            self.pace.append((now, done))
            while len(self.pace) > 2 and now - self.pace[0][0] > 8:
                self.pace.popleft()
        self.tell()

    def work(self, job, control):
        state, error = "ready", None
        try:
            with self.web() as web:
                self.fetch_engine(web, job, control)
                self.fetch_model(web, job, control)
        except Stopped:
            state = "paused"
        except Trouble as trouble:
            state, error = "failed", {"key": trouble.key, "detail": trouble.detail, **getattr(trouble, "more", {})}
        except Exception as exc:  # noqa: BLE001 - the page says what happened instead of waiting for ever
            state, error = "failed", {"key": "unknown", "detail": f"{type(exc).__name__}: {exc}"[:400]}
        with self.lock:
            if self.state["job"] is job:
                job.update(state=state, error=error)
                self.keep()
        self.tell(True)

    def came(self, item, size=0):
        with self.lock:
            item["done"], item["size"] = True, size or item["size"]
            self.live = {"done": 0, "doing": "load"}
            self.pace.clear()
            self.keep()

    def fetch(self, web, job, item, control):
        job["at"] = item["name"]
        file = {key: item[key] for key in ("url", "size", "sha256")}
        token = self.token() if item["url"].startswith(models.HUB + "/") else ""
        if token:  # never kept with the job
            file["headers"] = models.bearer(models.HUB, token)
        download(web, file, Path(item["target"]), control, self.progress)
        self.came(item, Path(item["target"]).stat().st_size)

    def fetch_engine(self, web, job, control):
        """The archives, unpacked beside the engine's place and tried there before it gets its name: a
        build that does not run here is found out before the model's gigabytes."""
        made = job["engine"]
        items = [item for item in job["items"] if item["kind"] == "engine"]
        if made["program"] or not items:
            return
        for item in items:
            if not item.get("done") or not Path(item["target"]).is_file():
                self.fetch(web, job, item, control)
        home = Path(made["folder"])
        fresh = home.with_name(home.name + ".unpacking")
        shutil.rmtree(fresh, ignore_errors=True)
        try:
            for item in items:
                self.progress("unpack", 0)
                unpack(Path(item["target"]), fresh, control, item["name"])
            program = engines.program_in(fresh, made["engine"])
            if program is None:
                raise Trouble("no_program", made["engine"])
            self.progress("try", 0)
            tried = trial.try_engine(made["engine"], program, made["build"])
            if not tried["ok"]:
                trouble = Trouble(tried["key"], tried.get("line", ""))
                trouble.more = {"next": "build", "builds": self.other_builds(made)}
                raise trouble
            control.check()
            inner = program.relative_to(fresh)
            engines.record(fresh, engine=made["engine"], version=made["version"], label=made.get("label", ""), build=made["build"], program=str(inner),
                           installed=time.time(), checked=bool(made.get("checked")))
            if home.exists():
                shutil.rmtree(home)
            settle(fresh, home)
        finally:
            shutil.rmtree(fresh, ignore_errors=True)
        with self.lock:
            made["program"] = str(home / inner)
            self.keep()
        for item in items:
            Path(item["target"]).unlink(missing_ok=True)

    def other_builds(self, made) -> list[str]:
        """What to offer when a build does not start: the simpler ones after it in this computer's list."""
        rows = [row["build"] for row in engines.builds(made["engine"], self.computer(), engines.table()[made["engine"]]["assets"])]
        after = rows[rows.index(made["build"]) + 1:] if made["build"] in rows else rows
        return [build for build in after if build in ("vulkan", "cpu", "oldpc", "standard")]

    def fetch_model(self, web, job, control):
        for item in job["items"]:
            if item["kind"] == "engine" or item.get("done"):
                continue
            if item["kind"] == "model":
                self.fetch(web, job, item, control)
                continue
            Path(item["target"]).mkdir(parents=True, exist_ok=True)
            job["at"] = item["name"]

            def follow(done, whole, item=item):
                item["size"] = max(whole, 1)
                self.progress("load", done)
            trial.pull(job["engine"]["program"], item["name"], item["target"], self.proxy(), profile.free_port(11500), control, follow)
            self.came(item)

    def profile(self, profiles=(), port=0) -> dict:
        """The server's profile of a finished job, for "Model servers"; port: where it has been already."""
        job = self.state["job"]
        if not job or job["state"] != "ready" or not job["model"]["file"]:
            raise Trouble("not_ready", "")
        made, card = job["engine"], job["model"]
        pulled = next((item["target"] for item in job["items"] if item["kind"] == "pull"), "")
        return profile.make(made["engine"], made["program"], card["file"], name=card["name"], memory=card["memory"], vision=card["vision"], table=card.get("table", ""),
                            sees=card["sees"], folder=pulled, port=port, profiles=profiles)

    # -- What was downloaded, later --------------------------------------------------------------------
    def shelf(self, running=()) -> dict:
        """For the page that manages it: engines with their versions, model files with sizes. running: the
        commands of the servers that run now; what they use is marked, and cannot be deleted."""
        places = self.folders()
        return {"folders": places, "places": hardware.places(),
                "engines": [{**row, "used": used(row["folder"], running)} for row in engines.installed(places["engines"])],
                "models": [{**row, "used": used(row["value"], running)} for row in model_catalog.gguf_files([Path(places["models"])])]}

    def versions(self, engine: str) -> list[dict]:
        """The engine's versions on GitHub, each with the builds that run here."""
        with self.web() as web:
            found = engines.releases(engine, web.text)
        self.releases.update({(engine, row["version"]): row for row in found})
        rows = [{**row, "builds": engines.builds(engine, self.computer(), row["assets"])} for row in found]
        return [row for row in rows if row["builds"]]

    def remove_engine(self, folder, running=()) -> None:
        if used(folder, running):
            raise Trouble("in_use", folder)
        root = self.folders()["engines"]
        engines.remove(root, folder)
        self.tidy(root)

    @staticmethod
    def tidy(root):
        """The folders the app made itself, once nothing is left in them; one the user chose stays."""
        root = Path(root)
        for folder in (root / ".downloads", *((root, root.parent) if root.parent.name == "Workroom Agent" else ())):
            try:
                folder.rmdir()  # refuses one that holds anything
            except OSError:
                pass

    def remove_model(self, path, running=()) -> int:
        """A model with all its parts, from the app's own folder only; its vision part too, when no other
        model is left beside it. Returns the bytes freed."""
        root, path = Path(self.folders()["models"]).resolve(), Path(path).resolve()
        if root not in path.parents or path.suffix.lower() != ".gguf" or not path.is_file():
            raise Trouble("not_ours", str(path))
        if used(str(path), running):
            raise Trouble("in_use", path.name)
        stem = models.SHARD.sub("", path.name)
        gone = [file for file in path.parent.glob("*.gguf") if models.SHARD.sub("", file.name) == stem]
        rest = [file for file in path.parent.glob("*.gguf") if file not in gone]
        if all("mmproj" in file.name.lower() for file in rest):
            gone += rest
        freed = 0
        for file in gone:
            size = file.stat().st_size
            file.unlink()
            freed += size
        folder = path.parent
        while folder != root and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent
        self.tidy(root)
        return freed

    def move(self, kind: str, folder, running=()) -> dict:
        """The folder of engines or models to another place, whole: copied and compared by size, then the
        old one deleted. Returns {"old", "new"} for the profiles that name it."""
        if self.busy():
            raise Trouble("busy", "")
        old, new = Path(self.folders()[kind]).absolute(), Path(str(folder)).absolute()
        if used(old, running):
            raise Trouble("in_use", str(old))
        if new == old or old in new.parents or new in old.parents:
            raise Trouble("folder", str(new))
        if new.exists() and any(new.iterdir()):
            raise Trouble("not_empty", str(new))
        if old.is_dir():
            new.parent.mkdir(parents=True, exist_ok=True)
            if old.stat().st_dev == new.parent.stat().st_dev:
                if new.exists():
                    new.rmdir()
                settle(old, new)
            else:
                self.copy_over(old, new)
        with self.lock:
            self.state[f"{kind}_dir"] = str(new)
            job = self.state["job"]
            if job and job["state"] != "ready":
                # Its files are named by the old place: chosen again, they are found where they are now.
                job.update(state="failed", error={"key": "moved", "detail": str(new)})
            self.keep()
        return {"old": str(old), "new": str(new)}

    @staticmethod
    def copy_over(old, new):
        size = engines.size_of(old)
        free = hardware.free_space(new)
        if free < size + SPARE:
            raise Trouble("space", f"{new}|{size + SPARE - free}")
        try:
            shutil.copytree(old, new, symlinks=True, dirs_exist_ok=True)
            if engines.size_of(new) != size:
                raise OSError("the copy is not whole")
        except (OSError, shutil.Error) as error:
            shutil.rmtree(new, ignore_errors=True)
            raise Trouble("write", str(error)) from error
        shutil.rmtree(old, ignore_errors=True)


def used(path, running) -> bool:
    return any(os.path.normcase(str(path)) in os.path.normcase(str(line)) for line in running)
