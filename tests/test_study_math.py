"""What the learning mode's program counts by itself: answers known to be right and wrong, answers as people type them,
and texts that must not be read at all."""
import time

import pytest

from sim_gui.services import study_math as m

RIGHT = [
    {"kind": "derivative", "f": "x**2*sin(x)", "answer": "2*x*sin(x)+x**2*cos(x)"},
    {"kind": "derivative", "f": "ln(3*x+1)/x", "answer": "3/(x*(3*x+1)) - ln(3*x+1)/x**2"},
    {"kind": "derivative", "f": "(2*x-1)^5", "answer": "10*(2*x-1)^4"},
    {"kind": "derivative", "f": "sqrt(x^2+1)", "answer": "x/√(x²+1)"},
    {"kind": "equation", "left": "2**(x+1)", "right": "16", "roots": ["3"]},
    {"kind": "equation", "left": "sqrt(x+6)", "right": "x", "roots": ["3"]},
    {"kind": "equation", "left": "log(x-1, 2)", "right": "3", "roots": ["9"]},
    {"kind": "equation", "left": "log₂(x-1)", "right": "3", "roots": ["9"]},
    {"kind": "equation", "left": "4**x-5*2**x+4", "right": "0", "roots": ["0", "2"]},
    {"kind": "equation", "left": "2*sin(x)", "right": "1", "from": "0", "to": "2*pi", "roots": ["pi/6", "5*pi/6"]},
    {"kind": "equation", "left": "2*cos(x)**2-3*cos(x)+1", "right": "0", "from": "0", "to": "2*pi", "roots": ["0", "pi/3", "5*pi/3", "2*pi"]},
    {"kind": "equation", "left": "tan(x)", "right": "1", "from": "0", "to": "2*pi", "roots": ["pi/4", "5*pi/4"]},
    {"kind": "equation", "left": "(x-1)**2", "right": "0", "roots": ["1"]},
    {"kind": "equation", "left": "x**2+1", "right": "0", "roots": []},
    {"kind": "extremum", "f": "x**3-3*x", "from": "0", "to": "2", "max": "2", "min": "-2"},
    {"kind": "extremum", "f": "x*exp(-x)", "from": "0", "to": "3", "max": "1/e", "min": None},
    {"kind": "number", "expr": "120/(60+40)", "answer": "1,2"},
    {"kind": "integers", "left": "log(x+3, 2)", "sign": "<", "right": "4", "answer": "15"},
    {"kind": "same", "left": "(a+b)^2", "answer": "a²+2ab+b²"},
    # Once thrown away by mistake: both sides die out, the float's digits end, no sign of multiplication.
    {"kind": "equation", "left": "4**x", "right": "8**(x-1)", "roots": ["3"]},
    {"kind": "equation", "left": "sqrt(4**x - 3)", "right": "2**x - 1", "roots": ["1"]},
    {"kind": "equation", "left": "x*exp(-x)", "right": "0", "roots": ["0"]},
    {"kind": "equation", "left": "2cos(x) + sqrt(3)", "right": "0", "from": "0", "to": "2pi", "roots": ["5pi/6", "7pi/6"]},
]
WRONG = [
    ({"kind": "derivative", "f": "x**2*sin(x)", "answer": "2*x*cos(x)"}, "slope"),
    ({"kind": "equation", "left": "sqrt(x+6)", "right": "x", "roots": ["3", "-2"]}, "root"),
    ({"kind": "equation", "left": "2*sin(x)", "right": "1", "from": "0", "to": "2*pi", "roots": ["pi/6"]}, "missed"),
    ({"kind": "equation", "left": "2*sin(x)", "right": "1", "from": "0", "to": "pi/2", "roots": ["pi/6", "5*pi/6"]}, "outside"),
    ({"kind": "equation", "left": "x**2", "right": "4", "roots": ["2"]}, "missed"),
    ({"kind": "equation", "left": "(x-1)**2", "right": "0", "roots": ["1", "2"]}, "root"),
    ({"kind": "equation", "left": "(x-1)**2*(x-3)", "right": "0", "roots": ["3"]}, "missed"),
    ({"kind": "extremum", "f": "x**3-3*x", "from": "0", "to": "2", "max": "2", "min": "0"}, "min"),
    ({"kind": "number", "expr": "120/(60+40)", "answer": "1.5"}, "sum"),
    ({"kind": "integers", "left": "x**2-9", "sign": "<=", "right": "0", "answer": "5"}, "count"),
    ({"kind": "integers", "left": "x", "sign": ">", "right": "0", "answer": "300"}, "endless"),
    ({"kind": "equation", "left": "9**x-4*3**x+3", "right": "0", "roots": ["1"]}, "missed"),
    ({"kind": "same", "left": "(a+b)^2", "answer": "a^2+b^2"}, "same"),
    ({"kind": "equation", "left": "sin(x)^2+cos(x)^2", "right": "1", "roots": ["0"]}, "endless"),
]
UNREAD = [
    {"kind": "number", "expr": "__import__('os').getcwd()", "answer": "1"}, {"kind": "number", "expr": "x.__class__", "answer": "1"},
    {"kind": "number", "expr": "f(3)", "answer": "1"}, {"kind": "number", "expr": "(lambda: 1)()", "answer": "1"}, {"kind": "number", "expr": "[x for x in y]", "answer": "1"},
    {"kind": "number", "expr": "9**9**9**9", "answer": "1"}, {"kind": "number", "expr": "sin", "answer": "1"}, {"kind": "number", "expr": "1" * 400, "answer": "1"},
    {"kind": "number", "expr": "sin(x=1)", "answer": "1"}, {"kind": "number", "expr": "open", "answer": "1"}, {"kind": "plot"}, {"kind": "number", "expr": "2", "answer": ""}, {}, None, "text",
]


