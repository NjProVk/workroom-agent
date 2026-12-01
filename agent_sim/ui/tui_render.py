"""Rich Markdown rendered as prompt_toolkit fragments, only for the optional TUI."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from io import StringIO
import re

from prompt_toolkit.lexers import Lexer
from rich.console import Console
from rich.markdown import Markdown
from rich.style import Style
from rich.text import Text
from rich.panel import Panel

_ANSI = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


@lru_cache(maxsize=1024)
def _prompt_style(style: Style | None) -> str:
    if not style:
        return ""
    parts = []
    for name, color in (("fg", style.color), ("bg", style.bgcolor)):
        if color and not color.is_default:
            red, green, blue = color.get_truecolor()
            if style.dim and name == "fg":
                red, green, blue = (int(channel * 0.7) for channel in (red, green, blue))
            parts.append(f"{name}:#{red:02x}{green:02x}{blue:02x}")
    if style.dim and not style.color:
        parts.append("fg:#888888")
    for attr in ("bold", "italic", "underline", "reverse", "strike"):
        if getattr(style, attr):
            parts.append(attr)
    return " ".join(parts)


@dataclass
class _Block:
    kind: str
    text: str
    width: int = 0
    fragments: list | None = None


class Transcript:
    """Cache finished blocks; only the changing Markdown block is parsed again."""

    def __init__(self):
        self.blocks: list[_Block] = []
        self.size = 0
        self.console = Console(file=StringIO(), force_terminal=True, color_system="truecolor",
                               highlight=False, markup=False, legacy_windows=False)

    def append(self, text: str, kind: str = "plain") -> None:
        # Tool stdout and model text may contain terminal controls; they must stay in the log pane.
        text = _CONTROL.sub("", _ANSI.sub("", text.replace("\r\n", "\n").replace("\r", "\n")))
        if not text:
            return
        self.size += len(text)
        if self.blocks and self.blocks[-1].kind == kind and not kind.startswith("permission:"):
            self.blocks[-1].text += text
            self.blocks[-1].fragments = None
        else:
            self.blocks.append(_Block(kind, text))
        if self.size > 120_000:
            while len(self.blocks) > 1 and self.size > 100_000:
                self.size -= len(self.blocks.pop(0).text)
            if self.size > 120_000:
                block = self.blocks[0]
                block.text = block.text[-100_000:]
                block.fragments = None
                self.size = len(block.text)

    def render(self, width: int) -> tuple[str, list[list[tuple[str, str]]]]:
        width = max(12, width)
        options = self.console.options.update(width=width)
        lines: list[list[tuple[str, str]]] = [[]]
        for block in self.blocks:
            if block.fragments is None or block.width != width:
                if block.kind.startswith("permission:"):
                    renderable = Panel(Text(block.text), border_style=block.kind.split(":", 1)[1])
                else:
                    renderable = (Markdown(block.text, hyperlinks=False, inline_code_lexer="text")
                                  if block.kind == "markdown" else Text(block.text, end=""))
                block.fragments = [(_prompt_style(segment.style), segment.text)
                                   for segment in self.console.render(renderable, options)
                                   if not segment.control]
                block.width = width
            for style, text in block.fragments:
                parts = text.split("\n")
                for index, part in enumerate(parts):
                    if index:
                        lines.append([])
                    if part:
                        lines[-1].append((style, part))
        plain = "\n".join("".join(text for _, text in line) for line in lines)
        return plain, lines


class TranscriptLexer(Lexer):
    def __init__(self):
        self.lines: list[list[tuple[str, str]]] = [[]]
        self.revision = 0

    def update(self, lines):
        self.lines = lines
        self.revision += 1

    def lex_document(self, document):
        lines = self.lines
        return lambda number: lines[number] if 0 <= number < len(lines) else []

    def invalidation_hash(self):
        return self.revision
