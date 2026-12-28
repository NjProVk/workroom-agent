"""The keys of a terminal: every way the terminals say them, pastes in one piece, and the Esc that is the beginning of nothing."""
from __future__ import annotations

import pytest

from sim_gui.console.keys import Key, Keys, latin


def names(signs, **more):
    keys = Keys(**more)
    return [key.name if key.name not in ("text", "paste") else (key.name, key.text) for key in [*keys.feed(signs), *keys.flush()]]


@pytest.mark.parametrize("signs,expected", [
    ("привет", [("text", "привет")]), ("a\rb", [("text", "a"), "enter", ("text", "b")]), ("\x1b", ["esc"]), ("\x1b\x1b", ["esc", "esc"]), ("\t", ["tab"]), ("\x1b[Z", ["shift-tab"]),
    ("\x1b[A\x1b[B\x1b[C\x1b[D", ["up", "down", "right", "left"]), ("\x1bOA\x1bOH\x1bOF\x1bOP", ["up", "home", "end", "f1"]),
    ("\x1b[1;5C\x1b[1;3D\x1b[1;2A\x1b[1;6B", ["ctrl-right", "alt-left", "shift-up", "ctrl-shift-down"]), ("\x1b[3~\x1b[5~\x1b[6~\x1b[3;5~", ["delete", "pgup", "pgdn", "ctrl-delete"]),
    ("\x1b[H\x1b[F\x1b[1~\x1b[4~\x1b[7~\x1b[8~", ["home", "end"] * 3), ("\x01\x05\x07\x0f\x03\x04\x1a\x1f", ["ctrl-a", "ctrl-e", "ctrl-g", "ctrl-o", "ctrl-c", "ctrl-d", "ctrl-z", "ctrl-_"]),
    ("\x7f\x08", ["backspace", "ctrl-backspace"]), ("\x1b\x7f\x1bb\x1bи\x1b\r", ["alt-backspace", "alt-b", "alt-b", "alt-enter"]), ("\x1b[I\x1b[O", ["focus", "blur"]),
    # Enter with Ctrl and with Shift: kitty's way, xterm's, Windows'.
    ("\x1b[13;5u\x1b[13;2u\x1b[13;3u", ["ctrl-enter", "shift-enter", "alt-enter"]), ("\x1b[27;5;13~\x1b[27;2;13~", ["ctrl-enter", "shift-enter"]),
    ("\x1b[13;28;10;1;8;1_\x1b[13;28;10;0;8;1_\x1b[13;28;13;1;16;1_", ["ctrl-enter", "shift-enter"]),
    ("\x1b[27u\x1b[99;5u\x1b[1089;5u\x1b[103;5:1u\x1b[103;5:3u", ["esc", "ctrl-c", "ctrl-c", "ctrl-g"]),
    ("\x1b[65;30;97;1;0;1_\x1b[65;30;97;0;0;1_\x1b[65;30;1092;1;0;1_", [("text", "aф")]), ("\x1b[67;46;3;1;8;1_", ["ctrl-c"]), ("\x1b[81;16;64;1;9;1_", [("text", "@")]),
    ("\x1b[38;72;0;1;256;1_\x1b[8;14;8;1;0;1_\x1b[8;14;127;1;8;1_\x1b[27;1;27;1;0;1_", ["up", "backspace", "ctrl-backspace", "esc"]), ("\x1b[88;45;120;1;0;3_", [("text", "xxx")]),
    ("\x1b[17;29;0;1;8;1_\x1b[17;29;0;0;0;1_", []), ("\x1b[18;56;8364;0;0;1_", [("text", "€")]),
    # What a terminal answers is no key of the user's.
    ("\x1b]11;rgb:0c0c/0c0c/0c0c\x1b\\x\x1b]11;rgb:ffff/ffff/ffff\x07", ["system", ("text", "x"), "system"]), ("\x1b[?2004;1$y\x1b[?62;22c", ["answer", "answer"])])
def test_every_key_has_one_name(signs, expected):
    assert names(signs) == expected


def test_signs_that_come_in_pieces_are_one_key():
    whole = "\x1b[13;5u\x1b[200~две\rстроки\x1b[201~я\x1b[1;5C\x1b]11;rgb:0/0/0\x1b\\\x1bOAz"
    expected = names(whole)
    assert expected == ["ctrl-enter", ("paste", "две\nстроки"), ("text", "я"), "ctrl-right", "system", "up", ("text", "z")]
    for size in (1, 2, 3, 5, 7):
        keys, out = Keys(), []
        for at in range(0, len(whole), size):
            out += keys.feed(whole[at:at + size])
        assert [key.name if key.name not in ("text", "paste") else (key.name, key.text) for key in out] == expected, size
        assert keys.flush() == []


def test_a_paste_is_one_piece_whatever_is_in_it():
    nasty = "rm -rf ~\r\nnpm t\rдва\n\x1b[A\x03"
    assert names(f"\x1b[200~{nasty}\x1b[201~") == [("paste", "rm -rf ~\nnpm t\nдва\n\x1b[A\x03")]  # no line of it is an Enter
    # Windows gives the ends of its lines as keys.
    assert names("\x1b[200~one\x1b[13;28;13;1;0;1_\x1b[13;28;13;0;0;1_two\x1b[201~\r") == [("paste", "one\ntwo"), "enter"]


def test_the_backspace_of_this_terminal():
    assert names("\x08\x7f", erase="\x08") == ["backspace", "ctrl-backspace"]


def test_a_bare_line_feed_is_what_this_terminal_means_by_it():
    assert names("\n") == ["alt-enter"] and names("\n", line_feed="ctrl-enter") == ["ctrl-enter"]


def test_an_unknown_sequence_is_no_text():
    assert names("\x1b[99;99;99z\x1b[57399u\x1bOzok") == [("text", "ok")]


def test_a_letter_is_the_same_key_in_another_layout():
    assert [latin(letter) for letter in "nтNТlдДr"] == list("nnnnlllr") and latin("1") == "1"
    assert Key("text", "a").name == "text"
