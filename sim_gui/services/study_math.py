"""What a program can check by itself in the learning mode (sim_gui/study_hub.py): numbers, expressions, roots.

The expressions come from a model or from a learner's keyboard. Such a text becomes a tree of a few kinds of nodes,
with names from a short list, and only that tree is counted: nothing else in it can be reached, and floats end where
a whole number would grow without end.

    program(check)          is the key the composer gave right? ("ok" | "wrong" | "cannot", why, what)
    agree(check, value)     does the one who solved the task without seeing the key say the same?
    answered(check, typed)  a learner's answer: True, False, or None when it cannot be read

check, by its kind:
    number      {"expr", "answer"}: the count that leads to the answer
    same        {"left", "answer"}: two ways to write one expression
    derivative  {"f", "answer"}, in x
    equation    {"left", "right", "roots", "from", "to"}: every root, on a stretch when one is given
    extremum    {"f", "from", "to", "max", "min"}: one that is not asked for is null
    integers    {"left", "sign", "right", "answer"}: how many whole numbers fit
"""
from __future__ import annotations

import ast
import copy
import math
import re
import unicodedata

LONGEST = 220
VARIABLES = set("xyzabcdkmnpqrtuvw")
CONSTANTS = {"pi": math.pi, "e": math.e, "E": math.e}
SUPERSCRIPTS, SUBSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-"), str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
SIGNS = {"^": "**", "·": "*", "×": "*", "∙": "*", "⋅": "*", "−": "-", "–": "-", "—": "-", "÷": "/", "π": "pi", "∶": "/", ":": "/",
         "\u00a0": " ", "\u202f": " ", "\u2009": " ", "[": "(", "]": ")", "{": "(", "}": ")"}
NOTHING = {"∅", "-", "нет", "none", "no", "no roots", "no solutions", "нет корней", "нет решений"}
GRID, WIDE = 24000, 60.0


class Unread(ValueError):
    """The text is no expression."""


def _power(a, b):
    if a < 0 and b != int(b):
        raise ValueError("no real value")
    return a ** b


def _log(a, base=None):
    return math.log(a) if base is None else math.log(a) / math.log(base)


FUNCTIONS = {"sin": math.sin, "cos": math.cos, "tan": math.tan, "tg": math.tan, "cot": lambda a: 1 / math.tan(a), "ctg": lambda a: 1 / math.tan(a),
             "asin": math.asin, "arcsin": math.asin, "acos": math.acos, "arccos": math.acos, "atan": math.atan, "arctan": math.atan, "arctg": math.atan,
             "exp": math.exp, "ln": math.log, "log": _log, "lg": math.log10, "sqrt": math.sqrt, "cbrt": lambda a: math.copysign(abs(a) ** (1 / 3), a), "abs": abs}
TAKES = {"log": (1, 2)}
NAMES = {"__builtins__": {}, "_power": _power, **CONSTANTS, **FUNCTIONS}


# Reading ---------------------------------------------------------------------------------------------------------------
def _based_logs(t):
    """log₂(8), log_2(8) and log2(8) as log(8, 2)."""
    while found := re.search(r"log_?(\d+|\(\d+\))\s*\(", t):
        depth, at = 1, found.end()
        while at < len(t) and depth:
            depth += {"(": 1, ")": -1}.get(t[at], 0)
            at += 1
        if depth:
            raise Unread(t)
        t = f"{t[:found.start()]}log({t[found.end():at - 1]}, {found[1].strip('()')}){t[at:]}"
    return t


