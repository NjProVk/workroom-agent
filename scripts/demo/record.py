"""Record the README's demo clips and screenshots from the running application.

    .venv\\Scripts\\python.exe scripts\\demo\\record.py              # every scene, into docs/media
    .venv\\Scripts\\python.exe scripts\\demo\\record.py hero         # one scene
    .venv\\Scripts\\python.exe scripts\\demo\\record.py --frames     # also keep the PNG frames
    .venv\\Scripts\\python.exe scripts\\demo\\record.py home --out docs\\screenshots   # the guide's first picture

What runs is the application itself: its Python side, the agent_sim engine inside it, the engine's
real tools on a small demo project, approvals, the console, the cache numbers on their way through
the app. Only the model is scripted (scenes.py): a local server that answers like llama.cpp,
reasoning first, and reports how much of each prompt it found in its cache by comparing the
prompt with the one before, as llama.cpp does.

Everything lives in a short folder of its own, removed afterwards (C:\\projects, or the one --folder
names; never a temporary folder, whose path would show your user name): a data folder of its own
(no chats, settings or keys of yours), a stand-in API key, MCP servers and skills switched off. Needs Playwright's Chromium or
Chrome, and ffmpeg on PATH for the clips. They are animated WebP: the same picture as a GIF at a quarter
of its size, and without the GIF's 256 colours (--format gif still makes one).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

STAND_IN_KEY = "demo-key-not-a-secret"
# Set before anything reads it: the engine takes this over a key in its config.ini.
os.environ["AGENT_SIM_API_KEY"] = STAND_IN_KEY
# A scene may have windows of Qt's own (scenes_hands.py, Screen): drawn into memory, never on the screen of whoever records.
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.name == "nt":  # drawn so, Qt knows only the fonts it is shown
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

import scenes  # noqa: E402
import scenes_beside  # noqa: E402
import scenes_chats  # noqa: E402
import scenes_devices  # noqa: E402
import scenes_hands  # noqa: E402
import scenes_layers  # noqa: E402
import scenes_learning  # noqa: E402
import scenes_more  # noqa: E402
import scenes_pages  # noqa: E402
import scenes_terminal  # noqa: E402
import style  # noqa: E402

scenes.SCENES.update({**scenes_more.MORE, **scenes_beside.BESIDE, **scenes_pages.PAGES, **scenes_hands.HANDS, **scenes_learning.LEARNING, **scenes_devices.DEVICES, **scenes_chats.CHATS, "layers": scenes_layers.Layers, "terminal": scenes_terminal.InTheTerminal})

VIEW = {"width": 1440, "height": 810}  # 16:9, as a screen is
PRIVATE_FIELDS = """document.addEventListener("DOMContentLoaded", () => {
  const style = document.createElement("style");
  style.textContent = "#setting-engine_path, #setting-python_path { color: transparent !important; }";
  document.head.append(style);
});"""
MODEL = "coder-30b-q4_k_m"
# Chrome asks its maker's servers for this and that as it starts: here it finds no address but this computer's.
ALONE = ["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost"]


# ---------------------------------------------------------------- the scripted model server

PICTURE = re.compile(r'data:image/[^"]+')


def tokens(text: str) -> int:
    """About as many as a model counts; a picture is some twelve hundred, whatever its file weighs."""
    return max(1, round(len(PICTURE.sub("", text)) / 3.6) + 1200 * len(PICTURE.findall(text)))


class Model(BaseHTTPRequestHandler):
    """An OpenAI-compatible server with llama.cpp's extras: /v1/models with n_ctx, /tokenize, and
    timings (cache_n, prompt_n) on the last chunk of every answer."""

    def log_message(self, *_args):
        pass

    def reply_json(self, value):
        body = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/health"):
            return self.reply_json({"status": "ok"})
        if self.path.startswith("/slots"):
            return self.reply_json([{"id": 0, "n_ctx": 65536, "is_processing": False}])
        self.reply_json({"object": "list", "data": [{"id": MODEL, "object": "model", "meta": {"n_ctx": 65536}}]})

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if self.path.startswith("/tokenize"):
            return self.reply_json({"tokens": list(range(tokens(str(request.get("content", "")))))})
        state = self.server.state
        # The engine sends llama.cpp servers its fixed placeholder; any other key must be the stand-in.
        if self.headers.get("Authorization", "") not in ("", f"Bearer {STAND_IN_KEY}", "Bearer sk-no-key-required"):
            # A key other than the stand-in reached the demo: stop, without showing it.
            state["foreign_key"] = True
        messages = request.get("messages") or []
        move = self.named(state["scene"], messages, state["scene"].answer(messages, request))
        prompt = [json.dumps(request.get("tools") or [], sort_keys=True)] + \
                 [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in messages]
        # The best of the earlier prompts, as llama.cpp keeps them in memory: a subagent's requests in
        # between do not cost the chat its cache.
        earlier, best = state.setdefault("prompts", []), []
        for previous in earlier:
            same = next((index for index, (old, new) in enumerate(zip(previous, prompt)) if old != new), min(len(previous), len(prompt)))
            best = max(best, previous[:same], key=len)
        cached = sum(tokens(part) for part in best)
        earlier[:] = [previous for previous in earlier if previous != prompt[:len(previous)]][-12:] + [prompt]
        total = sum(tokens(part) for part in prompt)
        cached = min(cached, total - 1)
        self.stream(move, request, cached, total)

    @staticmethod
    def named(scene, messages, move):
        """The chat's title before the first words of the first answer, where the app asks for it
        (sim_gui/services/chat_titles.py)."""
        asked = scenes.last_user(messages)
        after = max((index for index, row in enumerate(messages) if row.get("role") == "user"), default=0)
        if (not scene.title or "<name_this_chat>" not in asked or "PLANNING PHASE" in asked
                or any("<chat_title>" in str(row.get("content")) for row in messages[after + 1:])):
            return move
        return {**move, "text": f"<chat_title>{scene.title}</chat_title>\n{move.get('text', '')}"}

    def stream(self, move, request, cached, total):
        streaming = bool(request.get("stream"))
        text, thinking = move.get("text", ""), move.get("thinking", "")
        call = move.get("tool")
        written = tokens(text + thinking + json.dumps(call or ""))
        timings = {"cache_n": cached, "prompt_n": total - cached, "predicted_n": written,
                   "prompt_ms": (total - cached) / 1.9, "prompt_per_second": 1900.0,
                   "predicted_ms": written * 21.0, "predicted_per_second": 47.6}
        usage = {"prompt_tokens": total, "completion_tokens": written, "total_tokens": total + written,
                 "prompt_tokens_details": {"cached_tokens": cached}}
        finish = "tool_calls" if call else "stop"
        if not streaming:
            message = {"role": "assistant", "content": text}
            if call:
                message["tool_calls"] = [{"id": call["id"], "type": "function",
                                          "function": {"name": call["name"], "arguments": json.dumps(call["arguments"])}}]
            return self.reply_json({"id": "demo", "object": "chat.completion", "created": int(time.time()), "model": MODEL,
                                    "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                                    "usage": usage, "timings": timings})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def chunk(delta, finish_reason=None, **extra):
            body = {"id": "demo", "object": "chat.completion.chunk", "created": int(time.time()), "model": MODEL,
                    "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}], **extra}
            self.wfile.write(("data: " + json.dumps(body, ensure_ascii=False) + "\n\n").encode())
            self.wfile.flush()

        try:
            time.sleep(move.get("wait", 0.35))  # reading the new part of the prompt
            chunk({"role": "assistant", "content": ""})
            if thinking:
                chunk({"content": "<think>\n"})
                for piece in pieces(thinking, 7):
                    chunk({"content": piece})
                    time.sleep(0.028)
                chunk({"content": "\n</think>\n"})
            for piece in pieces(text, 6 if move.get("written", True) else 4000):  # what nobody watches being written comes at once
                chunk({"content": piece})
                time.sleep(0.022)
            if call:
                arguments = json.dumps(call["arguments"])
                # Written at a model's own pace only where the picture shows how fast it writes.
                first, *rest = pieces(arguments, 12) if self.server.state["scene"].paced else [arguments]
                chunk({"tool_calls": [{"index": 0, "id": call["id"], "type": "function", "function": {"name": call["name"], "arguments": first}}]})
                for piece in rest:
                    time.sleep(0.044)
                    chunk({"tool_calls": [{"index": 0, "function": {"arguments": piece}}]})
            chunk({}, finish, usage=usage, timings=timings)
            self.wfile.write(b"data: [DONE]\n\n")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass


def pieces(text, size):
    return [text[index:index + size] for index in range(0, len(text), size)]


# ---------------------------------------------------------------- frames into a clip

class Frames:
    """The page's own screencast: a crisp PNG whenever it repaints, with the time it did."""

    def __init__(self, page, folder: Path):
        self.folder = folder
        self.folder.mkdir(parents=True, exist_ok=True)
        self.shots = []
        self.captions, self.focus = [], []  # what the styled clip shows when (style.py)
        self.waits = []  # (from, to, seconds): a wait the clip shows in fewer seconds than it took
        self.cdp = page.context.new_cdp_session(page)
        self.cdp.on("Page.screencastFrame", self.frame)
        self.recording = False

    def frame(self, event):
        try:
            self.cdp.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})
        except Exception:
            return
        if not self.recording:
            return
        path = self.folder / f"{len(self.shots):05d}.jpg"
        path.write_bytes(base64.b64decode(event["data"]))
        # On the recorder's own clock, which the captions and the camera marks use too.
        self.shots.append((time.time(), path))

    def start(self):
        self.recording = True
        self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92,
                                               "maxWidth": VIEW["width"], "maxHeight": VIEW["height"]})

    def stop(self):
        self.recording = False
        self.cdp.send("Page.stopScreencast")
        self.until = time.time()

    def slide(self, page, seconds):
        """A still shown for this long: a slideshow instead of the screencast."""
        path = self.folder / f"{len(self.shots):05d}.png"
        page.screenshot(path=str(path))
        clock = max(time.time(), self.shots[-1][0] + self.hold) if self.shots else time.time()
        self.shots.append((clock, path))
        self.hold = seconds

    hold = 2.0

    def clip_time(self, stamp):
        """A moment of the recording on the clip's own clock, where a long wait goes by faster."""
        saved = sum((min(stamp, end) - start) * (1 - seconds / (end - start)) for start, end, seconds in self.waits if stamp > start)
        return stamp - saved

    def clip(self, target: Path, width=1280, fps=12, styled=True, bare=False):
        """The frames as one clip (WebP, or a GIF by the target's name): styled (the app in a window on a
        gradient, captions, the camera; style.py) at a steady rate, or plain at their own times. bare: they are of
        a whole screen, not of the app's window."""
        hold = self.hold
        if not self.shots:
            raise RuntimeError("No frames were recorded")
        if styled:
            shots, captions, focus = ([(self.clip_time(stamp), *rest) for stamp, *rest in rows]
                                      for rows in (self.shots, self.captions, self.focus))
            entries = style.compose(shots, captions, focus, self.folder / "styled", fps=fps, hold=hold, bare=bare)
        else:
            entries = [(path, max(0.01, (self.shots[index + 1][0] if index + 1 < len(self.shots) else stamp + hold) - stamp))
                       for index, (stamp, path) in enumerate(self.shots)]
        listing = self.folder / "frames.txt"
        lines = []
        for path, seconds in entries:
            lines += [f"file '{path.as_posix()}'", f"duration {seconds:.3f}"]
        lines.append(f"file '{entries[-1][0].as_posix()}'")
        listing.write_text("\n".join(lines) + "\n", encoding="utf-8")
        target.parent.mkdir(parents=True, exist_ok=True)
        graph = f"fps={fps},scale={width}:-1:flags=lanczos"
        if target.suffix == ".gif":
            # One palette for the clip keeps the frames small (a palette per frame made them 30 times
            # larger); ordered dithering does not crawl from frame to frame as error diffusion does.
            graph += (",split[a][b];[a]palettegen=max_colors=256:stats_mode=full[p];"
                      "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle")
            coding = []
        else:
            coding = ["-c:v", "libwebp_anim", "-lossless", "0", "-q:v", "80", "-preset", "drawing", "-compression_level", "6"]
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                        "-vf", graph, *coding, "-loop", "0", str(target)], check=True)
        return target


