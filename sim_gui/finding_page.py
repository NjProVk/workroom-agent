"""What the page asks of the findings of a security program: the panel beside a chat of its folder, where the
user reads, writes, scores and decides. The findings are services/findings.py's, the scores cvss.py's.

A mistake of the user's comes back as {"problem": its key}, for the page to say in their language.
"""
from __future__ import annotations

import base64
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QFileDialog

from .services import cvss, finding_reports, weaknesses
from .program_page import file_name
from .services.findings import PICTURES, WRITINGS, WSTG, Unusable, class_of

SHOWN_PICTURE, SHOWN_WIDTH, SHOWN_WORDS = 1_500_000, 1600, 200_000
TYPES = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".gif": "gif", ".webp": "webp"}


def class_shown(kind) -> dict | None:
    """The class of a finding by its three names, None for words that name none of them."""
    told, test = class_of(kind), WSTG.search(str(kind or ""))
    number = told[4:] if told.startswith("cwe-") else ""
    known = weaknesses.of(number) or ({"cwe": f"CWE-{number}", "name": "", "vrt": "", "vrt_name": "", "wstg": ""} if number else None)
    if test:
        known = {**(known or {"cwe": "", "name": "", "vrt": "", "vrt_name": ""}), "wstg": test.group(0).upper()}
    return known


def shown(row: dict) -> dict:
    return {**row, "score": cvss.score(row["cvss"]), "class": class_shown(row["kind"])}


def picture(data: bytes, ending: str) -> str:
    """A picture for the page; a large one made smaller, its file stays as it was."""
    if len(data) > SHOWN_PICTURE:
        image = QImage.fromData(data)
        if not image.isNull():
            kept = QByteArray()
            buffer = QBuffer(kept)
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            (image.scaledToWidth(SHOWN_WIDTH, Qt.TransformationMode.SmoothTransformation) if image.width() > SHOWN_WIDTH else image).save(buffer, "JPEG", 85)
            data, ending = bytes(kept), ".jpg"
    return f"data:image/{TYPES[ending]};base64,{base64.b64encode(data).decode()}"


