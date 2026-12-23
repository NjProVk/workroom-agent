"""One place on a page: the element a selector names, or the words that stand beside a label.

A page's source becomes a small tree, put together as a browser would (an unclosed <p> or <td> ends where the next one
begins, a table gets its <tbody>), so that a path made in a browser finds the same element here. Selectors: tag, #id,
.class, [attribute="value"], :nth-of-type(n), :nth-child(n), :first-child, inside (a space) and right inside (>), a comma
for one or the other. That is what the app and the agent write; anything else is refused in words, not guessed at."""
from __future__ import annotations

from html.parser import HTMLParser
import re

VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
UNSEEN = frozenset("script style noscript template svg head title".split())
LINE = frozenset("address article aside blockquote br dd div dl dt fieldset figure footer form h1 h2 h3 h4 h5 h6 header hr li main nav ol option p pre section table tbody td tfoot th thead tr ul".split())
# What the start of a tag ends, when it was left open, and how far up to look for it.
ENDS = {"li": ({"li"}, {"ul", "ol"}), "dt": ({"dt", "dd"}, {"dl"}), "dd": ({"dt", "dd"}, {"dl"}), "option": ({"option"}, {"select"}), "tr": ({"tr", "td", "th"}, {"table"}),
        "td": ({"td", "th"}, {"tr", "table"}), "th": ({"td", "th"}, {"tr", "table"}), "tbody": ({"tr", "thead", "tbody"}, {"table"}), "tfoot": ({"tr", "thead", "tbody"}, {"table"})}
ENDS_P = LINE - {"br", "dd", "dt", "li", "option", "tbody", "td", "tfoot", "th", "thead", "tr"}

STEP = re.compile(r"""(?P<way>\s*>\s*|\s+)?(?P<tag>[\w-]+|\*)?(?P<rest>(?:\#(?:[\w-]|\\.)+|\.(?:[\w-]|\\.)+|\[[\w:-]+(?:[~|^$*]?=(?:"[^"]*"|'[^']*'|[\w-]+))?\]|:(?:first-child|last-child|nth-(?:of-type|child)\(\d+\)))*)""", re.X)
PART = re.compile(r"""\#((?:[\w-]|\\.)+)|\.((?:[\w-]|\\.)+)|\[([\w:-]+)(?:([~|^$*]?=)(?:"([^"]*)"|'([^']*)'|([\w-]+)))?\]|:([\w-]+)(?:\((\d+)\))?""")


class Node:
    __slots__ = ("tag", "attributes", "parent", "inside")

    def __init__(self, tag, attributes=(), parent=None):
        self.tag, self.attributes, self.parent, self.inside = tag, {name: value or "" for name, value in attributes}, parent, []

    def elements(self):
        return [one for one in self.inside if isinstance(one, Node)]

    def walk(self):
        """Every element inside, in the page's order; no recursion: a page may be nested as deep as it likes."""
        left = self.elements()[::-1]
        while left:
            node = left.pop()
            yield node
            left += node.elements()[::-1]

    def lines(self) -> list[str]:
        """The words inside as they are read: a line for each block."""
        found, left = [""], [self]
        while left:
            one = left.pop()
            if isinstance(one, str):
                found[-1] += one
            elif one is None:
                found.append("")
            elif one.tag not in UNSEEN and "hidden" not in one.attributes:
                block = one.tag in LINE
                found += [""] if block else []
                left += ([None] if block else []) + one.inside[::-1]
        return [line for line in (" ".join(line.split()) for line in found) if line]


class Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = self.at = Node("")

    def close_open(self, tags, until):
        node, last = self.at, None
        while node.parent is not None and node.tag not in until:
            if node.tag in tags:
                last = node
            node = node.parent
        if last is not None:
            self.at = last.parent

    def handle_starttag(self, tag, attributes):
        if tag in ENDS:
            self.close_open(*ENDS[tag])
        elif tag in ENDS_P:
            self.close_open({"p"}, {"button", "td", "th", "li", "div", "section", "article"})
        if tag == "tr" and self.at.tag == "table":
            self.push("tbody", ())
        node = Node(tag, attributes, self.at)
        self.at.inside.append(node)
        if tag not in VOID:
            self.at = node

    def push(self, tag, attributes):
        node = Node(tag, attributes, self.at)
        self.at.inside.append(node)
        self.at = node

    def handle_startendtag(self, tag, attributes):
        self.handle_starttag(tag, attributes)
        if tag not in VOID and self.at.tag == tag:
            self.at = self.at.parent

    def handle_endtag(self, tag):
        node = self.at
        while node.parent is not None and node.tag != tag:
            node = node.parent
        if node.parent is not None:
            self.at = node.parent

    def handle_data(self, data):
        self.at.inside.append(data)


def tree(source: str) -> Node:
    parser = Tree()
    parser.feed(source)
    parser.close()
    return parser.root


def steps(selector: str) -> list[tuple]:
    """(right inside?, tag, tests) of each step of one selector; ValueError for what is not known here."""
    found, at = [], 0
    selector = selector.strip()
    while at < len(selector):
        match = STEP.match(selector, at)
        if not match or match.end() == at or not (match["tag"] or match["rest"]) or bool(match["way"]) != bool(found):
            raise ValueError(f"This selector is not understood here: {selector}")
        tests = []
        for name, group, attribute, sign, *values, pseudo, count in PART.findall(match["rest"]):
            clear = lambda text: re.sub(r"\\(.)", r"\1", text)  # noqa: E731
            tests.append(("id", clear(name)) if name else ("class", clear(group)) if group else
                         ("attribute", attribute.lower(), sign, next((value for value in values if value), "")) if attribute else (pseudo, int(count or 1)))
        found.append(((match["way"] or "").strip() == ">", (match["tag"] or "*").lower(), tests))
        at = match.end()
    if not found:
        raise ValueError("The selector is empty")
    return found


def fits(node: Node, tag, tests) -> bool:
    if tag not in {"*", node.tag}:
        return False
    for sort, *values in tests:
        own = node.attributes
        if sort == "id":
            fine = own.get("id") == values[0]
        elif sort == "class":
            fine = values[0] in own.get("class", "").split()
        elif sort == "attribute":
            name, sign, wanted = values
            has = own.get(name)
            fine = has is not None and (not sign or {"=": has == wanted, "^=": has.startswith(wanted), "$=": has.endswith(wanted), "*=": wanted in has,
                                                     "~=": wanted in has.split(), "|=": has == wanted or has.startswith(wanted + "-")}[sign])
        else:
            beside = node.parent.elements() if node.parent else [node]
            if sort == "nth-of-type":
                beside = [one for one in beside if one.tag == node.tag]
            fine = beside[-1] is node if sort == "last-child" else len(beside) >= values[0] and beside[values[0] - 1] is node
        if not fine:
            return False
    return True


def matches(node: Node, path) -> bool:
    """Whether the element is the end of the path: each step before it stands above it, as the path says."""
    right, tag, tests = path[-1]
    if not fits(node, tag, tests):
        return False
    if len(path) == 1:
        return True
    above = node.parent
    while above is not None and above.tag:
        if matches(above, path[:-1]):
            return True
        if right:
            return False
        above = above.parent
    return False


def select(root: Node, selector: str) -> Node | None:
    """The first element of the page the selector names."""
    paths = [steps(one) for one in re.split(r",(?![^\[]*\])", selector)]
    return next((node for node in root.walk() if any(matches(node, path) for path in paths)), None)


def beside(root: Node, label: str) -> str | None:
    """What stands with a label: the rest of its line when there is one ("Price: 92 000"), else the next line."""
    wanted, lines = " ".join(label.split()).casefold(), root.lines()
    for index, line in enumerate(lines):
        at = line.casefold().find(wanted)
        if at < 0:
            continue
        rest = line[at + len(wanted):].strip(" :–—-·|\t")
        if rest:
            return rest
        if index + 1 < len(lines):
            return lines[index + 1]
    return None
