"""Whether an engine and a model really work here: the engine's program started before the model is
downloaded, the server asked for a word and a tool call once it runs, and, when it did not start,
what its output says about why and what to do next."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from ..model_servers import quiet

TOOL = {"type": "function", "function": {"name": "read_file", "description": "Read a text file and return what is in it.",
                                         "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}}
# What an engine prints -> (what happened, what to do next). The first that matches says it.
SIGNS = (
    (r"unknown model architecture|unknown (?:pre-)?tokenizer|invalid argument|unknown argument|unrecognized arguments", "old_engine", "engine"),
    (r"out of (?:device )?memory|ErrorOutOfDeviceMemory|failed to allocate|unable to allocate|bad_alloc|insufficient memory", "memory", "smaller"),
    (r"invalid magic|not within the file bounds|failed to read (?:magic|header)|file is corrupted", "file", "again"),
    (r"couldn't bind|address already in use|bind: Only one usage", "port", "port"),
    (r"error while loading shared libraries|no kernel image|illegal instruction|Library not loaded|cannot open shared object", "build", "build"),
)
# How the system ends a program that cannot run here: a library missing, an instruction the processor lacks.
BROKEN = {0xC0000135, 0xC0000139, 0xC000001D, 0xC000007B, 126, 127, 132, -4 & 0xFFFFFFFF}


def diagnose(output: str, code=None) -> dict:
    """{"key", "next", "line"}: line is the engine's own word on it, for the details."""
    lines = [line.strip() for line in str(output or "").splitlines() if line.strip()]
    for pattern, key, step in SIGNS:
        line = next((line for line in lines if re.search(pattern, line, re.IGNORECASE)), "")
        if line:
            return {"key": key, "next": step, "line": line[:300]}
    if code is not None and (code & 0xFFFFFFFF) in BROKEN:
        return {"key": "build", "next": "build", "line": f"exit code {code & 0xFFFFFFFF:#x}"}
    line = next((line for line in reversed(lines) if re.search(r"error|fail", line, re.IGNORECASE)), lines[-1] if lines else "")
    return {"key": "unknown", "next": "log", "line": line[:300]}


def try_engine(engine: str, program, build: str = "", timeout=180) -> dict:
    """The engine started for a moment without a model: {"ok", "devices"} or {"ok": False, "key", "next",
    "line"}. llama.cpp names the cards it sees; a build for a card that sees none is of no use here."""
    asked = "--list-devices" if engine == "llamacpp" else "--version"
    try:
        done = subprocess.run([str(program), asked], capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
                              cwd=str(Path(program).parent), **quiet())
    except subprocess.TimeoutExpired:
        return {"ok": False, "key": "build", "next": "build", "line": f"{asked}: no answer in {timeout} s"}
    except OSError as error:
        return {"ok": False, "key": "build", "next": "build", "line": str(error)[:300]}
    output = (done.stdout + b"\n" + done.stderr).decode("utf-8", "replace")
    if done.returncode:
        said = diagnose(output, done.returncode)
        # Nothing was asked of it but its name: whatever it says, this build does not run here.
        return {"ok": False, **said, "key": "build", "next": "build"}
    devices = re.findall(r"^\s+((?:CUDA|Vulkan|ROCm|SYCL|MTL|Metal)\w*: .+)$", output, re.MULTILINE)
    if engine == "llamacpp" and build not in ("", "cpu", "custom") and not devices:
        return {"ok": False, "key": "no_card", "next": "build", "line": output.strip()[-300:]}
    return {"ok": True, "devices": devices}


def ask(client, url: str, body: dict) -> tuple[dict, dict, float]:
    began = time.monotonic()
    answer = client.post(url.rstrip("/") + "/chat/completions", json=body)
    answer.raise_for_status()
    data = answer.json()
    return (data.get("choices") or [{}])[0].get("message") or {}, data, time.monotonic() - began


def speed_of(data: dict, seconds: float) -> float:
    """Tokens a second as the server counts them, else by the clock."""
    said = (data.get("timings") or {}).get("predicted_per_second")
    if said:
        return round(float(said), 1)
    count = (data.get("usage") or {}).get("completion_tokens") or 0
    return round(count / seconds, 1) if seconds > 0 else 0.0


