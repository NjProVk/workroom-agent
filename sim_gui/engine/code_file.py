"""The code of an engine's modules in one file, instead of a thousand small ones looked for in dozens of folders.

An engine writes it by itself when it has nothing else to do, from what Python compiled anyway, into the app's data
folder; the next ones read it whole at their start. It never decides what a module is: for each one the folders Python
would look through are compared with what they held when the file was written (one listing a folder instead of several
questions a module), and a module whose source has another size or time, that another one would now come before, or that
is not in the file is imported in the ordinary way. A file of another Python, a damaged or half-written one, or one
others can write to is not used at all. After an update of the app only the libraries of the same version are taken from
it. Compiled extensions, namespace packages and resources are Python's own affair.
"""
from __future__ import annotations

import hashlib
import importlib.util
from importlib.machinery import EXTENSION_SUFFIXES, SourceFileLoader
import marshal
import os
import sys
import time

MARK = b"workroom code 2\n"
DIGEST = 32
LARGEST = 64_000_000  # bytes: beyond this the file would take longer to read than it saves
WORTH_WRITING = 15  # modules read in the ordinary way before the file is written anew
KEPT_FILES = 4  # of other copies of the app, other Pythons
STANDARD = os.path.dirname(os.__file__)


class Loader(SourceFileLoader):
    """Python's own loader of a source file, but for where the compiled code comes from."""

    def __init__(self, fullname, path, code):
        super().__init__(fullname, path)
        self.code = code

    def get_code(self, fullname):
        code, self.code = self.code, None  # once: what loads the module again reads its file
        return super().get_code(fullname) if code is None else marshal.loads(code)


def python() -> str:
    """What compiled code and its place depend on."""
    return repr((sys.implementation.cache_tag, importlib.util.MAGIC_NUMBER, sys.version, sys.flags.optimize, sys.prefix, sys.base_prefix,
                 os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))


def version() -> str:
    from sim_gui.version import VERSION
    return VERSION


def private(path) -> bool:
    """Whether nobody else can write here. On Windows the user's profile, where the data folder is, is closed to others."""
    if os.name == "nt":
        return True
    found = os.stat(path)
    return found.st_uid == os.getuid() and not found.st_mode & 0o022


