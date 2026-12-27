"""The memory of one file's lines: which request brought each of them, and which took it out.

A layer is what one request of the user's changed. For every line the file has had since its first layer two things
are remembered: the layers it needs to be there, and the layers that take it away. The file with any set of layers is
then the lines that are seen with them. Nothing is merged and there are no conflict marks, so a request can leave from
the middle and come back while later ones stay.

The law: with the layers the file has now, the text is the file, byte for byte. Where the clever way of placing a change
would break it, a plainer way is taken, down to the whole file as one piece: whose line it is may then be told less
well, but nothing is lost.

What is in the folder and what is asked of the user is not decided here: services/layer_book.py.
"""
from __future__ import annotations

from collections import Counter, OrderedDict
import difflib
import hashlib
import re

CLOSERS = (b"}", b"]", b")", b"</")
OPENS = (b"{", b"[", b"(", b";", b",")
# A branch of something above it, or the next call of a chain: it is nothing without that. `.pay {` is no call.
GOES_ON = re.compile(rb"\s*(?:[})\]]\s*)*(?:else|elif|elsif|elseif|except|catch|finally|rescue|ensure)\b|\s*\??\.\w+\s*\(")
ENDS = re.compile(rb"\s*(?:[})\]][\s)}\];,]*|</[\w:-]+>|end|fi|done|esac)\s*")  # a line that only closes a block
WORD = re.compile(rb"[^\W\d_]+|\d+|[^\s\w]", re.ASCII)
PIECE = 2_000_000  # a larger file is one piece, as a picture is: it can go and come back, but not line by line
WORK = 20_000_000  # comparisons after which the matcher may skip lines that repeat thousands of times
STATES = 60
HEAP = 16  # lines nobody can see any more, before they are swept out


class _File:
    """"There is such a file": the first line of every one, unseen; one object for all."""
    def __deepcopy__(self, memo):
        return self


FILE = _File()


NOBODY = frozenset()


def _few(names, known={}):  # noqa: B006
    """One set for all lines that have the same names: a project has hundreds of thousands of lines, and few layers."""
    names = frozenset(names)
    if not names:
        return NOBODY
    if len(known) > 20_000:
        known.clear()
    return known.setdefault(names, names)


class Row:
    __slots__ = ("text", "need", "dead", "over", "styled", "fresh", "comma", "rests", "by")

    def __init__(self, text, need=NOBODY, dead=NOBODY, over=(), fresh=NOBODY):
        self.text, self.need, self.dead, self.over = text, _few(need), _few(dead), tuple(over)
        self.styled = ()  # the same line, tidied by others
        self.fresh = frozenset(fresh) or NOBODY  # the words that were not at this place before it
        self.comma = False  # the comma at its end is nobody's: it is there while a neighbour follows
        self.rests = ()  # others' lines this one is made from or stands within
        self.by = self.need  # whose words these are: a formatter's line needs the formatter, its words are not his

    def seen(self, on):
        return self.need <= on and not self.dead & on

    def lives(self, on):
        """It is there, or would be once whatever covers it goes."""
        return self.need <= on and not self.dead & self.need


def cut(data):
    if data is None:
        return []
    return [FILE] + ([data] if len(data) > PIECE or b"\0" in data[:8192] else data.splitlines(keepends=True))


def words(*texts):
    return {word for text in texts if text is not FILE for word in re.findall(r"\w+", text.decode("utf-8", "replace"))}


def _plain(text):
    """A line without what tidying changes: spaces, quotes, commas and semicolons."""
    return b"" if text is FILE else re.sub(rb"[\s'\"`;,]+", b"", text)


def _bare(text):
    """A line without the comma at its end."""
    end = text.rstrip()
    return end[:-1] + text[len(end):] if end.endswith(b",") else text


def _indent(text):
    return 99 if text is FILE else (len(text) - len(text.lstrip()) if text.strip() else -1)


def _aligned(old, new, key):
    keys = {}
    one, two = ([keys.setdefault(key(text), len(keys)) for text in side] for side in (old, new))
    many = Counter(two)
    return difflib.SequenceMatcher(None, one, two, autojunk=sum(many[text] for text in one) > WORK).get_opcodes()


