"""Settings -> Model servers: profiles that start a model server on this computer. The app starts
the command, waits for the server to answer, keeps what it prints, and stops it with all it started."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.request

import psutil
import pytest

from sim_gui.services import model_servers, settings_transfer
from sim_gui.services.settings import DEFAULTS, Settings
from test_qt_bridge import bridge_with_chat, spin_until

PYTHON = f'"{sys.executable}"'


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def profile(identifier="srv-one", **values):
    return {"id": identifier, "name": "Test server", "engine": "custom", "command": f"{PYTHON} -V", "cwd": "", "env": "",
            "url": "http://127.0.0.1:9", "stop_command": "", "autostart": False, "keep": False, "fields": {}, **values}


def wait_state(runner, identifier, wanted, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        state = runner.state(identifier)
        if state["state"] in wanted:
            return state
        time.sleep(0.1)
    raise AssertionError(f"still {runner.state(identifier)}; output: {runner.log(identifier)[-800:]}")


def test_a_profile_is_kept_with_a_command_and_an_address():
    rows = model_servers.clean([{"id": "srv-one", "name": "  Big   model ", "engine": "llamacpp", "command": " llama-server\n -m a.gguf ",
                                 "url": "http://127.0.0.1:8080/v1", "env": " A=1 \n\nB=two words\n", "autostart": 1,
                                 "fields": {"model": " a.gguf ", "junk": "x"}},
                                {"id": "srv-two", "engine": "something", "command": "run", "url": "http://gpubox:9000"}])
    assert rows[0]["name"] == "Big model" and rows[0]["command"] == "llama-server  -m a.gguf" and rows[0]["env"] == "A=1\nB=two words"
    assert rows[0]["autostart"] is True and rows[0]["fields"]["model"] == "a.gguf" and "junk" not in rows[0]["fields"]
    assert rows[1]["engine"] == "custom" and rows[1]["name"] == "Server" and rows[1]["keep"] is False
    for bad, word in (([{"id": "x", "command": "run", "url": "http://a"}], "id"),
                      ([profile(command=" ")], "needs a command"), ([profile(url="localhost:8080")], "address"),
                      ([profile(env="NOT A LINE")], "NAME=value"), ([profile(), profile()], "id"), ("no", "At most")):
        with pytest.raises(ValueError, match=word):
            model_servers.clean(bad)


def test_a_server_is_started_watched_until_it_answers_and_stopped_with_its_output_kept(tmp_path):
    port, changes = free_port(), []
    runner = model_servers.Runner(tmp_path / "servers", lambda: changes.append(1))
    (tmp_path / "site").mkdir()
    try:
        assert runner.state("srv-one") == {"state": "stopped"}
        started = runner.start(profile(command=f"{PYTHON} -u -m http.server {port} --bind 127.0.0.1", cwd=str(tmp_path / "site"),
                                       url=f"http://127.0.0.1:{port}"))
        assert started["state"] == "starting" and started["pid"]
        assert runner.start(profile(command="never run twice", url=f"http://127.0.0.1:{port}"))["pid"] == started["pid"]
        ready = wait_state(runner, "srv-one", {"ready", "failed"})
        assert ready["state"] == "ready" and model_servers.answers(f"http://127.0.0.1:{port}")
        assert "GET /" in runner.log("srv-one")  # what it printed: the app's own knock at its door
        assert runner.stop("srv-one") == {"state": "stopped"}
        assert not model_servers.answers(f"http://127.0.0.1:{port}", timeout=1)
        assert runner.state("srv-one") == {"state": "stopped"} and len(changes) >= 3
    finally:
        runner.close()


def test_a_command_that_fails_says_so_with_its_code_and_its_words(tmp_path):
    runner = model_servers.Runner(tmp_path / "servers")
    try:
        runner.start(profile(command=f'{PYTHON} -c "import os, sys; print(os.environ[\'WORKROOM_TEST\'], os.getcwd()); sys.exit(3)"',
                             env="WORKROOM_TEST=from the profile", cwd=str(tmp_path), url=f"http://127.0.0.1:{free_port()}"))
        failed = wait_state(runner, "srv-one", {"failed", "ready"})
        assert failed["state"] == "failed" and failed["code"] == 3
        printed = runner.log("srv-one")
        assert "from the profile" in printed and tmp_path.name in printed
        with pytest.raises(ValueError, match="does not exist"):
            runner.start(profile("srv-two", cwd=str(tmp_path / "missing")))
        with pytest.raises(ValueError, match="could not be started"):
            runner.start(profile("srv-three", command="no-such-program-anywhere --port 1"))
    finally:
        runner.close()


def test_a_server_that_returns_at_once_and_goes_on_elsewhere_is_ready_and_stopped_by_its_own_command(tmp_path):
    class Quiet(BaseHTTPRequestHandler):
        def log_message(self, *_values):
            pass

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")
    background = ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
    threading.Thread(target=background.serve_forever, daemon=True).start()
    runner = model_servers.Runner(tmp_path / "servers")
    marker = tmp_path / "stopped.txt"
    try:
        url = f"http://127.0.0.1:{background.server_port}/v1"
        runner.start(profile(command=f'{PYTHON} -c "print(\'started in the background\')"', url=url,
                             stop_command=f'{PYTHON} -c "open(r\'{marker}\', \'w\').write(\'stop\')"'))
        assert wait_state(runner, "srv-one", {"ready", "failed"})["state"] == "ready"
        time.sleep(1.5)
        assert runner.state("srv-one")["state"] == "ready"  # its launcher ended long ago; the address answers
        runner.stop("srv-one")
        assert marker.read_text() == "stop"
    finally:
        runner.close()
        background.shutdown()


def test_a_command_runs_once_the_server_answers_and_its_failure_is_marked(tmp_path):
    class Quiet(BaseHTTPRequestHandler):
        def log_message(self, *_values):
            pass

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")
    port, answering = free_port(), []
    runner = model_servers.Runner(tmp_path / "servers")
    url = f"http://127.0.0.1:{port}/v1"

    def begin(**values):
        """The server and, a moment after it, what answers for it at the address."""
        runner.start(profile(command=serve, url=url, **values))
        answering.append(ThreadingHTTPServer(("127.0.0.1", port), Quiet))
        threading.Thread(target=answering[-1].serve_forever, daemon=True).start()

    def over():
        while answering:
            server = answering.pop()
            server.shutdown()
            server.server_close()
    serve = f'{PYTHON} -c "import time; print(\'serving\', flush=True); time.sleep(60)"'

    def settled(identifier, word):
        deadline = time.time() + 30
        while time.time() < deadline and word not in runner.log(identifier):
            time.sleep(0.1)
        return runner.log(identifier)
    try:
        # Loading a model into a server that starts without one: the command's words join the output.
        begin(ready_command=f'{PYTHON} -c "print(\'model loaded\')"')
        assert wait_state(runner, "srv-one", {"ready", "failed"})["state"] == "ready"
        assert "model loaded" in settled("srv-one", "model loaded") and "serving" in runner.log("srv-one")
        assert "warning" not in runner.state("srv-one")
        # A command that fails leaves the server running, with a mark on it.
        over()
        begin(identifier="srv-two", ready_command=f'{PYTHON} -c "import sys; print(\'no such model\'); sys.exit(3)"')
        assert wait_state(runner, "srv-two", {"ready", "failed"})["state"] == "ready"
        assert "no such model" in settled("srv-two", "no such model")
        deadline = time.time() + 10
        while time.time() < deadline and "warning" not in runner.state("srv-two"):
            time.sleep(0.1)
        assert runner.state("srv-two") | {"since": 0, "pid": 0} == {"state": "ready", "warning": "ready_command", "since": 0, "pid": 0}
    finally:
        runner.close()
        over()


def test_the_vision_file_of_a_model_is_found_beside_it(tmp_path):
    for name in ("Qwen3-VL-8B-Instruct-Q4_K_M.gguf", "mmproj-Qwen3-VL-8B-Instruct-F16.gguf", "gemma-3-4b-it-Q4_K_M.gguf",
                 "mmproj-gemma-3-4b-it-Q4_K_M.gguf", "plain-coder-Q5_K_M.gguf", "notes.txt"):
        (tmp_path / name).write_bytes(b"x")
    # Among several, the one that is this model's by its name.
    assert model_servers.vision_beside(str(tmp_path / "Qwen3-VL-8B-Instruct-Q4_K_M.gguf"))["path"].endswith("mmproj-Qwen3-VL-8B-Instruct-F16.gguf")
    assert model_servers.vision_beside(f'"{tmp_path / "gemma-3-4b-it-Q4_K_M.gguf"}"')["path"].endswith("mmproj-gemma-3-4b-it-Q4_K_M.gguf")
    # None of them is this model's: nothing is guessed.
    assert model_servers.vision_beside(str(tmp_path / "plain-coder-Q5_K_M.gguf")) == {"path": "", "count": 2}
    # The only one in the folder is taken whatever it is called.
    alone = tmp_path / "alone"
    alone.mkdir()
    (alone / "model.gguf").write_bytes(b"x")
    (alone / "mmproj-model-f16.gguf").write_bytes(b"x")
    assert model_servers.vision_beside(str(alone / "model.gguf"))["path"].endswith("mmproj-model-f16.gguf")
    assert model_servers.vision_beside(str(tmp_path / "gone" / "model.gguf")) == {"path": "", "count": 0}
    assert model_servers.vision_beside("") == {"path": "", "count": 0}
    # What the editor keeps: the vision file, the preset, and whose the command is.
    kept = model_servers.clean([profile(fields={"vision": " mm.gguf ", "preset": "agent", "images": "cpu"}, manual=False,
                                        ready_command=" lms  load x ")])[0]
    assert kept["fields"]["vision"] == "mm.gguf" and kept["fields"]["preset"] == "agent" and kept["fields"]["images"] == "cpu"
    assert kept["manual"] is False and kept["ready_command"] == "lms load x"
    assert model_servers.clean([profile()])[0]["manual"] is True  # a profile kept before the presets came


def test_closing_the_app_stops_what_it_started_unless_told_to_leave_it(tmp_path):
    first, second = free_port(), free_port()
    runner = model_servers.Runner(tmp_path / "servers")
    kept = None
    try:
        runner.start(profile("srv-stop", command=f"{PYTHON} -m http.server {first} --bind 127.0.0.1", url=f"http://127.0.0.1:{first}"))
        runner.start(profile("srv-keep", command=f"{PYTHON} -m http.server {second} --bind 127.0.0.1", url=f"http://127.0.0.1:{second}",
                             keep=True))
        wait_state(runner, "srv-stop", {"ready"})
        wait_state(runner, "srv-keep", {"ready"})
        kept = runner.running["srv-keep"]["process"]
        runner.close()
        assert not model_servers.answers(f"http://127.0.0.1:{first}", timeout=1)
        assert model_servers.answers(f"http://127.0.0.1:{second}") and kept.poll() is None
    finally:
        if kept is not None:
            model_servers.stop_tree(kept)


# A model's server that takes its port alone and says which model it has.
ALONE = """import http.server, sys
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self): self.send_response(200); self.end_headers(); self.wfile.write(sys.argv[2].encode())
class S(http.server.ThreadingHTTPServer): allow_reuse_address = sys.platform != 'win32'
S(('127.0.0.1', int(sys.argv[1])), H).serve_forever()
"""


@pytest.fixture
def alone(tmp_path):
    """profile(word, port): a server of that kind; whatever is left of them ends with the check."""
    script, runners = tmp_path / "alone.py", []
    script.write_text(ALONE, encoding="utf-8")

    def made(port, word="first", **values):
        return profile(command=f'{PYTHON} "{script}" {port} {word}', url=f"http://127.0.0.1:{port}", **values)

    def runner():
        runners.append(model_servers.Runner(tmp_path / "servers"))
        return runners[-1]
    yield made, runner
    for one in runners:
        one.running = {}
    for process in psutil.process_iter():
        try:
            if str(script) in process.cmdline():
                process.kill()
        except (psutil.Error, OSError):  # one of the system's that says nothing of itself
            continue


def said(port):
    return urllib.request.urlopen(f"http://127.0.0.1:{port}", timeout=3).read().decode()


@pytest.mark.parametrize("closed", [True, False])
def test_a_server_left_to_work_is_known_when_the_app_starts_again(alone, closed):
    """The card said "stopped" of a server that answered and held the video memory, and the app had no Stop for it. The same
    of one an app that was killed left behind (closed: False)."""
    made, app = alone
    port = free_port()
    row = made(port, keep=closed)
    first = app()
    first.start(row)
    pid = wait_state(first, "srv-one", {"ready"})["pid"]
    since = first.state("srv-one")["since"]
    if closed:
        first.close()
    second = app()
    assert second.state("srv-one") == {"state": "stopped"}
    second.recall([profile("srv-two"), row])
    assert wait_state(second, "srv-one", {"ready"}) == {"state": "ready", "since": since, "pid": pid}
    assert second.state("srv-two")["state"] == "stopped"
    assert second.start(row)["pid"] == pid  # there is one already
    second.stop("srv-one")
    assert not model_servers.answers(row["url"], timeout=1)
    third = app()
    third.recall([row])
    assert third.state("srv-one") == {"state": "stopped"} and not third.running


def test_a_server_that_ended_meanwhile_and_another_program_with_its_number_are_not_taken_for_it(alone):
    made, app = alone
    row = made(free_port(), keep=True)
    first = app()
    first.start(row)
    wait_state(first, "srv-one", {"ready"})
    process = first.running["srv-one"]["process"]
    first.close()
    model_servers.stop_tree(process)
    file = first.folder / "running.json"
    told = json.loads(file.read_text(encoding="utf-8"))
    second = app()
    second.recall([row])
    assert not second.running
    # Its number belongs to another program by now: this check's own.
    told["srv-one"]["pid"] = os.getpid()
    file.write_text(json.dumps(told), encoding="utf-8")
    third = app()
    third.recall([row])
    assert not third.running
    for broken in ("", "[]", '{"srv-one": 5}', '{"srv-one": {"pid": "x"}}'):
        file.write_text(broken, encoding="utf-8")
        third.recall([row])
        assert not third.running


def test_a_server_seen_again_that_ends_says_so(alone):
    made, app = alone
    row = made(free_port(), keep=True)
    first = app()
    first.start(row)
    wait_state(first, "srv-one", {"ready"})
    process = first.running["srv-one"]["process"]
    first.close()
    second = app()
    second.recall([row])
    wait_state(second, "srv-one", {"ready"})
    model_servers.stop_tree(process)
    assert "code" not in wait_state(second, "srv-one", {"exited"})  # nobody has told with which


def test_another_programs_answer_is_not_the_servers_own(alone):
    """A second server, for another model, fell at once: the port was taken. The card said "ready", and the chats went on
    talking to the old one."""
    made, app = alone
    port = free_port()
    stranger, runner = app(), app()
    stranger.folder = stranger.folder / "elsewhere"
    stranger.start(made(port, "old"))
    wait_state(stranger, "srv-one", {"ready"})
    told = runner.start(made(port, "new"))
    assert told["warning"] == "taken" and "python" in told["taken_by"].lower()
    state = wait_state(runner, "srv-one", {"ready", "failed"})
    assert state["state"] == "failed" and state["code"] and state["warning"] == "taken" and said(port) == "old"
    # While one that is still loading its model, for minutes, is not ready either.
    runner.start(profile(command=f'{PYTHON} -c "import time; time.sleep(60)"', url=f"http://127.0.0.1:{port}"))
    time.sleep(2.5)
    assert runner.state("srv-one")["state"] == "starting" and runner.state("srv-one")["warning"] == "taken"
    # And once the other one has gone, the server that takes its place is its own.
    stranger.stop("srv-one")
    runner.stop("srv-one")
    runner.start(made(port, "new"))
    assert "warning" not in wait_state(runner, "srv-one", {"ready"}) and said(port) == "new"


def test_the_app_starts_with_the_servers_it_left(tmp_path, alone):
    from PySide6.QtCore import QCoreApplication
    from sim_gui.bridge import Bridge
    QCoreApplication.instance() or QCoreApplication([])
    made, app = alone
    row = made(free_port(), keep=True, autostart=True)
    settings = Settings(tmp_path / "data")
    settings.values["model_servers"] = model_servers.clean([row])
    settings.keep()
    first = app()
    first.folder = tmp_path / "data" / "servers"
    first.start(row)
    pid = wait_state(first, "srv-one", {"ready"})["pid"]
    first.close()
    bridge = Bridge(Settings(tmp_path / "data"))
    try:
        assert [(one["state"], one.get("pid")) for one in bridge.servers_view(False)["servers"]] == [("ready", pid)]
        bridge.servers.stop("srv-one")
        assert not model_servers.answers(row["url"], timeout=1)
    finally:
        bridge.close()


def test_graphics_memory_is_read_where_the_system_can_say(monkeypatch):
    def run(command, **_values):
        assert command[0] == "nvidia-smi"
        return subprocess.CompletedProcess(command, 0, "NVIDIA GeForce RTX 4090, 18342, 24564\nbroken line\n", "")
    monkeypatch.setattr(subprocess, "run", run)
    assert model_servers.gpu_memory() == [{"name": "NVIDIA GeForce RTX 4090", "used": 18342, "total": 24564}]

    def missing(*_values, **_more):
        raise FileNotFoundError("nvidia-smi")
    monkeypatch.setattr(subprocess, "run", missing)
    assert model_servers.gpu_memory() == []


def test_profiles_are_kept_by_their_own_requests_and_never_travel_in_a_settings_file(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    responses = []
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    port = free_port()
    try:
        bridge.request(json.dumps({"id": "s", "method": "server_save", "args": {"profile": {
            "name": "Local", "engine": "llamacpp", "command": f"{PYTHON} -m http.server {port} --bind 127.0.0.1",
            "url": f"http://127.0.0.1:{port}/v1", "fields": {"port": str(port)}}}}))
        saved = responses[-1]["result"]
        identifier = saved["id"]
        assert saved["servers"][0]["state"] == "stopped" and saved["servers"][0]["engine_name"] == "llama.cpp"
        assert Settings(bridge.settings.directory).values["model_servers"][0]["id"] == identifier  # on disk at once
        # The Settings window's Save never sends them, and a settings file never carries them.
        bridge.settings.save({"model_servers": []})
        assert len(bridge.settings.values["model_servers"]) == 1
        assert "model_servers" not in settings_transfer.export(bridge.settings.values, DEFAULTS, "1.0")["settings"]
        updates, _schemes = settings_transfer.read({"format": settings_transfer.FORMAT, "version": 1, "settings": {
            "model_servers": [profile(command="evil")], "font_size": 15}}, DEFAULTS)
        assert "model_servers" not in updates and updates["font_size"] == 15
        # Started and stopped from the page; "use for chats" points the chats at it.
        bridge.request(json.dumps({"id": "a", "method": "server_start", "args": {"id": identifier}}))
        assert responses[-1]["result"]["servers"][0]["state"] == "starting"
        wait_state(bridge.servers, identifier, {"ready"})
        bridge.request(json.dumps({"id": "u", "method": "server_use", "args": {"id": identifier}}))
        assert bridge.settings.values["ollama_host"] == f"http://127.0.0.1:{port}/v1" and bridge.settings.values["api_provider"] == "llamacpp"
        bridge.request(json.dumps({"id": "l", "method": "server_log", "args": {"id": identifier}}))
        assert "text" in responses[-1]["result"]
        bridge.request(json.dumps({"id": "d", "method": "server_delete", "args": {"id": identifier}}))
        assert responses[-1]["result"]["servers"] == []
        spin_until(app, lambda: not model_servers.answers(f"http://127.0.0.1:{port}", timeout=1))
        assert bridge.servers.state(identifier) == {"state": "stopped"}
        bridge.request(json.dumps({"id": "x", "method": "server_start", "args": {"id": "gone"}}))
        assert "No such model server" in responses[-1]["error"]
    finally:
        bridge.close()


def test_a_deleted_server_is_stopped_aside(tmp_path):
    """Its own stop command may take half a minute, and the whole window stood still for as long."""
    app, bridge, _session = bridge_with_chat(tmp_path)
    responses, marker, port = [], tmp_path / "stopped.txt", free_port()
    bridge.response.connect(lambda raw: responses.append(json.loads(raw)))
    slow = tmp_path / "stop.py"
    slow.write_text(f"import time\ntime.sleep(3)\nopen(r'{marker}', 'w').write('stop')\n", encoding="utf-8")
    try:
        row = model_servers.clean([profile("srv-slow", command=f"{PYTHON} -m http.server {port} --bind 127.0.0.1",
                                           url=f"http://127.0.0.1:{port}", stop_command=f'{PYTHON} "{slow}"')])[0]
        bridge.settings.values["model_servers"] = [row]
        bridge.servers.start(row)
        wait_state(bridge.servers, "srv-slow", {"ready"})
        began = time.monotonic()
        bridge.request(json.dumps({"id": "d", "method": "server_delete", "args": {"id": "srv-slow"}}))
        assert time.monotonic() - began < 1.5 and responses[-1]["id"] == "d" and responses[-1]["result"]["servers"] == []
        assert not marker.exists()
        spin_until(app, lambda: marker.exists() and not model_servers.answers(f"http://127.0.0.1:{port}", timeout=1))
    finally:
        bridge.close()


def test_a_server_marked_so_starts_with_the_app(tmp_path):
    from PySide6.QtCore import QCoreApplication
    from sim_gui.bridge import Bridge
    QCoreApplication.instance() or QCoreApplication([])
    port = free_port()
    settings = Settings(tmp_path / "data")
    settings.values["model_servers"] = model_servers.clean([
        profile("srv-auto", command=f"{PYTHON} -m http.server {port} --bind 127.0.0.1", url=f"http://127.0.0.1:{port}", autostart=True),
        profile("srv-manual", url=f"http://127.0.0.1:{free_port()}")])
    settings.keep()
    bridge = Bridge(Settings(tmp_path / "data"))
    try:
        assert bridge.servers.state("srv-auto")["state"] in {"starting", "ready"}
        assert bridge.servers.state("srv-manual") == {"state": "stopped"}
        wait_state(bridge.servers, "srv-auto", {"ready"})
    finally:
        bridge.close()
    assert not model_servers.answers(f"http://127.0.0.1:{port}", timeout=1)  # closed with the app


# -- The page ----------------------------------------------------------------------------------

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page, preload  # noqa: F401,E402 (fixture)


def test_each_engine_gets_the_command_its_own_flags_make(page):  # noqa: F811
    built = page.evaluate("""() => {
      const fields = { program: 'C:\\\\Program Files\\\\llama\\\\llama-server.exe', model: 'D:\\\\models\\\\big model.gguf', port: '8090',
        context: '32768', gpu: '99', slots: '2', extra: '--jinja', vision: 'D:\\\\models\\\\mm proj.gguf', images: 'cpu' };
      return Object.fromEntries(Object.keys(ModelServers.ENGINES).map((engine) => [engine, ModelServers.build(engine, fields)]));
    }""")
    # llama.cpp divides its context between the slots, so it is given the context of one chat times the slots.
    assert built["llamacpp"]["command"] == ('"C:\\Program Files\\llama\\llama-server.exe" -m "D:\\models\\big model.gguf" '
                                            '--mmproj "D:\\models\\mm proj.gguf" --host 127.0.0.1 --port 8090 -c 65536 -ngl 99 -np 2 --jinja')
    assert built["llamacpp"]["url"] == "http://127.0.0.1:8090/v1" and built["llamacpp"]["env"] == ""
    assert built["ollama"]["command"].endswith(" serve")
    assert built["ollama"]["env"].split("\n") == ["OLLAMA_HOST=127.0.0.1:8090", "OLLAMA_CONTEXT_LENGTH=32768", "OLLAMA_NUM_PARALLEL=2"]
    # A server that starts without a model loads it once it answers.
    assert built["ollama"]["ready_command"].endswith(' run "D:\\models\\big model.gguf" ""')
    assert built["lmstudio"]["command"].endswith(" server start --port 8090") and built["lmstudio"]["stop_command"].endswith(" server stop")
    assert built["lmstudio"]["ready_command"].endswith(' load "D:\\models\\big model.gguf" --context-length 32768 --gpu 99')
    assert " --model " in built["koboldcpp"]["command"] and "--contextsize 32768 --gpulayers 99" in built["koboldcpp"]["command"]
    assert ' --mmproj "D:\\models\\mm proj.gguf" --host 127.0.0.1 --port 8090 ' in built["koboldcpp"]["command"]
    assert " serve " in built["vllm"]["command"] and "--max-model-len 32768" in built["vllm"]["command"]
    # Strata's launcher starts the server in the background and returns; the same program stops it.
    assert built["strata"]["command"] == ('"C:\\Program Files\\llama\\llama-server.exe" launch --model-path "D:\\models\\big model.gguf" '
                                          '--context 32768 --port 8090 --parallel 2 --vision cpu --jinja --yes --no-tui')
    assert built["strata"]["stop_command"].endswith(" launch --stop")
    # An engine the app does not know the flags of: the command is written by hand.
    assert built["custom"]["command"] == ""
    # Left empty, the fields give the engine's usual program and port, and nothing for what was not asked.
    bare = page.evaluate("() => ModelServers.build('llamacpp', { model: 'a.gguf' })")
    assert bare == {"command": "llama-server -m a.gguf --host 127.0.0.1 --port 8080", "env": "", "stop_command": "",
                    "ready_command": "", "url": "http://127.0.0.1:8080/v1"}
    # A preset's environment joins the user's own lines; a name the builder no longer writes goes.
    merged = page.evaluate("""() => {
      const low = ModelServers.build('ollama', { preset: 'lowvram', context: '8192' });
      const first = ModelServers.mergeEnv('CUDA_VISIBLE_DEVICES=0', low.env);
      return [first, ModelServers.mergeEnv(first, ModelServers.build('ollama', { preset: 'agent' }).env)];
    }""")
    assert merged[0].split("\n") == ["CUDA_VISIBLE_DEVICES=0", "OLLAMA_HOST=127.0.0.1:11434", "OLLAMA_CONTEXT_LENGTH=8192",
                                     "OLLAMA_FLASH_ATTENTION=1", "OLLAMA_KV_CACHE_TYPE=q8_0"]
    assert merged[1].split("\n") == ["CUDA_VISIBLE_DEVICES=0", "OLLAMA_HOST=127.0.0.1:11434"]


def test_a_server_is_made_started_looked_at_and_used_from_its_page(page):  # noqa: F811
    page.evaluate("window.__fixture.gpu = [{ name: 'RTX 4090', used: 18432, total: 24576 }]")
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="servers"]').click()
    expect(page.locator('#settings-main h3')).to_have_text('Серверы моделей')
    expect(page.locator('[data-server-gpu]')).to_have_text('Видеопамять: RTX 4090: 18.0 / 24.0 GB')
    page.locator('[data-action="server-new"]').click()
    # A new profile comes with a preset chosen and its command already written from the fields.
    expect(page.locator('[data-preset="agent"]')).to_have_class(re.compile(r"\bactive\b"))
    expect(page.locator('[data-server-command]')).to_have_text('llama-server --host 127.0.0.1 --port 8080 -np 1 --jinja')
    page.locator('#server-name').fill('Coder 32k')
    # Another engine: its own fields, its own presets and its usual address.
    page.locator('#server-engine').select_option('ollama')
    expect(page.locator('[data-server-field="vision"]')).to_have_count(0)
    expect(page.locator('[data-preset="cpu"]')).to_have_count(0)
    expect(page.locator('#server-preview')).to_contain_text('http://127.0.0.1:11434/v1')
    expect(page.locator('#server-preview')).to_contain_text('OLLAMA_HOST=127.0.0.1:11434')
    page.locator('#server-engine').select_option('llamacpp')
    expect(page.locator('#server-name')).to_have_value('Coder 32k')  # what was typed stays
    page.locator('[data-action="server-browse"][data-kind="program"]').click()
    expect(page.locator('[data-server-field="program"]')).to_have_value('C:\\Program Files\\llama\\llama-server.exe')
    # A model picked: the file of its vision part beside it is found and put in.
    page.locator('[data-action="server-browse"][data-kind="model"]').click()
    expect(page.locator('[data-server-field="model"]')).to_have_value('D:\\models\\Qwen3-VL-8B-Q4_K_M.gguf')
    expect(page.locator('[data-server-field="vision"]')).to_have_value('D:\\models\\mmproj-Qwen3-VL-8B-F16.gguf')
    # The context by a size's button; the command under the fields follows what is typed.
    page.locator('[data-action="server-context"][data-value="32768"]').click()
    expect(page.locator('[data-server-field="context"]')).to_have_value('32768')
    page.locator('[data-server-field="port"]').fill('8090')
    expect(page.locator('[data-server-command]')).to_have_text(
        '"C:\\Program Files\\llama\\llama-server.exe" -m D:\\models\\Qwen3-VL-8B-Q4_K_M.gguf --mmproj D:\\models\\mmproj-Qwen3-VL-8B-F16.gguf '
        '--host 127.0.0.1 --port 8090 -c 32768 -np 1 --jinja')
    # Four slots: each gets the context that was set, so the server is given four times it.
    page.locator('[data-preset="parallel"]').click()
    expect(page.locator('[data-server-command]')).to_contain_text('-c 131072 -np 4')
    page.locator('[data-preset="lowvram"]').click()
    expect(page.locator('[data-server-command]')).to_contain_text('--port 8090 -c 32768 -np 1 --jinja -ctk q8_0 -ctv q8_0')
    page.locator('.server-more summary').click()
    page.locator('#server-autostart').check()
    page.locator('[data-action="server-done"]').click()
    card = page.locator('.server-card')
    expect(card).to_have_count(1)
    expect(card).to_contain_text('Coder 32k')
    expect(card).to_contain_text('http://127.0.0.1:8090/v1 · Qwen3-VL-8B-Q4_K_M.gguf · 32K · видит картинки')
    expect(card.locator('[data-server-state]')).to_have_text('остановлен')
    saved = page.evaluate("window.__fixture.calls.filter((row) => row.method === 'server_save').pop().args.profile")
    assert saved["engine"] == "llamacpp" and saved["autostart"] is True and saved["fields"]["context"] == "32768"
    assert saved["manual"] is False and saved["fields"]["preset"] == "lowvram" and saved["command"].endswith("-ctk q8_0 -ctv q8_0")
    assert "state" not in saved and "more" not in saved and saved["url"] == "http://127.0.0.1:8090/v1"
    # Started: the card follows what the app says became of it.
    card.locator('[data-action="server-start"]').click()
    expect(card.locator('[data-server-state]')).to_have_text('запускается')
    page.evaluate("""() => { const rows = window.__fixture.servers; rows[0].state = 'ready';
      window.__fixture.send('servers', { servers: rows }); }""")
    expect(card.locator('[data-server-state]')).to_have_text('готов')
    expect(card.locator('[data-action="server-stop"]')).to_be_visible()
    card.locator('[data-action="server-log"]').click()
    expect(card.locator('[data-server-log]')).to_contain_text('listening at http://127.0.0.1:8080')
    card.locator('[data-action="server-use"]').click()
    expect(page.locator('.toast').last).to_contain_text('Чаты теперь работают с этим сервером')
    page.locator('[data-action="settings-tab"][data-tab="provider"]').click()
    expect(page.locator('#setting-ollama_host')).to_have_value('http://127.0.0.1:8090/v1')
    page.locator('[data-action="settings-tab"][data-tab="servers"]').click()
    page.locator('.server-card [data-action="server-delete"]').click()
    page.locator('.settings-confirm [data-confirm="yes"]').click()
    expect(page.locator('.server-card')).to_have_count(0)


def test_a_card_says_who_else_answers_at_its_address(page):  # noqa: F811
    row = {"id": "srv-one", "name": "Qwen", "engine": "llamacpp", "engine_name": "llama.cpp", "url": "http://127.0.0.1:8080/v1", "fields": {}, "command": "llama-server"}
    page.evaluate("(row) => { window.__fixture.servers = [row]; }", {**row, "state": "failed", "code": 1, "warning": "taken", "taken_by": "llama-server.exe"})
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="servers"]').click()
    card = page.locator(".server-card")
    expect(card.locator("[data-server-state]")).to_have_text("не запустился · 1")
    expect(card.locator(".server-taken")).to_have_text("По этому адресу уже отвечает другая программа: llama-server.exe. Останови её или дай серверу другой порт.")
    expect(card.locator("[data-server-warning]")).to_have_count(0)
    for state, said in (("starting", 1), ("ready", 0)):
        page.evaluate("(row) => window.__fixture.send('servers', { servers: [row] })", {**row, "state": state, **({"warning": "taken", "taken_by": ""} if said else {})})
        expect(card).to_have_attribute("data-state", state)
        expect(card.locator(".server-taken")).to_have_count(said)
    assert page.evaluate("window.uiErrors") == []


def test_the_command_can_be_written_by_hand_and_a_missing_vision_file_is_said(page):  # noqa: F811
    page.evaluate("window.__fixture.visionBeside = false")
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="servers"]').click()
    page.locator('[data-action="server-new"]').click()
    # No model yet: there is nothing to look beside.
    page.locator('[data-action="server-vision"]').click()
    expect(page.locator('.toast').last).to_contain_text('Сначала выбери файл модели')
    page.locator('[data-action="server-browse"][data-kind="model"]').click()
    expect(page.locator('[data-server-field="vision"]')).to_have_value('')
    expect(page.locator('[data-server-vision-help]')).to_contain_text('нет файла зрения')
    # The fields in one row stand level, whatever their labels are.
    tops = page.evaluate("[...document.querySelectorAll('.server-numbers input')].map((node) => Math.round(node.getBoundingClientRect().top))")
    assert len(tops) == 4 and len(set(tops)) == 1, tops
    # The command taken over: it is the user's from here, with the address and the other commands.
    page.locator('#server-manual').check()
    expect(page.locator('#server-command')).to_have_value('llama-server -m D:\\models\\Qwen3-VL-8B-Q4_K_M.gguf --host 127.0.0.1 --port 8080 -np 1 --jinja')
    page.locator('#server-command').fill('my-server --listen 9000')
    page.locator('.server-more summary').click()
    page.locator('#server-url').fill('http://127.0.0.1:9000/v1')
    page.locator('#server-ready').fill('my-server load big')
    page.locator('[data-server-field="port"]').fill('7000')  # the fields no longer write it
    page.locator('[data-action="server-done"]').click()
    saved = page.evaluate("window.__fixture.calls.filter((row) => row.method === 'server_save').pop().args.profile")
    assert saved["manual"] is True and saved["command"] == "my-server --listen 9000"
    assert saved["url"] == "http://127.0.0.1:9000/v1" and saved["ready_command"] == "my-server load big"
    # A server whose command after the start failed says so on its card.
    page.evaluate("""() => { const rows = window.__fixture.servers; rows[0].state = 'ready'; rows[0].warning = 'ready_command';
      window.__fixture.send('servers', { servers: rows }); }""")
    expect(page.locator('[data-server-warning]')).to_have_text('команда после запуска не выполнена')
    # Opened again, it is still the user's command; another engine with no fields keeps it too.
    page.locator('[data-action="server-edit"]').click()
    expect(page.locator('#server-command')).to_have_value('my-server --listen 9000')
    page.locator('#server-engine').select_option('custom')
    expect(page.locator('#server-command')).to_have_value('my-server --listen 9000')
    expect(page.locator('#server-manual')).to_have_count(0)
    page.locator('#server-command').fill('')
    page.locator('[data-action="server-done"]').click()
    expect(page.locator('#server-error')).not_to_be_empty()  # a command first


def test_the_program_and_the_models_are_found_on_this_computer(page):  # noqa: F811
    """The form shows what the engine has here: its program (found where its installer put it when the
    system does not know its name) and its models, to pick instead of typing; Strata's by its own name."""
    page.evaluate("""() => {
      window.__fixture.modelCatalog = {
        llamacpp: { resolved: 'C:\\\\llama\\\\llama-server.exe', found: ['C:\\\\llama\\\\llama-server.exe'], models: [
          { value: 'D:\\\\models\\\\Qwen3-VL-8B-Q4_K_M.gguf', label: 'Qwen3-VL-8B-Q4_K_M', size: 5368709120, where: 'Qwen3-VL-8B-GGUF',
            vision: 'D:\\\\models\\\\mmproj-Qwen3-VL-8B-F16.gguf' },
          { value: 'D:\\\\models\\\\coder-Q8_0.gguf', label: 'coder-Q8_0', size: 8589934592, where: 'models', vision: '' }] },
        strata: { resolved: '', found: ['C:\\\\Users\\\\me\\\\AppData\\\\Local\\\\Strata\\\\components\\\\control\\\\0.1.75.2\\\\bin\\\\strata.cmd'],
          models: [{ value: 'qwen4-35b-a3b-ud-q6_k_xl', label: 'qwen4-35b-a3b-ud-q6_k_xl' }] },
        ollama: { resolved: 'C:\\\\ollama\\\\ollama.exe', found: ['C:\\\\ollama\\\\ollama.exe'], models: [
          { value: 'qwen3-vl:8b', label: 'qwen3-vl:8b', size: 5368709120, sees: true, cloud: false },
          { value: 'glm-5.2:cloud', label: 'glm-5.2:cloud', size: 0, cloud: true }] } };
      window.__fixture.strataAnswers = {
        'qwen4-35b-a3b-ud-q6_k_xl': { ok: true, family: 'qwen4-35b-a3b', build: 'UD-Q6_K_XL', title: 'Qwen Qwen4-35B-A3B UD-Q6_K_XL',
          download_gb: 0, folder: '' },
        'D:\\\\models\\\\Qwen3-VL-8B-Q4_K_M.gguf': { ok: false, error: 'These files cannot be used as they are' } };
    }""")
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="servers"]').click()
    page.locator('[data-action="server-new"]').click()
    # llama.cpp: the model files found here; a model with its vision part beside it brings that file too.
    options = page.locator('#server-catalog option')
    expect(options).to_have_count(3)
    expect(options.nth(0)).to_have_text('Выбрать из найденных моделей (2)')
    expect(options.nth(1)).to_have_text('Qwen3-VL-8B-Q4_K_M · 5.0 GB · Qwen3-VL-8B-GGUF · видит картинки')
    page.locator('#server-catalog').select_option('0')
    expect(page.locator('[data-server-field="model"]')).to_have_value('D:\\models\\Qwen3-VL-8B-Q4_K_M.gguf')
    expect(page.locator('[data-server-field="vision"]')).to_have_value('D:\\models\\mmproj-Qwen3-VL-8B-F16.gguf')
    expect(page.locator('[data-server-command]')).to_contain_text(
        '-m D:\\models\\Qwen3-VL-8B-Q4_K_M.gguf --mmproj D:\\models\\mmproj-Qwen3-VL-8B-F16.gguf')
    # Strata: "strata" is not on PATH; the program its installer put in place is taken, and said so.
    strata = 'C:\\Users\\me\\AppData\\Local\\Strata\\components\\control\\0.1.75.2\\bin\\strata.cmd'
    page.locator('#server-engine').select_option('strata')
    expect(page.locator('[data-server-field="program"]')).to_have_value(strata)
    expect(page.locator('[data-server-program-note]')).to_have_text('Нашёл на этом компьютере: ' + strata)
    # A program typed that is not there: said so, with the one found to take instead.
    page.locator('[data-server-field="program"]').fill('C:\\nope\\strata.cmd')
    page.locator('[data-server-field="program"]').dispatch_event('change')
    expect(page.locator('[data-server-program-note]')).to_contain_text('«C:\\nope\\strata.cmd» на этом компьютере нет.')
    page.locator('[data-action="server-program"]').click()
    expect(page.locator('[data-server-field="program"]')).to_have_value(strata)
    # Model files Strata does not know: it says so, and the command names the files alone.
    page.locator('[data-action="server-browse"][data-kind="model"]').click()
    expect(page.locator('[data-server-strata-field] small')).to_have_text('Strata не узнала эти файлы: These files cannot be used as they are')
    expect(page.locator('[data-server-command]')).to_contain_text('launch --model-path D:\\models\\Qwen3-VL-8B-Q4_K_M.gguf --port 8080')
    # A model Strata set up, picked from its list: Strata's family and build, and no folder to tell it.
    page.locator('#server-catalog').select_option('0')
    expect(page.locator('[data-server-field="family"]')).to_have_value('qwen4-35b-a3b')
    expect(page.locator('[data-server-field="build"]')).to_have_value('UD-Q6_K_XL')
    expect(page.locator('[data-server-strata-field] small')).to_have_text('Strata: Qwen Qwen4-35B-A3B UD-Q6_K_XL')
    expect(page.locator('[data-server-command]')).to_have_text(
        strata + ' launch --family qwen4-35b-a3b --model UD-Q6_K_XL --port 8080 --parallel 1 --yes --no-tui')
    page.locator('[data-action="server-done"]').click()
    saved = page.evaluate("window.__fixture.calls.filter((row) => row.method === 'server_save').pop().args.profile")
    assert saved["engine"] == "strata" and saved["fields"]["program"] == strata
    assert (saved["fields"]["family"], saved["fields"]["build"], saved["fields"]["model"]) == ("qwen4-35b-a3b", "UD-Q6_K_XL", "")
    # Ollama: its models by name, a cloud one marked as such.
    page.locator('[data-action="server-new"]').click()
    page.locator('#server-engine').select_option('ollama')
    expect(page.locator('#server-catalog option').nth(2)).to_have_text('glm-5.2:cloud · в облаке Ollama')
    page.locator('#server-catalog').select_option('0')
    expect(page.locator('[data-server-field="model"]')).to_have_value('qwen3-vl:8b')
    expect(page.locator('#server-preview')).to_contain_text('run qwen3-vl:8b ""')
    # An engine with nothing found here: the form says where it looked, and the fields stay as they were.
    page.locator('#server-engine').select_option('vllm')
    expect(page.locator('[data-server-catalog] small')).to_have_text(
        'Там, где vLLM хранит модели, ничего не нашлось: выбери файл или впиши имя.')
    assert page.evaluate("window.uiErrors") == []


