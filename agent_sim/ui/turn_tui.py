"""Fullscreen turn UI: scrollable output + always-visible input (prompt_toolkit only)."""
from __future__ import annotations

from agent_sim.core.i18n import t

import asyncio
from contextlib import redirect_stdout, redirect_stderr
import threading
import concurrent.futures
import time
from typing import Any, AsyncIterator

from agent_sim.core.confirmation import normalize_answer

from prompt_toolkit.application import Application
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.document import Document
from prompt_toolkit.formatted_text import HTML, FormattedText
from prompt_toolkit.shortcuts import print_formatted_text
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout.containers import HSplit, VSplit, Window
from prompt_toolkit.layout.controls import BufferControl, FormattedTextControl
from prompt_toolkit.layout.layout import Layout
from prompt_toolkit.layout.margins import ScrollbarMargin
from prompt_toolkit.styles import Style

from agent_sim.core import StreamEvent
from agent_sim.core.llm_stream import format_cache_stats_suffix
from agent_sim.core.run_control import RunControl, end_task
from agent_sim.ui import notices
from agent_sim.ui.live_keys import QUIET, keep_writers
from agent_sim.ui.tui_render import Transcript, TranscriptLexer
from agent_sim.core.debug import ignored as _ignored

TURN_STYLE = Style.from_dict({
    "separator": "#555555",
    "prompt": "bold yellow",
    "toolbar": "bg:#1e1e1e #cccccc",
    "toolbar-model": "bg:#1e1e1e #7bd88f bold",
    "toolbar-sep": "bg:#1e1e1e #555555",
    "toolbar-ctx": "bg:#1e1e1e #9cdcfe",
    "toolbar-hint": "bg:#1e1e1e #ce9178",
})


def _format_tool_call(payload: dict) -> str:
    from agent_sim.ui.console import format_tool_call_summary

    return format_tool_call_summary(payload)


def _format_tool_result(payload: dict) -> str:
    name = payload.get("name", "?")
    content = str(payload.get("content", ""))
    try:
        import json
        data = json.loads(content)
        if isinstance(data, dict):
            if data.get("is_vision_content"):
                return f"[{t('view.image')}] {data.get('url', '')}"
            if data.get("message") and "file_path" in data:
                return f"[{t('view.image')}] {data.get('file_path') or ''}\n{data.get('url') or ''}".rstrip()
    except Exception as error:
        _ignored("ui/turn_tui.py:62", error)
    from agent_sim.core.tool_results import result_words
    content = result_words(content, f"[{t('view.image')}]")
    if len(content) > 800:
        content = content[:800] + "..."
    return f"[{t('view.toolResult', name=name)}]\n{content}"