def _slide(side, start, end):
    """A piece that could as well stand a few lines up or down (a function between two like brackets) is put where it
    begins with an empty line or at a smaller indent."""
    up = down = 0
    while start - up > 1 and side[start - up - 1] == side[end - up - 1]:
        up += 1
    while end + down < len(side) and side[start + down] == side[end + down]:
        down += 1

    def rank(step):
        first, after = side[start + step], side[end + step] if end + step < len(side) else b""
        return (_indent(first) if first is not FILE and first.strip() else -1, _indent(after) if after and after is not FILE else -1, abs(step))
    return min(range(-up, down + 1), key=rank)


def _empty(text):
    return text is not FILE and (not text.strip() or ENDS.fullmatch(text) is not None)


def _head(side, at):
    """The line whose block the line `at` closes: the nearest one above that stands no deeper."""
    depth = _indent(side[at])
    return next((line for line in range(at - 1, 0, -1) if side[line].strip() and _indent(side[line]) <= depth), 0)


def _by_blocks(old, new, codes):
    """A bracket right after a change can be the same text and close another block than before: new lines at the end of one
    function and a whole one after it. Then its place is with the bracket among the changed lines that closes the old block."""
    there = {i1 + step: j1 + step for kind, i1, i2, j1, _j2 in codes if kind == "equal" for step in range(i2 - i1)}
    back, change = {now: was for was, now in there.items()}, None
    for kind, i1, i2, j1, j2 in codes:
        if kind != "equal":
            change = i1, i2, j1, j2
            continue
        while change and i1 < i2 and old[i1] is not FILE and ENDS.fullmatch(old[i1]):
            a1, a2, b1, b2 = change
            was, now = _head(old, i1), _head(new, j1)
            if there.get(was) == now:
                break
            if (at := next((at for at in range(b1, b2) if new[at] == old[i1] and _head(new, at) == there.get(was)), None)) is not None:
                yield a1, a2, b1, at
                there[i1], back[at], change = at, i1, (i1 + 1, i1 + 1, at + 1, j1 + 1)
            elif (at := next((at for at in range(a1, a2) if old[at] == new[j1] and _head(old, at) == back.get(now)), None)) is not None:
                yield a1, at, b1, b2
                there[at], back[j1], change = j1, at, (at + 1, i1 + 1, j1 + 1, j1 + 1)
            else:
                break
            i1, j1 = i1 + 1, j1 + 1
        if change:
            yield change
        change = None
    if change:
        yield change


def _likened(old, new, a1, a2, b1, b2):
    """A piece written anew, line by line as far as lines are alike: each has its own owner, and one whose word was
    struck out next to a line that went is not one with it."""
    one, two = ([Counter(WORD.findall(text)) for text in side] for side in (old[a1:a2], new[b1:b2]))
    m, n, pairs = len(one), len(two), []
    if m * n <= 2500:
        like = [[2 * sum((x & y).values()) / (sum(x.values()) + sum(y.values()) or 1) for y in two] for x in one]
        best = [[0.0] * (n + 1) for _ in range(m + 1)]
        for i in range(m - 1, -1, -1):
            for j in range(n - 1, -1, -1):
                best[i][j] = max(best[i + 1][j], best[i][j + 1], best[i + 1][j + 1] + like[i][j] if like[i][j] >= .5 else 0)
        i = j = 0
        while i < m and j < n:
            if like[i][j] >= .5 and best[i][j] == best[i + 1][j + 1] + like[i][j]:
                pairs.append((i, j))
                i, j = i + 1, j + 1
            elif best[i][j] == best[i + 1][j]:
                i += 1
            else:
                j += 1
    if m == n and len(pairs) < m:
        pairs = [(step, step) for step in range(m)] if all(i == j for i, j in pairs) else pairs
    i = j = 0
    for x, y in [*pairs, (m, n)]:
        if x > i or y > j:
            yield a1 + i, a1 + x, b1 + j, b1 + y
        if x < m:
            yield a1 + x, a1 + x + 1, b1 + y, b1 + y + 1
        i, j = x + 1, y + 1