def _written(text) -> str:
    """The text as Python would write it."""
    t = str(text).strip().rstrip(".;").strip()
    if not t or len(t) > LONGEST:
        raise Unread(t[:60])
    t = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+", lambda found: f"**({found[0].translate(SUPERSCRIPTS)})", t).translate(SUBSCRIPTS)
    for old, new in SIGNS.items():
        t = t.replace(old, new)
    t = re.sub(r"√\s*(\d+(?:[.,]\d+)?|[A-Za-z])", r"sqrt(\1)", t).replace("√", "sqrt")
    t = re.sub(r"(\d+(?:[.,]\d+)?)\s*°", r"(\1*pi/180)", t)
    t = re.sub(r"(?<=\d) (?=\d{3}(?!\d))", "", t)  # 1 500
    t = re.sub(r"(?<=\d),(?=\d)(?![^()]*\))", ".", t)  # 2,5 is a number, log(8,2) is not
    t = _based_logs(t)

    def name(found):
        word = found[0]
        if word in FUNCTIONS or word in CONSTANTS or word in VARIABLES:
            return word
        for known in sorted(FUNCTIONS, key=len, reverse=True):  # xcos(x), xsinx is left to the reader of names below
            if word.endswith(known) and set(word[:-len(known)]) <= VARIABLES:
                return "*".join([*word[:-len(known)], known])
        if word.endswith("pi") and set(word[:-2]) <= VARIABLES:
            return "*".join([*word[:-2], "pi"])
        if set(word) <= VARIABLES:
            return "*".join(word)
        raise Unread(word)
    t = re.sub(r"[A-Za-z]+", name, t)
    t = re.sub(r"(?<=[\d.)])\s*(?=[A-Za-z(])", "*", t)  # 5pi/6, 2(x+1), (x+1)(x-1)
    t = re.sub(r"\)\s*(?=\d)", ")*", t)
    t = re.sub(r"\b([a-z]|pi)\s*(?=\()", lambda found: found[1] + "*", t)  # x(x+1)
    t = re.sub(r"\b([a-z]|pi|e)\s+(?=[A-Za-z])", r"\1*", t)  # x cos(x)
    return t


KINDS = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Call, ast.Name, ast.Constant, ast.Load, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow, ast.UAdd, ast.USub)


class Expression:
    def __init__(self, text):
        try:
            tree = ast.parse(_written(text), mode="eval")
        except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
            raise Unread(str(text)[:60]) from exc
        self.names, called = set(), set()
        for node in ast.walk(tree):
            if not isinstance(node, KINDS):
                raise Unread(str(text)[:60])
            if isinstance(node, ast.Constant) and (isinstance(node.value, bool) or not isinstance(node.value, (int, float))):
                raise Unread(str(text)[:60])
            if isinstance(node, ast.Call):
                least, most = TAKES.get(getattr(node.func, "id", ""), (1, 1))
                if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS or node.keywords or not least <= len(node.args) <= most:
                    raise Unread(str(text)[:60])
                called.add(id(node.func))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and id(node) not in called:
                if node.id in VARIABLES:
                    self.names.add(node.id)
                elif node.id not in CONSTANTS:
                    raise Unread(node.id)
        self.tree = tree.body
        self.run, self.parts = self.made(self.tree), {}

    @staticmethod
    def made(node):
        """The tree as one function of the variables' values. It holds nothing but the kinds and the names let in above."""
        class Plain(ast.NodeTransformer):
            def visit_Constant(self, one):
                try:
                    return ast.Constant(float(one.value))
                except OverflowError as exc:
                    raise Unread("a number without end") from exc

            def visit_BinOp(self, one):
                self.generic_visit(one)
                return ast.Call(ast.Name("_power", ast.Load()), [one.left, one.right], []) if isinstance(one.op, ast.Pow) else one
        plain = ast.fix_missing_locations(ast.Expression(Plain().visit(copy.deepcopy(node))))
        code = compile(plain, "<expression>", "eval")
        return lambda env: eval(code, NAMES, env)  # noqa: S307 (the tree was let in node by node)

    def part(self, node):
        """A part of it as a function, made once: `size` asks for the same few thousands of times."""
        if id(node) not in self.parts:
            self.parts[id(node)] = self.made(node)
        return self.parts[id(node)]

    def at(self, **env) -> float | None:
        """The real value at a point, or None where it has none."""
        try:
            value = self.run(env)
        except (ValueError, ZeroDivisionError, OverflowError, KeyError, TypeError):
            return None
        return value if isinstance(value, (int, float)) and math.isfinite(value) and abs(value) < 1e15 else None

    def size(self, env, node=None) -> float:
        """How large the parts are that the value is made of. A value is nothing only beside them: (x-1)**2 a hair from 1
        is, x*exp(-x) at 50 is not, though it is far smaller."""
        node = self.tree if node is None else node
        if isinstance(node, ast.UnaryOp):
            return self.size(env, node.operand)
        if isinstance(node, ast.BinOp):
            a, b = self.size(env, node.left), self.size(env, node.right)
            if isinstance(node.op, (ast.Add, ast.Sub)):
                return a + b
            if isinstance(node.op, ast.Mult):
                return a * b
            value = self.part(node.right)(env)
            if isinstance(node.op, (ast.Div, ast.FloorDiv)):
                return a / abs(value)
            if isinstance(node.op, ast.Mod):
                return abs(value)
            return _power(a, value) if value > 0 else abs(self.part(node)(env))
        return abs(self.part(node)(env))


