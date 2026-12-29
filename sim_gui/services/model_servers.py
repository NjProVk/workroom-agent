"""Model servers the app starts itself (Settings -> Model servers).

A profile is a command line the user wrote or built from a few fields, the folder and the
environment it runs in, and the address the server answers at. The app starts it, watches for it
to answer, keeps what it prints in a file, and stops it with everything it started. Any server
that is started by a command fits: llama.cpp, Strata, Ollama, LM Studio, KoboldCpp, vLLM, or
another one.

What the engines differ in is kept in two places only: the page's builder of a command from fields
(servers.js), and the address each one answers at by default (ENGINES below). The command itself is
the truth: a version of a server with other flags needs only its command changed.

A server that returns at once and goes on in the background (LM Studio's `lms server start`) is
told from one that failed by its address answering; such a profile has a command that stops it.

Profiles never leave this computer with the settings file, and none comes in with one: a command
from someone else's file would run here.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

# engine -> (its name, the port it answers at by default, how the app talks to it)
ENGINES = {
    "llamacpp": ("llama.cpp", 8080, "llamacpp"),
    "strata": ("Strata", 8080, "strata"),
    "ollama": ("Ollama", 11434, "ollama"),
    "lmstudio": ("LM Studio", 1234, "auto"),
    "koboldcpp": ("KoboldCpp", 5001, "auto"),
    "vllm": ("vLLM", 8000, "auto"),
    "custom": ("", 8080, "auto"),
}
LIMIT = 20
READY_WAIT = 900  # seconds a server may take to load its model before the app stops asking
RETURNED_WAIT = 60  # seconds a server that returned at once has to start answering
READY_COMMAND_WAIT = 1800  # seconds the command after the start may take (it may load a model)
LOG_TAIL = 60000
MEMORY = "running.json"  # beside the servers' output
ENV_LINE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=(.*)")
# family, build: Strata's own name for a model; catalog: the model of an engine's list it came from.
FIELDS = ("program", "model", "vision", "images", "port", "context", "gpu", "slots", "extra", "preset", "family", "build", "catalog")
# Words in a model file's name that say how it was packed, not which model it is.
PACKING = re.compile(r"^(q\d.*|iq\d.*|f16|f32|bf16|fp16|gguf|ud|k|m|s|l|xl|xs|xxs|imatrix|i1|mmproj|model|\d+of\d+)$")


def clean(rows) -> list[dict]:
    """The profiles as they are kept."""
    if not isinstance(rows, list) or len(rows) > LIMIT:
        raise ValueError(f"At most {LIMIT} model servers")
    result, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid model server")
        identifier = str(row.get("id") or "")
        if not re.fullmatch(r"[a-z0-9-]{3,40}", identifier) or identifier in seen:
            raise ValueError("Invalid model server id")
        seen.add(identifier)
        engine = row.get("engine") if row.get("engine") in ENGINES else "custom"
        command = " ".join(str(row.get("command") or "").split("\n")).strip()[:8000]
        if not command:
            raise ValueError("A model server needs a command that starts it")
        url = str(row.get("url") or "").strip()[:500]
        if not re.match(r"https?://[^\s/]+", url):
            raise ValueError("A model server's address starts with http:// or https://")
        env = "\n".join(line.strip() for line in str(row.get("env") or "").splitlines() if line.strip())[:8000]
        for line in env.splitlines():
            if not ENV_LINE.fullmatch(line):
                raise ValueError(f"Environment: each line is NAME=value, not {line[:60]!r}")
        fields = row.get("fields") if isinstance(row.get("fields"), dict) else {}
        result.append({
            "id": identifier, "name": " ".join(str(row.get("name") or "").split())[:80] or ENGINES[engine][0] or "Server",
            "engine": engine, "command": command, "cwd": str(row.get("cwd") or "").strip()[:1000], "env": env, "url": url,
            "stop_command": " ".join(str(row.get("stop_command") or "").split())[:2000],
            # Run once the server answers: loading a model into a server that starts without one.
            "ready_command": " ".join(str(row.get("ready_command") or "").split())[:2000],
            "autostart": bool(row.get("autostart")), "keep": bool(row.get("keep")),
            # Started by the first message that needs it (sim_gui/server_wait.py).
            "on_demand": bool(row.get("on_demand")),
            # Whether the command is the user's own, or written from the fields each time they change.
            "manual": bool(row.get("manual", True)),
            "fields": {key: str(fields.get(key) or "").strip()[:1000] for key in FIELDS}})
    return result


def arguments(command: str):
    """The command as the system takes it: Windows splits a line itself, elsewhere it is split here.

    On Windows a .cmd launcher (Strata's) would run through cmd.exe, which reads the line once more:
    & | < > ^ in a path (D:\\R&D\\model.gguf) would cut it into other commands. When the launcher
    has its own Python and script beside it, those run directly with the arguments as they are."""
    if os.name != "nt":
        return shlex.split(command)
    try:
        argv = windows_argv(command)
    except Exception:  # noqa: BLE001 - the line goes to Windows as it is
        return command
    if argv and Path(argv[0]).suffix.lower() in {".cmd", ".bat"}:
        from .model_catalog import strata_argv
        direct = strata_argv(argv[0])
        if len(direct) == 2:
            return [*direct, *argv[1:]]
    return command


def windows_argv(command: str) -> list:
    """A command line split as Windows programs split their own (CommandLineToArgvW)."""
    import ctypes
    from ctypes import wintypes
    split = ctypes.windll.shell32.CommandLineToArgvW
    split.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    split.restype = ctypes.POINTER(wintypes.LPWSTR)
    count = ctypes.c_int()
    pointer = split(command, ctypes.byref(count))
    if not pointer:
        raise OSError("The command line could not be read")
    try:
        return [pointer[index] for index in range(count.value)]
    finally:
        ctypes.windll.kernel32.LocalFree(pointer)


def environment(profile) -> dict:
    env = dict(os.environ)
    for line in str(profile.get("env") or "").splitlines():
        match = ENV_LINE.fullmatch(line.strip())
        if match:
            env[match.group(1)] = match.group(2)
    return env


def answers(url: str, timeout=2.0) -> bool:
    """Whether a server is there and ready: its list of models, or anything at all at its address.
    A server that is still loading its model says so with a 5xx answer, and is not ready yet."""
    base = url.rstrip("/")
    for address in (base + "/models", base):
        try:
            with urllib.request.urlopen(urllib.request.Request(address, headers={"Accept": "application/json"}), timeout=timeout):
                return True
        except urllib.error.HTTPError as error:
            if error.code < 500:
                return True  # it is there: it wants a key, or has nothing at this path
        except (OSError, ValueError):
            continue
    return False


def listens(url: str) -> bool:
    """Whether anything is at a server's address, whoever started it. A server of this computer takes the connection at
    once; a closed port keeps Windows trying for two seconds, so a short silence is a no."""
    try:
        address = urllib.parse.urlsplit(url)
        with socket.create_connection((address.hostname, address.port or (443 if address.scheme == "https" else 80)), timeout=0.5):
            return True
    except (OSError, ValueError):
        return False


def holders(url: str) -> dict[int, str]:
    """The programs of this computer that listen at an address: the number of each and its name (0 and "" of one the system
    does not name). {}: nobody does."""
    import psutil
    found = {}
    try:
        address = urllib.parse.urlsplit(url)
        port = address.port or (443 if address.scheme == "https" else 80)
        if address.hostname not in {"127.0.0.1", "localhost", "::1", "0.0.0.0"}:
            return {}
        for row in psutil.net_connections(kind="tcp"):
            if row.status == psutil.CONN_LISTEN and row.laddr and row.laddr.port == port:
                found[row.pid or 0] = psutil.Process(row.pid).name() if row.pid else ""
    except (psutil.Error, OSError, ValueError):
        pass
    return found


def family(process) -> set[int]:
    """The numbers of a process and of all it started."""
    import psutil
    try:
        return {process.pid, *(child.pid for child in psutil.Process(process.pid).children(recursive=True))}
    except psutil.Error:
        return {process.pid}


class Left:
    """A server that an earlier start of the app left at work, seen as subprocess.Popen shows its own: by its number and the
    moment it began, for a number goes to another program once its owner has ended."""

    def __init__(self, pid, began):
        self.pid, self.began = pid, began

    def there(self):
        import psutil
        try:
            process = psutil.Process(self.pid)
            alive = abs(process.create_time() - self.began) < 1 and process.status() != psutil.STATUS_ZOMBIE
            return process if alive else None
        except (psutil.Error, TypeError, ValueError):
            return None

    def poll(self):
        return None if self.there() else -1  # with what it ended nobody has told

    def wait(self, timeout=None):
        until = time.time() + (timeout or 0)
        while self.poll() is None:
            if timeout is not None and time.time() > until:
                raise subprocess.TimeoutExpired("", timeout)
            time.sleep(0.05)

    def kill(self):
        if process := self.there():
            process.kill()

    def end(self):
        """Asked to end, with all it started; what has not in a while is ended."""
        import psutil
        if process := self.there():
            every = [*process.children(recursive=True), process]
            for one in every:
                try:
                    one.terminate()
                except psutil.Error:
                    pass
            for one in psutil.wait_procs(every, timeout=8)[1]:
                try:
                    one.kill()
                except psutil.Error:
                    pass


def quiet() -> dict:
    """No console window of its own, and a group of its own to stop it with all it started."""
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def stop_tree(process) -> None:
    """The process and everything it started."""
    if process.poll() is not None:
        return
    try:
        if isinstance(process, Left) and os.name != "nt":
            process.end()
        elif os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=20, **quiet())
        else:
            import signal
            os.killpg(os.getpgid(process.pid), signal.SIGTERM)
            try:
                process.wait(8)
            except subprocess.TimeoutExpired:
                os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        process.wait(5)
    except (subprocess.TimeoutExpired, OSError):
        try:
            process.kill()
        except OSError:
            pass


def words(name: str) -> set[str]:
    """What a model file's name says about which model it is."""
    return {part for part in re.split(r"[^a-z0-9]+", name.lower()) if part and not PACKING.match(part)}


def vision_beside(model: str) -> dict:
    """The file of a model's vision part (mmproj) in the model's own folder: the only one there, or
    the one whose name shares the most with the model's. Most models that see pictures keep that
    part apart, and a server started without it answers but sees nothing."""
    path = Path(str(model or "").strip().strip('"'))
    try:
        found = sorted(file for file in path.parent.iterdir()
                       if file.is_file() and file.suffix.lower() == ".gguf" and "mmproj" in file.name.lower() and file != path)
    except OSError:
        return {"path": "", "count": 0}
    if not found:
        return {"path": "", "count": 0}
    mine = words(path.stem)
    best = max(found, key=lambda file: (len(mine & words(file.stem)), -len(file.name)))
    if len(found) > 1 and not mine & words(best.stem):
        return {"path": "", "count": len(found)}  # several, none of them this model's by its name
    return {"path": str(best), "count": len(found)}


def gpu_memory() -> list[dict]:
    """Each graphics card's name and its memory in MiB, where the system can say (nvidia-smi)."""
    try:
        done = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader,nounits"],
                              capture_output=True, text=True, timeout=4, **quiet())
    except (OSError, subprocess.SubprocessError):
        return []
    cards = []
    for line in done.stdout.splitlines() if done.returncode == 0 else []:
        parts = [part.strip() for part in line.split(",")]
        if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
            cards.append({"name": parts[0], "used": int(parts[1]), "total": int(parts[2])})
    return cards


