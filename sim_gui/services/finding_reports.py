"""A program's findings given out: Markdown laid out the way HackerOne, Bugcrowd and Intigriti ask for it, JSON,
SARIF 2.1.0, and an archive with the evidence. Nothing here is sent to anybody: the page copies the text or
writes the file the user chose.

A report says what was found and how to see it. What only the app needs (its chats, its runs) stays out, and so
does a closed finding, unless it is asked for; a draft says that nobody has confirmed it. The headings are in
English, as the platforms' own forms are; the words under them are those of whoever wrote the finding.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import io
import json
import re
from urllib.parse import quote
import zipfile

from ..version import VERSION
from . import cvss, weaknesses
from .findings import METHOD, WHOLE_ADDRESS, WSTG, Findings, class_of, host_of, place_of
from .program_scope import Unreadable, read
from .quiet_text import masked, quiet_value, sound
from .updates import REPOSITORY

PLATFORMS = {"hackerone": "HackerOne", "bugcrowd": "Bugcrowd", "intigriti": "Intigriti", "yeswehack": "YesWeHack", "own": "", "contract": ""}
SHOWN = 4000  # characters of a piece of evidence that stand in the report itself
DRAFT = "> Draft: nobody has confirmed this finding yet."
FORBIDDEN = re.compile(r"[\\/:*?\"<>|\x00-\x1f]+")


# What a report says of a finding ----------------------------------------------------------------------------------
def where(row) -> tuple[str, str]:
    """(the method or "", the whole address), as they stand in a request."""
    method = METHOD.match(row["place"])
    path = (row["place"][method.end():] if method else row["place"]).strip()
    if WHOLE_ADDRESS.match(path):
        address = path
    else:
        address = row["target"].rstrip("/") + ("" if not path or path[0] in "/?#" else " ") + path
    return method.group(1).upper() if method else "", address


def class_words(row) -> dict:
    """The class by the names a form may ask for: {"cwe", "name", "vrt", "vrt_name", "wstg"}, or only {"name"}."""
    told = class_of(row["kind"])
    known = weaknesses.of(told[4:]) if told.startswith("cwe-") else None
    if known is None:
        known = {"cwe": told.upper() if told.startswith("cwe-") else "", "name": "" if told.startswith("cwe-") else row["kind"], "vrt": "", "vrt_name": "", "wstg": ""}
    test = WSTG.search(row["kind"])
    return {**known, **({"wstg": test.group(0).upper()} if test else {})}


def gravest_first(rows) -> list[dict]:
    return sorted(rows, key=lambda row: -((cvss.score(row["cvss"]) or {}).get("score") or 0))


def chosen(findings: Findings, ids=None) -> list[dict]:
    """The findings a report is about, the gravest first; without their numbers, all but the closed ones."""
    if ids:
        return gravest_first([row for row in (findings.get(identifier) for identifier in ids) if row is not None])
    return gravest_first([row for row in findings.rows if row["state"] != "closed"])


# Markdown ------------------------------------------------------------------------------------------------------------
def longest_run(text: str) -> int:
    return max((len(run) for run in re.findall(r"`+", text)), default=0)


def fenced(text: str) -> str:
    """The text in a frame of code that nothing in it can end."""
    fence = "`" * max(3, longest_run(text) + 1)
    return f"{fence}\n{text}\n{fence}"


def code(text: str) -> str:
    """One line of code that nothing in it can end."""
    text, fence = " ".join(text.split()), "`" * (longest_run(text) + 1)
    space = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{space}{text}{space}{fence}"


def proofs(program, findings, row, names=None) -> str:
    """What there is to see for a finding, and whose requests to look for on the other side."""
    parts = []
    for number, entry in enumerate(row["evidence"], 1):
        head = f"* **{number}. {entry['title'] or 'Evidence'}** ({entry['at'][:16].replace('T', ' ')} UTC" + (f", from {entry['machine']}" if entry["machine"] else "") + f", SHA-256 `{entry['print']}`)"
        file = (names or {}).get((row["id"], entry["print"]))
        if file:
            head += f", file {code(file)}"
        text = findings.text(entry)
        if entry.get("kind") == "image":
            head += "" if file else ", a picture: attach it to the report"
        elif entry.get("kind") == "har":
            head += "" if file else ", a HAR recording: attach it to the report"
        elif text:
            head += "\n\n" + fenced(text[:SHOWN] + ("\n[...]" if len(text) > SHOWN else ""))
        parts.append(head)
    addresses = ", ".join(line["rule"] + (f" ({line['note']})" if line.get("note") else "") for line in program.get("addresses") or [])
    if addresses:
        parts.append(f"* Tested from: {addresses}")
    carried = [f"{header['name']}: {quiet_value(header['name'], header['value'])}" for header in program.get("headers") or []]
    carried += [f"User-Agent: {masked(program['user_agent'])}"] if program.get("user_agent") else []
    if carried:
        parts.append("* The requests carried: " + ", ".join(code(line) for line in carried))
    return "\n".join(parts) or "None."


def one(program, findings, row, platform, names=None) -> str:
    method, address = where(row)
    known, score = class_words(row), cvss.score(row["cvss"])
    weakness = " ".join(part for part in (known["cwe"], known["name"]) if part)
    severity = f"{score['level'].capitalize()} ({score['score']:.1f}), `{score['vector']}`" if score else "not scored"
    place, proof = code(f"{method} {address}"), proofs(program, findings, row, names)
    steps, impact, fix = (row[key].strip() or "Not described." for key in ("steps", "impact", "fix"))
    lines = [f"# {row['title']}", ""] + ([DRAFT, ""] if row["state"] == "draft" else [])
    if platform == "bugcrowd":
        lines += [f"**Target:** {row['target']}", f"**VRT:** {known['vrt_name'] or 'choose the category in the form'}", f"**Weakness:** {weakness}", f"**URL / Location of vulnerability:** {place}",
                  f"**Severity:** {severity}", "", "## Description", "", "### Steps to Reproduce", "", steps, "", "### Proof of Concept", "", proof, "", "## Demonstrated Impact", "", impact, "", "## Suggested Fix", "", fix]
    elif platform == "intigriti":
        lines += [f"**Domain:** {row['target']}", f"**Endpoint / vulnerable component:** {place}", f"**Type:** {weakness}", f"**Severity:** {score['vector'] if score else 'not scored'}" + (f" ({score['score']:.1f})" if score else ""),
                  "", "## Proof of concept", "", "### Steps to reproduce", "", steps, "", "### Attachments and evidence", "", proof, "", "## Impact", "", impact, "", "## Recommended solution", "", fix]
    else:
        lines += ["## Summary:", "", f"**Asset:** {row['target']}", f"**Place:** {place}", f"**Weakness:** {weakness}", f"**Severity:** {severity}", "", "## Steps To Reproduce:", "", steps, "",
                  "## Supporting Material/References:", "", proof] + ([f"* Suggested fix: {fix}"] if row["fix"].strip() else []) + ["", "## Impact", "", impact]
    # A line with a name in bold ends in two spaces: the next one begins on its own line.
    return "\n".join(line + "  " if line.startswith("**") and not line.endswith("  ") else line for line in lines).rstrip() + "\n"


def markdown(program, findings: Findings, platform="hackerone", ids=None, names=None) -> str:
    """The findings one after another, each laid out for the platform."""
    return sound("\n---\n\n".join(one(program, findings, row, platform, names) for row in chosen(findings, ids))) or "No findings.\n"


# JSON and SARIF ---------------------------------------------------------------------------------------------------------
def told_program(program) -> dict:
    return {"name": program.get("name") or "", "platform": PLATFORMS.get(program.get("platform"), ""), "rules": program.get("link") or "", "safe_harbor": program.get("safe_harbor") or "unknown",
            "disclosure": program.get("disclosure") or "unknown", "contacts": program.get("contacts") or "", "tested_from": [line["rule"] for line in program.get("addresses") or []]}


def as_json(program, findings: Findings, names=None) -> str:
    rows = []
    for row in findings.rows:
        score = cvss.score(row["cvss"])
        rows.append({
            **{key: row[key] for key in ("id", "title", "state", "repeated", "target", "place")}, "class": {**class_words(row), "given": row["kind"]},
            **{key: row[key] for key in ("steps", "impact", "fix")},
            "cvss": {"version": score["version"], "vector": score["vector"], "score": score["score"], "severity": score["level"]} if score else None,
            "evidence": [{"title": entry["title"], "kind": entry.get("kind") or "text", "at": entry["at"], "from": entry["machine"], "sha256": entry["print"],
                          **({"file": names[row["id"], entry["print"]]} if names else {"text": findings.text(entry)} if entry.get("kind") != "image" else {})} for entry in row["evidence"]],
            "history": [{key: line[key] for key in ("what", "at", "who", "scheme", "round", "machine", "note")} for line in row["way"]],
            "created": row["created"], "updated": row["updated"]})
    return sound(json.dumps({"made_by": f"Workroom Agent {VERSION}", "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "program": told_program(program), "findings": rows},
                            ensure_ascii=False, indent=2)) + "\n"


def address_of(address: str) -> str:
    """An address whose every character may stand in a URI ("{id}" may not), whatever was written for one."""
    scheme, _, rest = (address if WHOLE_ADDRESS.match(address) else "https://" + address).partition("://")
    host, path, query = re.fullmatch(r"([^/?#]*)([^?#]*)(.*)", rest, re.S).groups()
    try:
        told = read("https://" + host)
        host = (f"[{told.hosts[0]}]" if ":" in str(told.hosts[0]) else str(told.hosts[0])) + (host[host.rindex(":"):] if re.search(r":\d+$", host) else "")
    except Unreadable:
        host = quote(host, safe="%:@!$&'()*+,;=~-._", errors="replace")
    allowed = "/%:@!$&'()*+,;=~-._"
    return scheme.lower() + "://" + re.sub(r"%(?![0-9A-Fa-f]{2})", "%25", host + quote(path, safe=allowed, errors="replace") + quote(query, safe=allowed + "?", errors="replace"))


def sarif(program, findings: Findings) -> str:
    rules, results = {}, []
    for row in chosen(findings):
        known, score, (method, address) = class_words(row), cvss.score(row["cvss"]), where(row)
        rule = known["cwe"] or re.sub(r"\W+", "-", known["name"]).strip("-")[:80] or "finding"
        entry = rules.setdefault(rule, {"id": rule, "name": known["name"] or rule, "shortDescription": {"text": known["name"] or rule},
                                        **({"helpUri": f"https://cwe.mitre.org/data/definitions/{known['cwe'][4:]}.html"} if known["cwe"] else {}),
                                        "properties": {"tags": ["security", *([f"external/cwe/{known['cwe'].lower()}"] if known["cwe"] else [])], "security-severity": "0.0"}})
        number = score["score"] if score else None
        entry["properties"]["security-severity"] = str(max(float(entry["properties"]["security-severity"]), number or 0.0))
        # The same finding in two files is the same result: its host, its place and its class make its print.
        mark = hashlib.sha256(json.dumps([list(host_of(row["target"])), [*place_of(row["place"])[:2], sorted(place_of(row["place"])[2])], class_of(row["kind"])]).encode()).hexdigest()
        uri = address_of(address)
        results.append({
            "ruleId": rule, "ruleIndex": list(rules).index(rule), "kind": "open" if row["state"] == "draft" else "fail",
            "level": "none" if row["state"] == "draft" else "warning" if number is None else "error" if number >= 7 else "warning" if number >= 4 else "note",
            "message": {"text": row["title"], "markdown": one(program, findings, row, "hackerone")},
            "locations": [{"physicalLocation": {"artifactLocation": {"uri": uri}}}],
            "webRequest": {"method": method or "GET", "target": uri}, "partialFingerprints": {"finding/v1": mark},
            "properties": {"id": row["id"], "state": row["state"], "repeated": row["repeated"], **({"security-severity": str(number), "cvss": score["vector"]} if score else {}),
                           **({"wstg": known["wstg"]} if known["wstg"] else {}), **({"vrt": known["vrt"]} if known["vrt"] else {})}})
    run = {"tool": {"driver": {"name": "Workroom Agent", "version": VERSION, "informationUri": f"https://github.com/{REPOSITORY}", "rules": list(rules.values())}}, "results": results, "columnKind": "utf16CodeUnits",
           "properties": {"program": told_program(program)}}
    return sound(json.dumps({"$schema": "https://json.schemastore.org/sarif-2.1.0.json", "version": "2.1.0", "runs": [run]}, ensure_ascii=False, indent=2)) + "\n"


# The archive ---------------------------------------------------------------------------------------------------------------
def archive(program, findings: Findings) -> bytes:
    """report.md, findings.json, findings.sarif, every piece of evidence in evidence/, and the SHA-256 of each file."""
    names, files = {}, {}
    for row in findings.rows:
        for number, entry in enumerate(row["evidence"], 1):
            data = findings.data(entry)
            if not data:
                continue
            title = FORBIDDEN.sub(" ", sound(entry["title"])).replace("..", " ").strip(" .")[:60]
            ending = entry.get("ending", ".txt")
            title = title[:-len(ending)].rstrip(" .") if title.lower().endswith(ending) else title
            name = f"evidence/{row['id']}-{number}" + (f" {title}" if title else "") + ending
            names[row["id"], entry["print"]], files[name] = name, data
    told = {key: names.get(key, "") for key in ((row["id"], entry["print"]) for row in findings.rows for entry in row["evidence"])}
    platform = program.get("platform") if program.get("platform") in {"hackerone", "bugcrowd", "intigriti"} else "hackerone"
    files = {"report.md": markdown(program, findings, platform, names=names).encode(), "findings.json": as_json(program, findings, told).encode(),
             "findings.sarif": sarif(program, findings).encode(), **files}
    kept = io.BytesIO()
    with zipfile.ZipFile(kept, "w", zipfile.ZIP_DEFLATED) as packed:
        for name, data in files.items():
            packed.writestr(name, data)
        packed.writestr("SHA256SUMS.txt", "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in files.items()))
    return kept.getvalue()
