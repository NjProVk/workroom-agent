"""What the lines of a file make and what they need: functions and keys, the elements of a page, their looks, files.

A request stands on another also where none of its lines was written from the other's: it calls a function the other
brought. So the files of a project are read as they are and as they would be without that request, and what was there and
is not there any more is told of, with the lines that need it (missing()). A word two requests merely have in common holds
nobody: on the history of real projects four of five such questions were in vain.

Python is read by Python, scripts by their brackets and quotes, pages and stylesheets by attributes and selectors. In other
languages it is known by its look which line defines something. Nothing is run, and what is not understood holds nobody.
"""
from __future__ import annotations

import ast
from bisect import bisect_left
import builtins
from collections import Counter
import datetime
import io
import json
from pathlib import Path
import re
import warnings

# The spaces names live in: a member or a key, an argument, an element of a page, its look, a variable of a stylesheet, a
# file, an address. A plain name lives in the space of its language ("py", "js", or the ending of the file), a method in
# that of its language too ("py."), for a script does not call one of Python's.
PART, ARG, MARK, LOOK, VAR, FILE, PLACE = ".", "=", "#", "{", "--", "/", "@"
NOWHERE = "?"  # what a line needs of this one is never there: Python has said that nobody gives it
LONGEST = 2_000_000  # letters of a file that is read for names
SCRIPTS = {"js", "mjs", "cjs", "jsx", "ts", "mts", "cts", "tsx"}
STYLES, PAGES = {"css", "scss", "sass", "less"}, {"html", "htm", "xhtml", "vue", "svelte", "svg", "xml", "jinja", "j2", "ejs", "hbs"}
DATA, PROSE = {"json", "jsonc", "yaml", "yml", "toml", "ini", "cfg", "env", "properties"}, {"md", "markdown", "txt", "rst", "adoc", "log", "csv", "tsv"}

# Members everything has, and words of the languages: they are nobody's.
COMMON = frozenset(name.lower() for one in (str, bytearray, list, dict, set, tuple, float, OSError, UnicodeDecodeError, Path, datetime.datetime, datetime.timedelta, re.Pattern, re.Match, io.TextIOWrapper)
                   for name in dir(one)) | frozenset("""
    abort abs action active add addeventlistener after all alt any append appendchild apply args aria array assert assign async attributes await back before bind blob block blur body
    bold boolean border bottom box break bubbles button call cancel case catch ceil center change charcodeat charset checked childnodes children class classlist classname clear click
    client clientheight clientwidth clientx clienty clone clonenode close closest code color column concat console const constructor content contentwindow context control cookie copy
    count create createelement createtextnode createobjecturl css ctrlkey currenttarget cursor cut data dataset date debug default defaultprevented defer delete deltay description
    detail device dialog dir disabled dispatchevent display div document documentelement done down drag draggable drop element elements else empty enabled end entries err error escape
    event every exec exists exp export extends false fetch file filename files fill filter finally find findindex findlast first firstchild firstelementchild flat flatmap flex floor
    focus font footer for foreach form format forward freeze from fromentries function get getattribute getboundingclientrect getcomputedstyle getelementbyid getitem global group handler
    has hasattribute hash hasownproperty head header headers height help hidden history host hour href html icon id if image import in includes index indexof info init inner innerheight
    innerhtml innertext innerwidth input insertadjacenthtml insertbefore instanceof int isarray isconnected isfinite isinteger isnan item items join json key keydown keys keyup kind label
    lang last lastchild left length let level light line lines link list load local localecompare localstorage location log main map mark match matches math max media message metakey method
    min mode module mousedown mousemove mouseup move name names navigator new next nextelementsibling nextsibling nodetype node none normal not now null number object off offset
    offsetheight offsettop offsetwidth on onchange onclick oninput onload only open option options origin other output padend padstart page parent parentelement parentnode parse path
    pathname pattern placeholder play points pop port position post postmessage preventdefault previous previouselementsibling print process promise prompt prototype push put query
    queryselector queryselectorall race raise random read readonly ready reason reduce reload remove removeattribute removechild removeeventlistener removeitem render repeat replace
    replaceall replacewith request require reset resolve response rest result results return reverse right role root round row rows run save screen script scroll scrollheight scrollintoview
    scrollto scrolltop search section select selected selectionend selectionstart self send session set setattribute setitem setproperty setselectionrange setter shift shiftkey show size
    slice small some sort source span splice split sqrt src start startswith state static status step stop stoppropagation string stringify style submit substring sum svg table tag
    tagname target test text textarea textcontent then this throw time timeout title to tofixed toggle tojson tolocalestring tolowercase top tostring touppercase transform trim trimend
    trimstart true trunc try type typeof uint8array undefined unshift up update url use user username utf8 value values version view visible void warn warning weight when where while width
    window with word words wrap write yield zip""".split())
KEYWORDS = frozenset("""abstract as async await break case catch class const continue debugger declare default delete do else enum export extends false finally for from function get if implements import in
    infer instanceof interface is keyof let namespace new null of override private protected public readonly return satisfies set static super switch this throw true try type typeof undefined using var void
    while with yield""".split())
HEADS = frozenset("if for while switch catch with function return await typeof new void throw yield super import case do else in instanceof extends".split())  # brackets after these are no method's
GIVES = re.compile(r"""  # what a line of any other language defines
      \b(?:def|class|function|func|fun|fn|sub|proc|const|let|var|val|type|interface|struct|enum|module|trait|(?i:table|view)|record|protocol|extension|namespace|defmodule|defp|macro|mixin)\s+(?i:if\s+not\s+exists\s+)?(?:self\.|\([^)]*\)\s*)?["`\[]?(\w+)
    | (?:^|[\s,({\[$@&*.])(\w+)\s*(?::?=(?![=>~])|:(?![:=]))                   # rate = 9, rate := 9, $rate = 9, home: 1
    | (?:^|[\s:.*&>])(\w+)\s*\([^()]*\)\s*(?:->|:|\{|=(?!=)|(?:const|throws|where|noexcept|override)\b)  # total(items) {, delivery(w: Int): Int = w
    | [\w>\]*&]\s+(\w+)\s*\([^()]*\)\s*$                                       # int total(items), and the bracket on the next line
    """, re.X)