@pytest.mark.parametrize("check", RIGHT, ids=lambda check: f"{check['kind']}-{check.get('f') or check.get('left') or check.get('expr')}")
def test_a_right_key_is_found_right(check):
    assert m.program(check)[0] == "ok", m.program(check)


@pytest.mark.parametrize("check, why", WRONG, ids=lambda value: str(value)[:50])
def test_a_wrong_key_is_thrown_out_and_it_is_said_why(check, why):
    assert m.program(check)[:2] == ("wrong", why), m.program(check)


@pytest.mark.parametrize("check", UNREAD, ids=lambda value: str(value)[:40])
def test_what_is_not_an_expression_is_never_run(check):
    assert m.program(check)[0] == "cannot"


def test_no_check_takes_long():
    began = time.perf_counter()
    for check in RIGHT:
        m.program(check)
    assert time.perf_counter() - began < 6


TRIG, TWO, HALF = RIGHT[9], {"kind": "equation", "left": "x**2", "right": "4", "roots": ["2", "-2"]}, {"kind": "number", "expr": "1/3", "answer": "1/3"}
TYPED = [
    (TRIG, "pi/6; 5pi/6", True), (TRIG, "5π/6, π/6", True), (TRIG, "π/6", False), (TRIG, "x = pi/6; x = 5pi/6", True), (TWO, "±2", True), (TWO, "2,-2", True), (TWO, "-2 и 2", True), (TWO, "2", False),
    (RIGHT[13], "∅", True), (RIGHT[13], "1", False), (RIGHT[0], "x(2sin(x)+x cos(x))", True), (RIGHT[0], "2x sin(x)", False),
    (RIGHT[15], "exp(-1)", True), (RIGHT[15], "0,368", True), (RIGHT[15], "0,37", True), (RIGHT[15], "0,4", False), (RIGHT[14] | {"min": None}, "2", True),
    (RIGHT[16], "6/5", True), (RIGHT[16], "1.2", True), (RIGHT[16], " 1,2 ч ", True), (RIGHT[16], "1,2.", True), (RIGHT[16], "1.3", False), (RIGHT[17], "15", True),
    (HALF, "0.33", True), (HALF, "0.3", False), (HALF, "0.34", False), ({"kind": "number", "expr": "4", "answer": "4%"}, "4", True), ({"kind": "number", "expr": "4", "answer": "4"}, "4 %", True),
    ({"kind": "number", "expr": "1500", "answer": "1500"}, "1 500", True), ({"kind": "number", "expr": "30", "answer": "30"}, "30°", True), ({"kind": "number", "expr": "1500", "answer": "1500"}, "1499.6", False),
    (RIGHT[18], "(b+a)(a+b)", True),
]