def try_server(url: str, model: str = "", timeout=600, step=None) -> dict:
    """The running server asked three things: {"answer", "tool", "speed", "model"} and, when something
    did not come, "key". step(name) is told what is being asked. A model that thinks first may spend
    the whole short answer on it: a thought is an answer here."""
    import httpx
    tell = step or (lambda name: None)
    result = {"answer": False, "tool": False, "speed": 0.0, "model": model}
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout, connect=10), trust_env=False) as client:
            if not model:
                listed = client.get(url.rstrip("/") + "/models").json()
                rows = listed.get("data") or [] if isinstance(listed, dict) else []
                result["model"] = model = str(rows[0].get("id") or "") if rows else ""
            tell("answer")
            message, data, seconds = ask(client, url, {"model": model, "max_tokens": 200, "messages": [
                {"role": "user", "content": "What is the capital of France? Answer with one short sentence."}]})
            result["answer"] = bool(str(message.get("content") or message.get("reasoning_content") or message.get("reasoning") or "").strip())
            result["speed"] = speed_of(data, seconds)
            tell("tool")
            message, data, seconds = ask(client, url, {"model": model, "max_tokens": 1500, "tools": [TOOL], "messages": [
                {"role": "user", "content": "Read the file notes.txt with the tool."}]})
            result["tool"] = any(called(call) for call in message.get("tool_calls") or [])
    except httpx.TimeoutException:
        return {**result, "key": "slow"}
    except (httpx.HTTPError, ValueError, AttributeError, IndexError, TypeError) as error:
        body = getattr(getattr(error, "response", None), "text", "")
        return {**result, "key": "no_answer", "line": f"{error} {body}".strip()[:300]}
    if not result["answer"]:
        result["key"] = "no_answer"
    elif not result["tool"]:
        result["key"] = "no_tool"
    return result


def called(call) -> bool:
    function = call.get("function") or {}
    arguments = function.get("arguments")
    try:
        arguments = json.loads(arguments) if isinstance(arguments, str) else arguments
    except ValueError:
        return False
    return function.get("name") == "read_file" and isinstance(arguments, dict) and "notes.txt" in str(arguments.get("path"))


# -- Ollama fetches and deletes its models itself -----------------------------------------------------------
OLLAMA_WAIT = 60  # seconds for its server to answer; it does within a few


@contextmanager
def ollama(program, folder, port: int, control, proxy: str = ""):
    """The address of an Ollama server of the app's own over this folder, for as long as it is needed. It is
    told to prune nothing: at its start it would throw away a download paused for more than an hour."""
    from ..model_servers import answers, stop_tree
    from ..proxies import variables
    from .downloads import Trouble
    env = {**os.environ, **variables(proxy), "OLLAMA_HOST": f"127.0.0.1:{port}", "OLLAMA_MODELS": str(folder), "OLLAMA_NOPRUNE": "1"}
    process = subprocess.Popen([str(program), "serve"], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, **quiet())
    try:
        url = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + OLLAMA_WAIT
        while not answers(url, 1.0):
            control.check()
            if process.poll() is not None or time.monotonic() > deadline:
                raise Trouble("build", f"ollama serve: {process.returncode if process.returncode is not None else 'no answer'}")
            control.wait(0.5)
        yield url
    finally:
        stop_tree(process)


def pull(program, name: str, folder, proxy: str, port: int, control, progress) -> None:
    """A model into Ollama's folder. Ollama checks the digests and goes on after a break itself.
    progress(bytes there, bytes in all)."""
    import httpx

    from .downloads import Trouble
    try:
        layers: dict = {}
        with ollama(program, folder, port, control, proxy) as url, httpx.Client(
                timeout=httpx.Timeout(120, connect=10), trust_env=False) as client, client.stream("POST", url + "/api/pull", json={"model": name}) as answer:
            answer.raise_for_status()
            done = False
            for line in answer.iter_lines():
                control.check()
                row = json.loads(line) if line.strip() else {}
                if row.get("error"):
                    raise Trouble("offline", row["error"])
                if row.get("digest"):
                    layers[row["digest"]] = (int(row.get("completed") or 0), int(row.get("total") or 0))
                    progress(sum(there for there, _all in layers.values()), sum(whole for _there, whole in layers.values()))
                done = done or row.get("status") == "success"
            if not done:
                raise Trouble("offline", "ollama")
    except (httpx.HTTPError, ValueError) as error:
        raise Trouble("offline", f"ollama: {error or type(error).__name__}") from error


def forget(program, name: str, folder, port: int) -> None:
    """One of Ollama's models deleted by Ollama: it knows which files the others need."""
    import httpx

    from .downloads import Control, Trouble
    try:
        with ollama(program, folder, port, Control()) as url, httpx.Client(timeout=httpx.Timeout(120, connect=10), trust_env=False) as client:
            answer = client.request("DELETE", url + "/api/delete", json={"model": name})
    except httpx.HTTPError as error:
        raise Trouble("write", f"ollama: {error or type(error).__name__}") from error
    if answer.status_code not in (200, 404):  # 404: it is gone already
        raise Trouble("write", f"ollama: {answer.status_code} {answer.text}")


# -- From a profile to an answer -------------------------------------------------------------------------
def launch(runner, row: dict, control, step=None) -> dict:
    """The profile's server started (model_servers.Runner), waited for and asked: what try_server says,
    or {"key", "next", "line"} of a start that failed. When the graphics memory ran out, "holders" names
    the programs that take it: closing one is the user's to do."""
    from .hardware import holders
    tell = step or (lambda name: None)
    tell("start")
    runner.start(row)
    while (state := runner.state(row["id"]))["state"] == "starting":
        control.wait(0.5)
    if state["state"] != "ready":
        said = diagnose(runner.log(row["id"]), state.get("code"))
        return {**said, **({"holders": holders()} if said["key"] == "memory" else {})}
    return try_server(row["url"], row["fields"]["model"] if row["engine"] == "ollama" else "", step=step)