class FindingPage:
    METHODS = ("findings", "finding_choices", "finding_score", "finding_edit", "finding_state", "finding_remove", "finding_evidence", "finding_evidence_add", "finding_evidence_drop",
               "finding_report", "findings_export")

    def __init__(self, hub, page):
        self.hub, self.page, self.bridge = hub, page, hub.bridge

    def request(self, identifier, method, args):
        self.bridge.reply(identifier, getattr(self, method)(args))

    # What the panel shows -------------------------------------------------------------------------------
    def findings(self, args) -> dict | None:
        """The findings of the program over a chat, or over a folder; None where no program is in force."""
        session = self.page.session(args)
        row = self.hub.program_of(session) if session else None
        return self.told(row["id"]) if row and row["id"] else None

    def told(self, program, **more) -> dict:
        row, kept = self.page.programs_row(program), self.hub.findings(program)
        return {"program": {"id": row["id"], "name": row.get("name") or "", "platform": row.get("platform") or "own"}, "problem": "findingsUnreadable" if kept.problem else "",
                "rows": [shown(finding) for finding in kept.public()], **more}

    def finding_choices(self, _args) -> dict:
        """The metrics of both CVSS versions and the usual classes, for the calculator and the form."""
        return {"cvss": cvss.choices(), "classes": list(weaknesses.KNOWN.values())}

    def finding_score(self, args) -> dict | None:
        return cvss.score(args.get("vector"))

    # The user's changes ------------------------------------------------------------------------------------
    def changed(self, args, work) -> dict:
        """work(the findings) done, and the panel as it is after it, or {"problem": key}."""
        program = self.page.programs_row(args.get("program"))["id"]
        kept = self.hub.findings(program)
        try:
            more = work(kept) or {}
        except Unusable as exc:
            return {"problem": exc.key or "findingNoEvidence"}
        except ValueError as exc:
            if not str(exc).startswith("finding"):
                raise
            return {"problem": str(exc)}
        self.hub.findings_changed(program)
        return self.told(program, **more)

    def finding_edit(self, args) -> dict:
        fields = args.get("fields") if isinstance(args.get("fields"), dict) else {}
        return self.changed(args, lambda kept: {"saved": kept.edit(str(args.get("id") or ""), fields)["id"]})

    def finding_state(self, args) -> dict:
        return self.changed(args, lambda kept: kept.mark(args.get("id"), str(args.get("state") or "")) and None)

    def finding_remove(self, args) -> dict:
        return self.changed(args, lambda kept: kept.remove(args.get("id")))

    # Evidence -------------------------------------------------------------------------------------------------
    def finding_evidence(self, args) -> dict:
        """One piece of evidence whole: {"kind", "text"} or {"kind": "image", "image"}; "gone" when its file is
        not there any more, or not the one that was kept."""
        kept = self.hub.findings(self.page.programs_row(args.get("program"))["id"])
        entry = next((entry for entry in (kept.get(args.get("id")) or {"evidence": []})["evidence"] if entry["print"] == args.get("print")), None)
        data = kept.data(entry) if entry else b""
        if not data:
            return {"kind": "gone"}
        if entry.get("kind") == "image":
            return {"kind": "image", "image": picture(data, entry["ending"])}
        text = kept.text(entry)
        return {"kind": entry.get("kind") or "text", "text": text[:SHOWN_WORDS], "cut": len(text) > SHOWN_WORDS}

    def finding_evidence_add(self, args) -> dict:
        path = ""
        if args.get("choose"):
            endings = " ".join("*" + ending for ending in (*PICTURES, ".har", *sorted(WRITINGS)))
            path, _ = QFileDialog.getOpenFileName(self.bridge.dialog_parent(), self.bridge.settings.text("findingEvidence"), str(Path.home()), f"({endings})")
            if not path:
                return self.told(self.page.programs_row(args.get("program"))["id"])

        def add(kept):
            row, by = kept.known(args.get("id")), {"who": "user"}
            if path:
                kept.attach(row, path, args.get("title"), by)
            elif not kept.evidence(row, {"evidence": args.get("text"), "evidence_title": args.get("title")}, by):
                raise ValueError("findingFileEmpty")
            else:
                kept.keep()
        return self.changed(args, add)

    def finding_evidence_drop(self, args) -> dict:
        return self.changed(args, lambda kept: kept.drop(args.get("id"), args.get("print")))

    # Given out --------------------------------------------------------------------------------------------------
    def finding_report(self, args) -> dict:
        """One finding, or several, as Markdown for a platform: for the page to copy."""
        row = self.page.programs_row(args.get("program"))
        return {"text": finding_reports.markdown(row, self.hub.findings(row["id"]), str(args.get("kind") or ""), [str(identifier) for identifier in args.get("ids") or []])}

    def findings_export(self, args) -> dict:
        """All of them in a file the user chooses: its name, "" when they thought better of it."""
        row, kind = self.page.programs_row(args.get("program")), str(args.get("kind") or "")
        kept = self.hub.findings(row["id"])
        if kind in {"hackerone", "bugcrowd", "intigriti"}:
            ending, words, made = f"-{kind}.md", "Markdown (*.md)", lambda: finding_reports.markdown(row, kept, kind).encode()
        elif kind in {"json", "sarif", "archive"}:
            ending, words, made = {"json": ("-findings.json", "JSON (*.json)", lambda: finding_reports.as_json(row, kept).encode()),
                                   "sarif": ("-findings.sarif", "SARIF (*.sarif)", lambda: finding_reports.sarif(row, kept).encode()),
                                   "archive": ("-findings.zip", "ZIP (*.zip)", lambda: finding_reports.archive(row, kept))}[kind]
        else:
            raise ValueError("Unknown kind of report")
        name = file_name(row["name"], "program") + ending
        path, _ = QFileDialog.getSaveFileName(self.bridge.dialog_parent(), self.bridge.settings.text("findingExport"), str(Path.home() / name), words)
        if path:
            Path(path).write_bytes(made())
        return {"file": Path(path).name if path else ""}
