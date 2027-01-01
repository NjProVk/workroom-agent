"""Rich console streaming with an in-Live › footer for cancel/inject."""
from __future__ import annotations

from agent_sim.core.i18n import t

import re
import asyncio
import threading
import time
from contextlib import contextmanager
from typing import AsyncIterator, Callable, Iterator

from rich.console import Console, Group
from rich.live import Live
from rich.markdown import Markdown
from rich.markup import escape as markup_escape
from rich.panel import Panel
from rich.text import Text

from agent_sim.core import StreamEvent
from agent_sim.core.llm_stream import format_cache_stats_suffix
from agent_sim.core.run_control import RunControl, end_task
from agent_sim.core.debug import ignored as _ignored
from agent_sim.core.vocabulary import encoding
from agent_sim.ui import notices
from agent_sim.ui.live_keys import LiveKeys, keep_writers

console = Console()
cl100k_base = encoding()

# Active stream UI hooks — ask_user / Confirm must suspend Live + key thread
# or panels get half-erased and the key thread takes what is typed as the answer.
_stream_suspend: Callable[[], None] | None = None
_stream_resume: Callable[[], None] | None = None
_live_keys: LiveKeys | None = None  # the keyboard of the turn in progress
_stream_suspend_depth = 0
_stream_suspend_lock = threading.Lock()


@contextmanager
def suspend_stream_ui() -> Iterator[None]:
    """Stop Live footer and release keyboard while nested Rich prompts run."""
    global _stream_suspend_depth
    with _stream_suspend_lock:
        _stream_suspend_depth += 1
        first = _stream_suspend_depth == 1
        suspend = _stream_suspend
        resume = _stream_resume
    if first and suspend is not None:
        try:
            suspend()
        except Exception as error:
            _ignored("ui/console.py:50", error)
    try:
        yield
    finally:
        with _stream_suspend_lock:
            _stream_suspend_depth = max(0, _stream_suspend_depth - 1)
            last = _stream_suspend_depth == 0
            resume = _stream_resume
        if last and resume is not None:
            try:
                resume()
            except Exception as error:
                _ignored("ui/console.py:62", error)


def question_shown(over: Callable[[], bool] = lambda: False) -> None:
    """A question is on the screen now: it may be answered once the keyboard rests (LiveKeys.settle). over: the question is
    not waited for any more."""
    keys = _live_keys
    if keys is not None:
        keys.settle(over)
        return
    # Asked between two turns (on leaving): what was typed before it is nobody's message.
    keys = LiveKeys(RunControl())
    keys.start()
    try:
        keys.settle(over)
    finally:
        keys.stop()


_THINK_BLOCK = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
_THINK_OPEN = re.compile(r"<think>", re.IGNORECASE)
_HTML_TAG = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9_-]*)(\s[^>]*)?>")
_CODE_FENCE = re.compile(r"(```[\s\S]*?```)")
_LEADING_WS = re.compile(r"(?m)^([ \t]+)")


def _escape_think_literal(raw: str) -> str:
    esc = raw.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return _LEADING_WS.sub(lambda m: "\u00a0" * len(m.group(1)), esc)


def _escape_html_tags(text: str) -> str:
    return _HTML_TAG.sub(
        lambda m: f"&lt;{m.group(1)}{m.group(2)}{m.group(3) or ''}&gt;",
        text,
    )


def _protect_think_blocks(text: str) -> str:
    pieces: list[str] = []
    pos = 0
    for m in _THINK_BLOCK.finditer(text):
        pieces.append(text[pos:m.start()])
        pieces.append(_escape_think_literal(m.group(0)))
        pos = m.end()
    tail = text[pos:]
    open_m = _THINK_OPEN.search(tail)
    if open_m:
        pieces.append(tail[: open_m.start()])
        pieces.append(_escape_think_literal(tail[open_m.start():]))
    else:
        pieces.append(tail)
    return "".join(pieces)


def _render_assistant_text(text: str):
    if not text:
        return Text("")
    pieces: list[str] = []
    for part in _CODE_FENCE.split(text):
        if part.startswith("```"):
            pieces.append(part)
        else:
            pieces.append(_escape_html_tags(_protect_think_blocks(part)))
    return Markdown("".join(pieces))