@pytest.mark.parametrize("check, typed, right", TYPED, ids=lambda value: str(value)[:44])
def test_an_answer_is_read_as_people_type_it(check, typed, right):
    assert m.answered(check, typed) is right


@pytest.mark.parametrize("typed", ["", "  ", "не знаю", "((", "2+", "import os"])
def test_what_cannot_be_read_is_not_called_wrong(typed):
    assert m.answered(RIGHT[16], typed) is None


def test_the_one_who_solved_it_blind_is_compared_with_the_key():
    assert m.agree(TRIG, ["5*pi/6", "pi/6"]) and not m.agree(TRIG, ["pi/6"])
    assert m.agree(RIGHT[14], {"max": "2", "min": "-2"}) and not m.agree(RIGHT[14], {"max": "2"})
    assert m.agree(RIGHT[15], "exp(-1)") and m.agree(RIGHT[4], "3") and m.agree(RIGHT[13], [])
    assert not m.agree(RIGHT[16], None) and not m.agree(RIGHT[16], "a lot")


@pytest.mark.parametrize("typed", ["1；-2", "1、-2", "１；－２", "١؛ -٢", "१; -२", "১; -২", "1 and -2", "x = 1; x = -2"])
def test_roots_are_read_from_any_keyboard(typed):
    """A Chinese keyboard types a semicolon of its own, an Arabic one digits of its own."""
    assert m.answered({"kind": "equation", "roots": ["1", "-2"]}, typed) is True


@pytest.mark.parametrize("typed", ["0.5", "0,5", "０．５", "٠٫٥", "०.५", "1/2"])
def test_a_number_is_read_from_any_keyboard(typed):
    assert m.answered({"kind": "number", "answer": "1/2"}, typed) is True


def test_a_power_typed_small_stays_a_power():
    assert m.answered({"kind": "same", "answer": "x^2 + 1"}, "x² + 1") is True


@pytest.mark.parametrize("expr,answer,verdict", [("23//4+23%4", "8", "ok"), ("(2+3)**2-10//3", "22", "ok"), ("17 % 5", "2", "ok"), ("-7 // 2", "-4", "ok"), ("17%5", "3", "wrong"), ("5 // 0", "0", "cannot")])
def test_whole_division_and_what_is_left_are_counted_as_a_program_does(expr, answer, verdict):
    """A course of Python asks for them, and tasks with them were thrown out unread."""
    assert m.program({"kind": "number", "expr": expr, "answer": answer})[0] == verdict


def test_a_per_cent_behind_a_number_is_no_sign_of_a_program():
    check = {"kind": "number", "expr": "30/200*100", "answer": "15"}
    assert m.answered(check, "15%") is True and m.answered(check, "15 %") is True and m.answered(check, "14%") is False


def test_a_whole_number_may_be_written_with_a_point():
    """As a program prints what a division gives; of anything else there is nothing to say."""
    assert [m.pointed(one) for one in ("3.0", "3,0", " -2.00 ", "٣٫٠", "3", " -12", 3.0, 3)] == [True, True, True, True, False, False, True, False]
    assert [m.pointed(one) for one in ("3.5", "6/2", "3 шт", "", None)] == [None] * 5