class TurnTUI:
    """One-renderer UI for a generation turn: log + › input + toolbar."""

    def __init__(self, control: RunControl):
        self.control = control
        self.log_buffer = Buffer(read_only=True)
        self.input_buffer = Buffer(multiline=False)
        self._thinking_open = False
        self._result = ""
        self._app: Application | None = None
        self._stream_error: BaseException | None = None
        self._pending_prompt = None
        self._asked = False     # a question is on the screen and does not take the keyboard yet
        self._last_key = 0.0
        self._deferred_log = []
        self._tags = notices.PlanTags()
        self._generating = {}
        self._prompt_lock = asyncio.Lock()
        self._loop = None
        self._ui_thread = None
        self._transcript = Transcript()
        self._log_lexer = TranscriptLexer()
        self._log_dirty = False
        self._log_width = 0

        self.input_window = Window(
            BufferControl(buffer=self.input_buffer, focus_on_click=True),
            height=1,
            dont_extend_height=True,
        )
        self.log_window = Window(
            BufferControl(buffer=self.log_buffer, lexer=self._log_lexer),
            wrap_lines=False,
            right_margins=[ScrollbarMargin(display_arrows=True)],
        )

        input_row = VSplit(
            [
                Window(
                    FormattedTextControl(HTML("<style class='prompt'>› </style>")),
                    width=2,
                    dont_extend_width=True,
                    height=1,
                ),
                self.input_window,
            ],
            height=1,
            padding=0,
        )

        root = HSplit(
            [
                self.log_window,
                Window(FormattedTextControl(self._input_hint), height=1, style="class:separator"),
                input_row,
                Window(
                    FormattedTextControl(self._toolbar_text),
                    height=1,
                    dont_extend_height=True,
                    style="class:toolbar",
                ),
            ]
        )

        self.input_buffer.on_text_changed += lambda _: setattr(self, "_last_key", time.monotonic())
        self.kb = KeyBindings()
        from agent_sim.ui.editing import add_editing_bindings
        add_editing_bindings(self.kb)

        @self.kb.add("c-k")
        def _stop_tool(event) -> None:
            self._append("\n" + self.control.request_tool_cancel() + "\n")

        @self.kb.add("escape")
        def _esc(event) -> None:
            self.input_buffer.text = ""

        @self.kb.add("c-p")
        def _stop_turn(event) -> None:
            self.control.request_cancel()
            self._append("\n⏹ " + t("keys.stopping") + "\n")

        @self.kb.add("pageup")
        def _page_up(event) -> None:
            self.layout.focus(self.log_window)
            self.log_buffer.cursor_up(count=15)

        @self.kb.add("pagedown")
        def _page_down(event) -> None:
            self.layout.focus(self.log_window)
            self.log_buffer.cursor_down(count=15)

        @self.kb.add("c-end")
        def _follow(event) -> None:
            self.layout.focus(self.input_window)
            self.log_buffer.cursor_position = len(self.log_buffer.text)

        @self.kb.add("c-c")
        def _ctrl_c(event) -> None:
            if self.control.cancelled:
                event.app.exit(exception=KeyboardInterrupt)  # pressed again while the turn is still ending: the program ends
                return
            _stop_turn(event)

        @self.kb.add("enter")
        def _enter(event) -> None:
            self._last_key = time.monotonic()
            if self._asked:
                return  # meant for the message, not for the question that has just come up
            text = self.input_buffer.text.strip()
            self.input_buffer.reset()
            if text.startswith("/"):
                response = self.control.handle_runtime_command(text)
                if response is not None:
                    self._append("\n" + response + "\n")
                    return
            if self._pending_prompt is not None:
                kind, default, future = self._pending_prompt
                if kind in ("confirm", "tool_confirm", "mcp_change", "path_read_confirm", "path_write_confirm"):
                    if not text:
                        answer = default
                    elif normalize_answer(text) == "y":
                        answer = True
                    elif normalize_answer(text) == "n":
                        answer = False
                    elif normalize_answer(text) == "a" and kind != "confirm":
                        answer = "a"
                    elif normalize_answer(text) == "r":
                        answer = "r"
                    else:
                        self._append("\n" + t("tui.typeAllow" if kind != "confirm" else "tui.type") + "\n", prompt=True)
                        return
                else:
                    answer = text
                if not future.done():
                    future.set_result(answer)
                return
            if text:
                self._append("\n" + self.control.say(text) + "\n")

        self.layout = Layout(root, focused_element=self.input_window)

    def _toolbar_text(self) -> Any:
        parts = []
        for label in self._generating.values():
            parts.append(("class:toolbar-hint", " · " + label + " "))
        return parts + list(self.control.toolbar_parts())

    def _input_hint(self):
        if self._pending_prompt is not None:
            kind = self._pending_prompt[0]
            if kind in ("tool_confirm", "mcp_change", "path_read_confirm", "path_write_confirm"):
                return t("tui.hintAllow")
            if kind == "confirm":
                return t("tui.hintConfirm")
            return t("tui.hintAnswer")
        return t("tui.hintMessage")

    def _append(self, text: str, kind: str = "plain", *, prompt=False) -> None:
        if not text:
            return
        if (self._pending_prompt is not None or self._asked) and not prompt:
            self._deferred_log.append((text, kind))
            return
        self._transcript.append(text, kind)
        self._log_dirty = True
        if self._app is None:
            self._refresh_log()
        else:
            self._app.invalidate()

    def _refresh_log(self, app=None) -> None:
        app = app or self._app
        width = max(12, app.output.get_size().columns - 1) if app else 88
        if not self._log_dirty and width == self._log_width:
            return
        new, lines = self._transcript.render(width)
        self._log_lexer.update(lines)
        follow = not hasattr(self, "layout") or not self.layout.has_focus(self.log_window)
        cursor = len(new) if follow else min(self.log_buffer.cursor_position, len(new))
        self.log_buffer.set_document(Document(text=new, cursor_position=cursor), bypass_readonly=True)
        self._log_dirty = False
        self._log_width = width

    def _close_thinking(self) -> None:
        if self._thinking_open:
            self._append("\n")
            self._thinking_open = False

    def _handle_event(self, event: StreamEvent) -> None:
        if event.type == "status":
            payload = event.payload or {}
            if isinstance(payload, dict):
                self.control.update_stats(
                    model_name=str(payload.get("model") or self.control.model_name),
                    ctx_limit=int(payload.get("ctx_limit") or 0) or None,
                )
            return

        if event.type == "thinking":
            chunk = self._tags.feed(str(event.payload or ""))
            if not self._thinking_open:
                self._append(f"\n── {t('view.thinking')} ──\n")
                self._thinking_open = True
            self._append(chunk, kind="markdown")
            return

        if event.type == "thinking_done":
            self._close_thinking()
            return

        if event.type == "tool_args":
            self._close_thinking()
            payload = event.payload if isinstance(event.payload, dict) else {}
            name = str(payload.get("name") or "tool")
            from agent_sim.core.tool_args_stream import tool_argument_path
            path = payload.get("path") or tool_argument_path(str(payload.get("args_partial") or ""))
            key = payload.get("call_id") or payload.get("index", 0)
            filename = str(path).replace("\\", "/").rsplit("/", 1)[-1]
            self._generating[key] = f"{filename} · {name} · {path}" if path else name
            delta = str(payload.get("delta") or "")
            if not getattr(self, "_tool_args_open", False):
                self._tool_args_open = True
                self._append(f"\n── {t('view.generating', name=name)} ──\n")
            if delta:
                self._append(delta)
            return

        if event.type == "tool_call":
            self._generating.clear()
            self._close_thinking()
            if getattr(self, "_tool_args_open", False):
                self._append("\n")
                self._tool_args_open = False
            self._append("\n" + _format_tool_call(event.payload) + "\n")
            return

        if event.type == "tool_result":
            self._close_thinking()
            broken = event.payload.get("name") in notices.BROKEN
            self._append(("⚠ " + notices.broken_step(event.payload.get("content")) if broken else _format_tool_result(event.payload)) + "\n\n")
            return

        if event.type == "content":
            payload = str(event.payload or "")
            if not payload:
                return
            self._close_thinking()
            self.control.partial_content = (self.control.partial_content or "") + payload
            self._append(payload, kind="markdown")
            return

        if event.type == "cancelled":
            self._close_thinking()
            self.control.outcome = "cancelled"
            self._append("\n⏹ " + t("keys.interrupted") + "\n")
            return

        if event.type == "ended":
            self._close_thinking()
            self.control.outcome = str((event.payload or {}).get("reason") or "empty")
            self._append("\n⚠ " + notices.ended(event.payload) + "\n")
            return

        if event.type == "done":
            self._generating.clear()
            self._close_thinking()
            self._result = str(event.payload or "")
            return

        if event.type == "stats":
            self._close_thinking()
            s = event.payload or {}
            self.control.update_stats(
                model_name=str(s.get("model") or self.control.model_name),
                in_tok=int(s.get("in_tok") or 0),
                ctx_limit=int(s.get("ctx_limit") or 0) or None,
            )
            model = s.get("model") or self.control.model_name
            ctx_limit = s.get("ctx_limit") or 0
            in_tok = s.get("in_tok") or 0
            ctx_part = f"ctx {in_tok}/{ctx_limit}" if ctx_limit else f"in {in_tok}"
            line = (
                f"\n—— {model} | {s.get('elapsed', 0)}s | "
                f"{s.get('tps', 0)} tok/s | {ctx_part} | out {s.get('out_tok', 0)}"
                f"{format_cache_stats_suffix(s)}"
            )
            if s.get("cancelled"):
                line += " | " + t("view.stopped")
            self._append(line + " ——\n")
            return

        if event.type == "error":
            self._close_thinking()
            self.control.outcome = "error"
            self._append("\n✖ " + "\n  ".join(notices.refused(event.payload, self.control.model_name)) + "\n")
            self._result = self._result or str(event.payload or "")

    async def _ask(self, kind, message, default):
        async with self._prompt_lock:
            suffix = " [y/n/a/r]" if kind in ("tool_confirm", "mcp_change", "path_read_confirm", "path_write_confirm") else " [y/n/r]" if kind == "confirm" else ""
            color = "magenta" if kind == "path_write_confirm" else "cyan" if kind == "path_read_confirm" else "yellow"
            self._append("\n" + t("tui.toolQuestion") + suffix + "\n" + message + "\n", kind="permission:" + color, prompt=True)
            draft = None
            try:
                draft = await self._keyboard_rests()
                future = asyncio.get_running_loop().create_future()
                self._pending_prompt = (kind, default, future)
                self.layout.focus(self.input_window)
                if self._app is not None:
                    self._app.invalidate()  # the line under the question names its keys now
                return await future
            finally:
                self._pending_prompt = None
                if draft is not None:
                    self.input_buffer.document = Document(draft, len(draft))
                if self._app is not None:
                    self._app.invalidate()
                deferred, self._deferred_log = self._deferred_log, []
                for text, kind in deferred:
                    self._append(text, kind)

    async def _keyboard_rests(self) -> str:
        """The question is on the screen. What is typed until the keyboard rests belongs to the message being written; it is set
        aside then, and returned."""
        shown, empty = time.monotonic(), not self.input_buffer.text
        self._asked = True
        try:
            while self._app is not None and self._app.is_running:
                rest = QUIET - (time.monotonic() - max(shown, self._last_key))
                if rest <= 0:
                    break
                await asyncio.sleep(min(rest, 0.05))
        finally:
            self._asked = False
        draft = self.input_buffer.text
        self.input_buffer.reset()
        return "" if empty and normalize_answer(draft) in ("y", "n", "a", "r") else draft  # an answer given too soon

    def _ask_from_worker(self, kind, message, default, check=None):
        if threading.get_ident() == self._ui_thread:
            raise RuntimeError("A synchronous tool prompt cannot run on the UI thread")
        from agent_sim.core.tool_control import _current_tool_call

        call = _current_tool_call.get()
        future = asyncio.run_coroutine_threadsafe(self._ask(kind, message, default), self._loop)
        while True:
            if check is not None and check():
                future.cancel()
                return True
            try:
                return future.result(timeout=0.1)
            except concurrent.futures.CancelledError:
                return False if kind in ("confirm", "tool_confirm", "mcp_change") else ""
            except concurrent.futures.TimeoutError:
                if self.control.cancel.is_set() or (call and call.stop_requested.is_set()) or self._loop.is_closed():
                    future.cancel()
                    return False if kind in ("confirm", "tool_confirm", "mcp_change") else ""

    async def run_stream(self, stream: AsyncIterator[StreamEvent]) -> str:
        from agent_sim.ui.prompt_bridge import prompt_handler

        self.control.status_text = t("keys.hint")
        self._loop = asyncio.get_running_loop()
        self._ui_thread = threading.get_ident()
        # A tool's own thread may be the one that waits for the model's server.
        notices.listen(self.control, lambda text: self._loop.call_soon_threadsafe(self._append, "\n⏳ " + text + "\n"))
        # Capture the real console output before redirecting tool prints to the log pane.
        self._app = Application(layout=self.layout, key_bindings=self.kb, style=TURN_STYLE,
                                full_screen=True, mouse_support=False, min_redraw_interval=0.05,
                                before_render=self._refresh_log)
        owner = self

        class LogOutput:
            encoding = "utf-8"

            def write(self, text):
                if text and not owner._loop.is_closed():
                    owner._loop.call_soon_threadsafe(owner._append, text)
                return len(text)

            def flush(self):
                pass

            def isatty(self):
                return False

        async def consume():
            try:
                async for event in stream:
                    self._handle_event(event)
            except BaseException as exc:
                self._stream_error = exc
                self._append("\n✖ " + t("error", error=exc) + "\n")
            finally:
                await asyncio.sleep(0.05)
                if self._app.is_running:
                    self._app.exit()

        with prompt_handler(self._ask_from_worker), redirect_stdout(LogOutput()), redirect_stderr(LogOutput()):
            keep_writers()
            consumer = asyncio.create_task(consume())
            try:
                await self._app.run_async()
            finally:
                self.control.draft = self.input_buffer.text  # what was not sent yet stays in the message line
                if self._pending_prompt is not None:
                    self._pending_prompt[2].cancel()
                await end_task(consumer)
        self._refresh_log()
        log = self.log_buffer.text
        if log.strip():
            fragments = []
            for index, line in enumerate(self._log_lexer.lines):
                if index:
                    fragments.append(("", "\n"))
                fragments.extend(line)
            print_formatted_text(FormattedText(fragments), end="" if log.endswith("\n") else "\n",
                                 output=self._app.output)
        if self._stream_error is not None:
            raise self._stream_error
        return self._result or log