def number(text) -> float:
    t = re.sub(r"\s*%\s*$", "", str(text).strip().rstrip(".").strip())
    found = Expression(t)
    value = None if found.names else found.at()
    if value is None:
        raise Unread(str(text)[:60])
    return value


# Comparing -------------------------------------------------------------------------------------------------------------
def _close(a, b, part=1e-6):
    return abs(a - b) <= part * max(1.0, abs(a), abs(b))


POINTS = [0.37, 0.81, 1.3, 2.1, 2.9, 3.7, 5.2, 7.7, -0.6, -1.4, -2.3, 0.05]


def _places(names):
    """The same dozen places for every pair of expressions, the variables apart from each other."""
    names = sorted(names)
    return [{name: point + 0.417 * index * (1 + 0.1 * at) for index, name in enumerate(names)} for at, point in enumerate(POINTS)]


def _same(one, other, names=None, part=1e-6):
    pairs = [(one(env), other(env)) for env in _places(names or {"x"})]
    both = [(a, b) for a, b in pairs if a is not None and b is not None]
    if len(both) < 3:
        raise Unread("no place to compare")
    return all(_close(a, b, part) for a, b in both)


def _slope(f, x):
    step = 1e-3 * max(1.0, abs(x))
    around = [f.at(x=x + shift * step) for shift in (-2, -1, 1, 2)]
    return None if None in around else (around[0] - 8 * around[1] + 8 * around[2] - around[3]) / (12 * step)


# Roots and extremes ----------------------------------------------------------------------------------------------------
class _Difference:
    def __init__(self, left, right):
        self.left, self.right = Expression(left), Expression(right)
        if (self.left.names | self.right.names) - {"x"}:
            raise Unread("a variable but x")

    def at(self, x):
        a, b = self.left.at(x=x), self.right.at(x=x)
        return None if a is None or b is None else a - b

    def share(self, x) -> float | None:
        """How large the difference is beside the parts it is made of; None where it has no value."""
        value = self.at(x)
        if not value:
            return value
        try:
            env = {"x": x}
            return abs(value) / (self.left.size(env) + self.right.size(env))
        except (ValueError, ZeroDivisionError, OverflowError):
            return None

    def nothing(self, x, part=1e-9):
        share = self.share(x)
        return share is not None and share <= part

    def root(self, x):
        """Nothing here and something beside it. Where two huge parts run side by side the difference is nothing for long."""
        here = self.share(x)
        if here is None or here > 1e-9:
            return False
        beside = [share for share in (self.share(x - 0.01), self.share(x + 0.01)) if share is not None]
        return any(share > 1e3 * here + 1e-13 for share in beside)