# ---------------------------------------------------------------- the application

def start_app(base: Path, scene):
    from PySide6.QtWidgets import QApplication
    from sim_gui.app import FRONTEND, app_icon
    from sim_gui.bridge import Bridge
    from sim_gui.services.settings import DEFAULT_ENGINE, Settings
    from sim_gui.web_host import WebHost

    app = QApplication.instance() or QApplication([])
    model = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    model.state = {"scene": scene}
    threading.Thread(target=model.serve_forever, daemon=True).start()
    projects = scene.make_projects(base)
    settings = Settings(base / ".data", str(DEFAULT_ENGINE))
    spaces = [{"id": f"demo{index}", "name": name, "folders": [str(folder)]} for index, (name, folder) in enumerate(projects)]
    settings.save({
        "language": "en", "theme": scene.theme, "font_size": 15,
        "ollama_host": f"http://127.0.0.1:{model.server_port}/v1", "model": MODEL, "api_provider": "llamacpp",
        "model_context_tokens": 65536, "default_project": str(projects[0][1]),
        "workspaces": spaces, "active_workspace": spaces[0]["id"],
        "use_mcp": False, "mcp_enabled": [], "skills_enabled": False, "persistent_memory": False,
        "use_rag": False, "deep_research": False, "tray_enabled": False, "desktop_notifications": False,
        "telegram_approvals": False, "schedules_enabled": False, "llama_slots": False,
        "plan_read": True, "show_cache_stats": True, "show_message_tokens": True, "show_todo_panel": True,
        **scene.extra_settings(),
    })
    # What a scene sets up before the app starts (a server to find, another model), and with it.
    if hasattr(scene, "prepare"):
        scene.prepare(settings, f"http://127.0.0.1:{model.server_port}/v1", base)
    bridge = Bridge(settings)
    try:
        if hasattr(scene, "ready"):
            scene.ready(bridge)
        host = WebHost(bridge, FRONTEND, app_icon(), scene.theme, settings.directory)
    except BaseException:
        bridge.close()  # it holds the data folder's files, and the recording's folder goes away
        raise
    host.idle.timeout.disconnect()
    return app, model, bridge, host, projects


