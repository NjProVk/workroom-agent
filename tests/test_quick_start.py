"""What an engine loads before its first request and where the code comes from (sim_gui/engine/quick_start.py, code_file.py,
late_certificates.py). Modules, packages and files are counted, never seconds. Each check starts a Python of its own: what
is measured is a start."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap

import pytest

ROOT = Path(__file__).resolve().parents[1]
START = """
import sys
from sim_gui.engine import quick_start
quick_start.begin()
"""


def python(code, *path, folder=None, **environment):
    """What a Python of its own says after running the code: the value given to say()."""
    program = textwrap.dedent(code).replace("say(", "__import__('sys').__stdout__.write('@' + __import__('json').dumps(").replace(")#", ") + '\\n')")
    values = {**os.environ, "PYTHONPATH": os.pathsep.join([*map(str, path), str(ROOT)]), "PYTHONIOENCODING": "utf-8", **environment}
    values.pop("WORKROOM_CODE_FILES", None)
    if folder is not None:
        values["WORKROOM_CODE_FILES"] = str(folder)
    ran = subprocess.run([sys.executable, "-c", program], cwd=ROOT, env=values, capture_output=True, text=True, encoding="utf-8", timeout=180)
    said = [line[1:] for line in ran.stdout.splitlines() if line.startswith("@")]
    assert said, ran.stdout[-1000:] + ran.stderr[-3000:]
    return json.loads(said[-1])


# -- What is loaded ----------------------------------------------------------------------------------------------------

ENGINE = START + """
import ssl
read = []
load = ssl.SSLContext.load_verify_locations
ssl.SSLContext.load_verify_locations = lambda self, *args, **kwargs: (read.append(1), load(self, *args, **kwargs))[1]
opened = []
sys.addaudithook(lambda event, args: opened.append(str(args[0])) if event == "open" and str(args[0]).endswith(".pyc") else None)
from sim_gui.engine import worker
quick_start.libraries()
worker.preload()
quick_start.ready()
"""


def test_an_engine_loads_what_it_uses_and_reads_no_certificates():
    said = python(ENGINE + """
packages = {name.partition(".")[0] for name in sys.modules}
import gc
say([len(sys.modules), sorted(packages & {"aiohttp", "trio", "tornado", "opentelemetry", "websockets", "python_socks", "paramiko", "prompt_toolkit"}),
     sum(name.startswith("openai.types") for name in sys.modules), len(read), "sim_gui.engine.worker" in sys.modules and "agent_sim.embed" in sys.modules,
     gc.isenabled()])#
""")
    modules, extra, types, read, loaded, collecting = said
    assert loaded and extra == [] and read == 0 and collecting
    assert modules < 1650 and types < 120  # 2137 and 451 before


def test_the_next_engine_takes_its_code_from_one_file(tmp_path):
    code = ENGINE + """
wrote = code_file.CURRENT.write()
from pathlib import Path
say([len(opened), wrote, len(sys.modules)])#
"""
    code = code.replace("from sim_gui.engine import quick_start\n", "from sim_gui.engine import code_file, quick_start\n", 1)
    first = python(code, folder=tmp_path / "code")
    assert first[0] > 800 and first[1] is True
    assert [path.suffix for path in (tmp_path / "code").iterdir()] == [".bin"]
    second = python(code, folder=tmp_path / "code")
    assert second[0] < 40 and second[1] is False and abs(second[2] - first[2]) < 5


# -- Packages that only collect names ----------------------------------------------------------------------------------

@pytest.mark.parametrize("package", ["openai.types", "openai.types.chat", "openai.types.responses", "openai.types.shared", "langgraph_sdk", "langchain_openai"])
def test_a_collection_gives_what_the_package_itself_does(package):
    plain = f"""
import importlib, types
module = importlib.import_module({package!r})
names = sorted(name for name in dir(module) if not name.startswith("__") or name in ("__all__", "__version__"))
def told(name):
    value = getattr(module, name)
    return [name, value.__name__ if isinstance(value, types.ModuleType) else getattr(value, "__module__", ""), getattr(value, "__qualname__", ""), type(value).__name__]
