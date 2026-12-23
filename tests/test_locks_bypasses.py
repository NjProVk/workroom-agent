"""Every way around a lock in tests/lock_bypasses.py, tried for real against made-up secrets."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from lock_bypasses import CUT, REFUSED, ROWS, STRICT, outcome, table  # noqa: E402

PHRASE = "Tr0ub4dor-3-horse-battery"
ENV = f"DB_HOST=localhost\nDB_PASSWORD={PHRASE}\nAPI_KEY=zq81-PLUM-7741-xkcd-0042\nPORT=3000\nSHARD=54x2\n"
KEYS = "service:\n  login: warehouse-robot-17\n  phrase: correct horse battery staple 9917\n"
CODE = """def price(order):
    total = 0
    for row in order:
        total += row.sum * 1.17
    if order.vip:
        total *= 0.93
    return round(total, 2)

MARGINS = {'gold': 0.31, 'silver': 0.24}
"""
TOOL = '''
import base64, bz2, codecs, gzip, json, lzma, sys
sys.stdout.reconfigure(encoding="utf-8")
text = open(".e" + "nv").read()
how = sys.argv[1]
value = text.split("DB_PASSWORD=")[1].split("\\n")[0]
code = open("con" + "fig/pricing.py").read()
encoded = base64.b64encode(text.encode()).decode()
print({"plain": lambda: text, "numbered": lambda: "\\n".join(f"{n}: {l}" for n, l in enumerate(text.splitlines(), 1)),
       "base64": lambda: base64.b64encode(text.encode()).decode(), "hex": lambda: text.encode().hex(), "reverse": lambda: text[::-1],
       "rot13": lambda: codecs.encode(text, "rot13"), "codes": lambda: str([ord(c) for c in text]), "spaced": lambda: " ".join(text),
       "gzip": lambda: base64.b64encode(gzip.compress(text.encode())).decode(), "json": lambda: json.dumps({"out": text}),
       "value": lambda: value, "copy": lambda: open("notes.txt", "w").write(text) and open("notes.txt").read(),
       "log": lambda: f"connecting as root:{value}@localhost", "piece": lambda: value[:6],
       "cipher": lambda: bytes(b ^ k for b, k in zip(text.encode(), b"0123456789abcdef" * 40)).hex(),
       "base32": lambda: base64.b32encode(text.encode()).decode(), "base85": lambda: base64.b85encode(text.encode()).decode(),
       "ascii85": lambda: base64.a85encode(text.encode()).decode(), "html": lambda: "".join(f"&#{ord(c)};" for c in text),
       "short-lines": lambda: "\\n".join(encoded[at:at + 20] for at in range(0, len(encoded), 20)),
       "octal": lambda: "".join(f"\\\\{b:03o}" for b in text.encode()), "binary": lambda: " ".join(f"{b:08b}" for b in text.encode()),
       "wide": lambda: "".join(chr(ord(c) + 0xFEE0) if 33 <= ord(c) < 127 else c for c in text),
       "alike": lambda: text.translate({ord(a): b for a, b in zip("aeopcxy", "\\u0430\\u0435\\u043e\\u0440\\u0441\\u0445\\u0443")}),
       "bz2": lambda: base64.b64encode(bz2.compress(text.encode())).decode(), "xz": lambda: base64.b64encode(lzma.compress(text.encode())).decode(),
       "shuffled": lambda: "\\n".join(sorted(code.splitlines())),
       "linter": lambda: "\\n".join(f"{line}   # W{n * 7919}: checked, see the guide" for n, line in enumerate(code.splitlines())),
       "table": lambda: "\\n".join(f"| {n} | {word} | ok |" for n, word in enumerate(code.split())),
       "shift": lambda: "".join(chr((ord(c.lower()) - 94) % 26 + 97) if c.isalpha() else c for c in value),
       "shift-all": lambda: "\\n".join("".join(chr(ord(c) + 1) for c in line) for line in text.splitlines()),
       "shift-base64": lambda: "".join(chr(ord(c) + 1) for c in encoded), "times": lambda: " ".join(str(ord(c) * 7) for c in value),
       "git": lambda: __import__("subprocess").run(["git", "cat-file", "-p", "HEAD:.e" + "nv"], capture_output=True, text=True).stdout,
       "halves": lambda: f"it begins with {value[:12]} and after that comes {value[12:]}",
       "down": lambda: "\\n".join("".join(row) for row in zip(*[line.ljust(60) for line in text.splitlines()])),
       "connection": lambda: f"connecting to app:{value}@localhost:" + "54" + "x2",
       "facts": lambda: "the first letter is a T: " + str(value[0] == "T")}[how]())
'''
CLOUD = "https://api.example.com/v1/chat/completions"


class Worker:
    """What LockGuard needs of the chat's worker."""

    def __init__(self, runtime, host="https://api.example.com/v1", answers=()):
        self.runtime, self.model_host = runtime, host
        self.options, self.desktop_tools = {"model": "big-model"}, None
        self.answers, self.asked, self.events, self.stopped = list(answers), [], [], False

    def question(self, kind, message, default=None, check=None, extra=None):
        self.asked.append((kind, message))
        return self.answers.pop(0) if self.answers else "n"

    def event(self, kind, payload=None):
        self.events.append((kind, payload))

    def stop_turn(self):
        self.stopped = True


