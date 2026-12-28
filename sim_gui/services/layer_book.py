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

from . import kept_base, layer_names
from .instructions import NAMES as NOTES
from .weave import FILE, Weave, digest

HAND = "hand"
TAIL, SECONDS = 8, 30  # writes of a file that may still turn out to have come in another order
TOLD = 100
MOST = 300  # requests of a project: beyond that the oldest are let go
HELD = 200_000  # remembered lines of all files in memory, some 30 MB: beyond that they are read from the disk again
HEAVY = 8_000_000  # bytes of a file's lines, seen and unseen: one that is made anew all the time is not followed any more
NOTES = {name.casefold() for name in NOTES}  # nearly every request adds a word there: that ties nobody to anybody
# What a program writes as it runs ties nobody either: an agent tries out what it made, and the next one writes over that.
RESULTS = (".json", ".jsonl", ".csv", ".tsv", ".txt", ".log", ".xml")
LISTS = {"package.json", "composer.json", "tsconfig.json", "jsconfig.json", "requirements.txt"}  # written by commands, and a program's own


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


def _why():
    return {"lines": 0, "names": set(), "files": set(), "below": set(), "through": ""}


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


class Half(OSError):
    """A file could not be written, and of those written before it these could not be made as they were (files)."""

    def __init__(self, exc, files):
        super().__init__(exc.errno, exc.strerror or str(exc), exc.filename)
        self.files = files


class Damaged(Exception):
    """What is kept of a file cannot be read: it is let go, and the work may be done again (sim_gui/layers.py does)."""


def sound(table, row) -> bool:
    """Whether what is kept of a request or of a file can be read."""
    try:
        return bool(json.loads(row["data"]) if table == "layers" else row["path"] and Weave.load(json.loads(zlib.decompress(row["data"]))))
    except (zlib.error, ValueError, KeyError, IndexError, TypeError):
        return False