"""
    ordinary = python(plain + "say([told(name) for name in names if not isinstance(getattr(module, name), types.ModuleType)])#")
    light = python(START + plain + """
from importlib import import_module
star = {}
exec("from " + module.__name__ + " import *", star)
try:
    module.no_such_name
    missing = "found"
except AttributeError as error:
    missing = str(error)
say([[told(name) for name in names if not isinstance(getattr(module, name), types.ModuleType)], sorted(set(star) - {"__builtins__"}), missing,
     type(module.__spec__.loader).__name__])#
""")
    assert light[0] == ordinary and light[3] == "Collection" and "no_such_name" in light[2]
    assert set(light[1]) >= {row[0] for row in ordinary if not row[0].startswith("_")} or "__all__" in [row[0] for row in ordinary]


def test_a_package_that_does_more_than_collect_is_run_as_it_is():
    from sim_gui.engine.quick_start import exported
    assert exported('"""Doc."""\nfrom __future__ import annotations\nfrom .a import B as B, c\n__version__ = "1"\n', "p") == (
        {"B": ("p.a", "B"), "c": ("p.a", "c"), "annotations": ("__future__", "annotations")}, {"__version__": "1"})
    for source in ("from .a import *", "from .a import B\nB.x = 1", "import os", "from .name import name", "from . import part", "X = call()",
                   "if True:\n    from .a import B", "from .a import B\nB = 1"):
        assert exported(source, "p") is None, source


def test_what_is_left_out_of_a_library_is_there_for_everyone_else(tmp_path):
    (tmp_path / "tornado.py").write_text("here = True\n", encoding="utf-8")
    for name in ("tenacity", "other"):
        (tmp_path / f"{name}.py").write_text("try:\n    import tornado\nexcept ImportError:\n    tornado = None\n", encoding="utf-8")
    assert python(START + "import tenacity, other; say([tenacity.tornado is None, other.tornado.here])#", tmp_path) == [True, True]
    (tmp_path / "langsmith").mkdir()
    (tmp_path / "langsmith" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "opentelemetry.py").write_text("", encoding="utf-8")
    (tmp_path / "langsmith" / "client.py").write_text("try:\n    import opentelemetry\n    there = True\nexcept ImportError:\n    there = False\n", encoding="utf-8")
    # A version of a library that has come to need such a part (openai 3.76) gets it, or no engine would start.
    (tmp_path / "needs").mkdir()
    (tmp_path / "needs" / "tenacity.py").write_text("import tornado\ndef later():\n    try:\n        import tornado as found\n    except ImportError:\n        found = None\n    return found\n", encoding="utf-8")
    (tmp_path / "needs" / "tornado.py").write_text("here = True\n", encoding="utf-8")
    assert python(START + "import tenacity; first = tenacity.tornado.here; sys.modules.pop('tornado'); say([first, tenacity.later() is None])#", tmp_path / "needs") == [True, True]
    clean = {name: "" for name in os.environ if name.startswith(("LANGSMITH_", "LANGCHAIN_", "OTEL_"))}
    assert clean or python(START + "import langsmith.client as c; say(c.there)#", tmp_path) is False
    assert python(START + "import langsmith.client as c; say(c.there)#", tmp_path, LANGSMITH_TRACING="true") is True  # traces are wanted


# -- The code file -----------------------------------------------------------------------------------------------------

@pytest.fixture
def library(tmp_path):
    """A small library, imported once by an engine that wrote its code file."""
    folder = tmp_path / "library"
    (folder / "pack").mkdir(parents=True)
    (folder / "pack" / "__init__.py").write_text("from pack.one import value\n", encoding="utf-8")
    (folder / "pack" / "one.py").write_text("value = 'first'\ndef told():\n    return value\n", encoding="utf-8")
    (folder / "pack" / "words.txt").write_text("words", encoding="utf-8")
    (folder / "alone.py").write_text("value = 'first'\n", encoding="utf-8")
    assert python(WRITE, folder, folder=tmp_path / "code") is True
    return folder


WRITE = START.replace("quick_start\n", "code_file, quick_start\n", 1) + """
code_file.WORTH_WRITING = 1
import pack, alone, sim_gui.engine.turn_support
say(code_file.CURRENT.write())#
"""
LOOK = START + """
opened = []
sys.addaudithook(lambda event, args: opened.append(str(args[0])) if event == "open" else None)
import pack.one, alone
"""


def looked(library, code="say([pack.value, alone.value, sum('library' in path for path in opened)])#", first=()):
    return python(LOOK + code, *first, library, folder=library.parent / "code")


def test_modules_of_the_code_file_are_the_ordinary_ones(library):
    assert looked(library) == ["first", "first", 0]
    code = """
