"""Exercise rendering and actual prompt_toolkit frames without launching a real terminal."""
import asyncio
from pathlib import Path
import sys

from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput
from prompt_toolkit.styles import Style
from prompt_toolkit.utils import get_cwidth

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from agent_sim.core.run_control import RunControl
from agent_sim.core.stream import StreamEvent
from agent_sim.ui.tui_render import Transcript
from agent_sim.ui.turn_tui import TurnTUI


def test_markdown_headings_tables_lists_and_highlighted_code():
    transcript = Transcript()
    transcript.append("# Heading\n\n**bold** and *italic* and `inline`\n\n"
                      "- first\n- second\n\n"
                      "| Name | Value |\n| --- | --- |\n| item | 42 |\n\n"
                      "```python\nprint('hello')\n```\n", "markdown")
    text, lines = transcript.render(70)
    assert "Heading" in text and "# Heading" not in text
    assert "bold" in text and "**bold**" not in text and "```" not in text
    assert "Name" in text and "42" in text and "--- |" not in text
    assert "print('hello')" in text and "first" in text and "second" in text
    styles = {style for line in lines for style, _ in line}
    assert "bold" in styles and "italic" in styles
    assert any("fg:#" in style for style in styles), "Code must keep syntax highlighting"
    for style in styles:
        Style.from_dict({"fragment": style})  # Every Rich style must be accepted by prompt_toolkit.


def test_streaming_markdown_reparses_open_fences_and_reflows_on_resize():
    transcript = Transcript()
    transcript.append("**", "markdown")
    transcript.render(80)
    transcript.append("bold**\n\n```python\nprint(1)", "markdown")
    text, _ = transcript.render(80)
    assert "bold" in text and "**bold**" not in text and "print(1)" in text
    transcript.append("\n```\n\n" + "Русский текст 日本語 " * 12, "markdown")
    wide, _ = transcript.render(80)
    narrow, _ = transcript.render(30)
    assert len(narrow.splitlines()) > len(wide.splitlines())
    assert max(get_cwidth(line) for line in narrow.splitlines()) <= 30


def test_tool_text_is_literal_and_cannot_write_terminal_controls():
    transcript = Transcript()
    transcript.append("**assistant**\n", "markdown")
    transcript.append("\n[tool]\n**literal**\n\x1b[2J\x1b]0;title\x07file.txt\n")
    text, _ = transcript.render(70)
    assert "**assistant**" not in text and "**literal**" in text
    assert "file.txt" in text and "\x1b" not in text and "\x07" not in text


def test_tui_runs_with_rendered_markdown_and_readonly_log():
    async def run():
        ui = TurnTUI(RunControl(ui_mode="tui"))

        async def events():
            for delta in ("## Answer\n\n**", "Success", "**\n\n```python\nprint(1)\n```\n"):
                yield StreamEvent(type="content", payload=delta)
                await asyncio.sleep(0.06)
            yield StreamEvent(type="done", payload="result")

        with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
            result = await asyncio.wait_for(ui.run_stream(events()), 4)
        assert result == "result"
        assert "Answer" in ui.log_buffer.text and "Success" in ui.log_buffer.text
        assert "**Success**" not in ui.log_buffer.text and "```" not in ui.log_buffer.text
        assert ui.log_buffer.read_only()
        assert ui.input_buffer.text == ""
    asyncio.run(run())