def changes(old, new):
    """How new differs from old: ("style" or "edit", i1, i2, j1, j2)."""
    head = tail = 0
    while head < min(len(old), len(new)) and old[head] == new[head]:
        head += 1
    while tail < min(len(old), len(new)) - head and old[-1 - tail] == new[-1 - tail]:
        tail += 1
    codes = [(kind, i1 + head, i2 + head, j1 + head, j2 + head) for kind, i1, i2, j1, j2 in _aligned(old[head:len(old) - tail], new[head:len(new) - tail], lambda text: text)]
    for i1, i2, j1, j2 in _by_blocks(old, new, [("equal", 0, head, 0, head), *codes, ("equal", len(old) - tail, len(old), len(new) - tail, len(new))]):
        if (i1, j1) == (i2, j2):
            continue
        if i1 == i2:
            move = _slide(new, j1, j2)
            yield "edit", i1 + move, i2 + move, j1 + move, j2 + move
        elif j1 == j2:
            move = _slide(old, i1, i2)
            yield "edit", i1 + move, i2 + move, j1 + move, j2 + move
        else:
            # Lines that were only tidied are found first: they stay with whoever wrote them.
            for inner, a1, a2, b1, b2 in _aligned(old[i1:i2], new[j1:j2], lambda text: _plain(text) or text):
                a1, a2, b1, b2 = a1 + i1, a2 + i1, b1 + j1, b2 + j1
                if inner == "equal":
                    for step in range(a2 - a1):
                        yield "style", a1 + step, a1 + step + 1, b1 + step, b1 + step + 1
                elif inner == "replace" and b"".join(map(_plain, old[a1:a2])) == b"".join(map(_plain, new[b1:b2])):
                    yield "style", a1, a2, b1, b2
                elif inner == "replace":
                    yield from (("edit", *part) for part in _likened(old, new, a1, a2, b1, b2))
                else:
                    yield "edit", a1, a2, b1, b2


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else ""


def _same_ends(data):
    """The file with line ends of one kind: git on Windows writes others than there were (core.autocrlf)."""
    return data if data is None or b"\0" in data[:8192] else data.replace(b"\r\n", b"\n")