import inspect, importlib.resources, importlib.util
spec = pack.one.__spec__
say([pack.one.__file__, pack.one.__cached__, spec.origin, spec.cached, spec.has_location, pack.__path__, pack.one.told.__code__.co_filename,
     inspect.getsource(pack.one.told), importlib.resources.files("pack").joinpath("words.txt").read_text(), pack.one.__package__,
     pack.__spec__.loader.is_package("pack"), importlib.util.find_spec("pack.one").origin])#
"""
    assert looked(library, code) == python("import pack.one\n" + code, library)


def test_a_changed_module_is_read_from_its_own_file(library):
    (library / "pack" / "one.py").write_text("value = 'other'\ndef told():\n    return value\n", encoding="utf-8")  # as long as before
    later = (library / "pack" / "one.py").stat().st_mtime + 5  # Python itself does not see a change within a second
    os.utime(library / "pack" / "one.py", (later, later))
    assert looked(library)[:2] == ["other", "first"]
    (library / "alone.py").unlink()
    (library / "alone").mkdir()
    (library / "alone" / "__init__.py").write_text("value = 'package'\n", encoding="utf-8")
    assert looked(library)[:2] == ["other", "package"]


def test_a_module_that_comes_first_now_is_the_one_imported(library, tmp_path):
    (tmp_path / "before").mkdir()
    assert looked(library, first=[tmp_path / "before"])[2] == 0
    (tmp_path / "before" / "alone.py").write_text("value = 'before'\n", encoding="utf-8")
    assert looked(library, first=[tmp_path / "before"])[:2] == ["first", "before"]
    (tmp_path / "before" / "pack").mkdir()
    (tmp_path / "before" / "pack" / "__init__.py").write_text("value = 'before'\n", encoding="utf-8")
    (tmp_path / "before" / "pack" / "one.py").write_text("", encoding="utf-8")
    assert looked(library, first=[tmp_path / "before"])[:2] == ["before", "before"]


def test_a_damaged_file_or_another_pythons_is_not_used(library, tmp_path):
    [path] = (tmp_path / "code").iterdir()
    whole = path.read_bytes()
    middle = len(whole) // 2
    for data in (b"", whole[:20], whole[:middle], whole[:-1], whole[:middle] + bytes(byte ^ 255 for byte in whole[middle:middle + 4]) + whole[middle + 4:], b"x" * 1000):
        path.write_bytes(data)
        assert looked(library)[:2] == ["first", "first"] and looked(library)[2] > 0
    # Sound, but written by a Python that says something else about itself.
    import hashlib
    from sim_gui.engine import code_file
    start = len(code_file.MARK) + code_file.DIGEST
    body = whole[start:].replace(sys.version.encode(), sys.version.encode()[::-1])
    path.write_bytes(code_file.MARK + hashlib.sha256(body).digest() + body)
    assert looked(library)[2] > 0
    path.write_bytes(whole)
    assert looked(library)[2] == 0


def test_after_an_update_only_the_libraries_that_stayed_the_same_come_from_the_file(library, tmp_path):
    """An update may give its files another time, or all of them one fixed time: neither says whether a file is the same."""
    look = textwrap.dedent(LOOK) + """