def format_tool_call_summary(payload: dict) -> str:
    """Compact tool-call line — never dump huge write_file content into one repr."""
    name, word = payload.get("name", "?"), t("view.tool")
    args = payload.get("args", {}) or {}
    if not isinstance(args, dict):
        return f"[{word}: {name}({args!r})]"

    if name == "write_file":
        path = args.get("path", "?")
        content = str(args.get("content", ""))
        n_lines = content.count("\n") + (1 if content else 0)
        return f"[{word}: write_file(path={path!r}, {t('view.size', lines=n_lines, chars=len(content))})]"

    if name == "edit_file":
        path = args.get("path", "?")
        old_s = str(args.get("old_string", ""))
        new_s = str(args.get("new_string", ""))
        return (
            f"[{word}: edit_file(path={path!r}, "
            f"old=<{len(old_s)} chars>, new=<{len(new_s)} chars>, "
            f"replace_all={args.get('replace_all', False)})]"
        )

    if name == "create_directory":
        return f"[{word}: create_directory(path={args.get('path', '?')!r})]"

    parts: list[str] = []
    for k, v in args.items():
        s = repr(v)
        if len(s) > 140:
            s = s[:140] + "…'"
        parts.append(f"{k}={s}")
    return f"[{word}: {name}({', '.join(parts)})]"


# Back-compat alias used inside this module
_format_tool_call = format_tool_call_summary


def format_tool_args_preview(name: str, args_partial: str) -> str:
    """
    Human-readable preview of partially-streamed tool JSON args.
    For write_file, show path + decoding content string as it grows.
    """
    if not args_partial:
        return ""

    if name in ("write_file", "edit_file"):
        from agent_sim.core.tool_args_stream import tool_argument_path
        path = tool_argument_path(args_partial)

        field = "content" if name == "write_file" else "new_string"
        key = f'"{field}"'
        idx = args_partial.find(key)
        if idx >= 0:
            colon = args_partial.find(":", idx + len(key))
            if colon >= 0:
                rest = args_partial[colon + 1 :].lstrip()
                if rest.startswith('"'):
                    body = _unescape_partial_json_string(rest[1:])
                    header = f"path: {path}\n\n" if path else ""
                    return header + body

        if path:
            return f"path: {path}\n\n{args_partial}"
    return args_partial


def tool_stream_title(name: str, preview: str) -> str:
    path = next((line[5:].strip() for line in preview.splitlines()[:3] if line.startswith("path:")), "")
    filename = path.replace("\\", "/").rsplit("/", 1)[-1]
    return f"{name} · {filename} · {path}" if path else name

def _unescape_partial_json_string(raw: str) -> str:
    """Decode a possibly-incomplete JSON string body (no closing quote yet)."""
    out: list[str] = []
    i = 0
    n = len(raw)
    while i < n:
        c = raw[i]
        if c == '"':
            break
        if c == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            mapping = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\", "/": "/"}
            if nxt in mapping:
                out.append(mapping[nxt])
                i += 2
                continue
            if nxt == "u" and i + 5 < n:
                try:
                    out.append(chr(int(raw[i + 2 : i + 6], 16)))
                    i += 6
                    continue
                except ValueError:
                    pass
            out.append(nxt)
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


_EXT_LEXER = {
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".js": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".jsx": "jsx",
    ".json": "json",
    ".md": "markdown",
    ".py": "python",
    ".sh": "bash",
    ".ps1": "powershell",
    ".xml": "xml",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".sql": "sql",
}