def remove(folder: Path):
    """The recording's own folder, read-only files included (Git writes its objects read-only)."""
    def writable(function, path, _error):
        os.chmod(path, stat.S_IWRITE)
        function(path)
    for _ in range(3):
        try:
            shutil.rmtree(folder, onexc=writable)
            return
        except OSError:
            time.sleep(1)  # a console the app closed may still hold its folder for a moment
    print(f"Could not remove {folder} completely")


NEUTRAL = ("C:\\projects", "C:\\workroom-demo") if os.name == "nt" else ("/tmp/projects", "/tmp/workroom-demo")


def neutral_folder() -> Path:
    """The first of the short folders that does not exist yet. Never a temporary folder: that one
    lies in the user's own folder, and its path, with the user's name, would be on screen."""
    for candidate in map(Path, NEUTRAL):
        if not candidate.exists():
            return candidate
    raise SystemExit(f"{' and '.join(NEUTRAL)} exist already: give --folder, a short folder that does not")


def run_scene(name, out: Path, keep_frames: bool, folder: Path | None, kind="webp"):
    from playwright.sync_api import sync_playwright

    scene = scenes.SCENES[name]()
    # A short folder of its own, so the paths on screen say nothing about this computer.
    folder = folder or neutral_folder()
    if folder.exists():
        raise SystemExit(f"{folder} exists already: choose a folder that does not")
    folder.mkdir(parents=True)
    base = folder
    try:
        app, model, bridge, host, projects = start_app(base, scene)
    except BaseException:
        remove(base)
        raise
    done, failures = threading.Event(), []

    def drive():
        try:
            with sync_playwright() as pw:
                try:
                    browser = pw.chromium.launch(channel="chrome", headless=True, args=ALONE)
                except Exception:
                    browser = pw.chromium.launch(headless=True, args=ALONE)
                context = browser.new_context(viewport=VIEW, device_scale_factor=1, bypass_csp=True)
                context.add_init_script(path=str(Path(__file__).with_name("cursor.js")))
                # Settings -> General shows the engine's folder, a path on this computer: the
                # recording draws those fields' text transparent (their values stay as they are).
                context.add_init_script(script=PRIVATE_FIELDS)
                page = context.new_page()
                page.goto(host.url)
                page.wait_for_function("window.agentSimReady === true")
                page.wait_for_timeout(600)
                frames = Frames(page, base / "frames" / name)
                try:
                    scene.run(Stage(page, frames, base / "shots", projects))
                except Exception:
                    # What the page showed when the scene stopped: to see why, beside the clips.
                    out.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(out / f"{name}-failed.png"))
                    raise
                if model.state.get("foreign_key"):
                    raise RuntimeError("A key other than the stand-in reached the demo server; nothing was kept")
                for shot in (base / "shots").glob("*.png"):
                    out.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(shot, out / shot.name)
                if frames.shots:
                    frames.clip(out / f"{name}.{kind}", **scene.clip)
                    if keep_frames:
                        shutil.copytree(frames.folder, out / f"{name}-frames", dirs_exist_ok=True)
                browser.close()
        except Exception as exc:  # noqa: BLE001
            failures.append("".join(traceback.format_exception(exc)))
        finally:
            done.set()

    threading.Thread(target=drive, daemon=True).start()
    while not done.is_set():
        app.processEvents()
        time.sleep(0.01)
    host.close()
    bridge.close()
    model.shutdown()
    if hasattr(scene, "close"):
        scene.close()  # what the scene started beside the app (a server of its own)
    remove(base)
    if failures:
        raise SystemExit(failures[0])


