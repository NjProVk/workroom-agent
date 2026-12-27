"""Names one request brings and another uses: a function, a key of a translation, a class of a stylesheet.

Lines tell who stands on whom only where one was written from another. A call of a function that an earlier request
brought is a line of its own; without the function the program breaks. What a name is differs from language to language,
so this is a guess, and it errs on the side of asking: a question too many costs one press, a silent break costs the trust
in the switch. Words of the languages themselves and of comments are nobody's names, or every request would stand on
every other.
"""
from __future__ import annotations

from functools import lru_cache
import re

DEFINES = re.compile(r"""
      \b(?:def|class|function|func|fun|fn|const|let|var|val|type|interface|struct|enum|import|module|trait|table|record|protocol|extension)\s+(?:self\.)?(\w+)
    | (?:^|[\s,({.\#$])(\w+)\s*(?:=(?!=)|:(?!:))                       # rate = 9, "home": 1, color: red
    | (?:^|\s|,)[.\#](-?\w[\w-]*)[^;{}]*\{                             # .pay {
    | \b(?:id|class|name|for|key)=["']([\w-]+)                         # id="code"
    | (?:^|[\s:.])(\w+)\s*\([^()]*\)\s*(?:->|:|\{|$)                   # total(items) {, delivery(w: number): number {
    | --([\w-]+)\s*:                                                   # --edge: #263247
    """, re.X)
WORDS = re.compile(r"\w+")
# Text for people, not for a machine: its words are no names.
PROSE = (".md", ".markdown", ".txt", ".rst", ".adoc", ".log", ".csv")
COMMENT = re.compile(r"""^\s*(?:\#(?![\w-]+\s*[{,.:>\[])|//|/\*|\*(?:\s|/|$)|<!--|--\s|;;|%%|"{3}|'{3}|REM\b)""")
TAILS = re.compile(r"""(?:\s\#\s|(?<![:"'\w])//\s|/\*).*$""")
OF_LANGUAGES = frozenset("""
    abstract alias also and any app apply args array assert async await auto base begin bool boolean break byte bytes callback case catch char class clone
    console const constructor continue data debugger declare default defer delete dict document double elif else elsif elseif empty enum enumerate error
    except export extends extern false filter final finally first fixed float fmt foreach form format from func function get global goto href html if
    implements import include index inline input insert instanceof int integer interface into isinstance item items join keyof keys lambda last len length
    let list local long main map match math max method min mod module mut mutable namespace native new next nil none not null number object of open operator
    optional or out override package panic param params parent pass path print println private process protected proto public query raise range read
    readonly record reduce register replace request require response result return returns reversed root row rows self set setter short signed sizeof some
    sort sorted source split static std str string struct sub sum super switch synchronized table template test text then this throw throws time title trait
    true try tuple type typedef typeof undefined union unknown unless unsafe unset unsigned until update use using value values var vec virtual void
    volatile when where while width window with word words write yield zip
    absolute active after align anchor animation area article aside background before block body bold border both bottom box button center clear color
    column content cursor dark direction display div even fill fixed flex font footer grid head header height hidden hover img important inherit inner
    justify label left letter light line link margin media meta middle none normal opacity order outline overflow padding pointer position print radius
    relative repeat right scale section select shadow size small solid span square stretch strong style submit svg target tbody td thead top transform
    transition uppercase url user vertical viewport visibility weight white wrap
    select insert create alter drop where join inner outer left right group having limit values primary foreign references constraint unique varchar text
    print input open file files line lines name names number
    addeventlistener appendchild argv array attributeerror baseexception capitalize casefold ceil children classlist closest contains createelement
    createtextnode dataset datetime decode encode encoding endswith exception exists exit extend filenotfounderror firstchild floor foreach fromentries
    getattr getattribute getelementbyid haskey hasattr id indexerror indexof innerhtml innertext isarray isdigit isoformat json keyerror localstorage
    lower lstrip math mkdir notimplementederror onclick oninput oserror padstart parentnode parse parsefloat parseint pathlib popitem preventdefault
    promise push queryselector queryselectorall readlines removeattribute removechild removeeventlistener removeprefix rstrip runtimeerror sessionstorage
    setattr setattribute setdefault settimeout slice splice splitlines startswith stderr stdin stdout stopiteration strftime strip stringify style sys
    systemexit textcontent toggle tofixed tolocalestring tolowercase tostring touppercase trim typeerror upper utf valueerror
    ascii async charset content device doctype initial lang noopener noreferrer px rem rgba rgb stylesheet utf8 viewport
""".split())


