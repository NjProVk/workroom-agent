"""The whole memory as one Markdown file, for another computer or to read: a section for the shared notes and one for
each project, a heading for each note. What a heading cannot say stands in a comment under it. A file written by hand,
with headings and no comments, is read as well."""
from __future__ import annotations

import re

from .notebook import BODY_LIMIT, TITLE_LIMIT, checked_term

SECTION = re.compile(r"##\s+(.*)<!-- notebook: (global|project) -->$")
HEADING = re.compile(r"#{1,6}\s+(.+)$")
KNOWN = re.compile(r"<!-- (written .*) -->\s*$")
FENCE = re.compile(r"\s*(```|~~~)")
FIELDS = {"written": "updated", "until": "until", "from": "project", "by": "author", "used": "used", "private": "private"}


def write(title, sections):
    """sections: [("global" or "project", heading, notes)]."""
    lines = [f"# {title}", ""]
    for scope, name, notes in sections:
        if not notes:
            continue
        lines += [f"## {name} <!-- notebook: {scope} -->", ""]
        for note in notes:
            known = " | ".join(f"{word} {str(note[field]).replace('|', ' ').replace('>', ' ')}" for word, field in FIELDS.items() if note[field])
            # A line of the note that looks like a heading would begin another note.
            body = re.sub(r"(?m)^(\\*#)", r"\\\1", note["body"].replace("\r\n", "\n"))
            lines += [f"### {' '.join(note['title'].split())}", f"<!-- {known} -->", "", body.strip(), ""]
    return "\n".join(lines).rstrip() + "\n"


def read(text):
    """[{"scope", "name", "title", "body", and what else was written of it}]; name is the project's."""
    lines = text.replace("\r\n", "\n").lstrip("\ufeff").split("\n")
    ours = any(SECTION.match(line) for line in lines)
    scope, name, notes, note, fenced = "global", "", [], None, False
    for line in lines:
        section = SECTION.match(line.rstrip())
        if section:
            scope, name, note = section[2], section[1].strip() if section[2] == "project" else "", None
            continue
        if not ours and FENCE.match(line):
            fenced = not fenced  # a "# comment" in a piece of code is no heading
        heading = None if fenced else HEADING.match(line.rstrip() if ours else unclosed(line.rstrip()))
        if heading and (not ours or line.startswith("### ")):
            note = {"scope": scope, "name": name, "title": heading[1][:TITLE_LIMIT], "lines": []}
            notes.append(note)
        elif note is not None and not note["lines"] and (known := KNOWN.match(line)):
            note.update(details(known[1]))
        elif note is not None:
            note["lines"].append(re.sub(r"^\\(\\*#)", r"\1", line) if ours else line)
    for note in notes:
        note["body"] = "\n".join(note.pop("lines")).strip()[:BODY_LIMIT]
    return [note for note in notes if note["body"]]


def unclosed(line):
    """"## Title ##" without the marks at its end, which others may write; the one of "## C#" is the title's own."""
    bare = line.rstrip("#")
    return bare.rstrip() if bare != line and bare[-1:].isspace() else line


def details(text):
    found = {}
    for part in text.split(" | "):
        word, _, value = part.partition(" ")
        if word in FIELDS and value.strip():
            found[FIELDS[word]] = value.strip()
    for field in ("used", "private"):
        if field in found:
            found[field] = int(found[field]) if found[field].isdigit() else 0
    try:
        found["until"] = checked_term(found.get("until"))
    except ValueError:
        found["until"] = ""
    if not re.fullmatch(r"\d{4}-\d\d-\d\d(?: \d\d:\d\d:\d\d)?", found.get("updated", "")):
        found.pop("updated", None)
    if found.get("author") not in {"agent", "user", "file"}:
        found.pop("author", None)
    return found
