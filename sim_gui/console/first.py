"""The first start: with which model to work. The servers of this computer that answer are found by themselves, one in the cloud wants a key, any
other its address; and before anything begins the model is asked one short question. The same is where another server is added later on.
"""
from __future__ import annotations

import re

from sim_gui import i18n

from .check import facts, server_of
from .keys import Key, latin
from .listing import Listing, Row
from .text import At, at_home, cut, one_line, width, wrap
from .words import VARIABLE, chosen_here

USUAL = ("llamacpp", "ollama", "lmstudio")  # shown though they are not running: what a novice may have, or is to install
LOADED = ("llamacpp", "strata")             # these hold one model, and have it ready: to ask it costs nothing
START = {"llamacpp": "firstStart_llamacpp", "ollama": "firstStart_ollama", "lmstudio": "firstStart_lmstudio"}
SPINNER, TURN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏", 0.12


class First(Listing):
    title, searches = "firstTitle", False

    def __init__(self, talk, fresh: bool = True):
        """fresh: nothing was ever set up. Else a server is added to those there are."""
        super().__init__(talk)
        self.fresh, self.step = fresh, "servers"
        self.presets, self.found, self.about_app = [], None, {}   # the servers the app knows; those that answer, None: they are looked for
        self.server, self.key, self.models = None, "", []         # the one that was chosen, the key typed for it, its models
        self.checks, self.asking = {}, None    # {address: what came of the question}; what is asked just now, and since when
        self.then = None                       # what is done once the model has answered; None: it was only asked to be told of
        self.detected, self.address = 0, "http://"  # the address as it was typed last: one letter of it may be all that is wrong
        talk.ask("setup_presets", self.known)
        self.detect()

    def heading(self) -> str:
        return "Workroom Agent" if self.fresh else self.words(self.title)

    def asks(self) -> str:
        return self.words("firstWhichModel", name=self.server["name"]) if self.step == "models" else self.words("firstWhichCloud" if self.step == "cloud" else "firstWhich")

    @property
    def nothing(self) -> str:
        return "settingsSearchNothing" if self.searches else "loading"  # the app tells a moment later which servers there are

    def right(self) -> list:
        if not self.fresh:
            return []
        name = i18n.strings(self.words.chosen).get("languageName") or self.words.chosen
        name = name if self.words.chosen in ("en", "de") else name[:1].lower() + name[1:]
        return [(self.words("firstLanguage", language=name), "d")]

    def writing(self) -> tuple[str, str]:
        return self.words("firstKeyNext"), self.words("askKeyEsc")

    def leaving(self) -> str:
        return self.words("firstLater" if self.fresh and self.step == "servers" else "askKeyEsc")

    # What there is ----------------------------------------------------------------------------------------------------------------
    def known(self, result, refused) -> None:
        if not refused:
            self.presets, self.about_app = result["presets"], result
            self.again()

    def detect(self) -> None:
        self.wakes = self.talk.clock() + TURN

        def came(result, refused):
            self.found = [] if refused else result
            self.detected, self.told = self.detected + 1, None
            self.again()
            if self.detected == 1 and self.found:
                self.at = self.found[0]["id"]
            self.peek()
        self.talk.ask("setup_detect", came)

    def again(self) -> None:
        t = self.words
        if self.step == "models":
            return self.fill([Row(name, "", (one_line(name), "", ""), name) for name in self.models])
        if self.step == "cloud":
            return self.fill([Row(one["id"], "", (one["name"], "", ""), one) for one in self.presets if not one.get("local")])
        found = {one["id"]: one for one in self.found or []}
        here = [*found.values(), *(one for one in self.presets if one["id"] in USUAL and one["id"] not in found and not any(one["url"] == other["url"] for other in found.values()))]
        cloud = [re.sub(r"^.*\(|\)$", "", one["name"]) for one in self.presets if not one.get("local")][:4]
        rows = [Row(one["id"], t("firstHere"), (one["name"], "", ""), one) for one in here]
        rows += [Row("cloud", t("firstCloud"), (t("firstOthers", names=", ".join(cloud)), "", ""), None), Row("other", t("firstCloud"), (t("setupOther"), "", ""), None)]
        return self.fill(rows)

    # On the screen ----------------------------------------------------------------------------------------------------------------
    def line(self, one: Row, room: int) -> list:
        t, number = self.words, self.shown.index(one) + 1
        if self.step == "models":
            return [(one.told[0], "")]
        lead = [(f"{number:>2}  ", "b")] if self.talk.draws else []  # else the list has numbers of its own
        if one.data is None or self.step == "cloud":
            return [*lead, (cut(one.told[0], room - 4), "")]
        server, answers = one.data, one.key in {found["id"] for found in self.found or []}
        models = server.get("models") or []
        said = one_line(re.split(r"[\\/]", models[0])[-1]) if len(models) == 1 else t("setupModels", count=len(models)) if answers else ""
        state = (t("firstLooking"), "d") if self.found is None else (t("firstAnswers"), "g") if answers else (t("firstSilent"), "d")
        at, edge = 4 + max(width(row.told[0]) for row in self.shown if row.data) + 3, room - width(state[0])
        name = [*lead, (one.told[0], ""), At(at), (cut(server_of(server["url"]), max(6, edge - at - 2)), "")]
        middle = at + 20
        return [*name, *([At(middle), (cut(said, edge - middle - 2), "")] if edge - middle > 10 else []), At(edge), state]

    def about(self, one: Row, room: int, most: int) -> list:
        t, talk = self.words, self.talk
        if self.asking is not None and (self.waits() or self.asking[2:3] == ((one.data or {}).get("url"),)):
            waited = talk.clock() - self.asking[1]
            return [[(SPINNER[int(talk.clock() / TURN) % len(SPINNER)] + " ", "y"), (t("firstAsking", time=t.took(max(1, waited))) if waited >= 1 else t("setupChecking"), "")]]
        found = self.checks.get((self.server or one.data or {}).get("url") if self.step != "servers" else (one.data or {}).get("url"))
        out = []
        if found is not None and found.get("ok"):
            out += wrap([(facts(t, found) if "seconds" in found else t("checkupBusy"), "")], room, [("✓ ", "g")], [("  ", "")])
        elif found is not None:
            out += self.trouble(found, room)
        elif self.step == "servers" and one.data and self.found is not None and one.key not in {row["id"] for row in self.found}:
            out += wrap([(t(START.get(one.key, "firstStart_other")), "")], room)
        if self.fresh and self.step == "servers":
            place = at_home(talk.folder) + (", " + t("consoleBranch", branch=one_line(talk.branch)) if talk.branch else "")
            out += [[("✓ ", "g"), (t("firstFolder", folder=place), "")]]
            if (self.about_app.get("network") or {}).get("available"):
                out += wrap([(t("firstInternet"), "")], room, [("✓ ", "g")], [("  ", "")])
        return out

    def trouble(self, found: dict, room: int) -> list:
        t, why = self.words, found["why"]
        out = wrap([(t(why), "")], room, [("✗ ", "r")], [("  ", "")])
        if detail := one_line(found.get("detail"), 300):
            out += wrap([(detail, "d")], room, [("  ", "")], [("  ", "")])
        return out + wrap([(t({"modelKeyRefused": "firstOtherKey", "modelUnknown": "firstOtherModel", "modelNoMoney": "firstMoney"}.get(why, "firstTryAgain")), "")], room, [("  ", "")], [("  ", "")])

    def waits(self) -> bool:
        """Something is asked that the user has pressed Enter for."""
        return self.asking is not None and (self.asking[0] == "list" or self.then is not None)

    def keys(self, one: Row | None) -> list[str]:
        t = self.words
        if one is None or self.waits():
            return []
        begins = self.step == "models" or self.step == "servers" and one.data is not None and len(one.data.get("models") or []) == 1
        return [t("firstKeyMove"), t("firstKeyBegin") if begins else t("firstKeyAgain") if self.step == "servers" and one.data is not None and not one.data.get("models") else t("firstKeyNext")]

    # The keys ---------------------------------------------------------------------------------------------------------------------
    def press(self, key: Key) -> str | None:
        if self.typing is not None:
            return super().press(key)
        if self.waits():
            if key.name in ("esc", "ctrl-c"):
                self.asking = self.then = None  # its answer comes to nobody
            return None
        if key.name == "esc" and self.step != "servers" and not self.find.text:
            came, self.server = (self.server or {}).get("id") if self.step == "models" else "cloud", None
            self.go("servers")
            self.at = next((row.key for row in self.shown if row.key == came), "cloud" if came else "other")  # back to the row it was entered by
            return None
        before = self.at
        did = super().press(key)
        if self.at != before:
            self.peek()
        return did

    def act(self, key: Key, one: Row | None) -> str | None:
        name = key.name
        if name == "text" and key.text.isdecimal() and 0 < int(key.text) <= len(self.shown):
            self.at = self.shown[int(key.text) - 1].key
        elif name == "text" and latin(key.text) == "l" and self.fresh:
            self.talk.page = Languages(self.talk, self)
        elif name == "enter" and one is not None:
            self.enter(one)
        return None

    def enter(self, one: Row) -> None:
        t = self.words
        if self.step == "models":
            refused = (self.checks.get(self.server["url"]) or {}).get("why") == "modelKeyRefused"
            return self.ask_key(self.server) if refused else self.begin(one.data)
        if one.key == "cloud":
            return self.go("cloud")
        if one.key == "other":
            return self.ask_for(t("firstAddress"), self.address, self.typed_address)
        if self.step == "cloud":
            return self.ask_key(one.data)
        if one.key not in {found["id"] for found in self.found or []}:
            self.found = None
            self.told = "", t("firstLookingAgain")
            return self.detect()
        self.server, self.key, self.models = one.data, "", one.data["models"]
        if len(self.models) == 1:
            return self.begin(self.models[0])
        return self.go("models")

    def typed_address(self, words: str) -> None:
        if server_of(words):
            self.address = words if "://" in words else f"http://{words}"
            self.reach({"id": "", "name": server_of(words), "url": self.address, "provider": "auto"})

    def ask_key(self, server: dict) -> None:
        def typed(words):
            if words:
                self.reach(server, words)
        self.ask_for(self.words("firstKeyFrom", name=server["name"], url=server["keys"]) if server.get("keys") else self.words("firstKeyFor", name=server["name"]), "", typed, secret=True)

    def go(self, step: str) -> None:
        self.step, self.searches = step, step == "models"
        self.find.put("")
        self.again()
        self.look(anew=True)

    def reach(self, server: dict, key: str = "") -> None:
        """Its list of models, with the key that was typed for it."""
        self.server, self.key, asked = server, key, ("list", self.talk.clock())
        self.asking, self.wakes = asked, self.talk.clock() + TURN

        def came(result, refused):
            if self.asking is not asked:
                return
            self.asking = None
            if refused or not result["ok"]:
                status = 0 if refused else result.get("status")
                self.checks[server["url"]] = {"ok": False, "why": "modelKeyRefused" if status in (401, 403) else "consoleOffline", "detail": str(refused) if refused else result.get("error")}
                if status in (401, 403):  # it wants one, or another one
                    self.ask_key(server)
                if key or status not in (401, 403):
                    self.told = "r", self.words("firstRefused", name=server["name"], why=self.words(self.checks[server["url"]]["why"]))
                return
            self.checks.pop(server["url"], None)
            self.models = result["models"]
            if not self.models:  # it does not say which it has
                self.ask_for(self.words("firstModelName", name=server["name"]), "", lambda words: words and self.begin(words))
            elif len(self.models) == 1:
                self.begin(self.models[0])
            else:
                self.go("models")
        self.talk.ask("setup_check", came, url=server["url"], key=key)

    # The question to the model ------------------------------------------------------------------------------------------------------
    def peek(self) -> None:
        """A server that has its one model ready is asked at once: what it says stands there before anything is chosen."""
        one = self.chosen()
        if self.step == "servers" and one is not None and one.key in LOADED and len((one.data or {}).get("models") or []) == 1 and one.data["url"] not in self.checks and self.asking is None:
            self.ask_model(one.data, one.data["models"][0], "")

    def ask_model(self, server: dict, model: str, key: str, then=None) -> None:
        self.then = then
        if self.asking is not None and self.asking[2:] == (server["url"], model, key):
            return  # it is being asked already, and now somebody waits for it
        asked = ("model", self.talk.clock(), server["url"], model, key)
        self.asking, self.wakes = asked, self.talk.clock() + TURN

        def came(result, refused):
            self.checks[server["url"]] = {"ok": False, "why": "consoleModelFailed", "detail": str(refused)} if refused else {**result, "asked": model}
            if self.asking is not asked:
                return
            then, self.asking, self.then = self.then, None, None
            if then is not None and self.checks[server["url"]]["ok"]:
                then()
        self.talk.ask("model_check", came, url=server["url"], key=key, model=model, provider=server.get("provider") or "auto")

    def begin(self, model: str) -> None:
        server, key = self.server or self.chosen().data, self.key
        known = self.checks.get(server["url"]) or {}
        if known.get("ok") and known.get("asked") == model:
            return self.keep(server, model, key)
        return self.ask_model(server, model, key, lambda: self.keep(server, model, key))

    def keep(self, server: dict, model: str, key: str) -> None:
        network = {"network": True} if self.fresh and (self.about_app.get("network") or {}).get("available") else {}

        def kept(result, refused):
            if refused:
                self.told = "r", self.words.said(refused)
                return
            self.talk.settings = result
            if self.talk.page is self:
                self.talk.page = None
            self.talk.set_up(model, self.fresh)
        self.talk.ask("setup_finish", kept, url=server["url"], provider=server.get("provider") or "auto", model=model, **({"key": key} if key else {}), **({"language": self.words.chosen} if self.fresh else {}), **network)

    def tick(self, now: float) -> None:
        self.wakes = now + TURN if self.asking is not None or self.found is None else None


class Languages(Listing):
    title = "language"

    def __init__(self, talk, first: First):
        super().__init__(talk)
        self.first = first
        self.fill([Row(code, "", (name, "", code), code) for code, name in i18n.names().items()])
        self.at = self.words.chosen

    def keys(self, one: Row | None) -> list[str]:
        return [self.words("consoleKeyChoose")] if one else []

    def act(self, key: Key, one: Row | None) -> str | None:
        if key.name == "enter" and one is not None:
            self.words.speak(one.key)
            self.talk.screen.repaint()
            left = self.words.language != one.key and not chosen_here(self.words.environment)
            self.first.told = ("y", self.words("consoleLanguageLeft", setting=f"{VARIABLE}={one.key}")) if left else None
            self.first.again()
            self.talk.page = self.first
        return None

    def press(self, key: Key) -> str | None:
        if super().press(key) == "close":
            self.talk.page = self.first
        return None