def _said(path, rows):
    """The lines as text, without those that are only for people."""
    if path.lower().endswith(PROSE):
        return []
    said = [row.decode("utf-8", "replace") if isinstance(row, bytes) else row for row in rows]
    return [TAILS.sub("", text) for text in said if not COMMENT.match(text)]


def _explicit(text):
    """Names a line brings for certain: they count even when short."""
    found = DEFINES.findall(text)
    # Before a colon in a text for people stands a word, not a name; behind `def` it is one in any alphabet.
    made = [one[0] for one in found if one[0]] + [name for one in found for name in one[1:] if name and name.isascii()]
    if several := re.match(r"\s*(?:export\s+)?(?:const|let|var)?\s*[\[({]?\s*(\w+(?:\s*,\s*\w+)+)\s*[\])}]?\s*:?=(?!=)", text):  # low, high = 1, 2
        made += WORDS.findall(several.group(1))
    return {part for name in made for part in WORDS.findall(name)} | {name for name in made if "-" in name}


def _imported(text):
    """What a line fetches from elsewhere. Whoever uses it breaks without the line, however common the name is."""
    made = re.findall(r"\bas\s+(\w+)", text) if re.match(r"\s*(?:import|from|use|with)\b", text) else []
    if listed := re.match(r"\s*(?:import|from\b.*?\bimport)\s+(?:type\s+)?(?:\*\s+as\s+)?[({]?([\w\s,]+)", text):  # import { one, two } from
        made += [name for name in WORDS.findall(listed.group(1)) if name not in ("from", "as", "import")]
    return {name for name in made if len(name) > 1}


def _names(found, least):
    return {name for name in found if len(name) > least and not name[0].isdigit() and name.lower() not in OF_LANGUAGES}


def names(path, rows, fresh=None):
    """The names these lines bring, for certain and perhaps. fresh: the words that were not at their places before."""
    texts = _said(path, rows)
    sure, likely = {name for text in texts for name in _explicit(text)}, {word for text in texts for word in WORDS.findall(text)}
    if fresh is not None:
        sure, likely = {name for name in sure if name in fresh or "-" in name}, likely & fresh
    fetched = {name for text in texts for name in _imported(text)}
    # In an unknown language any longer word may be a name; one with letters of another alphabet hardly is.
    return _names(sure, 1) | (fetched if fresh is None else fetched & fresh), {name for name in _names(likely, 3) if name.isascii()}


def brought(path, rows, fresh=None):
    sure, likely = names(path, rows, fresh)
    return sure | likely


def used(path, rows):
    texts = _said(path, rows)
    return {word for text in texts for word in WORDS.findall(text)} | {word for text in texts for word in re.findall(r"[\w]+(?:-[\w]+)+", text)}


@lru_cache(maxsize=100_000)
def _of(prose, text):
    texts = [] if prose else [text]
    return ({name for one in _said("", texts) for name in _explicit(one)}, {word for one in _said("", texts) for word in WORDS.findall(one)},
            {name for one in _said("", texts) for name in _imported(one)}, used("", texts))


def of_line(path, text, fresh=None):
    """(what one line brings for certain, what perhaps, what it uses). Files are gone through again and again: kept."""
    certain, every, fetched, uses = _of(path.lower().endswith(PROSE), text)
    if fresh is not None:
        certain, every, fetched = {name for name in certain if name in fresh or "-" in name}, every & fresh, fetched & fresh
    return _names(certain, 1) | fetched, {name for name in _names(every, 3) if name.isascii()}, uses


def called(path):
    """What a file is called in others' lines: logo.svg is logo, cart/index.js is cart."""
    *home, name = path.replace("\\", "/").split("/")
    stem = name.partition(".")[0]
    return home[-1] if home and stem in ("index", "__init__", "mod", "main") else stem