def _roots(difference, low, high) -> list[float]:
    """Every root on the stretch that a fine grid can see: a change of sign, or a touch."""
    grid = [low + (high - low) * i / GRID for i in range(GRID + 1)]
    values = [difference.at(x) for x in grid]
    found = []

    def add(x):
        if not any(abs(x - one) < 1e-5 * max(1, abs(x)) for one in found) and difference.root(x):
            found.append(x)
    for i, value in enumerate(values):
        if value is None:
            continue
        if value == 0 or i in (0, GRID):
            add(grid[i])
        after = values[i + 1] if i < GRID else None
        if after is not None and value * after < 0 and not (difference.nothing(grid[i], 1e-13) and difference.nothing(grid[i + 1], 1e-13)):
            a, b = grid[i], grid[i + 1]
            for _ in range(80):
                middle = (a + b) / 2
                there = difference.at(middle)
                if there is None:
                    break
                a, b = (a, middle) if value * there <= 0 else (middle, b)
            add((a + b) / 2)
        elif 0 < i < GRID and values[i - 1] is not None and after is not None and abs(value) <= abs(values[i - 1]) and abs(value) <= abs(after) \
                and 1e-13 < (difference.share(grid[i]) or 0) < 1e-2:
            a, b = grid[i - 1], grid[i + 1]
            for _ in range(90):
                p, q = a + (b - a) / 3, b - (b - a) / 3
                u, v = difference.at(p), difference.at(q)
                if u is None or v is None:
                    break
                a, b = (a, q) if abs(u) < abs(v) else (p, b)
            else:
                add((a + b) / 2)
        elif value is not None and i > 0 and values[i - 1] is None or after is None and i < GRID:
            _edge(difference, grid, values, i, add)  # where the expression begins or ends: sqrt(x-2) = 0
    return sorted(found)


def _edge(difference, grid, values, i, add):
    for beside in (i - 1, i + 1):
        if 0 <= beside <= GRID and values[beside] is None:
            inside, outside = grid[i], grid[beside]
            for _ in range(70):
                middle = (inside + outside) / 2
                inside, outside = (middle, outside) if difference.at(middle) is not None else (inside, middle)
            add(inside)
            add(round(inside, 9))


def _extremes(f, low, high) -> tuple[float, float]:
    grid = [low + (high - low) * i / 20000 for i in range(20001)]
    values = [f.at(x=x) for x in grid]
    if None in values:
        raise Unread("the function is not there on the whole stretch")
    out = []
    for sign in (1, -1):
        i = max(range(len(values)), key=lambda at: sign * values[at])
        a, b, best = grid[max(0, i - 1)], grid[min(len(grid) - 1, i + 1)], values[i]
        for _ in range(90):
            p, q = a + (b - a) / 3, b - (b - a) / 3
            u, v = f.at(x=p), f.at(x=q)
            if u is None or v is None:
                break
            a, b = (a, q) if sign * u > sign * v else (p, b)
        last = f.at(x=(a + b) / 2)
        out.append(best if last is None or sign * best > sign * last else last)
    return out[0], out[1]


# The key ---------------------------------------------------------------------------------------------------------------
def _given(value):
    return value not in (None, "", [], {})


def _shown(value):
    return f"{value:.6g}"