class Stage:
    """What a scene does on the page: a visible cursor that moves before it clicks, typing at a
    person's pace, waits, screenshots, and the recording around it."""

    def __init__(self, page, frames, out, projects):
        self.page, self.frames, self.out, self.projects = page, frames, out, projects
        self.view = None  # the part of the page the camera shows while it is moved in
        self.pressed = (-100, -100)  # where the last click was
        self.asked = ""  # the question whose button was waited for last

    def record(self):
        self.frames.start()

    def stop(self):
        self.frames.stop()

    def pause(self, ms):
        self.page.wait_for_timeout(ms)

    def point(self, target, steps=22):
        locator = self.page.locator(target).first if isinstance(target, str) else target
        box = None
        for _ in range(30):  # a page that draws itself again may replace the element in between
            locator.wait_for(state="visible", timeout=90_000)
            try:
                locator.scroll_into_view_if_needed(timeout=5_000)
            except Exception:  # replaced while scrolling: look it up again
                self.page.wait_for_timeout(100)
                continue
            box = locator.bounding_box()
            self.page.wait_for_timeout(100)
            if box and box == locator.bounding_box():
                break  # else the page still moves, and it would stand elsewhere by the time of the click
        x, y = box["x"] + min(box["width"] / 2, 60), box["y"] + box["height"] / 2
        self.reveal(x, y)
        self.page.mouse.move(x, y, steps=steps)
        return x, y

    def reveal(self, x, y):
        """A point the camera does not show (it is moved in on something else): the camera goes back
        out to the whole window first, so a click or typing is never off screen."""
        if self.view is None:
            return
        left, top, width, height = self.view
        inset = 16
        if left + inset <= x <= left + width - inset and top + inset <= y <= top + height - inset:
            return
        self.focus(None)
        self.pause(int(style.MOVE * 600))

    def click(self, target, steps=22, before=180):
        x, y = self.point(target, steps)
        # What came under a hand that rests takes no press for its first second (frontend/aim.js).
        self.pause(before if max(abs(x - self.pressed[0]), abs(y - self.pressed[1])) > 8 else max(before, 1100))
        self.page.mouse.click(x, y)
        self.pressed = x, y

    def link(self, action):
        """A link of the sidebar; in a window this low some of them are folded into its menu."""
        link = self.page.locator(f'.sidebar [data-action="{action}"]').first
        if not link.is_visible():
            self.click("#sidebar-more")
            link = self.wait(f'#popover [data-action="{action}"]').first
            self.pause(350)
        self.click(link)

    def caption(self, text):
        """The step's caption on the styled clip, from now until the next (None: none)."""
        self.frames.captions.append((time.time(), text))

    def focus(self, target=None, zoom=1.6):
        """The camera moves in on target (a selector, a locator or a page rectangle: x, y, width,
        height), or back out with None."""
        rect = None
        if isinstance(target, tuple):
            rect = tuple(float(value) for value in target)
        elif target is not None:
            locator = self.page.locator(target).first if isinstance(target, str) else target
            box = locator.bounding_box()
            rect = (box["x"], box["y"], box["width"], box["height"]) if box else None
        self.frames.focus.append((time.time(), rect, zoom if rect else 1))
        self.view = style.view_rect(rect, zoom) if rect else None

    def around(self, target):
        """The page rectangle around everything target finds (a selector or locator), for the camera
        to show all of it at once."""
        locator = self.page.locator(target) if isinstance(target, str) else target
        boxes = [box for box in (item.bounding_box() for item in locator.all()) if box]
        left, top = min(box["x"] for box in boxes), min(box["y"] for box in boxes)
        right = max(box["x"] + box["width"] for box in boxes)
        bottom = max(box["y"] + box["height"] for box in boxes)
        return (left, top, right - left, bottom - top)

    def slide(self, seconds):
        self.page.evaluate("document.getElementById('demo-cursor')?.style.setProperty('display', 'none')")
        self.frames.slide(self.page, seconds)

    def type(self, text, delay=32):
        self.page.keyboard.type(text, delay=delay)

    def wait(self, target, timeout=90_000, within=None):
        """within: at most this many seconds of the wait are in the clip (an engine's start, a model at work)."""
        locator = self.page.locator(target) if isinstance(target, str) else target
        started = time.time()
        locator.first.wait_for(state="visible", timeout=timeout)
        if within is not None:
            self.shorten(started, within)
        return locator

    def question(self, value="y", within=None):
        """The button of the card that asks, once that is another card than the last one: the next question comes in its place."""
        button = self.wait(f'#question:not([data-id="{self.asked}"]) [data-action="answer"][data-value="{value}"]', within=within)
        self.asked = self.page.locator("#question").get_attribute("data-id")
        return button

    def shorten(self, since, within):
        """What has passed since that moment takes at most this many seconds of the clip."""
        if (ended := time.time()) - since > within:
            self.frames.waits.append((since, ended, within))

    def shot(self, name, target=None):
        path = self.out / f"{name}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        cursor = "(shown) => document.getElementById('demo-cursor')?.style.setProperty('display', shown)"
        self.page.evaluate(cursor, "none")
        (self.page.locator(target) if target else self.page).screenshot(path=str(path))
        self.page.evaluate(cursor, "")
        return path


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("scenes", nargs="*", help=", ".join(scenes.SCENES))
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "media")
    parser.add_argument("--frames", action="store_true", help="keep each scene's frames beside its clip")
    parser.add_argument("--format", choices=("webp", "gif"), default="webp")
    parser.add_argument("--folder", type=Path, help="a short folder that does not exist yet, made for the recording "
                                                   "and removed after it; the paths on screen show it (by default "
                                                   "the first free one of " + ", ".join(NEUTRAL) + ")")
    args = parser.parse_args()
    if shutil.which("ffmpeg") is None:
        raise SystemExit("ffmpeg is needed on PATH for the clips")
    for name in args.scenes or [name for name in scenes.SCENES if name != "home"]:
        started = time.monotonic()
        run_scene(name, args.out, args.frames, args.folder, args.format)
        print(f"{name}: {time.monotonic() - started:.0f} s")


if __name__ == "__main__":
    main()