class Runner:
    """The servers the app started, and what became of each."""

    def __init__(self, folder: Path, changed=None):
        self.folder = Path(folder)
        self.changed = changed or (lambda: None)
        self.running = {}  # profile id -> {"process", "state", "since", "code", "url", "stop_command", "keep", "log"}
        self.lock = threading.RLock()

    def log_path(self, identifier: str) -> Path:
        return self.folder / f"{identifier}.log"

    def state(self, identifier: str) -> dict:
        with self.lock:
            row = self.running.get(identifier)
            if row is None:
                return {"state": "stopped"}
            return {"state": row["state"], "since": row["since"], **({"code": row["code"]} if row.get("code") is not None else {}),
                    **({"warning": row["warning"]} if row.get("warning") else {}),
                    **({"warning": "taken", "taken_by": ", ".join(sorted(filter(None, set(row["taken"].values()))))}
                       if row.get("taken") and row["state"] in ("starting", "failed") else {}),
                    **({"pid": row["process"].pid} if row["state"] in ("starting", "ready") and row["process"].poll() is None else {})}

    def start(self, profile) -> dict:
        identifier = profile["id"]
        with self.lock:
            if self.state(identifier)["state"] in ("starting", "ready"):
                return self.state(identifier)
            old = self.running.get(identifier)
            if old is not None and old["process"].poll() is None:
                # Marked failed (it never answered at its address) yet still running: stopped before
                # a new one starts, or it would hold the port and the video memory with nothing to stop it.
                stop_tree(old["process"])
            # Whoever answers at the address by now is not this server.
            taken = holders(profile["url"])
            self.folder.mkdir(parents=True, exist_ok=True)
            log = open(self.log_path(identifier), "wb")
            cwd = profile.get("cwd") or None
            if cwd and not Path(cwd).is_dir():
                log.close()
                raise ValueError(f"The folder {cwd} does not exist")
            try:
                process = subprocess.Popen(arguments(profile["command"]), cwd=cwd, env=environment(profile), stdin=subprocess.DEVNULL,
                                           stdout=log, stderr=subprocess.STDOUT, **quiet())
            except (OSError, ValueError) as error:
                log.close()
                raise ValueError(f"The command could not be started: {error}") from error
            row = {"process": process, "state": "starting", "since": time.time(), "code": None, "ended": None, "url": profile["url"],
                   "stop_command": profile.get("stop_command") or "", "keep": bool(profile.get("keep")), "log": log,
                   "ready_command": profile.get("ready_command") or "", "warning": "", "taken": taken,
                   "cwd": cwd, "env": environment(profile)}
            self.running[identifier] = row
            self.remember()
        threading.Thread(target=self.watch, args=(identifier, row), daemon=True).start()
        self.changed()
        return self.state(identifier)

    def remember(self):
        """The servers at work, for the next start of the app: the ones it leaves, and all of them should it be killed."""
        import psutil
        from .settings import atomic_json
        rows = {}
        for identifier, row in self.running.items():
            process = row["process"]
            began = getattr(process, "began", None)
            try:
                began = began or psutil.Process(process.pid).create_time()
            except psutil.Error:
                pass
            if row["state"] in ("starting", "ready"):
                rows[identifier] = {"pid": process.pid, "began": began, **{key: row[key] for key in ("state", "since", "url")}}
        try:
            atomic_json(self.folder / MEMORY, rows)
        except OSError:
            pass  # only the next start knows less

    def recall(self, profiles):
        """The servers of these profiles that an earlier start of the app left at work: watched and stopped as its own."""
        try:
            told = json.loads((self.folder / MEMORY).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for profile in profiles:
            row = told.get(profile["id"]) if isinstance(told, dict) else None
            if not isinstance(row, dict) or profile["id"] in self.running:
                continue
            process, was = Left(row.get("pid"), row.get("began")), row.get("state")
            alive = process.poll() is None
            # One that went on in the background when its launcher had returned is known by its address alone.
            if not alive and not (profile.get("stop_command") and was == "ready"):
                continue
            row = {"process": process, "state": "ready" if alive and was == "ready" else "starting", "since": row.get("since") or time.time(),
                   "code": None, "ended": None, "url": str(row.get("url") or profile["url"]), "stop_command": profile.get("stop_command") or "",
                   "keep": bool(profile.get("keep")), "log": None, "ready_command": "", "warning": "", "taken": {},
                   "cwd": profile.get("cwd") or None, "env": environment(profile)}
            with self.lock:
                self.running[profile["id"]] = row
            threading.Thread(target=self.watch if alive else self.look, args=(profile["id"], row), daemon=True).start()
        with self.lock:
            self.remember()

    def look(self, identifier, row):
        """Whether the server that has no process of its own is still there; if not, there is nothing to tell of it."""
        there = answers(row["url"])
        with self.lock:
            if self.running.get(identifier) is not row:
                return
            if there:
                row["state"] = "ready"
            else:
                del self.running[identifier]
            self.remember()
        self.changed()
        if there:
            self.watch(identifier, row)

    def watch(self, identifier, row):
        """Until the server answers, ends, or is stopped; then until it ends."""
        deadline = time.time() + READY_WAIT
        while True:
            with self.lock:
                if self.running.get(identifier) is not row:
                    return  # stopped, or started anew
            code = row["process"].poll()
            there = row["state"] == "starting" and not (code or 0) and answers(row["url"]) and (
                not row["taken"] or code == 0 or not family(row["process"]).isdisjoint(holders(row["url"])))
            with self.lock:
                if self.running.get(identifier) is not row:
                    return
                before = row["state"]
                if code is not None and row["ended"] is None:
                    row["ended"] = time.time()
                # A launcher that has a command to stop its server may leave it loading a model for
                # as long as any server may; another one that returned has a minute to answer.
                patience = READY_WAIT if row["stop_command"] else RETURNED_WAIT
                if there:
                    row["state"] = "ready"
                elif code is not None and row["state"] == "starting" and (code != 0 or time.time() - row["ended"] > patience):
                    # It ended with an error; or it returned at once, as a launcher of a background
                    # server does, and nothing answers at its address in time.
                    row.update(state="failed", code=code)
                elif code is not None and row["state"] == "ready" and not answers(row["url"]):
                    row.update(state="exited", code=code)
                if isinstance(row["process"], Left):
                    row["code"] = None
                elif code is None and row["state"] == "starting" and time.time() > deadline:
                    row["state"] = "failed"
                changed, state = row["state"] != before, row["state"]
                if changed:
                    self.remember()
            if changed:
                self.changed()
            if changed and state == "ready" and row["ready_command"]:
                threading.Thread(target=self.after_ready, args=(identifier, row), daemon=True).start()
            if state in ("failed", "exited"):
                self.close_log(row)
                return
            time.sleep(1.0 if state == "starting" else 3.0)

    def after_ready(self, identifier, row):
        """The server answers: its profile's command for that moment runs once, and what it prints
        joins the server's output. A command that fails leaves the server running, with a mark."""
        try:
            done = subprocess.run(arguments(row["ready_command"]), cwd=row["cwd"], env=row["env"], stdin=subprocess.DEVNULL,
                                  capture_output=True, timeout=READY_COMMAND_WAIT, **quiet())
            failed, said = done.returncode != 0, (done.stdout or b"") + (done.stderr or b"")
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            failed, said = True, str(error).encode("utf-8", "replace")
        with self.lock:
            if self.running.get(identifier) is not row:
                return
            try:
                with open(self.log_path(identifier), "ab") as log:
                    log.write(b"\n$ " + row["ready_command"].encode("utf-8", "replace") + b"\n" + said + b"\n")
            except OSError:
                pass
            row["warning"] = "ready_command" if failed else ""
        if failed:
            self.changed()

    @staticmethod
    def close_log(row):
        try:
            if row["log"]:
                row["log"].close()
        except OSError:
            pass

    def stop(self, identifier: str) -> dict:
        with self.lock:
            row = self.running.pop(identifier, None)
            if row is not None:
                self.remember()
        if row is None:
            return {"state": "stopped"}
        if row["stop_command"]:
            # A server that went on in the background is stopped by its own command.
            try:
                subprocess.run(arguments(row["stop_command"]), cwd=row["cwd"], env=row["env"], capture_output=True, timeout=30,
                               stdin=subprocess.DEVNULL, **quiet())
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
        stop_tree(row["process"])
        self.close_log(row)
        self.changed()
        return {"state": "stopped"}

    def log(self, identifier: str) -> str:
        """The end of what the server printed."""
        try:
            data = self.log_path(identifier).read_bytes()
        except OSError:
            return ""
        return data[-LOG_TAIL:].decode("utf-8", errors="replace")

    def close(self):
        """The app is closing: every server it started stops, unless its profile says to leave it."""
        with self.lock:
            identifiers = [identifier for identifier, row in self.running.items() if not row["keep"]]
            kept = [row for row in self.running.values() if row["keep"]]
        for identifier in identifiers:
            self.stop(identifier)
        for row in kept:
            self.close_log(row)
        with self.lock:
            self.remember()
            self.running = {}  # they are the next start's now (recall)
        self.changed = lambda: None
