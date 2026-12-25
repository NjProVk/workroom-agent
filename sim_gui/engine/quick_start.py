"""What makes an engine start fast. Nothing here changes what the engine does, only when its libraries' code is read.

An engine imports more than a thousand modules, and most of its start went into finding and opening their files one by
one, into parts of the libraries it never uses and into reading the same certificates four times. So:

- the code of all of them comes from one file (code_file.py), once an engine has written it;
- a package that only collects names from its modules loads the module behind a name when the name is asked for: the
  OpenAI library alone names some five hundred classes, a chat needs a few dozen (COLLECTIONS);
- a part a library can do without, and says so itself by asking for it in a try, is left out there (LEFT_OUT);
- certificates are read when a connection first needs them, not when a library is loaded.

begin() comes before the engine's other imports. Whatever goes wrong here, Python's ordinary import does the work.
"""
from __future__ import annotations

import gc
from importlib.machinery import PathFinder, SourceFileLoader
import os
import sys

from sim_gui.engine import code_file

# Packages whose __init__ is nothing but "from .module import Name"; one that is more than that is run as it is.
COLLECTIONS = {"openai.types", "langsmith.types", "langgraph_sdk", "langchain_openai", "langchain_openai.chat_models"}
BELOW = ("openai.types.",)  # and the packages under these
# Module -> who asks for it at its own start, ready for the answer that it is not installed. A later version of a library
# may have come to need it: whether it is ready is looked at each time (ready_without).
LEFT_OUT = {
    "openai._vendor.httpx_aiohttp": ("openai._base_client",),  # another HTTP client, for those who choose it
    "httpx._main": ("httpx",),                                 # the httpx command
    "opentelemetry": ("langsmith.client",),                    # traces sent to a telemetry server
    "tornado": ("tenacity",),                                  # another event loop
    "trio": ("httpcore._synchronization", "httpcore2._synchronization"),  # and another one
    "httpcore._backends.trio": ("httpcore",),
    "httpcore2._backends.trio": ("httpcore2",),
}
TRACING = ("LANGSMITH_", "LANGCHAIN_", "OTEL_")


def importer():
    """The frame of the module whose import statement is being carried out."""
    frame = sys._getframe(1)
    while frame is not None:
        name = frame.f_globals.get("__name__", "")
        if name != __name__ and not name.startswith(("importlib", "_frozen_importlib")):
            return frame
        frame = frame.f_back
    return None


def ready_without(frame) -> bool:
    """Whether the statement being carried out stands in a try. The code says so itself: its exception table names the
    stretches that have a handler (start, length, handler and depth of each, in pieces of six bits)."""
    numbers, value = [], 0
    for byte in frame.f_code.co_exceptiontable:
        value = value << 6 | byte & 63
        if not byte & 64:
            numbers.append(value)
            value = 0
    return any(2 * start <= frame.f_lasti < 2 * (start + length) for start, length in zip(numbers[::4], numbers[1::4]))


def left_out(name) -> bool:
    """Whether the one who asks for this module now is told that there is none."""
    frame = importer() if name in LEFT_OUT else None
    return frame is not None and frame.f_globals.get("__name__") in LEFT_OUT[name] and ready_without(frame) \
        and not (name == "opentelemetry" and traced())


def collection(name) -> bool:
    return name in COLLECTIONS or name.startswith(BELOW)


