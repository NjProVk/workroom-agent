"""The book of requests: every file the agents changed, line by line (weave.py), and what of it is in the folder now.

A layer is what one turn changed; a request of the user's is one layer and those of its rewordings, and of the turn that
took it out. A request goes from the folder and comes back; what others wrote there stays. No git is needed and none is
touched: only files are written, and only where they are exactly what the book knows of them. What changed past the app
(an editor, git, a program) is a layer too, the user's own.

One rule wherever lines of a request leave the folder: whoever stands on them is asked about first (Held), before
anything is touched. And "could not be read" is never "there is no such file".

Called from one thread at a time: sim_gui/layers.py.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sqlite3
import time
import uuid
import zlib

from . import layer_names
from .instructions import NAMES as NOTES
from .weave import FILE, Weave, digest

HAND = "hand"
TAIL, SECONDS = 8, 30  # writes of a file that may still turn out to have come in another order
TOLD = 100
MOST, ROWS = 300, 5000  # requests of a project, remembered lines of a file: beyond that the oldest are let go
NOTES = {name.casefold() for name in NOTES}  # nearly every request adds a word there: that ties nobody to anybody


def spans(numbers):
    """[2, 3, 4, 9] -> "lines 2-4, 9"."""
    out = []
    for number in numbers:
        if out and out[-1][1] == number - 1:
            out[-1][1] = number
        else:
            out.append([number, number])
    said = ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in out[:30]) + (", and more" if len(out) > 30 else "")
    return f"lines {said}" if len(numbers) > 1 else f"line {said}"


class LayerError(ValueError):
    def __init__(self, rows=()):
        self.rows = list(rows)
        super().__init__(", ".join(row.get("title") or row["id"] for row in self.rows))


class Held(LayerError):
    """Others stand on it (or, going back on, it stands on what is off): rows says who and why."""
    below = False


class Quarrel(LayerError):
    """It rewrote the same place as another that is there, neither knowing of the other."""


class Busy(OSError):
    """A file is not what it was a moment ago: somebody writes in it."""


class LayerBook:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.base = sqlite3.connect(self.directory / "layers.sqlite3", check_same_thread=False)
        for line in ("PRAGMA journal_mode=WAL", "PRAGMA secure_delete=ON", "PRAGMA synchronous=NORMAL", "CREATE TABLE IF NOT EXISTS layers (id TEXT PRIMARY KEY, data TEXT)",
                     "CREATE TABLE IF NOT EXISTS files (key TEXT PRIMARY KEY, path TEXT, root TEXT, data BLOB)"):
            self.base.execute(line)
        self.layers = {row[0]: json.loads(row[1]) for row in self.base.execute("SELECT id, data FROM layers")}
        self.where = {row[0]: (Path(row[1]), row[2]) for row in self.base.execute("SELECT key, path, root FROM files")}
        self.weaves, self.tails, self.done = {}, {}, []
        self.told = []
        self.fresh, self.gone = set(), []  # files that changed, and requests let go, since the page was last told
        self.stats, self.last = {}, {}  # a file's time and size when it was as it is known; who wrote in it last

    def close(self):
        self.base.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self.base.close()

    # the files ---------------------------------------------------------------------------------------
    @staticmethod
    def key(path):
        return os.path.normcase(str(Path(path).resolve()))

    def weave(self, key):
        if key not in self.weaves and key in self.where:
            row = self.base.execute("SELECT data FROM files WHERE key = ?", (key,)).fetchone()
            self.weaves[key] = Weave.load(json.loads(zlib.decompress(row[0])))
        return self.weaves.get(key)

    @staticmethod
    def _disk(path):
        try:
            return Path(path).read_bytes()
        except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
            return None
        except PermissionError:
            if Path(path).is_dir():  # Windows says it so
                return None
            raise

    def _write(self, path, data):
        """Whole or not at all, and with the rights the file had."""
        path = Path(path)
        if data is None:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        beside = path.with_name(f"{path.name}.tmp-{uuid.uuid4().hex[:6]}")
        try:
            beside.write_bytes(data)
            if path.exists():
                shutil.copymode(path, beside)
            os.replace(beside, path)
        except BaseException:
            beside.unlink(missing_ok=True)
            raise

    def _save(self, *keys, layers=()):
        """In one step: a power cut leaves the book as it was or as it is."""
        self.fresh.update(keys)
        with self.base:
            for key in keys:
                path, root = self.where[key]
                data = zlib.compress(json.dumps(self.weaves[key].dump(), ensure_ascii=False).encode("utf-8"), 3)
                self.base.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?)", (key, str(path), root, data))
            for name in layers:
                if name in self.layers:
                    self.base.execute("INSERT OR REPLACE INTO layers VALUES (?, ?)", (name, json.dumps(self.layers[name], ensure_ascii=False)))
                else:
                    self.base.execute("DELETE FROM layers WHERE id = ?", (name,))

    # what is heard of --------------------------------------------------------------------------------
    def _enter(self, info, key):
        """The layer is known, and that it is in this file."""
        row = self.layers.get(info["id"])
        if row is None:
            order = max((one["order"] for one in self.layers.values()), default=0) + 1
            row = self.layers[info["id"]] = {"id": info["id"], "chat": info.get("chat") or "", "root": info.get("root") or "", "title": info.get("title") or "",
                                             "of": info.get("of") or "", "kind": info.get("kind") or "", "order": order, "at": time.time(), "files": []}
        if key not in row["files"]:
            row["files"].append(key)
        return row

    def _hand(self, key, act):
        """What somebody changed past the app: act gets a name for it, which counts only when it was needed. One who writes
        on and on is one, until somebody else writes there."""
        weave, last = self.weaves[key], self.last.get(key, "")
        name = last if last.startswith(HAND) and last in weave.on else f"{HAND}:{uuid.uuid4().hex[:10]}"
        act(name)
        if name in weave.layers():
            self._enter({"id": name, "root": self.where[key][1], "kind": HAND}, key)
            self.last[key] = name
            return name
        return ""

    def wrote(self, info, path, before, after):
        """This layer's turn changed the file from before to after. Chats write side by side and the app may hear of the
        second write first: such a one finds its place among the last ones."""
        if before == after:
            return
        key, new = self.key(path), []
        weave = self.weave(key)
        if weave is None:
            weave = self.weaves[key] = Weave(before)
            self.where[key] = (Path(path).resolve(), info.get("root") or "")
        tail = self.tails.get(key)
        if tail and (time.monotonic() - tail["at"] > SECONDS or len(tail["writes"]) >= TAIL):
            tail = None
        if weave.text() != before:
            if weave.text() == after:
                return  # heard already: a command in another chat saw the same change
            if tail and (order := self._in_order(tail["writes"], info, before, after)):
                self.weaves[key] = weave = Weave.load(tail["start"]) if tail["start"] else Weave(order[0][1])
                for name, was, now in order:
                    if weave.text() != was:
                        self._hand(key, lambda hand, was=was: weave.seen_as(was, hand))
                    weave.write(name, now)
                self._enter(info, key)
                self.last[key] = order[-1][0]
                self._prune(key)
                tail["writes"] = order
                return self._save(key, layers=self.layers)
        if tail is None:
            fresh = not weave.rows or not weave.layers()
            tail = self.tails[key] = {"start": None if fresh else weave.dump(), "writes": [], "at": 0}
        if weave.text() != before:
            was = weave.text()
            hand = self._hand(key, lambda name: weave.seen_as(before, name))
            if hand:
                tail["writes"].append((hand, was, before))
                new.append(hand)
        weave.write(info["id"], after)
        self._enter(info, key)
        self.last[key] = info["id"]
        tail["writes"].append((info["id"], before, after))
        tail["at"] = time.monotonic()
        self._save(key, layers=[info["id"], *new])

    def _in_order(self, writes, info, before, after):
        """The last writes of a file with this one where it belongs, or None."""
        for at, (name, was, now) in enumerate(writes):
            if name.startswith(HAND) and was == before and now == after:
                return [*writes[:at], (info["id"], before, after), *writes[at + 1:]]  # it had been taken for somebody's own
            if was == after and (at == 0 or writes[at - 1][2] == before):
                return [*writes[:at], (info["id"], before, after), *writes[at:]]
        return None

    def _prune(self, key):
        """Layers of nobody's that are in no file any more."""
        there = self.weaves[key].layers()
        for name in [name for name, row in self.layers.items() if key in row["files"] and name not in there]:
            self.layers[name]["files"].remove(key)
            if not self.layers[name]["files"]:
                self.gone.append((self.layers[name]["chat"], name))
                del self.layers[name]

    def renamed(self, info, old, new, data):
        """A command moved a file: the lines keep their owners under the new name."""
        one, two = self.key(old), self.key(new)
        weave = self.weave(one)
        if weave is None or weave.text() != data or self.weave(two) is not None:
            self.wrote(info, old, data, None)
            return self.wrote(info, new, None, data)
        self.where[two] = (Path(new).resolve(), self.where[one][1])
        self.weaves[two] = weave.moved(info["id"])
        weave.write(info["id"], None)
        self._enter(info, one)
        for name in self.weaves[two].layers():
            self._enter(self.layers[name], two)
        self._save(one, two, layers=self.layers)

    def skipped(self, info, paths, count=0):
        """Files of a request that are not followed (a film, a thousand generated ones): its eye does not reach them."""
        row = self.layers.get(info["id"])
        names = sorted({*(row or {}).get("skipped", []), *(Path(path).name for path in paths)})[:20]
        if row is not None:
            row["skipped"], row["skips"] = names, max(count, len(names), row.get("skips", 0))
            self.fresh.update(row["files"][:1])
            self._save(layers=[info["id"]])

    @staticmethod
    def _stat(path):
        try:
            seen = os.stat(path)
            return seen.st_mtime_ns, seen.st_size
        except OSError:
            return None

    def look(self, paths, quick=False):
        """What changed in these files past the app is taken in. Returns the files that had. quick: one with the time and
        the size it had is not read again."""
        found, new = [], []
        for path in paths:
            key = self.key(path)
            if key not in self.where:
                continue
            path = self.where[key][0]
            stat = self._stat(path)
            if quick and key in self.stats and self.stats[key] == stat:
                continue
            weave, data = self.weave(key), self._disk(path)
            if weave.text() != data:
                new.append(self._hand(key, lambda name, weave=weave, data=data: weave.seen_as(data, name)))
                self.tails.pop(key, None)
                found.append(key)
            # A file written this very moment may be written again within the same tick of its clock.
            self.stats[key] = stat if stat is None or time.time_ns() - stat[0] > 2_000_000_000 else ()
        if found:
            self._save(*found, layers=[name for name in new if name])
        return found

    def look_at(self, chat, quick=True):
        """The same for all files of a chat's requests."""
        return self.look([self.where[key][0] for key in self._files([name for name, row in self.layers.items() if row["chat"] == chat])], quick)

    # requests ----------------------------------------------------------------------------------------
    def request_of(self, layer):
        return (self.layers.get(layer) or {}).get("of") or layer

    def chain(self, request):
        """The request with its rewordings and the turns that took it out, in their order."""
        return [name for name, row in sorted(self.layers.items(), key=lambda pair: pair[1]["order"]) if name == request or row["of"] == request]

    def words(self, request, seen=None):
        """The layer whose words the request has now: its own, or those of a rewording."""
        chain = [name for name in self.chain(request) if self.layers[name]["kind"] != "takeout"]
        seen = seen or self._on(chain) or set(self.layers.get(request, {}).get("kept") or chain)
        return next((name for name in reversed(chain) if name in seen), request)

    def _files(self, layers):
        return sorted({key for name in layers for key in self.layers[name]["files"]})

    def _near(self, layers):
        """The files of the projects these layers are in."""
        roots = {os.path.normcase(self.layers[name]["root"]).rstrip("\\/") + os.sep for name in layers if self.layers.get(name, {}).get("root")}
        own = set(self._files([name for name in layers if name in self.layers]))
        return [key for key in self.where if key in own or any(key.startswith(root) for root in roots)]

    def _on(self, layers):
        return {name for name in layers if any(name in self.weave(key).on for key in self.layers[name]["files"])}

    def about(self, request):
        """What the page shows of a request; None when it changed no file."""
        row = self.layers.get(request)
        chain = self.chain(request)
        if row is None or not self._files(chain):
            return None
        there, outs = self._on(chain), [name for name in chain if self.layers[name]["kind"] == "takeout"]
        words = [name for name in chain if name not in outs]
        state = "out" if set(outs) & there else "on" if there else "off"
        seen, plus, minus, works = there or set(row.get("kept") or words), 0, 0, False
        for key in self._files(chain):
            weave = self.weave(key)
            on = weave.on | seen & weave.layers()
            for one in weave.rows:
                if one.text is FILE:
                    works |= bool(one.by & seen and one.seen(on))
                elif one.by & seen and one.seen(on):
                    plus, works = plus + 1, True
                elif not one.by & seen and one.need <= on and one.dead & on and one.dead & on <= seen:
                    minus, works = minus + 1, True
        if state == "on" and not works:
            state = "covered"  # later requests rewrote all of it
        now = self.words(request, seen)
        return {"id": request, "chat": row["chat"], "title": self.layers[now]["title"], "words": now, "kind": row["kind"], "state": state, "files": len(self._files(chain)), "plus": plus, "minus": minus,
                "variants": len(words), "variant": max((at for at, name in enumerate(words, 1) if name in seen), default=len(words)),
                "parts": {name: self.layers[name]["kind"] for name in chain}, "touched": {name: count for name in chain if name in there and self.layers[name]["kind"] and (count := len(self.touched(name)))},
                **({"skipped": row["skipped"], "skips": row["skips"]} if row.get("skipped") else {})}

    def news(self):
        """{chat: {request: what the page shows of it, None for one that is let go}}, of the requests whose files changed since
        this was last asked."""
        keys, self.fresh, gone, self.gone = self.fresh, set(), self.gone, []
        told = {}
        for chat, name in gone:
            if chat and name not in self.layers:
                told.setdefault(chat, {})[name] = None
        heads = {self.request_of(name) for key in keys if key in self.where for name in self.weave(key).layers() if name in self.layers}
        for name in heads:
            row = self.layers.get(name)
            if row and row["chat"] and row["kind"] != HAND:
                told.setdefault(row["chat"], {})[name] = self.about(name)
        return told

    # who stands on whom ------------------------------------------------------------------------------
    def _names(self, layers, on, near):
        """{later layer: the names of these layers it uses}. A name that was there before them is not theirs."""
        order = min(self.layers[name]["order"] for name in layers)
        sure, likely, old, said, others, made = set(), set(), set(), set(), {}, set()
        for key in near:
            weave, path = self.weave(key), self.where[key][0].name
            seen = set(weave.on) | on & weave.layers()
            for row in weave.rows:
                if not row.seen(seen):
                    continue
                if row.text is FILE:
                    if row.by & layers:
                        made |= {layer_names.called(str(self.where[key][0]))}
                    continue
                if row.by & layers:
                    one, two = layer_names.names(path, [row.text], row.fresh)
                    sure, likely = sure | one, likely | two
                elif row.by:
                    late = {name for name in row.by if self.layers.get(name, {}).get("order", 0) > order}
                    for name in late:
                        others.setdefault(name, set()).update(layer_names.used(path, [row.text]))
                    if not late:
                        old |= layer_names.names(path, [row.text])[0]
                        said |= layer_names.used(path, [row.text])
                else:
                    old |= layer_names.used(path, [row.text])
        mine = (sure - old) | (likely - old - said) | {name for name in made if len(name) > 1} - old
        return {name: sorted(mine & words) for name, words in others.items() if mine & words}

    def _above(self, layers):
        """Who would be left without ground: {later layer: {"lines", "names"}}, and those that stand on them."""
        found, todo, near = {}, [set(layers)], self._near(layers)
        while todo:
            some = todo.pop()
            why = {}
            for key in self._files(some):
                weave, path = self.weave(key), self.where[key][0].name
                for name in some & weave.on if path.casefold() not in NOTES else ():
                    for top, lines in weave.above(name).items():
                        row = why.setdefault(top, {"lines": 0, "names": [], "files": set()})
                        row["lines"] += lines
                        row["files"].add(path)
            for top, names in self._names(some, some, near).items():
                why.setdefault(top, {"lines": 0, "names": [], "files": set()})["names"] = names
            for top, reason in why.items():
                if top not in found and top not in layers and top in self._on([top]):
                    found[top] = reason
                    todo.append({top})
        return found

    def _below(self, layers):
        """What these stand on that is off: {earlier layer: {"lines", "names"}}."""
        found, todo = {}, [set(layers)]
        while todo:
            some, why = todo.pop(), {}
            for key in self._files(some):
                weave, path = self.weave(key), self.where[key][0].name
                on = weave.on | some | layers
                for row in weave.rows if path.casefold() not in NOTES else ():
                    if row.by & some and row.lives(on):
                        for name in {name for rest in row.rests for name in rest.by} - on:
                            found_ = why.setdefault(name, {"lines": 0, "names": [], "files": set()})
                            found_["lines"] += 1
                            found_["files"].add(path)
            near = self._near(some)
            for name in {name for key in near for name in self.weave(key).layers()} - some - layers - set(found) - set(why):
                if name in self.layers and name not in self._on([name]) and self.layers[name]["kind"] != HAND:
                    if names := self._names({name}, {name} | some, near):
                        if hit := sorted({word for top in some if top in names for word in names[top]}):
                            why[name] = {"lines": 0, "names": hit, "files": set()}
            for name, reason in why.items():
                if name not in found and name not in layers and name in self.layers:
                    found[name] = reason
                    todo.append({name})
        return found

    def _told(self, found, own=()):
        """Layers with their reasons as requests, for people to read."""
        rows = {}
        for name, why in sorted(found.items(), key=lambda pair: self.layers[pair[0]]["order"]):
            request = self.request_of(name)
            if request in own:
                continue
            info = self.layers.get(request) or self.layers[name]
            info = {**info, "title": self.layers[self.words(request)]["title"]} if request in self.layers else info
            row = rows.setdefault(HAND if info["kind"] == HAND else request, {"id": request, "title": info["title"], "chat": info["chat"], "kind": info["kind"], "lines": 0, "names": [], "files": []})
            row["lines"] += why.get("lines", 0)
            row["names"] = sorted({*row["names"], *why.get("names", ())})[:8]
            row["files"] = sorted({*row["files"], *why.get("files", ())})[:4]
        return list(rows.values())

    def standing(self, request):
        """Who stands on this request, itself aside."""
        layers = self._on(self.chain(request))
        return self._told(self._above(layers), {request}) if layers else []

    # the switch --------------------------------------------------------------------------------------
    def switch(self, request, on, together=False):
        """The request goes from the folder or comes back. Raises Held, Quarrel or Busy with nothing touched."""
        chain = self.chain(request)
        if not chain:
            raise KeyError(request)
        self.look([self.where[key][0] for key in self._files(chain)])
        outs = [name for name in chain if self.layers[name]["kind"] == "takeout"]
        there = self._on(chain)
        if on:
            if set(outs) & there:
                return self._change(request, set(outs) & there, set(), together)
            kept = set(self.layers[request].get("kept") or [name for name in chain if name not in outs])
            went = set(self.layers[request].pop("went", ())) & set(self.layers)  # what went with it comes back with it
            try:
                return self._change(request, set(), (kept | went - self._on(went)) - there, together)
            except (LayerError, OSError):
                self.layers[request]["went"] = sorted(went)
                raise
        if outs and not set(outs) & there and not together and self.standing(request):
            return self._change(request, set(), {outs[-1]}, together)  # taking it out was worked out before
        self.layers[request]["kept"] = [name for name in chain if name in there]
        self.layers[request].pop("went", None)
        return self._change(request, there, set(), together)

    def variant(self, request, number, together=False):
        """The request as it was worded the first, the second time."""
        chain = [name for name in self.chain(request) if self.layers[name]["kind"] != "takeout"]
        self.look([self.where[key][0] for key in self._files(chain)])
        there = self._on(chain)
        return self._change(request, there & set(chain[number:]), set(chain[:number]) - there, together)

    def _change(self, request, off, on, together=False):
        own = set(self.chain(request))
        if off and (found := {name: why for name, why in self._above(off).items() if name not in own}):
            if not together:
                raise Held(self._told(found))
            off = off | set(found)
            self.layers[request]["went"] = sorted(found)
        if on and (found := self._below(on)):
            if not together:
                held = Held(self._told(found))
                held.below = True
                raise held
            on = on | set(found)
        plan = self._planned(off, on)
        self._put(plan)
        before = {key: (sorted(self.weave(key).on - after), sorted(after - self.weave(key).on)) for key, (_was, _now, after) in plan.items()}
        for key, (_was, _now, after) in plan.items():
            self.weaves[key].on = set(after)
            self.weaves[key].note()
            self.tails.pop(key, None)
            self.last.pop(key, None)
        self._save(*plan, layers=[request])
        done = {"id": request, "files": [str(self.where[key][0]) for key in plan], "with": self._told({name: {} for name in off | on if name not in own}),
                "skipped": self.layers[request].get("skipped") or []}
        self.done = [*self.done[-49:], {**done, "before": before}]
        return done

    def _planned(self, off, on):
        """{file: (as it is, as it will be, its layers then)}"""
        plan = {}
        for key in self._files(off | on):
            weave = self.weave(key)
            after = (weave.on - off) | on & weave.layers()
            if pairs := weave.quarrels(after) - weave.quarrels(weave.on):
                others = {name for pair in pairs for name in pair} - on
                raise Quarrel(self._told({name: {} for name in others if name in self.layers}))
            if after != weave.on:
                plan[key] = (weave.text(), weave.text(after), after)
        return plan

    def _put(self, plan):
        """All or nothing. Between the look and the writing somebody may have written too: only what was seen is written over."""
        changed = {key: row for key, row in plan.items() if row[0] != row[1]}
        for key, (was, _now, _after) in changed.items():
            path = self.where[key][0]
            if self._disk(path) != was:
                raise Busy(16, "changed meanwhile", str(path))
            if path.is_file():
                with open(path, "r+b"):
                    pass  # held by another program: better known before the first file is written
        done = []
        try:  # what goes first: a folder may have become a file, or a file a folder
            for key, (was, now, _after) in sorted(changed.items(), key=lambda pair: pair[1][1] is not None):
                path = self.where[key][0]
                if self._disk(path) != was:
                    raise Busy(16, "changed meanwhile", str(path))
                done.append(key)
                self._write(path, now)
                self._tell(path, now)
                if now is None:
                    self._sweep(path.parent, self.where[key][1])
        except OSError:
            for key in sorted(done, key=lambda key: changed[key][0] is not None):
                if self._disk(self.where[key][0]) != changed[key][0]:
                    self._write(self.where[key][0], changed[key][0])
            raise

    @staticmethod
    def _sweep(folder, root):
        """Folders that are empty now, up to the project's own. One that is in use (a console stands in it) harms nobody."""
        while root and folder != Path(root) and folder.is_relative_to(root):
            try:
                folder.rmdir()
            except OSError:
                return
            folder = folder.parent

    def _tell(self, path, data):
        """Written as the file tools write theirs down, so that a command running beside is not taken for the one who did
        it (engine/command_snapshots.py)."""
        folder = self.directory / "runtime" / "layers" / "core" / "file-history"
        self.told = [*self.told[-TOLD:], {"path": str(path), "backup": None, "after_hash": digest(data) or None}]
        try:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "index.json").write_text(json.dumps(self.told, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def undo(self):
        """The last press taken back, whatever was written since. None when there is none."""
        if not self.done:
            return None
        last = self.done[-1]
        off = {name for _gone, came in last["before"].values() for name in came}
        on = {name for gone, _came in last["before"].values() for name in gone}
        keys = [key for key in last["before"] if key in self.where]
        self.look([self.where[key][0] for key in keys])
        done = self._change(last["id"], self._on(off & set(self.layers)), on & set(self.layers) - self._on(on & set(self.layers)), together=True)
        self.done = self.done[:-2]
        return done

    # what the agent did to others' lines --------------------------------------------------------------
    def _own(self, layer):
        return set(self.chain(self.request_of(layer)))

    def touched(self, layer):
        """Lines of others that rewording a request, or taking it out, changed: for the user to say whether that is right."""
        if layer not in self.layers or self.layers[layer].get("settled"):
            return []
        rows, own, line = [], self._own(layer), lambda text: text.decode("utf-8", "replace").strip()
        for key in self.layers[layer]["files"]:
            for row, instead, alone in self.weave(key).touched(layer, own):
                if line(row.text):
                    owner = self.request_of(min(row.by, key=lambda name: self.layers.get(name, {}).get("order", 0)))
                    rows.append({"path": str(self.where[key][0]), "owner": owner, "title": (self.layers.get(owner) or {}).get("title", ""), "kind": (self.layers.get(owner) or {}).get("kind", ""),
                                 "was": line(row.text), "now": "\n".join(line(one.text) for one in instead), "alone": alone})
        return rows

    def settle(self, layer):
        """The user has seen them and leaves them so."""
        self.layers[layer]["settled"] = True
        self.fresh.update(self.layers[layer]["files"])
        self._save(layers=[layer])

    def give_back(self, layer):
        """These lines of others return to how they were."""
        keys = list(self.layers[layer]["files"])
        self.look([self.where[key][0] for key in keys])
        own, start = self._own(layer), {key: self.weave(key).dump() for key in keys}
        was = {key: self.weave(key).text() for key in keys}
        for key in keys:
            self.weave(key).give_back(layer, own)
        try:
            self._put({key: (was[key], self.weave(key).text(), None) for key in keys})
        except OSError:
            for key in keys:
                self.weaves[key] = Weave.load(start[key])
            raise
        self.layers[layer]["settled"] = True
        for key in keys:
            self.tails.pop(key, None)
        self._save(*keys, layers=[layer])

    # what an agent is told ----------------------------------------------------------------------------
    def brief(self, request, closed=lambda path: False):
        """Where the lines of a request stand, for the agent that is to rework it or to take it out: its own ("mine"), those a
        later one rewrote ("met"), those of others in the same files ("others"), and its names that others use.
        closed: files of which the model is told nothing."""
        own, hidden = set(self.chain(request)), 0
        mine, met, others, order = [], [], {}, {name: row["order"] for name, row in self.layers.items()}
        for key in self._files(own):
            path, root = self.where[key]
            if closed(str(path)):
                hidden += 1
                continue
            name = path.relative_to(root).as_posix() if root and path.is_relative_to(root) else path.as_posix()
            rows = [row for row, _text in self.weave(key).shown() if row.text is not FILE]
            its = [at for at, row in enumerate(rows, 1) if row.by & own]
            if its:
                mine.append((name, "the whole file" if len(its) == len(rows) else spans(its)))
            places = {}
            for at, row in enumerate(rows, 1):
                if row.by and not row.by & own:
                    owner = self.request_of(max(row.by, key=lambda one: order.get(one, 0)))
                    places.setdefault((Weave.met(row, own), owner), []).append(at)
            for (joint, owner), numbers in places.items():
                if joint:
                    met.append((f"{name} {spans(numbers)}", self._called(owner)))
                else:
                    others.setdefault(owner, []).append(f"{name} {spans(numbers)}")
        there = self._on(own)
        used = {name for names in self._names(there, there, self._near(there)).values() for name in names} if there else set()
        near = sorted(others, key=lambda name: abs(order.get(name, 0) - order[request]))[:15]
        return {"request": self.layers[self.words(request)]["title"], "mine": mine, "met": met[:15], "others": [(self._called(name), "; ".join(others[name])) for name in sorted(near, key=lambda name: order.get(name, 0))],
                "names": sorted(name for name in used if name.isidentifier())[:40], "closed": hidden}

    def _called(self, request):
        row = self.layers.get(request) or {}
        return "the user's own edits" if row.get("kind") == HAND else (self.layers[self.words(request)]["title"] if row else "") or "another request"

    # letting go --------------------------------------------------------------------------------------
    def forget(self, chat):
        """A chat was deleted: its work stays in the files, its words go from the book."""
        self._fold({name for name, row in self.layers.items() if row["chat"] == chat})

    def tidy(self, most=MOST):
        """The oldest requests become part of what the project simply is. One that is off keeps its lines here alone: it stays."""
        roots, old = {}, set()
        for name, row in sorted(self.layers.items(), key=lambda pair: pair[1]["order"]):
            if not row["of"]:
                roots.setdefault(row["root"], []).append(name)
        for names in roots.values():
            old.update(names[:max(0, len(names) - most)])
        for key, weave in self.weaves.items():
            if len(weave.rows) > max(ROWS, 12 * len(weave.shown())):
                names = sorted({self.request_of(name) for name in weave.layers()} & set(self.layers), key=lambda name: self.layers[name]["order"])
                old.update(names[:max(1, len(names) // 3)])
        layers = set()
        for name in old:
            chain = self.chain(name)
            if all(set(chain) & self.weave(key).layers() <= self.weave(key).on for key in self._files(chain)):
                layers.update(chain)
        if layers:
            self._fold(layers)

    def _fold(self, layers):
        keys = self._files(layers)
        for key in keys:
            self.weave(key).fold(layers & self.weave(key).layers())
            self.tails.pop(key, None)
        for name in layers:
            self.gone.append((self.layers[name]["chat"], name))
            del self.layers[name]
        self.done = [row for row in self.done if not {row["id"]} & layers]
        self._save(*keys, layers=layers)
        self.base.execute("PRAGMA wal_checkpoint(TRUNCATE)")
