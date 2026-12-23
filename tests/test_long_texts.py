"""What a model, a program or a site wrote is read in the app's own thread too: whatever it is, it takes no time worth a
wait. A row of dashes in a bookmarked answer, as pytest and psql print them, stopped the whole app for good."""
import time

import pytest

from sim_gui import schemes
from sim_gui.services import answer_extras, chat_titles, check_commands, memory_file, quiet_text, search, store, watchers

LONG = 60_000
SIGNS = ["-", "- ", "--- ", "|", "|-", ":-", ":---:|", "*", "**", "**a ", "* ", "_", "__a ", "~~a ", "`", "``a", "[", "[a](", "[a](b(", "![", ">", "> ", "#", " ", "\t ", "\n", " \n", "<", "a", "1", "漢", "=", "=\"",
         "<suggest>", "<suggest> ", "<choices>", "<option>", "<question>", "<handoff>", "</handoff>", "```", "Tests: ", "1 passing ", "\\", "{", "$a.", "token: ", "\"", "a_"]
READERS = {
    "bookmark": lambda text: search.bare(text, 240), "bookmark, whole": search.bare, "suggestions": answer_extras.take, "handoff": schemes.parse_handoff,
    "checks": check_commands.heard, "title": chat_titles.split, "memory file": lambda text: memory_file.read("# " + text), "watched value": watchers.number, "watched change": lambda text: watchers.difference(text, text[::-1] + "x"),
    "seam": lambda text: store.seam(text, "ab" + text), "secrets": quiet_text.masked,
}


@pytest.mark.parametrize("name", READERS)
def test_no_text_is_read_for_long(name):
    slow = {}
    for sign in SIGNS:
        for tail in ("", " x", "\0"):
            text = "<suggest>x</suggest><handoff>{}</handoff>" + sign * (LONG // len(sign)) + tail
            began = time.perf_counter()
            READERS[name](text)
            took = time.perf_counter() - began
            if took > 1.5:
                slow[sign + tail] = round(took, 1)
                if len(slow) > 2 or took > 8:
                    raise AssertionError(slow)
    assert not slow, slow


@pytest.mark.parametrize("line, kept", [
    ("--------------------------------------------- Captured stdout call ----------------------------------------------", True), ("---------+-----------+--------", True),
    ("| --- | :---: | ---: |", False), ("|---|---|", False), ("--- | ---", False), ("---", False), ("***", False), ("* * *", False), ("___", False), ("--", True), ("**a**", True), ("| a | b |", True)])
def test_a_line_that_only_draws_is_left_out_of_a_bookmark(line, kept):
    assert (search.bare("before\n" + line + "\nafter") != "before after") is kept