class Weave:
    def __init__(self, base):
        self.rows = [Row(text) for text in cut(base)]
        self.on = set()  # the layers that are in the file now
        self.clash = set()  # pairs that rewrote one place without seeing each other: not to be shown together
        self.states = OrderedDict()  # {digest of the file: the layers it had}: how it was before, to know it again

    # what is seen -----------------------------------------------------------------------------------
    def shown(self, on=None):
        """[(row, its text)] of the lines seen with these layers. Where the file is deleted there are none; one that was
        deleted and made again has its later life above the first."""
        on, out, following = self.on if on is None else on, [], b""
        seen = [row for row in self.rows if row.seen(on)]
        lives = [at for at, row in enumerate(seen) if row.text is FILE][:2]
        for row in reversed(seen[lives[0]:lives[1] if len(lives) > 1 else None] if lives else []):
            text = row.text
            if text is not FILE:
                if row.comma and following and not following.startswith(CLOSERS):
                    end = text.rstrip()
                    text = end + b"," + text[len(end):]
                following = text.strip() or following
            out.append((row, text))
        return out[::-1]

    def text(self, on=None):
        """The file with these layers; None when there is none."""
        seen = [text for _row, text in self.shown(on)]
        if FILE not in seen[:1]:
            return None
        lines = seen[1:]
        end = b"\r\n" if lines and lines[0].endswith(b"\r\n") else b"\n"  # for a last line that has others after it now
        return b"".join(text if text.endswith(b"\n") or at == len(lines) - 1 else text + end for at, text in enumerate(lines))

    def layers(self):
        return {who for row in self.rows for who in (*row.need, *row.dead)}

    def above(self, layer, on=None):
        """Who stands on this layer: {the later one: how many of its lines}."""
        on, found = self.on if on is None else on, Counter()
        for row in self.rows:
            if row.by and layer not in row.by and row.lives(on) and any(layer in rest.by for rest in row.rests):
                found.update(row.by)
        return dict(found)

    def quarrels(self, on):
        return {pair for pair in self.clash if pair <= on}

    # a change ---------------------------------------------------------------------------------------
    def write(self, layer, after):
        """The file as it is became `after`, and it was this layer's doing. Returns the way it was placed."""
        self.note()
        on = self.on | {layer}
        before, base, fresh = self.text(), self.text(frozenset()), layer not in self.on | self.layers()
        if layer in self.on and self.text(self.on - {layer}) == after and not any(layer in row.by and row.lives(self.on) and not row.seen(self.on) for row in self.rows):
            self._leave(layer)  # it took back all it had done here
            self.note()
            return "back"
        kept = list(self.rows), [(row, row.dead, row.styled, row.text, row.comma) for row in self.rows], set(self.clash)
        for way in ("comma", "fine", "whole"):
            self._place(layer, after, on, way)
            if self.text(on) == after and self.text(frozenset()) == base and (not fresh or self.text(self.on) == before):
                self.on = on
                self.sweep()
                self.note()
                return way
            self.rows, self.clash = list(kept[0]), set(kept[2])
            for row, dead, styled, text, comma in kept[1]:
                row.dead, row.styled, row.text, row.comma = dead, styled, text, comma
        raise AssertionError("the lines do not add up to the file")

    def seen_as(self, data, hand):
        """The file is not as it is known: somebody changed it past the app. A state it was in before is known again
        (another branch and back, an editor's undo); anything else is a layer of its own, named `hand`."""
        if self.text() == data:
            return
        known = self.on if _same_ends(self.text()) == _same_ends(data) else self.states.get(digest(_same_ends(data)))
        if known is not None and (self.text(set(known)) == data or self._other_ends(set(known), data)):
            self.on = set(known)
            self.note()
        else:
            self.write(hand, data)

    def _other_ends(self, on, data):
        """The same file but for its line ends: all lines take them on, the unseen ones too."""
        end = b"\r\n" if data and data.count(b"\r\n") == data.count(b"\n") else b"\n"
        was = [row.text for row in self.rows]
        for row in self.rows:
            if row.text is not FILE and row.text.endswith(b"\n"):
                row.text = row.text.rstrip(b"\r\n") + end
        if self.text(on) == data:
            return True
        for row, text in zip(self.rows, was):
            row.text = text
        return False

    def _leave(self, layer):
        for row in self.rows:
            row.dead = _few(row.dead - {layer} | (row.need & {layer}))
        self.on.discard(layer)
        self.sweep(0)

    def sweep(self, heap=None):
        """A line whose own writer took it back is never seen again. What it stood on and covered goes over to the lines in
        its place; one that others' lines are made from stays, for they stand on its writer."""
        gone = {id(row) for row in self.rows if row.dead & row.need}
        if len(gone) <= (HEAP if heap is None else heap):
            return
        kept = [row for row in self.rows if id(row) not in gone]
        for row in kept:  # grows as it goes
            for rest in row.rests:
                if id(rest) in gone and not rest.by <= row.by:
                    gone.discard(id(rest))
                    kept.append(rest)

        def past(row, side):
            out, todo, met = [], list(getattr(row, side))[::-1], set()
            while todo:
                one = todo.pop()
                if id(one) in met:
                    continue
                met.add(id(one))
                if id(one) in gone:
                    todo.extend(reversed(getattr(one, side)))
                else:
                    out.append(one)
            return out
        sides = [(row, past(row, "over"), past(row, "rests"), past(row, "styled")) for row in kept]
        for row, over, rests, styled in sides:
            row.over, row.rests, row.styled = tuple(over), tuple(rests), tuple(styled)
        self.rows = [row for row in self.rows if id(row) not in gone]
        self.on &= self.layers()

    def note(self):
        mark = digest(_same_ends(self.text()))
        self.states.pop(mark, None)
        self.states[mark] = sorted(self.on)
        while len(self.states) > STATES:
            self.states.popitem(last=False)

    def _place(self, layer, after, on, way):
        shown = self.shown(on)
        place = {id(row): index for index, row in enumerate(self.rows)}
        at, old, new = [place[id(row)] for row, _text in shown], [text for _row, text in shown], cut(after)
        mine = frozenset({layer})
        if new and not old:  # a file that was deleted is made again: nothing of the first comes up in it
            for row in self.rows:
                row.dead = _few(row.dead | mine)
        first = int(bool(old and new))  # the file itself stays the file it was
        steps = [("edit", first, len(old), first, len(new))] if way == "whole" else list(changes(old, new))
        rows = [self.rows[index] for index in at]
        for kind, i1, i2, j1, j2 in reversed(steps):
            gone, came = rows[i1:i2], new[j1:j2]
            spot = at[i2 - 1] + 1 if i2 > i1 else (at[i1 - 1] + 1 if i1 else 0)
            if kind == "style":
                if len(gone) == len(came) == 1:
                    if old[i1] == came[0]:
                        continue
                    if way == "comma" and _bare(old[i1]) == _bare(came[0]):  # a comma for a neighbour's sake is nobody's
                        for row in (gone[0], *self._same_place(gone[0], on)):
                            row.text, row.comma = _bare(row.text), True
                        continue
                self.rows[spot:spot] = self._restyled(mine, gone, came)
                for row in gone:
                    row.dead = _few(row.dead | mine)
                continue
            if came:
                rests = self._made_from(gone, came)
                if i1:
                    rests += [rows[0]]  # in a file another request made there is no place without it
                    rests += self._within(rows, i1, i2, came)
                    if not gone and i2 < len(rows):
                        self._meet(layer, rows[i1 - 1].dead & rows[i2].dead, on)
            closed = set()
            for row in gone:
                self._meet(layer, row.dead, on)
                if layer in row.need:  # its own line written anew: whoever had closed that closes this one too
                    closed |= row.dead - mine
                self._bury(row, layer)
            known = words(*(row.text for row in gone)) - {word for row in gone if row.by == mine for word in row.fresh}
            fresh = [Row(text, mine, closed, gone, words(text) - known) for text in came]
            for row in fresh:
                row.rests = tuple(rests)
            if way == "comma" and came and j2 < len(new):  # the last of a list: a hidden one may come back after it
                last, above = came[-1].rstrip(), came[-2] if len(came) > 1 else new[j1 - 1] if j1 else FILE
                if last and not last.endswith(OPENS) and new[j2].strip().startswith(CLOSERS) and above is not FILE and above.rstrip().endswith(b","):
                    fresh[-1].comma = True
            self.rows[spot:spot] = fresh
        shown = self.shown(on)
        if len(shown) == len(new):  # a neighbour was taken out and the comma left: now it is somebody's
            for (row, text), want in zip(shown, new):
                if row.comma and text != want and _bare(text) == _bare(want):
                    spot = self.rows.index(row)
                    self.rows[spot:spot] = self._restyled(mine, [row], [want])
                    row.dead = _few(row.dead | mine)

    @staticmethod
    def _made_from(gone, came):
        """The lines whose words live on in the new ones. Where nothing of a line is left it is covered, not built upon."""
        said, found = words(*came), []
        for row in gone:
            todo, met = [row], set()
            while todo:  # and those the replaced line itself was written over
                one = todo.pop()
                if words(one.text) & said and not one.by <= met:
                    met |= one.by
                    found.append(one)
                todo.extend(one.over)
        return found

    @staticmethod
    def _within(rows, i1, i2, came):
        """The lines of others that hold the place of new ones: the head of the block they were put into, the condition
        they go on from. Two functions side by side do not hold each other."""
        first = next((text for text in came if text.strip()), None)
        if first is None:
            return []
        depth, above = _indent(first), [row for row in rows[1:i1] if row.text.strip()]
        if GOES_ON.match(first):
            return [next((row for row in reversed(above) if _indent(row.text) <= depth), rows[0])]
        if depth > 0:
            head = next((row for row in reversed(above) if _indent(row.text) < depth), None)
            if head is not None:
                return [head]
        if not above or i2 >= len(rows):
            return []
        below = next((row for row in rows[i2:] if row.text.strip()), None)
        if below is None or not rows[i1 - 1].by & rows[i2].by:
            return []
        apart = not rows[i1 - 1].text.strip() or not came[0].strip() or not came[-1].strip()
        closed = _indent(above[-1].text) > 0 or above[-1].text.strip().startswith(CLOSERS)
        if apart and closed and _indent(below.text) == 0 and not below.text.strip().startswith(CLOSERS):
            return []
        return [rows[i1 - 1], rows[i2]]

    def _same_place(self, row, on):
        """Hidden lines of the same place: those this one covers and those right after it. One of them may come back
        into the middle of the list, and then the comma is needed there."""
        found, todo = [], [*row.over]
        while todo:
            one = todo.pop()
            found.append(one)
            todo.extend(one.over)
        for one in self.rows[self.rows.index(row) + 1:]:
            if one.seen(on):
                break
            found.append(one)
        return [one for one in found if one.text is not FILE and one.text.strip() and not one.text.strip().startswith(CLOSERS)
                and not one.text.rstrip().endswith((b"{", b"[", b"(", b";"))]

    @staticmethod
    def _restyled(mine, gone, came):
        """The same, only tidied: a line stays with the one who wrote it."""
        spans, spot, out = [], 0, []
        for row in gone:
            spans.append((spot, spot + len(_plain(row.text)), row))
            spot = spans[-1][1]
        spot = 0
        for text in came:
            size = len(_plain(text))
            under = [row for start, end, row in spans if start < spot + size and end > spot] or [row for start, end, row in spans if start <= spot <= end][:1]
            one = Row(text, frozenset().union(*(row.need for row in under)) | mine, set().union(*(row.dead for row in under)), under,
                      frozenset().union(*(row.fresh for row in under)))
            one.by = _few(frozenset().union(*(row.by for row in under)))
            one.rests = tuple({id(rest): rest for row in under for rest in row.rests}.values())
            for row in under:
                row.styled += (one,)
            out.append(one)
            spot += size
        return out

    @staticmethod
    def _bury(row, layer):
        """A line is covered, and with it all that it covered."""
        todo, met = [row], set()
        while todo:
            one = todo.pop()
            if id(one) not in met:  # not "covered already": a formatter covered the tidied one, and another's may lie below
                met.add(id(one))
                one.dead = _few(one.dead | {layer})
                todo.extend([*one.over, *one.styled])

    def _meet(self, layer, others, on):
        self.clash |= {frozenset({layer, one}) for one in others - on - {layer}}

    # what a layer did to others' lines --------------------------------------------------------------
    @staticmethod
    def met(row, own):
        """A later request's line made from one of these layers', or standing within it: there the two meet. That they made
        the file is no such place."""
        return any(rest.by & own for rest in row.rests if rest.text is not FILE)

    def touched(self, layer, own):
        """The lines of others this layer changed or took out: [(row, its new lines, whether it can be given back)].
        own: the layers of the same request. A bracket or an empty line that is gone says nothing to anybody."""
        return [one for one in self._touched(layer, own) if any(not _empty(row.text) for row in (one[0], *one[1]))]

    def _touched(self, layer, own):
        """All of them. A place where a later request went on from a line of this one is both's."""
        found = []
        for row in self.rows:
            if row.text is FILE or layer not in row.dead or not row.by or row.by & own or not row.need <= self.on or (row.dead - {layer}) & self.on:
                continue
            if self.met(row, own):
                continue
            instead = [one for one in self.rows if layer in one.need and row in one.over]
            found.append((row, instead, not any(below.by & own or not below.by for one in instead for below in one.over)))
        return found

    def give_back(self, layer, own):
        """The lines touched() tells of return to how they were, as far as each stands apart from the layer's own work. A
        bracket comes with the block it closes: alone it would be one too many."""
        before = [row for row, _text in self.shown(self.on - {layer})]
        place, texts, back, bare = {id(row): at for at, row in enumerate(before)}, [row.text for row in before], set(), []
        for row, instead, alone in self._touched(layer, own):
            at = place.get(id(row), 0)
            if not alone:
                continue
            if not instead and _empty(row.text) and id(before[_head(texts, at)]) not in back:
                bare += [(row, at)] if not row.text.strip() else []
                continue
            back.add(id(row))
            row.dead = _few(row.dead - {layer})
            for one in instead:
                one.dead = _few(one.dead | {layer})
        for row, at in bare:
            if any(id(beside) in back for beside in before[at - 1:at + 2]):
                row.dead = _few(row.dead - {layer})
        self.note()

    # keeping it -------------------------------------------------------------------------------------
    def moved(self, layer):
        """The same lines of the same owners under a new name, which this layer gave the file."""
        weave, twins = Weave(None), {}
        for row in self.rows:
            twins[id(row)] = one = Row(row.text, row.need | {layer}, row.dead, (), row.fresh)
            one.by, one.comma = row.by, row.comma
            weave.rows.append(one)
        for row, one in zip(self.rows, weave.rows):
            one.over, one.rests = (tuple(twins[id(far)] for far in side if id(far) in twins) for side in (row.over, row.rests))
            one.styled = tuple(twins[id(far)] for far in row.styled if id(far) in twins)
        weave.on, weave.clash = self.on | {layer}, set(self.clash)
        weave.note()
        return weave

    def fold(self, layers):
        """These layers become part of what was there before the first one: a chat was deleted, a request is old."""
        there = layers & self.on
        self.rows = [row for row in self.rows if row.need & layers <= there and not row.dead & there]
        kept = {id(row) for row in self.rows}
        for row in self.rows:
            row.need, row.by, row.dead = _few(row.need - layers), _few(row.by - layers), _few(row.dead - layers)
            row.over, row.rests = (tuple(one for one in side if id(one) in kept) for side in (row.over, row.rests))
            row.styled = tuple(one for one in row.styled if id(one) in kept)
        self.on -= layers
        self.clash = {pair for pair in self.clash if not pair & layers}
        self.states = OrderedDict((mark, sorted(set(on) - layers)) for mark, on in self.states.items() if set(on) & layers == there)

    def dump(self):
        """For the disk: names once, and by their numbers after that."""
        place = {id(row): index for index, row in enumerate(self.rows)}
        far = lambda side: [place[id(row)] for row in side if id(row) in place]  # noqa: E731
        names = sorted({name for row in self.rows for side in (row.need, row.dead, row.by) for name in side} | self.on | {name for pair in self.clash for name in pair}
                       | {name for on in self.states.values() for name in on})
        number = {name: index for index, name in enumerate(names)}
        some = lambda side: sorted(number[name] for name in side)  # noqa: E731
        return {"names": names, "on": some(self.on), "clash": [some(pair) for pair in self.clash], "states": [[mark, some(on)] for mark, on in self.states.items()],
                "rows": [[None if row.text is FILE else row.text.decode("latin-1"), some(row.need), some(row.dead), far(row.over), far(row.styled),
                          sorted(row.fresh) if row.need else [], row.comma, far(row.rests), some(row.by)] for row in self.rows]}

    @classmethod
    def load(cls, data):
        names, weave = data["names"], cls(None)
        some = lambda numbers: _few(names[index] for index in numbers)  # noqa: E731
        weave.rows = [Row(FILE if text is None else text.encode("latin-1"), some(need), some(dead), (), fresh) for text, need, dead, _o, _s, fresh, _c, _r, _b in data["rows"]]
        for row, (_t, _n, _d, over, styled, _f, comma, rests, by) in zip(weave.rows, data["rows"]):
            row.over, row.rests, row.styled = (tuple(weave.rows[index] for index in side) for side in (over, rests, styled))
            row.comma, row.by = comma, some(by)
        weave.on, weave.clash = set(some(data["on"])), {some(pair) for pair in data["clash"]}
        weave.states = OrderedDict((mark, [names[index] for index in on]) for mark, on in data["states"])
        return weave