def exported(source: str, package: str):
    """What the __init__ of a package collects: {name: (module, name there)}, and its plain constants; None when it
    does anything else."""
    import ast
    from importlib.util import resolve_name
    names, constants = {}, {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue
        if isinstance(node, ast.ImportFrom):
            module = resolve_name("." * node.level + (node.module or ""), package) if node.level else node.module
            for alias in node.names:
                name = alias.asname or alias.name
                # A name that is also one of the package's modules: which of the two it means depends on the order.
                if alias.name == "*" or module == package or module.startswith(f"{package}.{name}.") or module == f"{package}.{name}":
                    return None
                names[name] = (module, alias.name)
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                constants[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                return None
        else:
            return None
    return None if names.keys() & constants.keys() else (names, constants)


class Collection(SourceFileLoader):
    """A package of COLLECTIONS: its names are looked up as they are asked for."""

    def __init__(self, loader):
        super().__init__(loader.name, loader.path)
        self.loader = loader

    def get_code(self, fullname):
        return self.loader.get_code(fullname)

    def exec_module(self, module):
        table = self.table()
        if table is None:
            return super().exec_module(module)
        names, constants = table
        if isinstance(self.loader, code_file.Loader):
            self.loader.code = None  # not needed, and it would keep the whole file in memory
        space = module.__dict__
        space.update(constants)

        def __getattr__(name):
            if name not in names:
                if name == "__all__":  # "import *" without a list takes every name there is
                    for one in names:
                        getattr(module, one)
                raise AttributeError(f"module {module.__name__!r} has no attribute {name!r}")
            from importlib import import_module
            origin, there = names[name]
            source = import_module(origin)
            try:
                value = getattr(source, there)
            except AttributeError:  # "from . import module"
                value = import_module(f"{origin}.{there}")
            space[name] = value
            return value
        space["__getattr__"] = __getattr__
        space["__dir__"] = lambda: sorted({*space, *names})
        return None

    def table(self):
        current = code_file.CURRENT
        if isinstance(self.loader, code_file.Loader) and self.name in current.collections:
            return current.collections[self.name]
        try:
            found = exported(self.get_source(self.name), self.name)
        except (ImportError, SyntaxError, ValueError):
            found = None
        current.found[self.name] = found
        return found


class Finder:
    """Before Python's own finders: the code file, the collections and what is left out."""

    @staticmethod
    def find_spec(name, path=None, target=None):
        if left_out(name):
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
        spec = code_file.CURRENT.find_spec(name, path)
        if collection(name):
            spec = spec or PathFinder.find_spec(name, path)
            if spec is not None and spec.submodule_search_locations is not None and isinstance(spec.loader, SourceFileLoader):
                spec.loader = Collection(spec.loader)
        return spec


def traced() -> bool:
    return any(name.startswith(TRACING) for name in os.environ)


def begin():
    """Before the engine's other imports."""
    gc.disable()  # until ready(): what is loaded stays, and looking through it again and again took a tenth of the start
    code_file.CURRENT.open(os.environ.pop("WORKROOM_CODE_FILES", ""))
    sys.meta_path.insert(0, Finder)
    if sys.platform == "win32":
        # Several libraries ask which Windows this is; the system takes its time to answer, and meanwhile
        # the modules load. The answer is kept by the platform module itself.
        import threading
        threading.Thread(target=system, name="system", daemon=True).start()


def system():
    import platform
    try:
        platform.platform()
        platform.processor()
    except Exception:  # noqa: BLE001 - whoever needs it asks again
        pass


def libraries():
    """Before the libraries: what they would look for or read at their start and an engine does without."""
    from sim_gui.engine import late_certificates
    late_certificates.install()
    try:
        # pydantic asks every installed package whether it brings a plugin for it: seconds on a slow disk.
        from pydantic.plugin import _loader
        if _loader._plugins is None:
            _loader._plugins = {}
    except (ImportError, AttributeError):
        pass


def ready():
    """The engine waits for its chat, or for the message."""
    if not gc.isenabled():
        gc.freeze()  # modules and classes are here to stay: the collector need not look at them
        gc.enable()


def write_later(still_wanted, seconds=3.0):
    """The code file, by a thread of its own when the engine has been left alone for a moment."""
    import threading
    import time

    def run():
        time.sleep(seconds)
        if still_wanted():
            try:
                code_file.CURRENT.write()
            except Exception:  # noqa: BLE001 - the next engine starts as this one did
                import traceback
                traceback.print_exc(file=sys.stderr)
    threading.Thread(target=run, name="code-file", daemon=True).start()


def over():
    """The first turn is over: everything a start needs has been loaded."""
    global _over
    if _over:
        return
    _over = True
    code_file.CURRENT = code_file.CURRENT.released()
    write_later(lambda: True)


def vocabulary():
    """The tokenizer's table from the code file: reading its own file (agent_sim/core/vocabulary.py) anew takes a quarter of a second."""
    from agent_sim.core.vocabulary import table as shipped
    from tiktoken_ext import openai_public
    load = openai_public.load_tiktoken_bpe

    def loaded(address, expected_hash=None):
        table = code_file.CURRENT.vocabulary(expected_hash) if expected_hash else None
        if table is None:
            table = shipped(address, expected_hash=expected_hash)
            if expected_hash:
                code_file.CURRENT.found_words[expected_hash] = table
        return table
    openai_public.load_tiktoken_bpe = loaded
    return lambda: setattr(openai_public, "load_tiktoken_bpe", load)


_over = False