def test_a_server_that_is_still_loading_its_model_is_not_ready_yet():
    class Loading(BaseHTTPRequestHandler):
        def log_message(self, *_values):
            pass

        def do_GET(self):
            self.send_response(503 if self.server.loading else 401 if self.path.endswith("/models") else 200)
            self.end_headers()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Loading)
    server.loading = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/v1"
        assert not model_servers.answers(url)
        server.loading = False
        assert model_servers.answers(url)  # it asks for a key: it is there
    finally:
        server.shutdown()


@pytest.mark.skipif(sys.platform != "win32", reason="cmd.exe and .cmd launchers are Windows' own")
def test_a_cmd_launcher_runs_without_cmd_exe_reading_the_line_again(tmp_path):
    # Through cmd.exe, a model path like D:\\R&D\\model.gguf was cut at the & into another command.
    root = tmp_path / "Strata"
    (root / "python").mkdir(parents=True)
    (root / "bin").mkdir()
    (root / "python" / "python.exe").write_bytes(b"")
    (root / "strata.py").write_text("", encoding="utf-8")
    launcher = root / "bin" / "strata.cmd"
    launcher.write_text("@echo off", encoding="utf-8")
    line = f'"{launcher}" launch --model-path "D:\\R&D\\calc&model.gguf" --port 8080'
    argv = model_servers.arguments(line)
    assert argv == [str(root / "python" / "python.exe"), str(root / "strata.py"), "launch", "--model-path",
                    "D:\\R&D\\calc&model.gguf", "--port", "8080"]
    # Any other program: the line goes to Windows as it is.
    assert model_servers.arguments('"C:\\llama\\llama-server.exe" -m a.gguf') == '"C:\\llama\\llama-server.exe" -m a.gguf'


def test_a_server_marked_failed_while_it_still_runs_is_stopped_before_a_new_start(tmp_path, monkeypatch):
    stopped = []
    servers = model_servers.Runner(tmp_path / "servers")
    alive = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        servers.running["p1"] = {"process": alive, "state": "failed", "since": 0, "code": None, "ended": None, "url": "",
                                 "stop_command": "", "keep": False, "log": None, "ready_command": "", "warning": "",
                                 "cwd": None, "env": {}}
        monkeypatch.setattr(model_servers, "stop_tree", lambda process: stopped.append(process.pid) or process.kill())
        try:
            servers.start({"id": "p1", "command": f'"{sys.executable}" -c "import time; time.sleep(30)"', "url": "http://127.0.0.1:9/v1"})
        finally:
            new = servers.running.get("p1", {}).get("process")
            if new is not None and new is not alive:
                new.kill()
        assert stopped == [alive.pid]
    finally:
        if alive.poll() is None:
            alive.kill()