class LayerBook:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        try:
            self._open()
        except (sqlite3.DatabaseError, ValueError) as exc:  # the disk was full, the power went: what can be read of it goes on
            self.base.close()
            if isinstance(exc, sqlite3.DatabaseError) and not kept_base.damaged(exc):
                raise
            said = kept_base.mend(self.directory / "layers.sqlite3", sound=sound)
            print(f"Layers: the book was damaged, {said['kept']} of it went on; the old one is {said['aside'].name}")
            self._open()
        self.weaves, self.pages, self.tails, self.done, self.saves = {}, {}, {}, [], 0
        self.told = []
        self.owed = {}  # a file that could not return after a failed press: (what it was, what the app had written there)
        self.fresh, self.gone = set(), []  # files that changed, and requests let go, since the page was last told
        self.stats, self.last = {}, {}  # a file's time and size when it was as it is known; who wrote in it last

    def _open(self):
        self.base = sqlite3.connect(self.directory / "layers.sqlite3", check_same_thread=False)
        for line in ("PRAGMA journal_mode=WAL", "PRAGMA secure_delete=ON", "PRAGMA synchronous=NORMAL", "CREATE TABLE IF NOT EXISTS layers (id TEXT PRIMARY KEY, data TEXT)",
                     "CREATE TABLE IF NOT EXISTS files (key TEXT PRIMARY KEY, path TEXT, root TEXT, data BLOB)"):
            self.base.execute(line)
        if os.name != "nt":
            os.chmod(self.directory / "layers.sqlite3", 0o600)  # lines of files that may be nobody else's to read
        self.layers = {row[0]: json.loads(row[1]) for row in self.base.execute("SELECT id, data FROM layers")}
        self.where = {row[0]: (Path(row[1]), row[2]) for row in self.base.execute("SELECT key, path, root FROM files")}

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
            try:
                self.weaves[key] = Weave.load(json.loads(zlib.decompress(row[0])))
            except (zlib.error, ValueError, KeyError, IndexError, TypeError) as exc:
                self._drop(key)
                raise Damaged(key) from exc
        return self.weaves.get(key)

    def moved(self, place):
        """The files of a project whose folder is elsewhere now: place(path) says where."""
        for key, (path, root) in list(self.where.items()):
            there = Path(place(str(path)))
            if there == path or self.key(there) in self.where:
                continue
            new = self.key(there)
            self.where[new] = (there, place(root) if root else root)
            del self.where[key]
            for kept in (self.weaves, self.stats, self.last, self.tails):
                if key in kept:
                    kept[new] = kept.pop(key)
            self.base.execute("UPDATE files SET key = ?, path = ?, root = ? WHERE key = ?", (new, str(there), self.where[new][1], key))
            for name, row in self.layers.items():
                if key in row["files"]:
                    row["files"] = [new if one == key else one for one in row["files"]]
                    self.base.execute("UPDATE layers SET data = ? WHERE id = ?", (json.dumps(row, ensure_ascii=False), name))
        self.base.commit()

    def _drop(self, key, skipped=False):
        """The file is not followed any more: its requests go on without it."""
        path = self.where.pop(key)[0]
        for name in [name for name, row in self.layers.items() if key in row["files"]]:
            row = self.layers[name]
            row["files"].remove(key)
            if skipped:
                self._skip(name, [path])
            if not row["files"]:
                self.gone.append((row["chat"], name))
                del self.layers[name]
            else:
                self.fresh.update(row["files"][:1])
        for known in (self.weaves, self.pages, self.tails, self.stats, self.last):
            known.pop(key, None)
        with self.base:
            self.base.execute("DELETE FROM files WHERE key = ?", (key,))
        self._save(layers=self._stored())

    def _stored(self):
        """All layers there are, and those the disk still has."""
        return {*self.layers, *(row[0] for row in self.base.execute("SELECT id FROM layers"))}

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
            for patience in (.03, .08, .2, .4, None):  # a server that watches the folder reads the file just now, on Windows
                try:
                    os.replace(beside, path)
                    break
                except PermissionError:
                    if patience is None:
                        raise
                    time.sleep(patience)
        except BaseException:
            beside.unlink(missing_ok=True)
            raise

    def _save(self, *keys, layers=()):
        """In one step: a power cut leaves the book as it was or as it is."""
        self.fresh.update(keys)
        self.saves += bool(keys)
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

    def wrote(self, info, path, before, after, command=False):
        """This layer's turn changed the file from before to after. Chats write side by side and the app may hear of the
        second write first: such a one finds its place among the last ones. command: a program did it, not a tool."""
        if before == after:
            return
        key, new = self.key(path), []
        ran = command and before is None and key.endswith(RESULTS) and Path(path).name.casefold() not in LISTS
        weave = self.weave(key)
        if weave is None:
            weave = self.weaves[key] = Weave(before)
            self.where[key] = (Path(path).resolve(), info.get("root") or "")
        tail = self._tail(key)
        if weave.text() != before:
            if order := self._in_order(tail["writes"], info, before, after):
                return self._again(key, info, order)
            if weave.text() == after:
                return  # heard already: a command in another chat saw the same change
            was = weave.text()
            hand = self._hand(key, lambda name: weave.seen_as(before, name))
            if hand:
                tail["writes"].append((hand, was, before))
                new.append(hand)
        weave.write(info["id"], after)
        self._enter(info, key)
        if ran:
            self.layers[info["id"]]["ran"] = sorted({*self.layers[info["id"]].get("ran", ()), key})
        self.last[key] = info["id"]
        tail["writes"].append((info["id"], before, after))
        tail["at"] = time.monotonic()
        self._save(key, layers=[info["id"], *new])

    def _tail(self, key):
        """The last writes of a file, and what it was before them."""
        tail, weave = self.tails.get(key), self.weaves[key]
        if tail is None or time.monotonic() - tail["at"] > SECONDS or len(tail["writes"]) >= TAIL:
            fresh = not weave.rows or not weave.layers()
            tail = self.tails[key] = {"start": None if fresh else weave.dump(), "writes": [], "at": time.monotonic()}
        return tail

    def _again(self, key, info, order):
        """The last writes of a file once more, in the order they really happened."""
        tail = self.tails[key]
        self.weaves[key] = weave = Weave.load(tail["start"]) if tail["start"] else Weave(order[0][1])
        for name, was, now in order:
            if weave.text() != was:
                self._hand(key, lambda hand, was=was: weave.seen_as(was, hand))
            weave.write(name, now)
        self._enter(info, key)
        self.last[key], tail["writes"] = order[-1][0], order
        self._prune(key)
        self._save(key, layers=self._stored())

    @staticmethod
    def _in_order(writes, info, before, after):
        """The last writes of a file with this one where it belongs, or None. What a look at the folder found first had
        been taken for somebody's own: of that, this part has its writer now."""
        for at, (name, was, now) in enumerate(writes):
            if name.startswith(HAND) and (was == before or now == after):
                return [*writes[:at], *([(name, was, before)] if was != before else []), (info["id"], before, after), *([(name, after, now)] if now != after else []), *writes[at + 1:]]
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
        if info["id"] in self.layers:
            self._skip(info["id"], paths, count)
            self.fresh.update(self.layers[info["id"]]["files"][:1])
            self._save(layers=[info["id"]])

    def _skip(self, name, paths, count=0):
        row = self.layers[name]
        row["skipped"] = sorted({*row.get("skipped", []), *(Path(path).name for path in paths)})[:20]
        row["skips"] = max(count, len(row["skipped"]), row.get("skips", 0))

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
            if key in self.owed and self._return(key, *self.owed[key]):
                del self.owed[key]
            if key in self.owed:
                continue  # what is there now was written by the app, and is nobody's change
            stat = self._stat(path)
            if quick and key in self.stats and self.stats[key] == stat:
                continue
            weave, data = self.weave(key), self._disk(path)
            if weave is None:
                continue
            if (was := weave.text()) != data:
                tail = self._tail(key)
                hand = self._hand(key, lambda name, weave=weave, data=data: weave.seen_as(data, name))
                if hand and self.weaves[key].on >= {hand}:
                    tail["writes"].append((hand, was, data))  # an agent's, perhaps, and its news is still on the way
                    tail["at"] = time.monotonic()
                else:
                    self.tails.pop(key, None)  # a state it was in before
                new.append(hand)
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
        seen, own, plus, minus, works, done = there or set(row.get("kept") or words), set(chain), 0, 0, False, set()
        for key in self._files(chain):
            weave = self.weave(key)
            on = weave.on | seen & weave.layers()
            for one in weave.rows:
                if one.lives(weave.on | own) if one.by & own else one.dead & own:
                    done.add(key)  # not one it made for a check of its own and put away
                if one.text is FILE:
                    works |= bool(one.by & seen and one.seen(on))
                elif one.by & seen and one.seen(on):
                    plus, works = plus + 1, True
                elif not one.by & seen and one.need <= on and one.dead & on and one.dead & on <= seen:
                    minus, works = minus + 1, True
        if not done:
            return None  # it took back all it had done: there is nothing to switch
        if state == "on" and not works:
            state = "covered"  # later requests rewrote all of it
        now = self.words(request, seen)
        return {"id": request, "chat": row["chat"], "title": self.layers[now]["title"], "words": now, "kind": row["kind"], "state": state, "files": len(done), "plus": plus, "minus": minus,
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
    def _loose(self):
        """The files whose lines tie nobody."""
        return {key for row in self.layers.values() for key in row.get("ran", ())} | {key for key, (path, _root) in self.where.items() if path.name.casefold() in NOTES}

    def _page(self, key, on=None):
        """What the lines of a file make and need (layer_names.py), as it is or with other layers in it. None: no file then."""
        shown = self.weave(key).shown(on)
        if not shown:
            return None
        rows = [row for row, _text in shown[1:]]
        text = b"".join(line if line.endswith((b"\n", b"\r")) else line + b"\n" for _row, line in shown[1:])
        if b"\0" in text[:8192] or len(rows) == 1 and text.count(b"\n") > 1:
            text = b""  # one piece: nothing in it is told apart
        found = next((one for one in self.pages.get(key, ()) if one[0] == rows and one[1] == text), None)
        if found is None:
            page = layer_names.read(self.where[key][0], text.decode("utf-8", "replace"), rows, shown[0][0])
            if on is not None and page.fault is not None and (whole := self._page(key)) and whole.fault is None:
                fault, page = page.fault, whole.only(rows or [shown[0][0]])  # it falls apart and cannot be read by itself
                page.fault = fault
            if any(key in row.get("ran", ()) for row in self.layers.values()):
                fault, page = page.fault, page.only([])  # its keys are the program's: they make no name
                page.fault, page.lines = fault, rows
            found = rows, text, page
        self.pages[key] = [found, *(one for one in self.pages.get(key, ()) if one is not found)][:4]  # as it is, and as it was thought of lately
        return found[2]

    def _born(self, row, word=""):
        """When a line was written: a number that grows, 0 before all requests. word: since when it says that; a line
        written anew may have it from the one before it."""
        when = max((self.layers[name]["order"] + 1 for name in row.by if name in self.layers), default=0) if row is not None else 0
        return min([when, *(self._born(one, word) for one in row.over if one.text is not FILE and word.encode() in one.text)]) if word and row is not None else when

    def _pages(self, layers):
        """The pages of all files of their projects."""
        return {key: page for key in self._near(layers) if (page := self._page(key)) is not None}

    def _above(self, off):
        """off: {file: layers} that are to go. Who would be left without ground: {later layer: why}, and those that stand on
        them. why: {"lines", "names", "files", "through": the request it stands on when it is not one of these itself}."""
        going = {name for layers in off.values() for name in layers}
        pages, found, todo, gone, new, loose = self._pages(going) if going else {}, {}, off if going else {}, {}, {}, self._loose()
        while todo:
            whys = {}
            for key, layers in todo.items():
                weave, path = self.weave(key), self.where[key][0].name
                for name in layers if key not in loose else ():
                    for top, lines in weave.above(name).items():
                        why = whys.setdefault(top, _why())
                        why["lines"] += lines
                        why["files"].add(path)
                        why["below"].add(name)
                gone[key] = gone.get(key, set()) | layers
                new[key] = self._page(key, weave.on - gone[key])
            for row, words in layer_names.missing(pages, new, self._born).items():
                makers = {name for lines in words.values() for line in lines if line is not None for name in line.by} & (going | set(found))
                for top in row.by:
                    why = whys.setdefault(top, _why())
                    why["names"] |= set(words)
                    why["below"] |= makers
            todo = {}
            for top, why in whys.items():
                if top not in found and top not in going and self._on([top]):
                    found[top] = why
                    why["through"] = "" if not why["below"] or why["below"] & going else self.request_of(max(why["below"], key=lambda name: self.layers[name]["order"]))
                    for key, layers in self._sets([top], True).items():
                        todo[key] = todo.get(key, set()) | layers
            if not todo:
                todo = self._falls(pages, new, gone, found)
        return found

    def _falls(self, pages, new, gone, found):
        """With nobody left who stands on them, a file may fall apart all the same: whoever wrote next to that place goes too."""
        for key, page in new.items():
            if page is None or page.fault is None or key not in pages or pages[key].fault is not None:
                continue
            for at in sorted(range(len(page.lines)), key=lambda at: abs(at - page.fault)):
                row = page.lines[at]
                tops = {name for name in row.by - gone[key] if name not in found and self.layers.get(name, {}).get("order", 0) > min(self.layers[one]["order"] for one in gone[key])} if row is not None else ()
                if tops:
                    todo = {}
                    for top in tops:
                        found[top] = {**_why(), "lines": 1, "files": {self.where[key][0].name}}
                        for one, layers in self._sets([top], True).items():
                            todo[one] = todo.get(one, set()) | layers
                    return todo
        return {}

    def _below(self, on):
        """on: {file: layers} that are to come. What they stand on that is off: {earlier layer: why}, as _above."""
        coming, found, todo, loose = {name for layers in on.values() for name in layers}, {}, on, self._loose()
        new = {key: self.weave(key).on | layers for key, layers in on.items()}
        while todo:
            whys, names = {}, {name for layers in todo.values() for name in layers}
            for key, layers in todo.items():
                weave, path = self.weave(key), self.where[key][0].name
                for row in weave.rows if key not in loose else ():
                    if row.by & layers and row.lives(new[key]):
                        for name in {name for rest in row.rests for name in rest.by} - new[key]:
                            why = whys.setdefault(name, _why())
                            why["lines"] += 1
                            why["files"].add(path)
                            why["below"] |= row.by & names
            near = self._near(names)  # what is there with all that is off, and is not without it
            off = {key: {name for name in self.weave(key).layers() - new.get(key, self.weave(key).on) if self.layers.get(name, {}).get("kind") not in (None, HAND, "takeout")} for key in near}
            if any(off.values()):
                state = {key: self._page(key, new.get(key)) for key in near}
                full = {key: self._page(key, new.get(key, self.weave(key).on) | off[key]) if off[key] else state[key] for key in near}
                for row, words in layer_names.missing({key: page for key, page in full.items() if page}, {key: state[key] for key in near if off[key]}, self._born).items():
                    if row.by & names:
                        for word, lines in words.items():
                            for name in {name for line in lines if line is not None for name in line.by} & set().union(*off.values()):
                                why = whys.setdefault(name, _why())
                                why["names"].add(word)
                                why["below"] |= row.by & names
            todo = {}
            for name, why in whys.items():
                if name not in found and name not in coming and name in self.layers:
                    found[name] = why
                    why["through"] = "" if why["below"] & coming else self.request_of(max(why["below"], key=lambda one: self.layers[one]["order"]))
                    for key, layers in self._sets([name], False).items():
                        todo[key] = todo.get(key, set()) | layers
                        new[key] = new.get(key, self.weave(key).on) | layers
        return found

    def _told(self, found, own=()):
        """Layers with their reasons as requests, for people to read."""
        def through(why):
            one = self.layers.get(why.get("through"))
            return {"title": self.layers[self.words(one["id"])]["title"], "kind": one["kind"]} if one else None
        rows = {}
        for name, why in sorted(found.items(), key=lambda pair: self.layers[pair[0]]["order"]):
            request = self.request_of(name)
            if request in own:
                continue
            info = self.layers.get(request) or self.layers[name]
            info = {**info, "title": self.layers[self.words(request)]["title"]} if request in self.layers else info
            row = rows.setdefault(HAND if info["kind"] == HAND else request, {"id": request, "title": info["title"], "chat": info["chat"], "kind": info["kind"], "lines": 0, "names": [], "files": [], "through": through(why)})
            row["through"] = row["through"] and through(why)
            row["lines"] += why.get("lines", 0)
            row["names"] = sorted({*row["names"], *why.get("names", ())})[:8]
            row["files"] = sorted({*row["files"], *why.get("files", ())})[:4]
        return list(rows.values())

    def standing(self, request):
        """Who stands on this request, itself aside."""
        layers = self._on(self.chain(request))
        return self._told(self._above(self._sets(layers, True)), {request}) if layers else []

    # the switch --------------------------------------------------------------------------------------
    def _sets(self, layers, there):
        """{file: those of the layers that are in it, or that are not}. git may have put back one file of several."""
        sets = {}
        for name in layers:
            for key in self.layers[name]["files"]:
                if (name in self.weave(key).on) == there:
                    sets.setdefault(key, set()).add(name)
        return sets

    def _saved(self, names):
        """The same from what a request's row keeps of it: {layer: its files}, None for all of them."""
        sets = {}
        for name, keys in names.items():
            for key in self.layers[name]["files"] if name in self.layers else ():
                if (keys is None or key in keys) and name not in self.weave(key).on:
                    sets.setdefault(key, set()).add(name)
        return sets

    @staticmethod
    def _spelled(sets):
        names = {}
        for key, layers in sets.items():
            for name in layers:
                names.setdefault(name, []).append(key)
        return names

    def switch(self, request, on, together=False):
        """The request goes from the folder or comes back. Raises Held, Quarrel or Busy with nothing touched."""
        chain = self.chain(request)
        if not chain:
            raise KeyError(request)
        self._look_around(chain)
        row, there = self.layers[request], self._on(chain)
        outs = {name for name in chain if self.layers[name]["kind"] == "takeout"}
        words = [name for name in chain if name not in outs]
        if on and not there and self.done and self.done[-1]["id"] == request and self.done[-1]["at"] == self.saves:
            return self._carry(request, *self._back(self.done[-1]), self.done[-1]["was"])  # off and on again at once: as it was
        if on:
            back = {} if set(words) & there and outs & there else {**(row.get("kept") or dict.fromkeys(words)), **(row.get("went") or {})}  # what went with it comes back with it
            return self._change(request, self._sets(outs & there, True), self._saved(back), together, {"went": None})
        if outs and not outs & there and not together and self.standing(request):
            return self._change(request, {}, self._sets([max(outs, key=chain.index)], False), together, {})  # taking it out was worked out before
        off = self._sets(there, True)
        return self._change(request, off, {}, together, {"kept": self._spelled(off), "went": None})

    def _look_around(self, chain):
        """Before a press: the request's files as they are, and the others of the project, where somebody may use it."""
        own = self._files(chain)
        self.look([self.where[key][0] for key in own])
        self.look([self.where[key][0] for key in self._near(chain) if key not in own], quick=True)

    def variant(self, request, number, together=False):
        """The request as it was worded the first, the second time."""
        chain = [name for name in self.chain(request) if self.layers[name]["kind"] != "takeout"]
        self._look_around(chain)
        return self._change(request, self._sets(chain[number:], True), self._sets(chain[:number], False), together, {})

    def _change(self, request, off, on, together, keep):
        """off, on: {file: layers}. keep: what the request's row remembers of it."""
        own, found = set(self.chain(request)), {}
        if off:
            found = {name: why for name, why in self._above(off).items() if name not in own}
            if found and not together:
                raise Held(self._told(found))
            more = self._sets(found, True)
            off = {key: off.get(key, set()) | more.get(key, set()) for key in {*off, *more}}
            keep = {**keep, "went": self._spelled(more)} if found and "went" in keep else keep
        if on and (below := self._below(on)):
            if not together:
                held = Held(self._told(below))
                held.below = True
                raise held
            more = self._sets(below, False)
            on = {key: on.get(key, set()) | more.get(key, set()) for key in {*on, *more}}
        return self._carry(request, off, on, keep)

    def _carry(self, request, off, on, keep):
        row, plan = self.layers[request], self._planned(off, on)
        self._put(plan)
        turned = {key: (sorted(self.weave(key).on - after), sorted(after - self.weave(key).on)) for key, (_was, _now, after) in plan.items()}
        for key, (_was, _now, after) in plan.items():
            self.weaves[key].on = set(after)
            self.weaves[key].note()
            self.tails.pop(key, None)
            self.last.pop(key, None)
        was, since = {name: row.get(name) for name in keep}, self.saves
        row.update(keep)
        self._save(*plan, layers=[request])
        others = {name for sides in turned.values() for side in sides for name in side} - set(self.chain(request))
        done = {"id": request, "files": [str(self.where[key][0]) for key in plan], "with": self._told({name: {} for name in others if name in self.layers}), "skipped": row.get("skipped") or []}
        self.done = [*self.done[-49:], {"id": request, "turned": turned, "was": was, "since": since, "at": self.saves}]
        return done

    def undo(self):
        """The last press taken back, whatever was written since. None when there is none."""
        if not self.done or self.done[-1]["id"] not in self.layers:
            return None
        last = self.done[-1]
        self.look([self.where[key][0] for key in last["turned"] if key in self.where])
        off, on = self._back(last)
        gone, still = set().union(*off.values()), last["at"] == self.saves  # still: nobody wrote since, it is what was there a moment ago
        if found := {} if still else {name: why for name, why in self._above(off).items() if name not in gone}:
            raise Held(self._told(found))  # built on it since
        done = self._carry(last["id"], off, on, last["was"])
        self.done = self.done[:-2]
        if still and self.done and self.done[-1]["at"] == last["since"]:
            self.done[-1]["at"] = self.saves  # and so it is after the press before that one
        return done

    def _back(self, last):
        """(off, on): the layers a press brought and those it took away, as far as they are still so."""
        turned = [(key, set(gone), set(came), self.weave(key)) for key, (gone, came) in last["turned"].items() if key in self.where]
        return ({key: names for key, _gone, came, weave in turned if (names := came & weave.on)},
                {key: names for key, gone, _came, weave in turned if (names := gone & weave.layers() - weave.on)})

    def _planned(self, off, on):
        """{file: (as it is, as it will be, its layers then)}"""
        plan = {}
        for key in {*off, *on}:
            weave = self.weave(key)
            after = (weave.on - off.get(key, set())) | on.get(key, set())
            if pairs := weave.quarrels(after) - weave.quarrels(weave.on):
                others = {name for pair in pairs for name in pair} - on.get(key, set())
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
            for key, (was, now, _after) in sorted(changed.items(), key=lambda pair: (pair[1][1] is not None, pair[0])):
                path = self.where[key][0]
                if self._disk(path) != was:
                    raise Busy(16, "changed meanwhile", str(path))
                done.append(key)
                self._write(path, now)
                self._tell(path, now)
                if now is None:
                    self._sweep(path.parent, self.where[key][1])
        except OSError as exc:
            for key in sorted(done, key=lambda key: changed[key][0] is not None):
                if not self._return(key, changed[key][0], changed[key][1]):
                    self.owed[key] = changed[key][:2]
            if lost := [self.where[key][0] for key in done if key in self.owed]:
                raise Half(exc, lost) from exc
            raise

    def _return(self, key, was, now) -> bool:
        """The file as it was before it was written (now); False while it cannot be."""
        path = self.where[key][0]
        try:
            there = self._disk(path)
            if there == now and there != was:
                self._write(path, was)
                self._tell(path, was)
            return True  # as it was, or somebody has gone on in it since, and that is theirs
        except OSError:
            return False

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
                owner = self.request_of(min(row.by, key=lambda name: self.layers.get(name, {}).get("order", 0)))
                rows.append({"path": str(self.where[key][0]), "owner": owner, "title": self.layers[self.words(owner)]["title"] if owner in self.layers else "", "kind": (self.layers.get(owner) or {}).get("kind", ""),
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
        there, used = self._sets(self._on(own), True), set()
        if there:
            for row, words in layer_names.missing(self._pages(own), {key: self._page(key, self.weave(key).on - layers) for key, layers in there.items()}, self._born).items():
                used |= set() if row.by <= own else set(words)
        near = sorted(others, key=lambda name: abs(order.get(name, 0) - order[request]))[:15]
        return {"request": self.layers[self.words(request)]["title"], "mine": mine, "met": met[:15], "others": [(self._called(name), "; ".join(others[name])) for name in sorted(near, key=lambda name: order.get(name, 0))],
                "names": sorted(name for name in used if name.isidentifier())[:40], "closed": hidden}

    def _called(self, request):
        row = self.layers.get(request) or {}
        return "the user's own edits" if row.get("kind") == HAND else (self.layers[self.words(request)]["title"] if row else "") or "another request"

    def name(self, titles):
        """The words of these requests are others now, or are gone from their chat."""
        known = [name for name, title in titles.items() if name in self.layers and self.layers[name]["title"] != title]
        for name in known:
            self.layers[name]["title"] = titles[name]
            self.fresh.update(self.layers[name]["files"][:1])
        if known:
            self._save(layers=known)

    # letting go --------------------------------------------------------------------------------------
    def forget(self, chat):
        """A chat was deleted: its work stays in the files, its words go from the book."""
        self._fold({name for name, row in self.layers.items() if row["chat"] == chat})

    def tidy(self, most=MOST, heavy=HEAVY):
        """The oldest requests become part of what the project simply is. One that is off keeps its lines here alone: it stays."""
        self.pages.clear()  # they are for the presses between two turns, and take three times what the lines do
        for key, weave in list(self.weaves.items()):
            size = sum(len(row.text) for row in weave.rows if row.text is not FILE)
            if size > heavy and size > 12 * len(weave.text() or b""):
                self._drop(key, skipped=True)
        roots, old = {}, set()
        for name, row in sorted(self.layers.items(), key=lambda pair: pair[1]["order"]):
            if not row["of"]:
                roots.setdefault(row["root"], []).append(name)
        for names in roots.values():
            old.update(names[:max(0, len(names) - most)])
        layers = set()
        for name in old:
            chain = self.chain(name)
            if all(set(chain) & self.weave(key).layers() <= self.weave(key).on for key in self._files(chain)):
                layers.update(chain)
        if layers:
            self._fold(layers)
        if sum(len(weave.rows) for weave in self.weaves.values()) > HELD:
            self.weaves.clear()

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
        for key in keys:  # where no request is left there is nothing to remember, the user's own edits neither
            if all((self.layers.get(name) or {"kind": HAND})["kind"] == HAND for name in self.weave(key).layers()):
                self._drop(key)
        self.base.execute("PRAGMA wal_checkpoint(TRUNCATE)")
