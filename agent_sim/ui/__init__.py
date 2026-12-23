"""UI: Rich console output, streaming.

Loaded when used: an app that runs the engine takes only the prompts (prompt_bridge) from here, and
the console's libraries are a good part of its start."""

_FROM = {"print_stream": "console", "format_tool_call_summary": "console", "stream_file_write_preview": "console",
         "build_idle_session": "session", "run_turn": "session"}


def __getattr__(name):
    if name not in _FROM:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from importlib import import_module
    return getattr(import_module(f"{__name__}.{_FROM[name]}"), name)


__all__ = [
    "print_stream",
    "build_idle_session",
    "run_turn",
    "format_tool_call_summary",
    "stream_file_write_preview",
]