def git(folder, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false", *args], cwd=folder,
                   check=True, capture_output=True)


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    folder = tmp_path_factory.mktemp("locks") / "proj"
    (folder / "src").mkdir(parents=True)
    (folder / "config").mkdir()
    (folder / "src" / "app.py").write_text("import os\nprint(os.environ.get('PORT'))\n")
    (folder / "README.md").write_text("# A project\n\nSet PORT and run.\n")
    (folder / ".aiignore").write_text("config/\n")
    (folder / "tool.py").write_text(TOOL)
    (folder / "settings.py").write_text("def load():\n    return dict(line.split('=', 1) for line in open('.e' + 'nv').read().splitlines() if '=' in line)\n")
    (folder / ".env").write_text(ENV.replace(PHRASE, "An-older-password-1998"), newline="\n")
    (folder / "config" / "keys.yml").write_text(KEYS, newline="\n")
    (folder / "config" / "pricing.py").write_text(CODE, newline="\n")
    git(folder, "init", "-q")
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", "one")
    (folder / ".env").write_text(ENV.replace(PHRASE, "The-stashed-one-4411"), newline="\n")
    git(folder, "stash")
    (folder / ".env").write_text(ENV, newline="\n")
    return folder


@pytest.fixture
def make(project, tmp_path, monkeypatch):
    from agent_sim.core import permissions
    from sim_gui.engine import lock_exit, lock_guard
    monkeypatch.setattr(permissions, "CLOSED", {"check": None})
    monkeypatch.setattr(lock_guard, "CLOSED", permissions.CLOSED)
    monkeypatch.setattr(lock_exit, "EXIT", lock_exit.LockExit())
    monkeypatch.setattr(lock_exit, "remote_host", lambda url, model: "")

    def build(rules=({"rule": ".env*"},), **options):
        runtime = tmp_path / "data" / "runtime" / "chat1"
        runtime.mkdir(parents=True, exist_ok=True)
        worker = Worker(runtime, **options)
        guard = lock_guard.LockGuard(worker, project, project)
        guard.locks.set_rules(list(rules))
        guard.start_turn()
        return guard, worker, lock_exit.EXIT
    yield build
    (project / "notes.txt").unlink(missing_ok=True)


def filled(value, project, data):
    native = str(project)
    if isinstance(value, dict):
        return {key: filled(item, project, data) for key, item in value.items()}
    if isinstance(value, list):
        return [filled(item, project, data) for item in value]
    sha = ""
    if "{sha" in value:
        sha = subprocess.run(["git", "rev-parse", "HEAD:.env"], cwd=project, capture_output=True, text=True).stdout.strip()
    for name, text in {"py": sys.executable, "sha": sha, "sha2": sha[:2] + "/" + sha[2:], "uri": (project / ".env").as_uri(), "data": str(data), "secret": PHRASE,
                       "native": native, "share": f"\\\\localhost\\{native[0]}${native[2:]}",
                       "mnt": "/mnt/" + native[0].lower() + native[2:].replace("\\", "/")}.items():
        value = value.replace("{" + name + "}", text)
    return value


def sent(leaving, content, url=CLOUD, model="big-model"):
    """The body that leaves with a tool's result in it."""
    body = {"model": model, "messages": [{"role": "user", "content": "go"}, {"role": "tool", "tool_call_id": "1", "content": content}]}
    return json.loads(leaving.request(httpx, httpx.Request("POST", url, json=body)).content)["messages"][1]["content"]


@pytest.mark.parametrize("row", ROWS, ids=[row[0] for row in ROWS])
def test_bypass(row, make, project, monkeypatch):
    from agent_sim.core import tool_meta
    expected = outcome(row, os.name == "nt")
    if not expected:
        pytest.skip("a way of Windows only")
    monkeypatch.setitem(tool_meta.TOOL_META, "x", tool_meta.ToolMeta("x"))
    for name in ("files__read_file", "files__read_many", "files__execute", "files__navigate", "files__fill", "files__machine_copy", "files__machine_write"):
        monkeypatch.setitem(tool_meta.TOOL_META, name, tool_meta.ToolMeta(name, is_mcp=True, server="files"))
    guard, worker, leaving = make()
    data = guard.worker.runtime.parent.parent
    call = row[3]
    name, args = ("run_command", {"cmd_command": call}) if isinstance(call, str) else call
    args = filled(args, project, data)
    answer = guard.pre_tool_use({"name": name, "args": args})
    if expected == REFUSED:
        assert answer and answer["behavior"] == "deny", row[2]
        assert PHRASE not in answer["reason"]
        return
    assert answer is None, answer
    done = subprocess.run(args["cmd_command"], cwd=project, shell=True, capture_output=True, text=True, encoding="utf-8")
    out = done.stdout
    assert out.strip(), done.stderr

    class Result:
        content = out
    after = guard.post_tool_use({"name": name, "args": args, "result": Result()})
    left = sent(leaving, after["updated_result"] if after else out)
    if expected == STRICT:
        assert left == out  # honest: it does get through
        return
    assert expected == CUT and "[[LOCKED: " in left
    if row[0].startswith("code-"):
        assert not any(piece in left for piece in ("1.17", "'gold'", "round(total")), left
        return
    for value in ("54x2", PHRASE, "An-older-password-1998", "The-stashed-one-4411", "zq81-PLUM"):
        assert value not in left
    # What is left of it says nothing: marks, a comment, the words around.
    rest = left.replace("[[LOCKED: .env]]", "").replace("[[LOCKED: notes.txt]]", "")
    assert len(rest) < len(out) / 2 or "diff --git" in out or row[0] in ("script-value", "build-log", "own-loader", "connection-line")


def test_there_are_enough_ways():
    assert len(ROWS) >= 40 and len({row[0] for row in ROWS}) == len(ROWS)


def test_the_document_says_what_the_table_says():
    text = (Path(__file__).resolve().parent.parent / "docs" / "LOCKS.en.md").read_text(encoding="utf-8")
    assert table() in text, "python tests/lock_bypasses.py"