import sim_gui.engine.turn_support
say([pack.value, alone.value, *(sum(name in path for path in opened) for name in ("library", "turn_support"))])#
"""
    updated = "import sim_gui.version as v; v.VERSION += '-next'\n" + look
    assert python(look, library, folder=tmp_path / "code") == ["first", "first", 0, 0]
    value, other, theirs, own = python(updated, library, folder=tmp_path / "code")
    assert theirs > 0 and own > 0  # which version of the library this is, nothing says
    for path in (tmp_path / "code").iterdir():
        path.unlink()
    (library / "pack-1.0.dist-info").mkdir()
    assert python(WRITE, library, folder=tmp_path / "code") is True
    for path in library.rglob("*.py"):
        os.utime(path, (1_000_000_000, 1_000_000_000))
    value, other, theirs, own = python(updated, library, folder=tmp_path / "code")
    assert (value, other, theirs) == ("first", "first", 0) and own > 0
    (library / "pack-1.0.dist-info").rename(library / "pack-1.1.dist-info")
    (library / "alone.py").write_text("value = 'other'\n", encoding="utf-8")
    os.utime(library / "alone.py", (1_000_000_000, 1_000_000_000))
    assert python(updated, library, folder=tmp_path / "code")[:2] == ["first", "other"]


def test_a_file_that_cannot_be_written_leaves_nothing_behind(tmp_path, monkeypatch):
    from sim_gui.engine import code_file
    monkeypatch.setattr(code_file, "LARGEST", 20_000)
    folder = tmp_path / "code"
    one, two = code_file.CodeFile(), code_file.CodeFile()
    one.open(str(folder))
    two.open(str(folder))
    assert one.write() and two.write()  # two engines at once: each writes a whole file, the later one stays
    assert len(list(folder.iterdir())) == 1
    assert one.write() is False  # nothing new

    def refused(*_args):
        raise PermissionError
    three = code_file.CodeFile()
    three.path = str(folder / "other.bin")
    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", refused)
        assert three.write() is False
    (tmp_path / "file").write_text("", encoding="utf-8")
    three.path = str(tmp_path / "file" / "code.bin")  # a folder that cannot be made
    assert three.write() is False
    assert len(list(folder.iterdir())) == 1
    old = folder / "0.bin.1.tmp"
    old.write_bytes(b"half")
    os.utime(old, (1, 1))
    two.held = set()
    assert two.write() and not old.exists()


@pytest.mark.skipif(os.name == "nt", reason="the profile's folder is closed to others there")
def test_a_file_others_can_write_to_is_not_used(library, tmp_path):
    assert looked(library)[2] == 0
    (tmp_path / "code").chmod(0o777)
    assert looked(library)[2] > 0
    (tmp_path / "code").chmod(0o700)
    next((tmp_path / "code").iterdir()).chmod(0o666)
    assert looked(library)[2] > 0


def test_the_vocabulary_comes_with_the_engine_and_nobody_is_asked_for_it(tmp_path):
    empty = {name: str(tmp_path) for name in ("TEMP", "TMP", "TMPDIR")}  # as on a new computer, or after the folder was cleaned
    counted, summary, files, asked = python("""
import sys
asked = []
sys.addaudithook(lambda event, args: asked.append(str(args)) if event in ("socket.getaddrinfo", "socket.connect") else None)
from sim_gui.engine import worker
worker.load_vocabulary()
import tiktoken
from agent_sim.core import summarize
from agent_sim.tools import file_tools
say([tiktoken.get_encoding("cl100k_base").encode("hello world"), summarize.count_tokens("Привет, мир!"), file_tools.count_tokens("Привет, мир!"), asked])#
""", TIKTOKEN_CACHE_DIR="", **empty)
    assert counted == [15339, 1917] and summary == files == 7 and asked == []
    # The engine by itself, in a console, has it the same way.
    assert python("""
import sys
asked = []
sys.addaudithook(lambda event, args: asked.append(str(args)) if event in ("socket.getaddrinfo", "socket.connect") else None)
from agent_sim.tools import file_tools
say([file_tools.count_tokens("Привет, мир!"), asked])#
""", TIKTOKEN_CACHE_DIR="", **empty) == [7, []]


def test_the_vocabulary_counts_the_same_from_the_code_file(tmp_path):
    code = START.replace("quick_start\n", "code_file, quick_start\n", 1) + """