CONTROL = frozenset("if for while switch catch return elif else unless until with do case when match foreach using lock synchronized await new throw sizeof typeof print echo not and or in".split())
QUOTED = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'')
REMARK = re.compile(r"""^\s*(?:\#(?!\s*(?:define|include|if))|//|/\*|\*(?:\s|/|$)|--\s|;;|%%|REM\b).*|(?:\s\#\s|(?<![:"'\w])//\s|\s--\s).*$""")
ATTRIBUTE = re.compile(r"""(?<![@:\w.-])([@:\w.-]+)\s*=\s*\\?(?:"([^"]*)|'([^']*)|\{?([^\s"'<>=`]+))""")
ROUTES = frozenset("get post put patch delete all use route options head handle handlefunc register path re_path url add_url_rule add_route add_api_route mapget mappost mapput mapdelete".split())
SERVERS = re.compile(r"(?i)^(?:app|api|router|server|routes?|r|mux|web|blueprint|bp|fastify|express|hono|koa)$")


class Page:
    """makes: {name: the lines that make it}; needs: {names of which any one will do: the lines that need it}; inner: who
    gives a word a meaning within one function; fault: the line at which the file falls apart, None when it is whole. A
    line is whatever stands for it with the one who asks (a row of weave.py)."""
    __slots__ = ("lines", "head", "makes", "needs", "inner", "fault")

    def __init__(self, lines, head=None):
        self.lines, self.head, self.makes, self.needs, self.inner, self.fault = lines, head, {}, {}, {}, None

    def make(self, at, *names):
        for name in names:
            self.makes.setdefault(name, set()).add(self.lines[at])

    def need(self, at, *names):
        self.needs.setdefault(names, set()).add(self.lines[at])

    def only(self, lines):
        """The same of some of the lines, where the rest cannot be read by itself."""
        page, there = Page(lines, self.head), {*lines, self.head}
        for mine, theirs in ((page.makes, self.makes), (page.needs, self.needs), (page.inner, self.inner)):
            mine.update((name, left) for name, where in theirs.items() if (left := where & there))
        return page

    def without(self, have):
        """{(names, line)}: what is needed here and is not in `have`."""
        return {(names, line) for names, lines in self.needs.items() if not any(name in have for name in names) for line in lines}


def called(path):
    """What a file is called in others' lines: logo.svg is logo, cart/index.js is cart."""
    *home, name = str(path).replace("\\", "/").split("/")
    stem = name.partition(".")[0] or name
    return home[-1] if home and stem in ("index", "__init__", "mod", "main") else stem


def read(path, text, lines, head=None) -> Page:
    """A file's page. lines: what stands for each line of it; head: for the file itself."""
    path = str(path).replace("\\", "/")
    page, name, stem = Page(lines or [head], head), path.rsplit("/", 1)[-1], called(path)
    ending = name.rpartition(".")[2].lower() if "." in name else ""
    kind = "py" if ending in ("py", "pyi", "pyw") else "js" if ending in SCRIPTS or ending in PAGES else ending
    home = path.split("/")[-3 if stem != name.partition(".")[0] else -2:][0] if "/" in path else ""
    for made in {(FILE, name), (FILE, stem), (kind, f"{home}.{stem}")}:
        page.makes[made] = {head}
    if ending in PROSE or len(text) > LONGEST or len(text) > 5000 + 300 * (text.count("\n") + 1):  # one that a tool pressed together
        return page
    try:
        if kind == "py":
            _python(page, text, stem, home)
        elif ending in SCRIPTS:
            _Script(page, text, 0, stem)
        elif ending in STYLES:
            _styles(page, text, 0)
        elif ending in PAGES:
            _markup(page, text, stem)
        elif ending in DATA or name.startswith(".env"):
            _data(page, text, ending == "json")
        else:
            _others(page, text, ending)
    except (SyntaxError, ValueError, RecursionError) as exc:  # not written to the end, or in an older Python
        page.fault = min(max(getattr(exc, "lineno", None) or 1, 1), len(page.lines)) - 1
        _others(page, text, kind)
    return page


# What of it all is missing ----------------------------------------------------------------------------------------------
def missing(pages, new, born=lambda line, word="": 0):
    """{line: {name: the lines that made it}}, when these files are as in `new` (None: gone) and not as in `pages`: who
    needs what nobody makes any more. What was missing before is not told of, and neither is what an older line needs as
    well: that one did without. born(line, name): when a line was written, or since when it gives this name."""
    have = Counter(name for page in pages.values() for name in page.makes)
    after = have.copy()
    for key, page in new.items():
        after.subtract(iter(pages[key].makes if key in pages else ()))
        after.update(iter(page.makes if page else ()))
    then = {name for name, count in after.items() if count > 0}
    gone = {name for key in new if key in pages for name in pages[key].makes} - then
    found, lost = [], {}
    for key, page in pages.items():
        if key not in new:
            left = {(names, line) for names, lines in page.needs.items() if any(name in gone for name in names) and not any(name in then for name in names) for line in lines}
        elif new[key] and page.fault is not None and new[key].fault is None:  # it was read by its look, now by itself: no telling them apart
            left = {(names, line) for names, line in new[key].without(then) if any(name in gone for name in names)}
        elif new[key]:
            there = set(page.lines)
            left = {(names, line) for names, line in new[key].without(then) if line in there} - page.without(have)
        else:
            continue
        for names, line in left:
            word = next((name for name in names if name in gone), names[0])
            makers = {maker for name in names if name in gone for one in new if one in pages for maker in pages[one].makes.get(name, ())}
            makers = makers or {*page.inner.get(word[1], ()), *page.makes.get(("py", word[1]), ()), *page.makes.get(("js", word[1]), ())}
            found.append((line, word if word[0] != NOWHERE else (key, word[1]), makers))
    first = {}
    for line, word, _makers in found:
        first[word] = min(first.get(word, born(line)), born(line))
    for line, word, makers in found:
        if not makers or first[word] >= min(born(maker, word[1]) for maker in makers):
            lost.setdefault(line, {}).setdefault(word[1].rpartition(".")[2] if word[0] not in (FILE, PLACE) else word[1], set()).update(makers)
    return lost