class CodeFile:
    def __init__(self):
        self.path = ""
        self.modules = {}      # name -> (folder, file, is it a package, size, time, where in the code, length)
        self.collections = {}  # package -> what it collects (quick_start.py)
        self.vocabularies = {}  # a vocabulary's checksum -> where in the code, length
        self.code = b""
        self.folders = {}
        self.found = {}        # what this engine worked out by itself: collections, vocabularies
        self.found_words = {}
        self.passed = set()    # modules there was no more room for
        self.held = set()      # the modules the file on the disk has or passed over

    # Reading ------------------------------------------------------------------------------------------
    def open(self, folder):
        if not folder:
            return
        self.path = os.path.join(folder, hashlib.sha256(python().encode()).hexdigest()[:16] + ".bin")
        try:
            if not (private(folder) and private(self.path)):
                self.path = ""
                return
            with open(self.path, "rb") as file:
                data = file.read()
        except OSError:  # none yet
            return
        start = len(MARK) + DIGEST
        if data[:len(MARK)] != MARK or hashlib.sha256(memoryview(data)[start:]).digest() != data[len(MARK):start]:
            return
        try:
            said, of, libraries, self.modules, self.passed, self.collections, self.vocabularies, length = marshal.loads(memoryview(data)[start:])
            if said != python():
                raise ValueError(said)
            self.code = memoryview(data)[len(data) - length:]
            if of != version():
                self.modules = self.unmoved(libraries)
            self.held = self.modules.keys() | self.passed
        except (EOFError, ValueError, TypeError):
            self.modules, self.passed, self.collections, self.vocabularies, self.code = {}, set(), {}, {}, b""

    def listing(self, folder) -> dict:
        """name -> entry, as the folder is now."""
        found = self.folders.get(folder)
        if found is None:
            try:
                with os.scandir(folder or ".") as entries:
                    found = {entry.name: entry for entry in entries}
            except OSError:
                found = {}
            self.folders[folder] = found
        return found

    def unchanged(self, row) -> bool:
        folder, file, package, size, changed = row[:5]
        home = os.path.join(folder, os.path.dirname(file)) if package else folder
        entry = self.listing(home).get(os.path.basename(file))
        try:
            now = entry.stat() if entry is not None else None
        except OSError:
            now = None
        return now is not None and (now.st_size, now.st_mtime_ns) == (size, changed)

    def installed(self, folder) -> list:
        """The libraries of a folder, each with its version, as pip notes them."""
        return sorted(name for name in self.listing(folder) if name.endswith((".dist-info", ".egg-info")))

    def unmoved(self, libraries) -> dict:
        """The modules an update of the app has left as they were: Python's own, and those of a folder whose libraries all
        have the versions they had. The times of its files say nothing then: an update may give them any."""
        same, found = {folder: bool(names) and names == self.installed(folder) for folder, names in libraries.items()}, {}
        for name, row in self.modules.items():
            homes = [folder for folder in (STANDARD, *same) if (row[0] + os.sep).startswith(folder + os.sep)]
            if not homes or not same.get(max(homes, key=len), True):
                continue
            home = os.path.join(row[0], os.path.dirname(row[1])) if row[2] else row[0]
            entry = self.listing(home).get(os.path.basename(row[1]))
            try:
                now = entry.stat() if entry is not None else None
            except OSError:
                now = None
            if now is not None and now.st_size == row[3]:
                found[name] = (*row[:4], now.st_mtime_ns, *row[5:])
        return found

    def find_spec(self, name, path=None):
        row = self.modules.get(name)
        if row is None:
            return None
        tail = name.rpartition(".")[2]
        for folder in sys.path if path is None else path:
            if not isinstance(folder, str):
                return None
            there = self.listing(folder)
            if folder == row[0]:
                # In one folder a package goes before a compiled module, and that before a source file.
                other = not row[2] and (tail in there or any(tail + suffix in there for suffix in EXTENSION_SUFFIXES))
                if other or not self.unchanged(row):
                    return None
                file = os.path.join(folder, row[1])
                return importlib.util.spec_from_file_location(
                    name, file, loader=Loader(name, file, self.code[row[5]:row[5] + row[6]]),
                    submodule_search_locations=[os.path.dirname(file)] if row[2] else None)
            if tail in there or tail + ".py" in there or any(tail + suffix in there for suffix in EXTENSION_SUFFIXES):
                return None
        return None

    def vocabulary(self, checksum):
        """A tokenizer's table as it was after its file had been read and checked, or None."""
        place = self.vocabularies.get(checksum)
        return marshal.loads(self.code[place[0]:place[0] + place[1]]) if place else None

    # Writing ------------------------------------------------------------------------------------------
    def loaded(self) -> dict:
        """The modules here now that a code file can hold: name -> (folder, file, is it a package)."""
        found = {}
        for name, module in list(sys.modules.items()):
            spec = getattr(module, "__spec__", None)
            if spec is None or spec.name != name or not isinstance(spec.loader, SourceFileLoader) or not spec.origin:
                continue
            package = spec.submodule_search_locations is not None
            home, file = os.path.split(spec.origin)
            if file != ("__init__.py" if package else name.rpartition(".")[2] + ".py"):
                continue
            if package:
                home, inner = os.path.split(home)
                file = os.path.join(inner, file)
            found[name] = (home, file, package)
        return found

    def released(self):
        """What stays of it once the start is over: the code is let go, later imports are ordinary ones."""
        rest = CodeFile()
        rest.path, rest.found, rest.found_words = self.path, self.found, self.found_words
        rest.held = {name for name in self.held if name not in self.modules or name not in sys.modules or self.unchanged(self.modules[name])}
        return rest

    def write(self):
        """The modules loaded now and those the file has, unless it has nearly all of them. The whole file or none."""
        if not self.path or len(self.loaded().keys() - self.held) < WORTH_WRITING:
            return False
        before = CodeFile()
        before.open(os.path.dirname(self.path))
        fresh, pieces, modules, passed, size = CodeFile(), [], {}, set(before.passed), 0

        def add(code):
            nonlocal size
            pieces.append(code)
            size += len(code)
            return size - len(code), len(code)
        for name, (folder, file, package) in self.loaded().items():
            if size >= LARGEST:
                passed.add(name)
                continue
            path = os.path.join(folder, file)
            entry = fresh.listing(os.path.dirname(path)).get(os.path.basename(path))
            try:
                about = entry.stat()
                code = marshal.dumps(SourceFileLoader(name, path).get_code(name))
                after = os.stat(path)
            except (AttributeError, OSError, ImportError, SyntaxError, ValueError):
                continue
            if (about.st_size, about.st_mtime_ns) == (after.st_size, after.st_mtime_ns):
                modules[name] = (folder, file, package, about.st_size, about.st_mtime_ns, *add(code))
            time.sleep(0)
        for name, row in before.modules.items():
            if name not in modules and size < LARGEST and before.unchanged(row):
                modules[name] = (*row[:5], *add(before.code[row[5]:row[5] + row[6]]))
        words = {key: add(before.code[at:at + length]) for key, (at, length) in before.vocabularies.items()}
        words |= {key: add(marshal.dumps(table)) for key, table in self.found_words.items() if key not in words}
        collections = {name: table for name, table in {**before.collections, **self.found}.items() if name in modules}
        libraries = {folder: names for folder in sys.path if isinstance(folder, str) and (names := fresh.installed(folder))}
        body = marshal.dumps((python(), version(), libraries, modules, passed - modules.keys(), collections, words, size)) + b"".join(pieces)
        folder = os.path.dirname(self.path)
        temporary = f"{self.path}.{os.getpid()}.tmp"
        try:
            os.makedirs(folder, mode=0o700, exist_ok=True)
            handle = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600)
            with os.fdopen(handle, "wb") as file:
                file.write(MARK + hashlib.sha256(body).digest())
                file.write(body)
            os.replace(temporary, self.path)
        except OSError:  # a folder closed to writing, a full disk, another engine reading the file at this moment
            try:
                os.remove(temporary)
            except OSError:
                pass
            return False
        self.held, self.found_words = modules.keys() | passed, {}
        self.tidy(folder)
        return True

    @staticmethod
    def tidy(folder):
        """Files of copies of the app long gone, and halves left by an engine that was ended while it wrote."""
        rows = sorted(((entry.stat().st_mtime, entry.path) for entry in os.scandir(folder) if entry.is_file()), reverse=True)
        whole = [path for _changed, path in rows if path.endswith(".bin")]
        halves = [path for changed, path in rows if path.endswith(".tmp") and changed < time.time() - 3600]
        for path in whole[KEPT_FILES:] + halves:
            try:
                os.remove(path)
            except OSError:
                pass


CURRENT = CodeFile()
