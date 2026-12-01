"""Shared word deletion and undo bindings for chat input buffers."""
import sys

from prompt_toolkit.filters import Condition


def delete_word(buffer, *, backward=True):
    if buffer.selection_state is not None:
        buffer.cut_selection()
    elif backward:
        offset = buffer.document.find_start_of_previous_word(count=1)
        buffer.delete_before_cursor(-offset if offset is not None else buffer.cursor_position)
    else:
        offset = buffer.document.find_next_word_ending(count=1)
        buffer.delete(offset if offset is not None else len(buffer.text) - buffer.cursor_position)


def _native_windows_input(input_source):
    if sys.platform != "win32":
        return False
    from prompt_toolkit.input.win32 import ConsoleInputReader
    return isinstance(getattr(input_source, "console_input_reader", None), ConsoleInputReader)


def add_editing_bindings(kb, *, after_delete=None):
    from prompt_toolkit.application.current import get_app
    editable = Condition(lambda: not get_app().current_buffer.read_only())

    def changed(event):
        if after_delete is not None:
            after_delete(event)

    @kb.add("c-h", filter=editable)
    @kb.add("backspace", filter=editable)
    def backspace(event):
        # Native console records: BS=0x08, Ctrl+BS=0x7f. VT input (including
        # modern Windows terminals) reverses these. Detect the actual reader,
        # not the OS; the Windows pipe input also carries VT sequences.
        word_delete = "\x7f" if _native_windows_input(event.app.input) else "\x08"
        if event.data == word_delete:
            delete_word(event.current_buffer)
        elif event.current_buffer.selection_state is not None:
            event.current_buffer.cut_selection()
        else:
            event.current_buffer.delete_before_cursor(1)
        changed(event)

    @kb.add("c-w", filter=editable)
    @kb.add("escape", "backspace", filter=editable)
    @kb.add("escape", "c-h", filter=editable)
    def backward_word(event):
        delete_word(event.current_buffer)
        changed(event)

    # Modified key protocols used by VT/Windows Terminal frontends.
    for sequence in ("[8;5u", "[127;5u", "[27;5;8~", "[27;5;127~"):
        kb.add("escape", *sequence, filter=editable)(backward_word)

    @kb.add("c-delete", filter=editable)
    def forward_word(event):
        delete_word(event.current_buffer, backward=False)
        changed(event)

    @kb.add("c-z", filter=editable, save_before=lambda event: False)
    def undo(event):
        event.current_buffer.undo()

    @kb.add("c-y", filter=editable, save_before=lambda event: False)
    def redo(event):
        event.current_buffer.redo()