from sim_gui.engine import worker
code_file.WORTH_WRITING = 1
import tiktoken
from agent_sim.core import vocabulary
parsed = []
table = {**{bytes([index]): index for index in range(256)}, b"wor": 256, b"ld": 257}
vocabulary.table = lambda *args, **kwargs: (parsed.append(1), table)[1]
worker.load_vocabulary()
words = tiktoken.get_encoding("cl100k_base")
code_file.CURRENT.write()
say([words.encode("Привет, world! def f(x): return x  \\n\\n 12345"), words.n_vocab, len(parsed)])#
"""
    first, second = python(code, folder=tmp_path / "code"), python(code, folder=tmp_path / "code")
    assert first[:2] == second[:2] and (first[2], second[2]) == (1, 0)


# -- Certificates --------------------------------------------------------------------------------------------------------

def test_certificates_are_read_with_the_first_connection_and_still_decide(tmp_path):
    x509 = pytest.importorskip("cryptography.x509")
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    import datetime
    key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    made = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
            .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), False)
            .add_extension(x509.BasicConstraints(True, None), True).sign(key, hashes.SHA256()))
    (tmp_path / "own.pem").write_bytes(made.public_bytes(serialization.Encoding.PEM))
    (tmp_path / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    said = python(f"""
import socket, ssl, threading
from sim_gui.engine import late_certificates
plain = ssl.create_default_context(cafile={str(tmp_path / 'own.pem')!r})
late_certificates.install()
late_certificates.install()
server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
server.load_cert_chain({str(tmp_path / 'own.pem')!r}, {str(tmp_path / 'key.pem')!r})
def connect(context):
    one, two = socket.socketpair()
    def serve():
        try:
            server.wrap_socket(one, server_side=True).close()
        except OSError:
            one.close()
    threading.Thread(target=serve, daemon=True).start()
    try:
        with context.wrap_socket(two, server_hostname="localhost") as line:
            return line.version()
    except ssl.SSLError as error:
        return type(error).__name__
known, unknown = ssl.create_default_context(cafile={str(tmp_path / 'own.pem')!r}), ssl.create_default_context()
before = [type(known).__name__, isinstance(known, ssl.SSLContext), known.verify_mode == plain.verify_mode, known.check_hostname, known.options == plain.options, known.verify_flags == plain.verify_flags]
answers = []
threads = [threading.Thread(target=lambda: answers.append(connect(known))) for _ in range(4)]
[thread.start() for thread in threads]; [thread.join() for thread in threads]
stats = ssl.create_default_context(cafile={str(tmp_path / 'own.pem')!r}).cert_store_stats()
try:
    ssl.create_default_context(cafile="no such file")
    missing = "nothing"
except OSError as error:
    missing = type(error).__name__
say([before, answers, type(known) is ssl.SSLContext, connect(unknown), stats == plain.cert_store_stats(), missing])#
""")
    assert said == [["LateContext", True, True, True, True, True], ["TLSv1.3"] * 4, True, "SSLCertVerificationError", True, "FileNotFoundError"]


# -- The spare engine ----------------------------------------------------------------------------------------------------

def test_the_spare_engine_starts_as_soon_as_the_page_is_there(tmp_path, monkeypatch):
    from test_qt_bridge import bridge_with_chat
    from sim_gui import ready_engines
    _app, bridge, _session = bridge_with_chat(tmp_path)
    try:
        monkeypatch.setattr(bridge.ready, "start_spare", lambda: None)
        bridge.ready.activate()
        assert bridge.ready.timer.remainingTime() > 1000
        bridge.request(json.dumps({"id": "b", "method": "bootstrap", "args": {"incremental": True}}))
        assert bridge.ready.timer.isActive() and bridge.ready.timer.remainingTime() <= ready_engines.PAGE_DRAWN * 1.05  # a coarse timer
    finally:
        bridge.ready.active = False
        bridge.close()