# Texts within programs --------------------------------------------------------------------------------------------------
def _key(page, at, word):
    if not re.search(r"[^\W\d]", word):
        return
    if word.startswith("--"):
        page.make(at, (VAR, word[2:]))
    elif word.startswith("/"):
        page.make(at, (PLACE, _address(word)))
    else:
        page.make(at, (PART, word), *([(PART, word.rpartition(".")[2])] if "." in word else []))


def _address(text):
    """/cart/<id>?all=1 is /cart/."""
    return re.split(r"[?#<{:*$]", text, maxsplit=1)[0].rstrip("/") or "/"


def _file(text):
    return re.split(r"[?#]", text, maxsplit=1)[0].rstrip("/").rpartition("/")[2]


def _text(page, at, text, kind, whole=True):
    """What a text in a program names: a key, an element, a file, an address, or a piece of a page."""
    whole_text, text = text, text.strip()
    if not re.search(r"[A-Za-z]", text):
        return
    if re.fullmatch(r"[\w$@#.:/\\+-]+", text, re.ASCII):
        if text.startswith("--"):
            page.need(at, (VAR, text[2:]))
        elif text.startswith("/"):
            page.need(at, (PLACE, _address(text)), (FILE, _file(text)))
        elif re.fullmatch(r"[.#][A-Za-z][\w-]*", text):
            page.need(at, (MARK, text[1:]))
        elif "/" in text or re.search(r"\w\.\w{1,5}$", text):
            page.need(at, (FILE, _file(text)), (FILE, called(text)), (PART, text), (PART, text.rpartition(".")[2]), (LOOK, text))
        elif whole and re.fullmatch(r"[A-Za-z_$][\w$:-]*", text) and text.lower() not in COMMON and len(text) > 1:
            page.need(at, (PART, text), (kind, text), (kind + ".", text), (MARK, text), (LOOK, text), (FILE, text))
        return
    if re.search(r"</?[A-Za-z]", text) or re.search(r"(?:class|id)=", text):
        _attributes(page, at, whole_text)
    elif re.match(r"(?i)\s*(?:select|insert|update|delete|create|alter|drop|with|pragma)\b", text):
        for made, word in re.findall(r"""(?i)\b(create\s+(?:virtual\s+|temp\s+)?(?:table|view)(?:\s+if\s+not\s+exists)?|from|join|into|update|table)\s+["`\[]?(\w+)""", text):
            page.make(at, (PLACE, word)) if made.lower().startswith("create") else page.need(at, (PLACE, word))
    elif re.fullmatch(r"""[\w\s#.,:>+~*\[\]\\="'()^$|-]+""", text, re.ASCII) and re.search(r"(?:^|[\s,>+~(\w\]])[.#][A-Za-z]|\[data-", text):
        for word in re.findall(r"[.#]([A-Za-z][\w-]*)", text):
            page.need(at, (MARK, word))
        for name, value in re.findall(r"""\[(data-[\w-]+)(?:[~|^$*]?=\\?["']?([\w-]+))?""", text):
            page.need(at, (MARK, value or name))
    for word in re.findall(r"var\(\s*--([\w-]+)\s*\)", text):
        page.need(at, (VAR, word))


def _liner(text, first=0):
    """The line a place of the text is in."""
    ends = [found.start() for found in re.finditer("\n", text)]
    return lambda place: first + bisect_left(ends, place)


def _attributes(page, at, text):
    line_of = _liner(text, at)
    for found in ATTRIBUTE.finditer(text):
        name, value = found[1].lower(), next((one for one in found.groups()[1:] if one is not None), "")
        line = min(line_of(found.start()), len(page.lines) - 1)
        if name in ("class", "classname", ":class"):
            for word in re.findall(r"(?<![\w${-])[A-Za-z_][\w-]*(?![\w${-])", value):
                page.make(line, (MARK, word))
                page.need(line, (LOOK, word))
        elif name in ("id", "name") and re.fullmatch(r"[\w-]+", value):
            page.make(line, (MARK, value))
        elif name.startswith("data-"):
            page.make(line, (MARK, value), (MARK, name), (PART, re.sub(r"-(\w)", lambda one: one[1].upper(), name[5:])))
        elif name in ("for", "htmlfor", "list", "aria-labelledby", "aria-describedby", "aria-controls"):
            for word in value.split():
                page.need(line, (MARK, word))
        elif name in ("href", "src", "action", "poster", "srcset", "data"):
            if value.startswith("#"):
                len(value) > 1 and page.need(line, (MARK, value[1:]))
            elif value and "://" not in value and not value.startswith(("data:", "mailto:", "$", "{")):
                page.need(line, (FILE, _file(value)), (PLACE, _address(value)))
        elif name.startswith(("on", "@", "v-on")):
            for word in re.findall(r"(?<![.\w$])([A-Za-z_$][\w$]*)\s*\(", value):
                page.need(line, ("js", word), ("js.", word), (PART, word))
        elif name == "style":
            for word in re.findall(r"(?:^|[;\s])--([\w-]+)\s*:", value):
                page.make(line, (VAR, word))
            for word in re.findall(r"var\(\s*--([\w-]+)\s*\)", value):
                page.need(line, (VAR, word))