def stream_file_write_preview(
    path: str,
    content: str,
    *,
    title: str = "",
    written: str | None = None,
) -> None:
    """
    Stream file content into the console while a write is about to happen. written: the whole of what the file
    will hold, when the content shown is only the change of it.

    Safe with Live stream UI (uses suspend_stream_ui). Does not change StreamEvent flow.
    """
    from pathlib import Path as _Path

    from rich.syntax import Syntax

    title = title or t("view.writing" if written is None else "view.changes")
    n_chars = len(content)
    whole = content if written is None else written
    size = t("view.size", lines=len(whole.splitlines()), chars=len(whole))
    lexer = _EXT_LEXER.get(_Path(path).suffix.lower(), "text") if written is None else "diff"

    # Cap how much we animate for huge payloads
    max_show = 16_000
    show = content if n_chars <= max_show else content[:max_show]
    truncated = n_chars > max_show
    lines = show.splitlines(keepends=True)
    total = max(len(lines), 1)
    batch = max(1, min(20, total // 50 or 1))
    # Soft pacing so large files feel live (~1.2s total max)
    delay = min(0.025, 1.2 / max(total / batch, 1)) if n_chars > 800 else 0.0
    window = 28

    with suspend_stream_ui():
        console.print(
            Panel(
                Text.from_markup(
                    f"[bold]{markup_escape(str(path))}[/bold]"
                    f"  |  {size}"
                ),
                title=f"[cyan]{title}[/cyan]",
                border_style="cyan",
            )
        )

        accumulated = ""
        # transient=True: animate during write, do not leave a huge code panel in history
        with Live(console=console, refresh_per_second=20, transient=True) as live:
            keep_writers()
            for i in range(0, len(lines), batch):
                accumulated += "".join(lines[i : i + batch])
                all_shown = accumulated.splitlines()
                start_line = max(1, len(all_shown) - window + 1)
                tail = "\n".join(all_shown[-window:])
                done = min(i + batch, len(lines))
                try:
                    body = Syntax(
                        tail,
                        lexer,
                        theme="monokai",
                        line_numbers=True,
                        word_wrap=True,
                        start_line=start_line,
                    )
                except Exception:
                    body = Text(tail)
                live.update(
                    Panel(
                        body,
                        title=(
                            f"[cyan]{title}[/cyan]  "
                            f"{done}/{len(lines)}"
                        ),
                        border_style="cyan",
                    )
                )
                if delay:
                    time.sleep(delay)

        if truncated:
            console.print(
                f"[dim]{t('view.cut', shown=max_show, chars=n_chars)}[/dim]",
                markup=True,
            )
        console.print(
            f"[green]{t('view.wrote', path=markup_escape(str(path)))}[/green] "
            f"[dim]({size})[/dim]",
            markup=True,
        )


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
        _ignored("ui/console.py:340", error)
    from agent_sim.core.tool_results import result_words
    content = result_words(content, f"[{t('view.image')}]")
    if len(content) > 500:
        content = content[:500] + "..."
    return f"[{t('view.toolResult', name=name)}]\n{content}"


def _window_text(text: str, max_lines: int = 14) -> str:
    """Keep Live body short so the › footer is never ellipsis-cropped."""
    lines = text.splitlines() or [""]
    if len(lines) <= max_lines:
        return text
    hidden = len(lines) - max_lines
    return t("view.above", count=hidden) + "\n" + "\n".join(lines[-max_lines:])


def _tool_args_finalize_panel(name: str, text: str):
    """
    Compact scrollback residue after tool-arg streaming.

    NEVER dump the full generated body (esp. write_file) — that already streams
    again in the post-confirm Writing file panel.
    """
    n_chars = len(text)
    n_lines = text.count("\n") + (1 if text else 0)
    # File-writing tools: one-line summary only (no code in history)
    if name in ("write_file", "edit_file", "create_directory"):
        path_line = ""
        for line in text.splitlines()[:3]:
            if line.startswith("path:"):
                path_line = line.strip()
                break
        detail = path_line or t("view.size", lines=n_lines, chars=n_chars)
        return Text.assemble((t("view.generated", name=name), "dim"), f"  {detail}")
    # Other tools: keep a short windowed snapshot only
    shown = _window_text(text, 10)
    return Panel(
        markup_escape(shown),
        title=(
            f"[cyan]{markup_escape(t('view.generated', name=name))}[/cyan] "
            f"[dim]{t('view.size', lines=n_lines, chars=n_chars)}[/dim]"
        ),
        border_style="cyan",
    )



def _tell(text: str, style: str) -> None:
    """A notice as it stands: the terminal wraps it by itself, and a path or a command in it can be copied whole."""
    console.print(Text(text, style=style), soft_wrap=True)


async def print_stream(
    stream: AsyncIterator[StreamEvent],
    control: RunControl | None = None,
    use_live: bool = True,
) -> str:
    global _stream_suspend, _stream_resume, _stream_suspend_depth, _live_keys

    full_content = ""
    current_block = ""
    current_thinking = ""
    current_tool_args = ""
    current_tool_name = "tool"
    live: Live | None = None
    mode: str | None = None  # "thinking" | "content" | "tool_args" | "footer"
    is_first_event = True
    chunks_received = 0
    active_generation_time = 0.0
    last_event_time = None
    current_tps = 0.0
    want_footer_after_suspend = False

    keys = LiveKeys(control)
    keys.start()
    tags = notices.PlanTags()
    live_transient = False

    def renderable():
        footer = keys.footer_text(current_tps)
        if mode == "thinking":
            shown = _window_text(current_thinking, 14)
            title = f"[dim]{t('view.thinking')}[/dim] [dim grey]({current_tps:.1f} t/s)[/dim grey]"
            body = Panel(
                markup_escape(shown + " ▋"),
                title=title,
                border_style="dim",
            )
            return Group(body, Text(""), footer)
        if mode == "tool_args":
            shown = _window_text(current_tool_args, 18)
            title = (
                f"[cyan]{markup_escape(t('view.generating', name=tool_stream_title(current_tool_name, current_tool_args)))}[/cyan] "
                f"[dim grey]({current_tps:.1f} t/s)[/dim grey]"
            )
            body = Panel(
                markup_escape(shown + " ▋"),
                title=title,
                border_style="cyan",
            )
            return Group(body, Text(""), footer)
        if mode == "content":
            shown = _window_text(current_block, 16)
            body = Group(
                _render_assistant_text(shown + " ▋"),
                Text(""),
                Text(f"⚡ {current_tps:.1f} tok/s", style="dim grey"),
            )
            return Group(body, Text(""), footer)
        # footer-only (transient) — never committed to scrollback
        return footer

    def ensure_live(new_mode: str) -> None:
        nonlocal live, mode, current_block, current_thinking, current_tool_args, live_transient
        if live is not None and mode == new_mode:
            live.update(renderable())
            return
        # Close previous Live. Footer-only / tool_args are transient → no code dump.
        tool_args_summary = None
        if live is not None:
            if mode == "tool_args":
                if current_tool_args:
                    tool_args_summary = _tool_args_finalize_panel(
                        current_tool_name, current_tool_args
                    )
                try:
                    live.update(Text(""))
                except Exception as error:
                    _ignored("ui/console.py:630", error)
            elif mode == "footer" or live_transient:
                try:
                    live.update(Text(""))
                except Exception as error:
                    _ignored("ui/console.py:635", error)
            elif mode == "thinking" and current_thinking:
                # Finalize WITHOUT footer (avoids duplicate › stuck above)
                live.update(
                    Panel(
                        markup_escape(current_thinking),
                        title=f"[dim]{t('view.thinking')}[/dim]",
                        border_style="dim",
                    )
                )
            elif mode == "content" and current_block:
                live.update(_render_assistant_text(current_block))
            live.stop()
            live = None
            if mode == "thinking":
                current_thinking = ""
            if mode == "tool_args":
                current_tool_args = ""
                if tool_args_summary is not None:
                    console.print(tool_args_summary)
            if mode == "content":
                current_block = ""
        mode = new_mode
        # tool_args Live is transient: streaming window must NOT leave full code in history
        live_transient = new_mode in ("footer", "tool_args")
        live = Live(
            renderable(),
            console=console,
            refresh_per_second=12,
            transient=live_transient,
            vertical_overflow="crop",
        )
        live.start()
        keep_writers()

    def stop_live(finalize: bool = True, keep_footer: bool = False) -> None:
        nonlocal live, mode, current_block, current_thinking, current_tool_args, live_transient
        if live is None:
            mode = None
            if keep_footer:
                ensure_live("footer")
            return

        tool_args_summary = None
        if mode == "tool_args":
            # Transient Live would erase any in-Live finalize — print a compact
            # one-liner AFTER stop instead of dumping the full generated body.
            if finalize and current_tool_args:
                tool_args_summary = _tool_args_finalize_panel(
                    current_tool_name, current_tool_args
                )
            try:
                live.update(Text(""))
            except Exception as error:
                _ignored("ui/console.py:688", error)
        elif mode == "footer" or live_transient:
            try:
                live.update(Text(""))
            except Exception as error:
                _ignored("ui/console.py:693", error)
        elif finalize:
            if mode == "thinking" and current_thinking:
                live.update(
                    Panel(
                        markup_escape(current_thinking),
                        title=f"[dim]{t('view.thinking')}[/dim]",
                        border_style="dim",
                    )
                )
            elif mode == "content" and current_block:
                live.update(_render_assistant_text(current_block))
            else:
                live.update(Text(""))

        live.stop()
        live = None
        prev = mode
        mode = None
        live_transient = False
        if prev == "thinking":
            current_thinking = ""
        if prev == "tool_args":
            current_tool_args = ""
            if tool_args_summary is not None:
                console.print(tool_args_summary)
        if prev == "content":
            current_block = ""
        if keep_footer:
            ensure_live("footer")

    def suspend_ui() -> None:
        # Pause key thread always (safe from any thread). Live is cleared on
        # tool_call in the async loop; if somehow still active, stop best-effort.
        keys.pause()
        try:
            stop_live(finalize=True, keep_footer=False)
        except Exception as error:
            _ignored("ui/console.py:731", error)

    def resume_ui() -> None:
        keys.resume()
        # Do not start Live from a worker thread (ask_user runs in to_thread).
        # footer_pump restores the › line on the asyncio loop.
        nonlocal want_footer_after_suspend
        want_footer_after_suspend = True

    _stream_suspend = suspend_ui
    _stream_resume = resume_ui
    _live_keys = keys
    if control:
        notices.listen(control, lambda text: _tell("⏳ " + text, "yellow"))

    async def footer_pump() -> None:
        nonlocal want_footer_after_suspend
        while True:
            if (
                want_footer_after_suspend
                and _stream_suspend_depth == 0
                and not keys.paused
            ):
                want_footer_after_suspend = False
                if live is None:
                    try:
                        ensure_live("footer")
                    except Exception as error:
                        _ignored("ui/console.py:758", error)
            if (
                live is not None
                and keys.dirty
                and not keys.paused
                and _stream_suspend_depth == 0
            ):
                keys.dirty = False
                try:
                    live.update(renderable())
                except Exception as error:
                    _ignored("ui/console.py:769", error)
            await asyncio.sleep(0.05)

    pump_task = asyncio.create_task(footer_pump())

    try:
        async for event in stream:
            from agent_sim.core.confirmation import confirmation_active
            while confirmation_active():
                await asyncio.sleep(0.02)
            if is_first_event:
                console.print()
                is_first_event = False

            if event.type in ("thinking", "content", "tool_args"):
                now = time.time()
                if last_event_time is not None:
                    active_generation_time += now - last_event_time
                last_event_time = now
                if event.type == "tool_args":
                    delta = ""
                    if isinstance(event.payload, dict):
                        delta = str(event.payload.get("delta") or "")
                    tok_src = delta or str(event.payload or "")
                else:
                    tok_src = str(event.payload or "")
                estimated_tokens = len(cl100k_base.encode(tok_src)) if tok_src else 1
                chunks_received += max(estimated_tokens, 1)
                current_tps = (
                    chunks_received / active_generation_time if active_generation_time > 0.1 else 0.0
                )
            else:
                last_event_time = None

            if event.type == "status":
                payload = event.payload or {}
                if control and isinstance(payload, dict):
                    control.update_stats(
                        model_name=str(payload.get("model") or control.model_name),
                        ctx_limit=int(payload.get("ctx_limit") or 0) or None,
                        in_tok=int(payload.get("in_tok") or 0) or None,
                    )
                if _stream_suspend_depth == 0:
                    ensure_live("footer")
                continue

            if event.type == "thinking":
                current_thinking += tags.feed(str(event.payload or ""))
                if _stream_suspend_depth == 0:
                    ensure_live("thinking")

            elif event.type == "thinking_done":
                current_thinking += tags.rest()
                stop_live(finalize=True, keep_footer=_stream_suspend_depth == 0)

            elif event.type == "tool_args":
                # Stream tool JSON args as the model generates them (before confirm)
                payload = event.payload if isinstance(event.payload, dict) else {}
                new_name = str(payload.get("name") or current_tool_name or "tool")
                partial = str(payload.get("args_partial") or "")
                # New tool call (or explicit reset) — do not keep previous tool's JSON
                if payload.get("reset") or new_name != current_tool_name:
                    if mode == "tool_args" and current_tool_args and new_name != current_tool_name:
                        # Finalize previous tool panel before starting the next
                        stop_live(finalize=True, keep_footer=False)
                    current_tool_name = new_name
                else:
                    current_tool_name = new_name
                current_tool_args = format_tool_args_preview(current_tool_name, partial)
                if _stream_suspend_depth == 0:
                    ensure_live("tool_args")

            elif event.type == "tool_call":
                # Always drop Live before tools — Confirm/ask_user fight Live redraws.
                stop_live(finalize=True, keep_footer=False)
                current_tool_args = ""
                current_tool_name = "tool"
                console.print(markup_escape(_format_tool_call(event.payload)), style="dim yellow")

            elif event.type == "tool_result":
                stop_live(finalize=True, keep_footer=False)
                current_tool_args = ""
                current_tool_name = "tool"
                if event.payload.get("name") in notices.BROKEN:
                    _tell("⚠ " + notices.broken_step(event.payload.get("content")), "yellow")
                else:
                    console.print(markup_escape(_format_tool_result(event.payload)), style="dim cyan")
                console.print()
                if _stream_suspend_depth == 0:
                    ensure_live("footer")

            elif event.type == "content":
                payload = str(event.payload or "")
                if not payload:
                    continue
                if control:
                    control.partial_content = (control.partial_content or "") + payload
                current_block += payload
                if _stream_suspend_depth == 0:
                    ensure_live("content")

            elif event.type == "cancelled":
                stop_live(finalize=True, keep_footer=False)
                if control:
                    control.outcome = "cancelled"
                _tell("\n⏹ " + t("keys.interrupted"), "yellow")

            elif event.type == "ended":
                stop_live(finalize=True, keep_footer=False)
                if control:
                    control.outcome = str((event.payload or {}).get("reason") or "empty")
                _tell("⚠ " + notices.ended(event.payload), "yellow")

            elif event.type == "done":
                stop_live(finalize=True, keep_footer=False)
                full_content = str(event.payload or "")

            elif event.type == "stats":
                stop_live(finalize=True, keep_footer=False)
                s = event.payload or {}
                if control:
                    control.update_stats(
                        model_name=str(s.get("model") or control.model_name),
                        in_tok=int(s.get("in_tok") or 0),
                        ctx_limit=int(s.get("ctx_limit") or 0) or None,
                    )
                model = s.get("model") or (control.model_name if control else "")
                model_part = f"🧠 {model}  |  " if model else ""
                ctx_limit = s.get("ctx_limit") or 0
                in_tok = s.get("in_tok") or 0
                if ctx_limit:
                    pct = min(100.0, 100.0 * in_tok / ctx_limit)
                    ctx_part = t("stats.context", used=in_tok, limit=ctx_limit, share=f"{pct:.1f}") + "  |  "
                else:
                    ctx_part = t("stats.input", tokens=in_tok) + "  |  "
                stats_str = (
                    f"{model_part}"
                    f"⏱️ {s.get('elapsed', 0)}s  |  "
                    f"⚡ {s.get('tps', 0)} tok/s  |  "
                    f"{ctx_part}"
                    f"📤 {s.get('out_tok', 0)} tok"
                    f"{format_cache_stats_suffix(s)}"
                )
                if s.get("cancelled"):
                    stats_str += "  |  ⏹ " + t("view.stopped")
                console.print(Text(stats_str, style="dim grey", justify="right"))
                console.print()


            elif event.type == "error":
                stop_live(finalize=True)
                if control:
                    control.outcome = "error"
                told, *more = notices.refused(event.payload, control.model_name if control else "")
                _tell("✖ " + told, "red")
                for line in more:
                    _tell("  " + line, "dim")
                full_content = full_content or str(event.payload or "")

    finally:
        with _stream_suspend_lock:
            _stream_suspend = None
            _stream_resume = None
            _stream_suspend_depth = 0
        _live_keys = None
        keys.stop()
        if control:
            control.draft = keys.buffer  # what was not sent yet stays in the message line
        try:
            await end_task(pump_task)
        finally:
            stop_live(finalize=True)

    return full_content


def print_markdown(text: str) -> None:
    console.print(Markdown(text))