def _checked(check) -> tuple[str, str, str]:
    kind = check.get("kind")
    if kind == "number":
        return ("ok", "", "") if _close(number(check["expr"]), number(check["answer"])) else ("wrong", "sum", _shown(number(check["expr"])))
    if kind == "same":
        left, answer = Expression(check["left"]), Expression(check["answer"])
        ok = _same(lambda env: left.at(**env), lambda env: answer.at(**env), left.names | answer.names)
        return ("ok", "", "") if ok else ("wrong", "same", "")
    if kind == "derivative":
        f, answer = Expression(check["f"]), Expression(check["answer"])
        ok = _same(lambda env: _slope(f, env["x"]), lambda env: answer.at(**env), part=1e-5)
        return ("ok", "", "") if ok else ("wrong", "slope", "")
    if kind == "equation":
        difference, roots = _Difference(check["left"], check["right"]), [number(root) for root in check.get("roots") or []]
        ends = _given(check.get("from")) and _given(check.get("to"))
        low, high = (number(check["from"]), number(check["to"])) if ends else (-WIDE, WIDE)
        if not low < high or high - low > 1000:
            raise Unread("the stretch")
        for root in roots:
            if not difference.nothing(root, 1e-6):
                return "wrong", "root", _shown(root)
            if ends and not low - 1e-9 <= root <= high + 1e-9:
                return "wrong", "outside", _shown(root)
        if sum(difference.nothing(low + (high - low) * i / 200, 1e-12) for i in range(201)) > 100:
            return "wrong", "endless", ""  # both sides are one and the same
        missed = [root for root in _roots(difference, low, high) if not any(_close(root, one, 1e-4) for one in roots)]
        return ("wrong", "missed", ", ".join(map(_shown, missed[:4]))) if missed else ("ok", "", "")
    if kind == "extremum":
        most, least = _extremes(Expression(check["f"]), number(check["from"]), number(check["to"]))
        if not _given(check.get("max")) and not _given(check.get("min")):
            raise Unread("nothing is asked")
        for name, real in (("max", most), ("min", least)):
            if _given(check.get(name)) and not _close(number(check[name]), real, 1e-5):
                return "wrong", name, _shown(real)
        return "ok", "", ""
    if kind == "integers":
        difference = _Difference(check["left"], check["right"])
        sign = str(check.get("sign") or "").replace("≤", "<=").replace("≥", ">=").replace(" ", "")
        if sign not in {"<", ">", "<=", ">="}:
            raise Unread(sign)
        have = []
        for whole in range(-300, 301):
            value = difference.at(float(whole))
            if value is not None and ("=" in sign if difference.nothing(float(whole), 1e-12) else (value < 0) == (sign[0] == "<")):
                have.append(whole)
        if have and (have[0] == -300 or have[-1] == 300):
            return "wrong", "endless", ""
        return ("ok", "", "") if len(have) == number(check["answer"]) else ("wrong", "count", str(len(have)))
    raise Unread(str(kind))


def program(check) -> tuple[str, str, str]:
    if not isinstance(check, dict):
        return "cannot", "unread", ""
    try:
        return _checked(check)
    except (Unread, KeyError, TypeError, AttributeError, RecursionError) as exc:
        return "cannot", "unread", str(exc)[:80]


def agree(check, value) -> bool:
    """value: what the blind solver gave, in the shape the key has."""
    try:
        kind = check.get("kind")
        if kind == "equation":
            ours, theirs = sorted(map(number, check.get("roots") or [])), sorted(map(number, value if isinstance(value, list) else [value]))
            return len(ours) == len(theirs) and all(_close(a, b, 1e-4) for a, b in zip(ours, theirs))
        if not _given(value):
            return False
        if kind in {"derivative", "same"}:
            one, other = Expression(check["answer"]), Expression(value)
            return _same(lambda env: one.at(**env), lambda env: other.at(**env), one.names | other.names)
        if kind == "extremum":
            asked = [name for name in ("max", "min") if _given(check.get(name))]
            said = value if isinstance(value, dict) else {asked[0]: value} if len(asked) == 1 else {}
            return bool(asked) and all(_given(said.get(name)) and _close(number(check[name]), number(said[name]), 1e-4) for name in asked)
        return _close(number(check["answer"]), number(value), 1e-4)
    except (Unread, KeyError, TypeError, AttributeError):
        return False


# A learner's answer ----------------------------------------------------------------------------------------------------
def _bare(typed) -> str:
    """Without what stands around a number: "x = 3", "1,2 h", "30°"."""
    t = re.sub(r"^\s*[A-Za-zА-Яа-я]\w{0,3}(?:\([a-z]\))?'?\s*=\s*", "", str(typed)).strip()
    return re.sub(r"\s*°\s*$", "", t)


def _loose_number(typed) -> tuple[float, int]:
    """(the value, how many digits after the point it was typed with; -1 for one that is not a decimal)."""
    t = _bare(typed)
    try:
        value = number(t)
    except Unread:
        cut = re.match(r"[-+−]?[\d.,/\s()*^√π]*[\d)π]", t)  # the unit after it
        if not cut or not re.fullmatch(r"\s*[^\W\d_]{1,12}\.?(?:\s*/\s*[^\W\d_]{1,6}\.?)?[²³]?\s*", t[cut.end():]):
            raise
        t, value = cut[0], number(cut[0])
    decimal = re.fullmatch(r"\s*[-+−]?\d+[.,](\d+)\s*%?\s*\.?\s*", t)
    return value, len(decimal[1]) if decimal else -1