# Python -----------------------------------------------------------------------------------------------------------------
KNOWN = frozenset(dir(builtins)) | {"__file__", "__name__", "__doc__", "__spec__", "__package__", "__path__", "__class__", "__qualname__", "__module__"}
FUNCTIONS, LISTS = (ast.FunctionDef, ast.AsyncFunctionDef), (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def _given(nodes):
    """{name: its lines}: what a module, a class or a function gives a name to itself, not what the functions within do."""
    found, afar, todo = {}, set(), list(nodes)
    while todo:
        one, names = todo.pop(), ()
        if isinstance(one, (*FUNCTIONS, ast.ClassDef)):
            found.setdefault(one.name, []).append(one.lineno - 1)
            continue
        if isinstance(one, (ast.Lambda, *LISTS)):
            todo += [inner.target for inner in ast.walk(one) if isinstance(inner, ast.NamedExpr)]
            continue
        if isinstance(one, ast.Name):
            names = () if isinstance(one.ctx, ast.Load) else (one.id,)
        elif isinstance(one, (ast.Import, ast.ImportFrom)):
            for alias in one.names:
                found.setdefault((alias.asname or alias.name).split(".")[0], []).append(alias.lineno - 1)
        elif isinstance(one, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
            names = (one.name,) if one.name else ()
        elif isinstance(one, ast.MatchMapping):
            names = (one.rest,) if one.rest else ()
        elif isinstance(one, (ast.Global, ast.Nonlocal)):
            afar.update(one.names)
        for name in names:
            found.setdefault(name, []).append(one.lineno - 1)
        todo.extend(ast.iter_child_nodes(one))
    return {name: lines for name, lines in found.items() if name not in afar}


def _python(page, text, stem, home):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # of the user's program, not of this one
        tree = ast.parse(text)
    top, modules, everything = _given(tree.body), {}, False
    for one in ast.walk(tree):
        if isinstance(one, ast.Global):
            for name in one.names:
                top.setdefault(name, []).append(one.lineno - 1)
        elif isinstance(one, (ast.Import, ast.ImportFrom)):
            for alias in one.names:
                everything |= alias.name == "*"
                modules[alias.asname or alias.name] = alias.name.rpartition(".")[2]
    for name, lines in top.items():
        for at in lines:
            page.make(at, ("py", name), ("py", f"{stem}.{name}"))
    todo = [(one, ()) for one in tree.body]  # a node, and what the functions and the class around it give names to
    while todo:
        one, around = todo.pop()
        at = getattr(one, "lineno", 1) - 1
        if isinstance(one, (*FUNCTIONS, ast.Lambda)):
            args = [*one.args.posonlyargs, *one.args.args, *one.args.kwonlyargs]
            rest = [arg for arg in (one.args.vararg, one.args.kwarg) if arg]
            for arg in args if isinstance(one, FUNCTIONS) else ():
                page.make(arg.lineno - 1, (ARG, f"{one.name}.{arg.arg}"))
            outside = [*one.args.defaults, *one.args.kw_defaults, *(arg.annotation for arg in (*args, *rest))]
            if isinstance(one, FUNCTIONS):
                outside.append(one.returns)
                for mark in one.decorator_list:
                    if isinstance(mark, ast.Call) and mark.args and isinstance(mark.args[0], ast.Constant) and str(mark.args[0].value).startswith("/"):
                        page.make(mark.lineno - 1, (PLACE, _address(mark.args[0].value)))  # @app.get("/cart")
                    else:
                        outside.append(mark)
            todo += [(part, around) for part in outside if part is not None]
            body = one.body if isinstance(one, FUNCTIONS) else [one.body]
            own = _given(body)
            for name, lines in (*own.items(), *((arg.arg, [arg.lineno - 1]) for arg in (*args, *rest))):
                page.inner.setdefault(name, set()).update(page.lines[line] for line in lines)
            inside = ({arg.arg for arg in (*args, *rest)} | set(own), False), *(level for level in around if not level[1])
            todo += [(part, inside) for part in body]
        elif isinstance(one, ast.ClassDef):
            own = _given(one.body)
            methods = {part.name for part in one.body if isinstance(part, FUNCTIONS)}
            for name, lines in own.items():
                for line in lines:
                    page.make(line, ("py.", name), (ARG, f"{one.name}.{name}"), *([] if name in methods else [(PART, name)]))
            for maker in one.body:
                if isinstance(maker, FUNCTIONS) and maker.name == "__init__":
                    for arg in (*maker.args.args[1:], *maker.args.kwonlyargs):
                        page.make(arg.lineno - 1, (ARG, f"{one.name}.{arg.arg}"))
            todo += [(part, around) for part in (*one.decorator_list, *one.bases, *(word.value for word in one.keywords))]
            todo += [(part, ((set(own), True), *around)) for part in one.body]
        elif isinstance(one, LISTS):
            own = {inner.id for part in one.generators for inner in ast.walk(part.target) if isinstance(inner, ast.Name)}
            inside = (own, False), *around
            todo.append((one.generators[0].iter, around))
            todo += [(part, inside) for part in (*([one.key, one.value] if isinstance(one, ast.DictComp) else [one.elt]), *(part.iter for part in one.generators[1:]), *(test for part in one.generators for test in part.ifs))]
        elif isinstance(one, ast.Name):
            if isinstance(one.ctx, ast.Load) and one.id not in KNOWN and one.id not in top and not any(one.id in names for names, _class in around):
                page.need(at, ("py" if everything else NOWHERE, one.id))
        elif isinstance(one, ast.Attribute):
            line = one.end_lineno - 1
            if not isinstance(one.ctx, ast.Load):
                page.make(line, (PART, one.attr))
            else:
                if isinstance(one.value, ast.Name) and one.value.id in modules:
                    page.need(line, ("py", f"{modules[one.value.id]}.{one.attr}"))
                if one.attr.lower() not in COMMON:
                    page.need(line, (PART, one.attr), ("py.", one.attr), ("py", one.attr))
            todo.append((one.value, around))
        elif isinstance(one, ast.ImportFrom):
            module = (one.module or home).rpartition(".")[2]
            for alias in one.names:
                page.need(alias.lineno - 1, (FILE, module) if alias.name == "*" else ("py", f"{module}.{alias.name}"))
        elif isinstance(one, ast.Import):
            for alias in one.names:
                page.need(alias.lineno - 1, (FILE, alias.name.rpartition(".")[2]))
        elif isinstance(one, ast.Dict):
            for key, value in zip(one.keys, one.values):
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    _key(page, key.lineno - 1, key.value)
                elif key is not None:
                    todo.append((key, around))
                todo.append((value, around))
        elif isinstance(one, ast.Call):
            name = one.func.id if isinstance(one.func, ast.Name) else one.func.attr if isinstance(one.func, ast.Attribute) else ""
            for word in one.keywords:
                if word.arg and name in ("dict", "SimpleNamespace", "Namespace"):
                    _key(page, word.lineno - 1, word.arg)
                elif word.arg:
                    page.need(word.lineno - 1, (ARG, f"{name}.{word.arg}"))
                todo.append((word.value, around))
            first = one.args[0] if one.args else None
            if name in ("path", "re_path", "route", "Route", "add_url_rule", "add_route", "add_api_route") and isinstance(first, ast.Constant) and isinstance(first.value, str):
                page.make(first.lineno - 1, (PLACE, _address("/" + first.value.lstrip("^/"))))
                first = None
            todo += [(part, around) for part in (one.func, *([first] if first is not None else []), *one.args[1:])]
        elif isinstance(one, ast.Subscript) and isinstance(one.slice, ast.Constant) and isinstance(one.slice.value, str) and not isinstance(one.ctx, ast.Load):
            _key(page, one.slice.lineno - 1, one.slice.value)
            todo.append((one.value, around))
        elif isinstance(one, ast.Compare) and any(isinstance(part, ast.Constant) and isinstance(part.value, str) and part.value.startswith("/") for part in one.comparators):
            for part in (one.left, *one.comparators):  # if path == "/cart"
                if isinstance(part, ast.Constant) and isinstance(part.value, str) and part.value.startswith("/"):
                    page.make(part.lineno - 1, (PLACE, _address(part.value)))
                else:
                    todo.append((part, around))
        elif isinstance(one, ast.Constant):
            if isinstance(one.value, str):
                _text(page, at, one.value, "py")
        elif isinstance(one, ast.JoinedStr):
            for part in one.values:
                if isinstance(part, ast.Constant):
                    _text(page, min(part.lineno, len(page.lines)) - 1, part.value, "py", whole=False)
                else:
                    todo.append((part, around))
        elif not (isinstance(one, ast.Expr) and isinstance(one.value, ast.Constant)):  # a text by itself is for people
            todo.extend((part, around) for part in ast.iter_child_nodes(one))


# Scripts ----------------------------------------------------------------------------------------------------------------
TOKEN = re.compile(r"""
    (?P<gap>(?:\s+|//[^\n]*|/\*(?:[^*]|\*(?!/))*(?:\*/|\Z))+)
  | (?P<text>"(?:[^"\\\n]|\\[\s\S])*"?|'(?:[^'\\\n]|\\[\s\S])*'?)
  | (?P<name>[^\W\d][\w$]*|[$@\#][\w$]*)
  | (?P<number>\d[\w.]*)
  | (?P<mark>=>|\.\.\.|\?\.(?!\d)|[=!]==?|&&|\|\||\?\?|.)
    """, re.X)
PATTERN = re.compile(r"/(?![*/])(?:[^\\/\[\n]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/[a-z]*")
PIECE = re.compile(r"(?:[^`\\$]|\\[\s\S]|\$(?!\{))*")


class _Script:
    """A script by its brackets: what each block gives a name to, and which names are used within which."""

    def __init__(self, page, text, first, stem):
        self.page, self.stem, self.first = page, stem, first
        self.what, self.word, self.said, self.line = [], [], [], []  # word: a text is only a quote there, what it says stands in said
        self._cut(re.sub(r"\A#!.*", "", text))
        self.word += ["", "", ""]  # nothing follows
        self.pair, self.block, self.begins, self.within, self.above, self.known = {}, {}, [0], [], [0], [set()]
        self.steps = 30 * len(self.what) + 100_000  # how far may be looked ahead in all: a tangle is not worth minutes
        self.taken, self.uses, self.bodies, self.alone = set(), [], set(), False  # alone: a module, whose names are not those of the other files
        open_, now = [], 0
        for at in range(len(self.what)):
            self.within.append(now)
            word = self.word[at] if self.what[at] == "mark" else ""
            if word in ("(", "[", "{"):
                if word == "{":
                    self.block[at] = len(self.above)
                    self.begins.append(at)
                    self.above.append(now)
                    self.known.append(set())
                    open_.append((at, now))
                    now = self.block[at]
                else:
                    open_.append((at, now))
            elif word in (")", "]", "}"):
                if page.fault is None and (not open_ or self.word[open_[-1][0]] + word not in ("()", "[]", "{}")):
                    page.fault = self.line[at]
                if open_:
                    begun, now = open_.pop()
                    self.pair[begun] = at
        if open_ and page.fault is None:
            page.fault = self.line[open_[-1][0]]
        for at in range(len(self.what)):
            if at not in self.taken:
                getattr(self, "_" + self.what[at], lambda at: None)(at)
        for word, line, block in self.uses:
            while block and word not in self.known[block]:
                block = self.above[block]
            if word not in self.known[block]:
                page.need(line, (NOWHERE if self.alone else "js", word))

    def _cut(self, text):
        at, line, braces, inside = 0, self.first, 0, []
        end, template = len(text), False
        while at < end:
            if template:
                piece = PIECE.match(text, at)
                self._put("piece", piece[0], line)
                line, at = line + piece[0].count("\n"), piece.end()
                template = False
                if text[at:at + 2] == "${":
                    inside.append(braces)
                    self._put("mark", "(", line)
                    at += 2
                else:
                    at += 1
                continue
            found = TOKEN.match(text, at)
            kind, word = found.lastgroup, found[0]
            at = found.end()
            if kind == "gap":
                line += word.count("\n")
                continue
            if word == "`":
                template = True
                continue
            if word == "/" and self._begins() and (pattern := PATTERN.match(text, at - 1)):
                self._put("number", "/", line)
                at = pattern.end()
                continue
            if word == "{":
                braces += 1
            elif word == "}":
                if inside and inside[-1] == braces:
                    inside.pop()
                    self._put("mark", ")", line)
                    template = True
                    continue
                braces -= 1
            self._put(kind, word[1:-1] if kind == "text" else word, line)
            line += word.count("\n") if kind == "text" else 0

    def _put(self, kind, word, line):
        self.what.append(kind)
        self.word.append(word if kind in ("name", "mark") else '"')
        self.said.append(word)
        self.line.append(line)

    def _begins(self):
        """Whether a value may begin here: then `/` begins a pattern and divides nothing."""
        return not self.what or (self.what[-1] == "mark" and self.word[-1] not in (")", "]", "}")) or (self.what[-1] == "name" and self.word[-1] in ("return", "typeof", "case", "in", "of", "delete", "void", "throw", "else", "await", "yield"))

    def _before(self, at, back=1):
        return self.word[at - back] if at >= back else ""

    def _past(self, at):
        """The place after this one, brackets as a whole."""
        self._step(1)
        return self.pair.get(at, at) + 1

    def _step(self, count):
        self.steps -= count
        if self.steps < 0:
            raise ValueError("too tangled to be read")

    def _give(self, at, block):
        word = self.word[at]
        self.taken.add(at)
        self.known[block].add(word)
        if block:
            self.page.inner.setdefault(word, set()).add(self.page.lines[self.line[at]])
        else:
            self.page.make(self.line[at], ("js", word), ("js", f"{self.stem}.{word}"))

    def _part(self, at, word):
        if word.lower() not in COMMON:
            self.page.need(self.line[at], (PART, word), ("js.", word), ("js", word))

    def _shape(self, at, block):
        """The names a pattern gives: a, {b, c: d = 1, ...rest}, [e, f]. Returns the place after it."""
        end = self.pair.get(at)
        if self.word[at] in ("{", "[") and end and self.what[at] == "mark":
            one, keys = at + 1, self.word[at] == "{"
            while one < end:
                if self.word[one] in (",", "..."):
                    one += 1
                    continue
                if keys and self.word[one] == "[" and self.word[self._past(one)] == ":":  # {[KEY]: value}
                    one = self._past(one) + 1
                elif keys and self.word[one + 1] == ":" and self.what[one] in ("name", "text", "number"):
                    self._part(one, self.said[one])
                    self.taken.add(one)
                    one += 2
                elif keys and self.what[one] == "name" and self._before(one) != "...":
                    self._part(one, self.word[one])
                one = max(self._shape(one, block), one + 1)
                while one < end and self.word[one] != ",":  # its value where none is given
                    one = self._past(one)
            return end + 1
        if self.what[at] == "name":
            self._give(at, block)
        return at + 1

    def _arguments(self, at, block):
        one, end = at + 1, self.pair.get(at, at)
        self.bodies.add(block)
        self._step(end - one)
        for inner in range(one, end):  # one argument's own value may come from another argument
            if self.within[inner] == self.within[at]:
                self.within[inner] = block
                if inner in self.block:
                    self.above[self.block[inner]] = block
        while one < end:
            while self.what[one] == "name" and one + 1 < end and self.what[one + 1] == "name" or self.word[one] == "...":  # private readonly a
                self.taken.add(one)
                one += 1
            one = self._shape(one, block)
            while one < end and self.word[one] != ",":  # its type, its value
                one = self._past(one)
            one += 1

    def _body(self, at):
        """The block of a function whose brackets end before `at`, past the type TypeScript has there."""
        if self.word[at] == ":":
            at += 1
            while at < len(self.what) and self.word[at] not in ("{", "=>", ";", ",", ")", "="):
                at = self._past(at)
        return self.block.get(at + 1 if self.word[at] == "=>" else at)

    def _mark(self, at):
        if self.word[at] == "(" and at in self.pair:
            end = self.pair[at] + 1
            if self.word[end] == "{" and (self._before(at) == "]" or at and self.what[at - 1] == "text"):  # [READ](size) {
                self._arguments(at, self.block[end])
            elif self.word[end] == "=>" or self.word[end] == ":" and self._before(at) in ("=", "(", ",", "async", ":", "return") and self._arrow(end):
                block = self._body(end)
                self._arguments(at, self.within[at] if block is None else block)

    def _arrow(self, at):
        while at < len(self.what) and self.word[at] not in ("=>", ";", ",", ")", "}"):
            at = self._past(at) if self.word[at] in ("(", "[", "{", "<") else at + 1
        return self.word[at] == "=>"

    def _name(self, at):
        word, before, after = self.word[at], self._before(at), self.word[at + 1]
        if before in (".", "?."):
            if after == "=":
                self.page.make(self.line[at], (PART, word))
                if self._before(at, 2) in ("window", "globalThis", "self", "exports", "module"):
                    self.page.make(self.line[at], ("js", word), ("js", f"{self.stem}.{word}"))
            else:
                self._part(at, word)
        elif after == "=>":
            block = self._body(at + 1)
            self._give(at, self.within[at] if block is None else block)
        elif (after == ":" or after == "?" and self.word[at + 2] == ":") and (before in ("{", "}", ",", ";", "readonly") or self._first(at)):
            self.page.make(self.line[at], (PART, word))  # or a label
        elif word in KEYWORDS and (after != "(" or word in HEADS) and self._keyword(at, word):
            pass
        elif after == "(" and at + 1 in self.pair and self.word[self.pair[at + 1] + 1] in ("{", ":") and (block := self._body(self.pair[at + 1] + 1)) is not None and before not in ("?", ":", "case", "new"):
            self.page.make(self.line[at], ("js.", word))  # total(items) {
            self._arguments(at + 1, block)
        elif word.startswith("#"):
            self.page.make(self.line[at], (PART, word))
        elif word not in KEYWORDS and before not in ("break", "continue"):
            if before in ("{", ",") and after in (",", "}") and self.within[at]:  # {total, rate}
                self.page.make(self.line[at], (PART, word))
            elif (after in ("=", ";") or self._first(at + 1)) and (before in ("{", "}", ";", "static", "private", "public", "readonly", "protected") or self._first(at)) and self._class(at):
                self.page.make(self.line[at], (PART, word))
                return
            self.uses.append((word, self.line[at], self.within[at]))

    def _first(self, at):
        """Whether it is the first of its line."""
        return not at or at < len(self.line) and self.line[at] > self.line[at - 1]

    def _class(self, at):
        """Whether this stands right in a class."""
        begun = self.begins[self.within[at]] - 1
        while begun > 0 and self.word[begun] not in (";", "}", ")", "class"):
            begun -= 1
        return self.word[begun] == "class"

    def _keyword(self, at, word):
        """What a word of the language gives names to. False: it is a plain name here."""
        block, one = self.within[at], at + 1
        while word == "var" and block and block not in self.bodies:
            block = self.above[block]
        if word in ("const", "let", "var", "using"):
            while one < len(self.what):
                one = self._shape(one, block)
                if self.word[one] in ("of", "in"):  # for (const row of rows)
                    break
                while one < len(self.what) and self.word[one] not in (",", ";", ")", "]", "}") and not self._ended(one):
                    one = self._past(one)
                if self.word[one] != ",":
                    break
                one += 1
        elif word == "function":
            one += self.word[one] == "*"
            if self.what[one:one + 1] == ["name"]:
                self._give(one, block)
                one += 1
            if self.word[one] == "(" and one in self.pair:
                body = self._body(self.pair[one] + 1)
                self._arguments(one, block if body is None else body)
        elif word in ("class", "interface", "enum", "namespace", "type") and self.what[one:one + 1] == ["name"] and self.word[one] not in KEYWORDS:
            self._give(one, block)
        elif word == "catch" and self.word[one] == "(" and one in self.pair:
            self._arguments(one, self.block.get(self.pair[one] + 1, block))
        elif word == "import" and self.word[one] not in ("(", "."):
            self._import(one)
        elif word == "export":
            self.alone = True
            if self.word[one] in ("{", "*"):
                self._export(one)
        else:
            return word not in ("get", "set", "of", "from", "as", "type", "is", "namespace", "using", "declare", "abstract", "async", "static") or self.what[at + 1:at + 2] == ["name"]
        return True

    def _ended(self, at):
        """Whether a new statement begins on this line, with no semicolon before it."""
        return self.line[at] > self.line[at - 1] and self.what[at] == "name" and self.word[at] not in ("in", "of", "instanceof", "as", "satisfies") and (self.what[at - 1] != "mark" or self.word[at - 1] in (")", "]", "}"))

    def _import(self, at):
        end = next((one for one in range(at, min(at + 400, len(self.what))) if self.what[one] == "text"), None)
        if end is None:
            return
        source, one, self.alone = called(self.said[end]), at, True
        self.taken.update(range(at, end + 1))
        self.page.need(self.line[end], (FILE, _file(self.said[end])), (FILE, source), (PART, self.said[end]))
        while one < end:
            if self.what[one] == "name" and self.word[one] not in ("from", "type", "as"):
                if self.word[one + 1] == "as":
                    self.page.need(self.line[one], ("js", f"{source}.{self.word[one]}"))
                    one += 2
                elif self._before(one) in ("{", ","):
                    self.page.need(self.line[one], ("js", f"{source}.{self.word[one]}"))
                self._give(one, 0)
            one += 1

    def _export(self, at):
        end, self.alone = self.pair.get(at, at), True
        source = called(self.said[end + 2]) if self.word[end + 1] == "from" and self.what[end + 2:end + 3] == ["text"] else ""
        for one in range(at + 1, end):
            if self.what[one] == "name" and self.word[one] != "as":
                if self.word[one + 1] in (",", "}"):
                    self.page.make(self.line[one], ("js", f"{self.stem}.{self.word[one]}"))
                if self._before(one) != "as":
                    self.page.need(self.line[one], ("js", f"{source}.{self.word[one]}")) if source else self.uses.append((self.word[one], self.line[one], 0))
                self.taken.add(one)

    def _text(self, at):
        word, before, after, line = self.said[at], self._before(at), self.word[at + 1], self.line[at]
        caller, giver = self._before(at, 2).lower(), self._before(at, 4)
        if after == ":" and before in ("{", ","):
            _key(self.page, line, word)
        elif before == "=" and caller in ("classname", "class"):
            _attributes(self.page, line, f'class="{word}"')
        elif before == "=" and caller == "id" or before == "(" and caller == "createelement":
            self.page.make(line, (MARK, word))
        elif before in ("(", ",") and any(self._before(at, back).lower() == "classlist" for back in (4, 6, 8)):
            self.page.make(line, (MARK, word))
            self.page.need(line, (LOOK, word))
        elif before == "(" and caller == "setproperty":
            _key(self.page, line, word)
        elif before == "(" and caller == "getelementbyid":
            self.page.need(line, (MARK, word))
        elif word.startswith("/") and (before in ("case", "===", "==") or before == "(" and (caller in ("startswith", "route") or caller in ROUTES and SERVERS.match(giver))):
            self.page.make(line, (PLACE, _address(word)))
        else:
            _text(self.page, line, word, "js")

    def _piece(self, at):
        _text(self.page, self.line[at], self.said[at], "js", whole=False)


# Stylesheets, pages, data -----------------------------------------------------------------------------------------------
def _still(found):
    return re.sub(r"[^\n]", " ", found[0])


def _styles(page, text, first):
    text = re.sub(r"/\*[\s\S]*?(?:\*/|\Z)|(?<![:\w\"'(])//[^\n]*", _still, text)
    line, begun, deep = _liner(text, first), 0, 0
    for found in re.finditer("[{};]", text):
        head, begun_at, begun = text[begun:found.start()], begun, found.end()
        deep += {"{": 1, "}": -1, ";": 0}[found[0]]
        if deep < 0 and page.fault is None:
            page.fault = line(found.start())
        if found[0] != "{":
            continue
        if name := re.match(r"\s*@(?:-\w+-)?(?:keyframes|mixin|function)\s+([\w-]+)", head):
            page.make(line(found.start()), (PLACE, "@" + name[1]))
        elif not head.lstrip().startswith("@"):
            for word in re.finditer(r"[.#](-?[A-Za-z_][\w-]*)", head):
                page.make(line(begun_at + word.start()), (LOOK, word[1]))
    if deep > 0 and page.fault is None:
        page.fault = line(text.rfind("{"))
    for found in re.finditer(r"--([\w-]+)\s*:|\$([\w-]+)\s*(:?)|var\(\s*--([\w-]+)\s*\)|\banimation(?:-name)?\s*:\s*([^;}]+)|url\(\s*[\"']?([^\"')\s]+)|@import\s+[\"']([^\"']+)", text):
        at = line(found.start())
        if found[1] or found[2]:
            (page.make if found[1] or found[3] else page.need)(at, (VAR, found[1] or "$" + found[2]))
        elif found[4]:
            page.need(at, (VAR, found[4]))
        elif found[5]:
            for word in re.findall(r"(?<![\w.-])[A-Za-z][\w-]*", found[5]):
                page.need(at, (PLACE, "@" + word))
        elif not (found[6] or found[7]).startswith(("data:", "http", "#")):
            page.need(at, (FILE, _file(found[6] or found[7])))


def _markup(page, text, stem):
    """A page, with the scripts and stylesheets in it."""
    line, text = _liner(text), re.sub(r"<!--[\s\S]*?(?:-->|\Z)", _still, text)

    def inner(found):
        if found[2].strip():
            _styles(page, found[2], line(found.start(2))) if found[1].lower() == "style" else _Script(page, found[2], line(found.start(2)), stem)
        return text[found.start():found.start(2)] + re.sub(r"[^\n]", " ", found[2]) + f"</{found[1]}>"
    text = re.sub(r"<(script|style)\b[^>]*>([\s\S]*?)</\1\s*>", inner, text, flags=re.I)
    _attributes(page, 0, text)


def _data(page, text, whole=False):
    if whole:
        try:
            json.loads(text)
        except json.JSONDecodeError as exc:
            page.fault = min(exc.lineno, len(page.lines)) - 1
    for at, row in enumerate(text.split("\n")[:len(page.lines)]):
        if row.lstrip().startswith(("#", "//", ";")):
            continue
        for found in re.finditer(r'"((?:[^"\\]|\\.)*)"(\s*:)?', row):
            if found[2]:
                _key(page, at, found[1])
            else:
                for word in found[1].split():
                    if re.search(r"\w\.\w{1,5}$", word):
                        page.need(at, (FILE, _file(word)))
        if found := re.match(r"\s*(?:-\s+|export\s+)?'?([\w./-]+)'?\s*[:=]", row):
            _key(page, at, found[1])
        elif found := re.match(r"\s*\[+([\w./-]+)\]+\s*$", row):
            _key(page, at, found[1])


def _others(page, text, kind):
    """Another language, line by line."""
    for at, row in enumerate(text.split("\n")[:len(page.lines)]):
        row = REMARK.sub("", row)
        for quoted in QUOTED.findall(row):
            _text(page, at, quoted[1:-1], kind)
        row = QUOTED.sub('""', row)
        made = {name for found in GIVES.findall(row) for name in found if name and name.lower() not in CONTROL and not name.isdigit()}
        if found := re.match(r"\s*(?:import|using|use|from|require|include)\b(.*)", row):
            made |= set(re.findall(r"\w+", found[1])[-1:]) | set(re.findall(r"\bas\s+(\w+)", found[1])) | set(re.findall(r"[{,]\s*(\w+)", found[1]))
        for name in made:
            page.make(at, (kind, name), (PART, name))
        for word in set(re.findall(r"[^\W\d]\w*", row)) - made:
            if len(word) > 1 and word.lower() not in COMMON and word.lower() not in KEYWORDS:
                page.need(at, (kind, word), (PART, word))
