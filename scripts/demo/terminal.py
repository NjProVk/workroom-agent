"""A terminal for the clips: the command workroom itself runs in a pseudo-terminal, and what it draws there is drawn over the
app's page as a window of its own. Needs pyte, and pywinpty on Windows (pip install pyte pywinpty)."""
from __future__ import annotations

import html
import json
import os
from pathlib import Path
import queue
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
COLUMNS, ROWS = 88, 21
COLOURS = {"default": "#d7dee8", "black": "#0b1017", "red": "#f0787a", "green": "#4fd1a1", "brown": "#e8b95c", "yellow": "#e8b95c", "blue": "#78a8f0",
           "magenta": "#c497e8", "cyan": "#6cc9d8", "white": "#d7dee8", "brightblack": "#7c8896"}
STYLE = """
#demo-terminal { position: fixed; z-index: 2147483000; left: 50%; top: 50%; transform: translate(-50%, -50%); transition: left .9s ease, top .9s ease, transform .9s ease;
  border: 1px solid #ffffff24; border-radius: 12px; overflow: hidden; background: #0c1219; box-shadow: 0 26px 70px #000b; }
#demo-terminal .bar { display: flex; align-items: center; gap: 8px; height: 34px; padding: 0 14px; background: #161e28; color: #93a0af; font: 13px "Segoe UI", sans-serif; }
#demo-terminal .bar i { width: 11px; height: 11px; border-radius: 50%; background: #ff5f57; } #demo-terminal .bar i + i { background: #febc2e; } #demo-terminal .bar i + i + i { background: #28c840; }
#demo-terminal .bar span { margin: 0 auto; padding-right: 52px; }
#demo-terminal pre { box-sizing: content-box; width: %dch; height: %dpx; margin: 0; padding: 14px 18px 16px; color: #d7dee8; font: 15px/21px "Cascadia Mono", Consolas, monospace; white-space: pre; }
#demo-terminal pre b { font-weight: 600; } #demo-terminal .at { background: #d7dee8; color: #0c1219; }
""".replace("width: %dch; height: %dpx", f"width: {COLUMNS}ch; height: {ROWS * 21}px")
DRAW = """([title, body]) => {
  let box = document.getElementById("demo-terminal");
  if (!box) {
    const style = document.createElement("style"); style.textContent = %s; document.head.append(style);
    box = document.createElement("div"); box.id = "demo-terminal";
    box.innerHTML = '<div class="bar"><i></i><i></i><i></i><span></span></div><pre></pre>'; document.documentElement.append(box);
  }
  box.querySelector("span").textContent = title; box.querySelector("pre").innerHTML = body;
}""" % json.dumps(STYLE)


class Terminal:
    def __init__(self, stage, folder: Path, title: str, environment: dict):
        import pyte
        self.stage, self.folder, self.title, self.environment = stage, folder, title, environment
        self.screen = pyte.Screen(COLUMNS, ROWS)
        self.stream, self.heard, self.program, self.drawn = pyte.Stream(self.screen), queue.SimpleQueue(), None, None
        self.prompt()

    # The shell is only played: its prompt and what is typed at it. What it starts is the real program.
    def prompt(self):
        self.stream.feed(f"\x1b[32m~/{self.folder.name}\x1b[0m $ ")

    def start(self, words: list[str]):
        command = [sys.executable, str(ROOT / "main.py"), "--terminal", *words]
        environment = {**os.environ, **self.environment, "TERM": "xterm-256color", "COLORTERM": "truecolor"}
        self.stream.feed("\r\n")
        if os.name == "nt":
            from winpty import PtyProcess
            self.program = PtyProcess.spawn(command, cwd=str(self.folder), env=environment, dimensions=(ROWS, COLUMNS))
        else:
            from ptyprocess import PtyProcessUnicode
            self.program = PtyProcessUnicode.spawn(command, cwd=str(self.folder), env=environment, dimensions=(ROWS, COLUMNS))

        def listen(program):
            while True:
                try:
                    self.heard.put(program.read(4096))
                except EOFError:
                    self.heard.put(None)
                    return
        threading.Thread(target=listen, args=(self.program,), daemon=True).start()

    def take(self):
        while not self.heard.empty():
            piece = self.heard.get()
            if piece is None:
                self.program = None
                self.stream.feed("\x1b[0m\r\n")
                self.prompt()
            else:
                self.stream.feed(piece)

    def body(self) -> str:
        rows = []
        for y in range(ROWS):
            pieces, last = [], None
            for x in range(COLUMNS):
                sign = self.screen.buffer[y][x]
                look = (sign.fg, sign.bg, sign.bold, sign.reverse, not self.screen.cursor.hidden and (x, y) == (self.screen.cursor.x, self.screen.cursor.y))
                if look != last:
                    pieces.append((look, []))
                    last = look
                pieces[-1][1].append(sign.data)
            rows.append("".join(self.piece(look, "".join(signs)) for look, signs in pieces).rstrip())
        return "\n".join(rows)

    @staticmethod
    def piece(look, text) -> str:
        colour, ground, bold, reverse, cursor = look
        if cursor:
            return f'<span class="at">{html.escape(text)}</span>'
        named = [COLOURS.get(one, one if one.startswith("#") else f"#{one}") for one in (colour, ground)]
        style = "" if colour == "default" else f"color: {named[0]};"
        style += "" if ground == "default" else f"background: {named[1]};"
        if reverse:
            style = f"color: #0c1219; background: {named[0]};"
        inside = html.escape(text)
        inside = f"<b>{inside}</b>" if bold else inside
        return f'<span style="{style}">{inside}</span>' if style else inside

    def draw(self):
        self.take()
        body = self.body()
        if body != self.drawn:
            self.drawn = body
            self.stage.page.evaluate(DRAW, [self.title, body])

    # What the scene does with it ------------------------------------------------------------------------------------
    def pause(self, ms):
        until = time.monotonic() + ms / 1000
        while True:
            self.draw()
            if time.monotonic() >= until:
                return
            self.stage.page.wait_for_timeout(45)

    def type(self, text, delay=34):
        for sign in text:
            if self.program is None:
                self.stream.feed(sign)
            else:
                self.program.write(sign)
            self.pause(delay)

    def press(self, sign):
        self.program.write(sign)
        self.pause(60)

    def shows(self, words) -> bool:
        return any(words in line for line in self.screen.display)

    def wait(self, words, timeout=90, within=None):
        """Until these words stand there. within: at most this many seconds of the wait are in the clip."""
        began = time.time()
        while not self.shows(words):
            if time.time() - began > timeout:
                raise RuntimeError(f"The terminal never showed {words!r}:\n" + "\n".join(self.screen.display))
            self.pause(45)
        if within is not None:
            self.stage.shorten(began, within)

    def move(self, left, top, scale=1.0):
        """To another place on the picture, and smaller: left and top of its corner, in the page's points."""
        self.stage.page.evaluate("([left, top, scale]) => { const box = document.getElementById('demo-terminal'), was = box.getBoundingClientRect(); "
                                 "box.style.transformOrigin = '0 0'; box.style.left = was.left + 'px'; box.style.top = was.top + 'px'; box.style.transform = 'scale(1)'; "
                                 "box.getBoundingClientRect(); box.style.left = left + 'px'; box.style.top = top + 'px'; box.style.transform = `scale(${scale})`; }", [left, top, scale])

    def close(self):
        if self.program is not None:
            self.program.terminate(force=True)