def _hits(typed, truth) -> bool:
    value, digits = _loose_number(typed)
    if _close(value, truth):
        return True
    # A number without end may be typed rounded, to two digits and more: 0.33 for a third.
    return digits >= 2 and abs(truth - round(truth, 6)) > 1e-9 and abs(value - round(truth, digits)) < 1e-9 and value != 0


def _several(typed) -> list[list[str]]:
    """The ways the answer may be a list: by semicolons and words, by commas."""
    t = re.sub(r"±\s*([^;,\s]+)", r"\1; -\1", str(typed).strip())
    if t.casefold().rstrip(".") in NOTHING:
        return [[]]
    parts = [part for part in re.split(r";|\n|\s(?:и|та|й|and|or|или|або|und|oder|y|o|et|ou|e|i|lub|oraz|và|hoặc)\s", t) if part.strip()]
    return [parts, [part for one in parts for part in one.split(",") if part.strip()]]


# Signs that stand for others on the keyboards of other languages; the wide forms and the digits are turned by their codes.
OTHERS = str.maketrans({"、": ";", "؛": ";", "،": ",", "٫": ".", "٬": "", "。": ".", "－": "-", "＝": "=", "　": " "})


def keyed(typed) -> str:
    """What was typed with the signs every keyboard has: "１；-２", "٠٫٥" and "०.५" are 1;-2 and 0.5. A small ² stays."""
    text = str(typed or "").translate(OTHERS)
    text = "".join(chr(ord(sign) - 0xFEE0) if "！" <= sign <= "～" else sign for sign in text)
    return "".join(str(unicodedata.digit(sign)) if unicodedata.category(sign) == "Nd" else sign for sign in text)


ROMAN = re.compile(r"(?=.)M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})")


def roman(typed) -> int | None:
    """The number a Roman numeral stands for, typed on any keyboard: chemistry writes a valence as III."""
    text = unicodedata.normalize("NFKC", str(typed or "")).strip().translate(str.maketrans("ІХСМ", "IXCM"))
    text = text.upper() if re.fullmatch(r"[ivx]{2,}", text) else text
    if not ROMAN.fullmatch(text):
        return None
    worth = ["IVXLCDM".index(sign) for sign in text]
    return sum((-1 if at + 1 < len(worth) and worth[at + 1] > one else 1) * (1, 5, 10, 50, 100, 500, 1000)[one] for at, one in enumerate(worth))


def pointed(text) -> bool | None:
    """Whether a whole number is written with a point, as a program prints what a division gives: 3.0. None for anything
    that is no whole number."""
    found = re.fullmatch(r"\s*[-+−]?\d+([.,]0+)?\s*", keyed(text))
    return bool(found[1]) if found else None


def answered(check, typed) -> bool | None:
    typed = keyed(typed)
    if not typed.strip():
        return None
    try:
        kind = check.get("kind")
        if kind == "equation":
            truth, read = sorted(map(number, check.get("roots") or [])), False
            for way in _several(typed):
                try:
                    if not way and not truth:
                        return True
                    values = [_loose_number(part)[0] for part in way]
                except Unread:
                    continue
                read = True
                if len(way) == len(truth) and all(any(_hits(part, one) for part in way) for one in truth) and len({round(value, 6) for value in values}) == len(truth):
                    return True
            return False if read else None
        if kind in {"derivative", "same"}:
            one, other = Expression(check["answer"]), Expression(_bare(typed))
            return _same(lambda env: one.at(**env), lambda env: other.at(**env), one.names | other.names)
        if kind == "extremum":
            return _hits(typed, number(check["max"] if _given(check.get("max")) else check["min"]))
        return _hits(typed, number(check["answer"]))
    except (Unread, KeyError, TypeError, AttributeError):
        return None
