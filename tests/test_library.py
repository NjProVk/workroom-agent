"""The project library (Settings -> Research): documents read into passages that keep their
page, searched by words or by meaning, and cited by number in the agent's answer."""
from __future__ import annotations

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time

import pytest

from sim_gui.services import library
from test_qt_bridge import FakeProcess, bridge_with_chat, spin_until
from test_worker_integration import Client, api  # noqa: F401 (fixture)

pytest.importorskip("pypdf")

RULES = """# Returns

A return is accepted within 14 calendar days of the day the goods were received.

## Who pays for delivery

The supplier pays for the return delivery when the reason is a defect; in every other case the buyer pays.

# Warranty

The warranty lasts two years and covers the battery for one year only.
"""


def tiny_pdf(pages: list[str]) -> bytes:
    """A PDF with one line of text on each page, written by hand."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {len(objects)} 0 R "
                       "/Resources << /Font << /F1 3 0 R >> >> >>")
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    return out + f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()


def contract(path):
    """A Word file with a heading, a page break and a table, written by hand as Word writes it: a
    zip whose document.xml holds the text and whose styles.xml names the styles."""
    import zipfile
    space = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'

    def paragraph(text, style=""):
        return (f'<w:p>{f"""<w:pPr><w:pStyle w:val="{style}"/></w:pPr>""" if style else ""}'
                f'<w:r><w:t xml:space="preserve">{text[:9]}</w:t></w:r><w:r><w:t>{text[9:]}</w:t></w:r></w:p>')

    def table(rows):
        return "<w:tbl>" + "".join("<w:tr>" + "".join(f"<w:tc>{paragraph(cell)}</w:tc>" for cell in row) + "</w:tr>" for row in rows) + "</w:tbl>"
    body = (paragraph("Supply contract", "1") + paragraph("The supplier ships the goods within ten working days of the order.")
            + '<w:p><w:r><w:br w:type="page"/></w:r></w:p>' + paragraph("7. Returns", "1")
            + paragraph("7.4. The costs of the return transport are borne by the supplier when the goods are defective.")
            + table([["Penalty", "0.1 percent per day"], ["Ceiling", "ten percent of the order"]]))
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", f'<?xml version="1.0" encoding="UTF-8"?><w:document {space}><w:body>{body}</w:body></w:document>')
        # The style's id is the document language's own; its name is what says it is a heading.
        archive.writestr("word/styles.xml", f'<?xml version="1.0" encoding="UTF-8"?><w:styles {space}><w:style w:type="paragraph" w:styleId="1">'
                                            '<w:name w:val="heading 1"/></w:style></w:styles>')


def read_all(shelf, **more):
    for row in shelf.docs():
        if row["status"] != "ready":
            shelf.read(row["id"], **more)
    return {row["name"]: row for row in shelf.docs()}


def test_a_new_library_is_opened_by_several_at_once(tmp_path):
    """The window asks what is in it while a file is being added: SQLite said "database is locked" then."""
    wrong = []

    def look(root, start):
        start.wait()
        try:
            library.Shelf(root).docs()
        except Exception as error:
            wrong.append(repr(error))
    for number in range(60):
        start = threading.Barrier(4)
        threads = [threading.Thread(target=look, args=(tmp_path / str(number), start)) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    assert wrong == []


def test_documents_become_passages_that_keep_their_page_and_heading(tmp_path):
    shelf = library.Shelf(tmp_path / "shelf")
    (tmp_path / "rules.md").write_text(RULES, encoding="utf-8")
    contract(tmp_path / "contract.docx")
    (tmp_path / "gateway.pdf").write_bytes(tiny_pdf(["The payment gateway returns a token for each charge.", "Webhooks are signed with the merchant secret.",
                                                     "Refunds are sent to the original card within five days."]))
    (tmp_path / "ru.txt").write_bytes("Возврат товара принимается в течение четырнадцати дней.\n\nДоставку оплачивает поставщик.".encode("cp1251"))
    (tmp_path / "page.html").write_text("<html><head><title>Limits</title></head><body><main><h1>Rate limits</h1>"
                                        "<p>Each key may send sixty requests a minute; more are refused with a 429 answer until the minute ends.</p>"
                                        + "<p>Bursts are allowed for short moments when the average stays under the limit of the key.</p>" * 6
                                        + "</main></body></html>", encoding="utf-8")
    for name in ("rules.md", "contract.docx", "gateway.pdf", "ru.txt", "page.html"):
        assert shelf.add_file(tmp_path / name)["status"] == "queued"
    docs = read_all(shelf)
    assert {name: row["status"] for name, row in docs.items()} == dict.fromkeys(docs, "ready")
    assert docs["gateway.pdf"]["pages"] == 3 and docs["contract.docx"]["pages"] == 2 and docs["gateway.pdf"]["chunks"] == 3
    assert shelf.stats()["docs"] == 5 and shelf.stats()["chunks"] == sum(row["chunks"] for row in docs.values())
    # By words: the passage, its document, its page and the heading it stands under.
    found = shelf.chunks(shelf.by_words("who pays for the return delivery"))
    assert found[0]["name"] == "rules.md" and found[0]["heading"] == "Who pays for delivery" and "the buyer pays" in found[0]["text"]
    transport = next(row for row in shelf.chunks(shelf.by_words("return transport costs defective")) if row["name"] == "contract.docx")
    assert transport["page"] == 2 and transport["heading"] == "7. Returns" and "7.4." in transport["text"]
    assert "Penalty | 0.1 percent per day" in "\n".join(row["text"] for row in shelf.chunks(shelf.by_words("penalty percent ceiling")))
    refund = shelf.chunks(shelf.by_words("refunds original card"))[0]
    assert (refund["name"], refund["page"]) == ("gateway.pdf", 3)
    # Other endings of a word still find it, in another language and another encoding too.
    russian = shelf.chunks(shelf.by_words("срок возврата товаров"))[0]
    assert russian["name"] == "ru.txt" and "четырнадцати дней" in russian["text"]
    assert shelf.chunks(shelf.by_words("sixty requests"))[0]["name"] == "page.html"
    assert shelf.by_words("zebra crossing") == [] and shelf.by_words("") == []
    # A whole page, by the document's name or a part of it.
    assert shelf.page("gateway", 2)["text"] == "Webhooks are signed with the merchant secret." and shelf.page("nothing", 1) is None
    # The same file twice, a kind that cannot be read, a file with no text in it.
    with pytest.raises(ValueError, match="already"):
        shelf.add_file(tmp_path / "rules.md")
    (tmp_path / "photo.png").write_bytes(b"\x89PNG")
    with pytest.raises(ValueError, match="cannot be read yet"):
        shelf.add_file(tmp_path / "photo.png")
    (tmp_path / "scan.pdf").write_bytes(tiny_pdf([""]))
    scan = shelf.add_file(tmp_path / "scan.pdf")
    shelf.read(scan["id"])
    assert shelf.doc(scan["id"])["status"] == "failed" and shelf.doc(scan["id"])["error"] == "scan"
    # A file that only calls itself a Word file says so.
    (tmp_path / "old.docx").write_bytes(b"\xd0\xcf\x11\xe0 an older .doc")
    old = shelf.add_file(tmp_path / "old.docx")
    shelf.read(old["id"])
    assert shelf.doc(old["id"])["status"] == "failed" and "not a Word .docx file" in shelf.doc(old["id"])["error"]
    # Removed: its passages are gone from the search with it.
    shelf.remove(docs["gateway.pdf"]["id"])
    assert shelf.by_words("payment gateway token") == [] and not (shelf.files / (docs["gateway.pdf"]["id"] + ".pdf")).exists()
    # The library's copy is what is read: the user's own file may go.
    (tmp_path / "rules.md").unlink()
    shelf.read(docs["rules.md"]["id"])
    assert shelf.doc(docs["rules.md"]["id"])["status"] == "ready"


def test_a_long_document_is_cut_into_passages_and_a_page_never_runs_into_the_next():
    long = " ".join(f"Sentence number {index} says something about the engine." for index in range(120))
    rows = list(library.passages([(1, "Intro", "Short opening."), (1, "Intro", long), (2, "Intro", "The second page begins here."),
                                  (2, "Details", "Another heading on the same page.")]))
    assert all(len(text) <= library.CHUNK * 1.5 for _page, _position, _heading, text in rows)
    assert [position for _page, position, _heading, _text in rows] == list(range(len(rows)))
    pages = [page for page, *_rest in rows]
    assert pages == sorted(pages) and rows[-1][2] == "Details" and rows[-2][3] == "The second page begins here."
    assert library.joined([1, 2, 3], [3, 4], limit=3)[0] == 3  # high in both rankings: first in the joined one
    assert library.folder_key("C:/work/Shop API") != library.folder_key("C:/other/Shop API")


class Embeddings(BaseHTTPRequestHandler):
    """An embeddings server whose vectors say which of a few subjects a text is about, whatever its words."""
    SUBJECTS = [("return", "refund", "money back", "send it back"), ("delivery", "shipping", "transport", "postage"), ("warranty", "guarantee", "battery")]
    seen = []

    def log_message(self, *_values):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).seen.append({"path": self.path, "key": self.headers.get("Authorization", ""), "model": body["model"], "count": len(body["input"])})
        rows = [{"index": index, "embedding": [float(sum(text.lower().count(word) for word in words)) + 0.01 for words in self.SUBJECTS]}
                for index, text in enumerate(body["input"])]
        data = json.dumps({"data": rows[::-1]}).encode()  # out of order: the index says which is which
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture
def embeddings():
    Embeddings.seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Embeddings)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()


def wait_ready(app, bridge, folder, count):
    def ready():
        view = bridge.library.view(folder)
        return len(view["docs"]) == count and all(row["status"] in {"ready", "failed"} for row in view["docs"]) and not (view["vectors"] or {}).get("left")
    spin_until(app, ready, timeout=60)
    return bridge.library.view(folder)


def test_a_document_told_as_ready_is_in_the_count_of_missing_vectors(tmp_path, monkeypatch):
    """The reader has a thread of its own, and may be done with a document in the middle of the view: whatever comes first there."""
    project = tmp_path / "shop"
    project.mkdir()
    (project / "rules.md").write_text(RULES, encoding="utf-8")
    _app, bridge, _session = bridge_with_chat(project, {"project_library": True, "library_mode": "both", "library_embed_url": "http://127.0.0.1:9/v1",
                                                        "library_embed_model": "tiny-embed", "ollama_host": "http://127.0.0.1:1/v1"})
    try:
        shelf = bridge.library.shelf(str(project))
        added = shelf.add_file(project / "rules.md")["id"]
        for name in ("vectors_left", "docs"):
            def then_it_is_read(*args, asked=getattr(shelf, name)):
                answer = asked(*args)
                monkeypatch.undo()
                shelf.read(added)
                return answer
            monkeypatch.setattr(shelf, name, then_it_is_read)
        view = bridge.library.view(str(project))
        assert view["vectors"]["left"] > 0 or [row["status"] for row in view["docs"]] != ["ready"]
        assert bridge.library.view(str(project))["vectors"]["left"] > 0
    finally:
        bridge.close()


def test_the_app_reads_documents_one_by_one_and_searches_by_meaning_too(tmp_path, embeddings):
    project = tmp_path / "shop"
    (project / "docs").mkdir(parents=True)
    (project / "docs" / "rules.md").write_text(RULES, encoding="utf-8")
    contract(project / "docs" / "contract.docx")
    (project / "docs" / "notes.bin").write_bytes(b"\x00\x01")  # not a document: a folder's other files are passed over
    app, bridge, session = bridge_with_chat(project, {"project_library": True, "library_mode": "both", "library_embed_url": embeddings,
                                                      "library_embed_model": "tiny-embed", "ollama_host": "http://127.0.0.1:1/v1"})
    events, replies = [], []
    bridge.changed.connect(lambda raw: events.append(json.loads(raw)))
    bridge.response.connect(lambda raw: replies.append(json.loads(raw)))
    folder = str(project)
    try:
        view = bridge.library.action({"action": "add", "id": session["id"], "paths": [str(project / "docs"), str(project / "gone.pdf")]})
        assert sorted(row["name"] for row in view["docs"]) == ["contract.docx", "rules.md"] and view["skipped"] == ["gone.pdf: nothing to read"]
        view = wait_ready(app, bridge, folder, 2)
        assert view["stats"]["docs"] == 2 and view["vectors"] == {"model": "tiny-embed", "left": 0} and view["error"] == ""
        assert [row["type"] for row in events].count("library") >= 2  # the page followed the reading
        assert all(row["path"] == "/v1/embeddings" and row["model"] == "tiny-embed" and row["key"] == "" for row in Embeddings.seen)
        # The library lives with the app's data, under the project's name, and adds nothing to the project.
        assert (bridge.settings.directory / "library" / library.folder_key(folder) / "library.db").is_file()
        # ("data" is this test's own folder of the app's settings.)
        assert sorted(path.name for path in project.iterdir()) == ["data", "docs"]
        assert sorted(path.name for path in (project / "docs").iterdir()) == ["contract.docx", "notes.bin", "rules.md"]
        # By meaning: no word of the question is in the passage that answers it.
        bridge.settings.values["library_mode"] = "meaning"
        found = bridge.library.search(folder, "can I get my money back", 3)
        assert found[0]["name"] == "rules.md" and "14 calendar days" in found[0]["text"]
        assert bridge.library.shelf(folder).by_words("can I get my money back")[:1] != [found[0]["id"]]
        # Both: what either way finds; the window's own search field gets the same passages.
        bridge.settings.values["library_mode"] = "both"
        bridge.request(json.dumps({"id": "s", "method": "library", "args": {"action": "search", "folder": folder, "query": "who pays postage"}}))
        spin_until(app, lambda: replies and replies[-1]["id"] == "s", timeout=30)
        names = [(row["name"], row["heading"]) for row in replies[-1]["result"]["results"]]
        assert ("rules.md", "Who pays for delivery") in names and ("contract.docx", "7. Returns") in names
        # The embeddings address is down: the search still answers, by words, and says why.
        bridge.settings.values["library_embed_url"] = "http://127.0.0.1:9/v1"
        assert bridge.library.search(folder, "warranty battery", 2)[0]["heading"] == "Warranty"
        assert "did not answer" in bridge.library.view(folder)["error"]
        # Files dropped on the page arrive as their bytes.
        bridge.settings.values["library_mode"] = "words"
        data = "data:text/plain;base64," + base64.b64encode(b"Invoices are due thirty days after the delivery note.").decode()
        view = bridge.library.action({"action": "upload", "folder": folder, "files": [{"name": "terms.txt", "data": data}, {"name": "x.exe", "data": data}]})
        assert len(view["skipped"]) == 1 and "x.exe" in view["skipped"][0]
        view = wait_ready(app, bridge, folder, 3)
        assert bridge.library.search(folder, "when are invoices due")[0]["name"] == "terms.txt"
        bridge.library.action({"action": "remove", "folder": folder, "doc": next(row["id"] for row in view["docs"] if row["name"] == "terms.txt")})
        assert len(bridge.library.view(folder)["docs"]) == 2
        # Switched off: the window still shows what is there, and nothing can be added.
        bridge.settings.values["project_library"] = False
        assert bridge.library.action({"action": "state", "folder": folder})["enabled"] is False
        with pytest.raises(ValueError, match="switched off"):
            bridge.library.action({"action": "add", "folder": folder, "paths": []})
    finally:
        bridge.close()


def test_the_key_of_the_embeddings_address_is_the_connections_or_another_models(tmp_path, embeddings):
    app, bridge, session = bridge_with_chat(tmp_path, {"project_library": True, "library_mode": "meaning", "library_embed_url": embeddings,
                                                       "library_embed_model": "tiny-embed", "ollama_host": embeddings})
    try:
        bridge.settings.api_key = lambda: "main-key"
        assert bridge.library.embedder() == (embeddings, "tiny-embed", "main-key")  # the same server as the chats
        bridge.settings.values["ollama_host"] = "http://127.0.0.1:1/v1"
        assert bridge.library.embedder()[2] == ""  # another server, with no model of Other models at it
        library.embed(embeddings, "tiny-embed", "main-key", ["a refund"])
        assert Embeddings.seen[-1]["key"] == "Bearer main-key"
        bridge.settings.values["library_mode"] = "words"
        assert bridge.library.embedder() is None
        with pytest.raises(ValueError, match="did not answer"):
            library.embed("http://127.0.0.1:9/v1", "m", "", ["x"], timeout=2)
    finally:
        bridge.close()


def test_a_web_page_is_read_and_fetched_again_when_its_time_comes(tmp_path):
    hits = []

    class Page(BaseHTTPRequestHandler):
        def log_message(self, *_values):
            pass

        def do_GET(self):
            hits.append(self.path)
            words = "A webhook is retried five times." if len(hits) == 1 else "A webhook is retried eight times, an hour apart."
            body = f"<html><head><title>Webhooks</title></head><body><article><h1>Webhooks</h1><p>{words}</p></article></body></html>".encode()
            self.send_response(200 if self.path == "/webhooks" else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app, bridge, session = bridge_with_chat(tmp_path, {"project_library": True})
    folder, base = str(tmp_path), f"http://127.0.0.1:{server.server_port}"
    try:
        with pytest.raises(ValueError, match="starts with http"):
            bridge.library.action({"action": "add_url", "folder": folder, "url": "docs.example.com"})
        view = bridge.library.action({"action": "add_url", "folder": folder, "url": base + "/webhooks", "refresh": "weekly"})
        assert view["docs"][0]["kind"] == "url" and view["docs"][0]["refresh"] == "weekly"
        bridge.library.action({"action": "add_url", "folder": folder, "url": base + "/missing"})
        view = wait_ready(app, bridge, folder, 2)
        by_name = {row["name"].split("/")[-1]: row for row in view["docs"]}
        assert by_name["webhooks"]["status"] == "ready" and by_name["missing"]["status"] == "failed" and by_name["missing"]["error"] == "fetch:404"
        shelf = bridge.library.shelf(folder)
        assert "retried five times" in shelf.chunks(shelf.by_words("webhook retried"))[0]["text"]
        # Not due yet; a week later it is, and the page's new words replace the old.
        assert shelf.due() == [] and [row["name"] for row in shelf.due(time.time() + 8 * 24 * 3600)] == [by_name["webhooks"]["name"]]
        shelf.set(by_name["webhooks"]["id"], updated=time.time() - 8 * 24 * 3600)
        bridge.library.last_refresh = 0
        bridge.library.tick()
        spin_until(app, lambda: len(hits) >= 3 and shelf.doc(by_name["webhooks"]["id"])["status"] == "ready", timeout=30)
        assert "eight times" in shelf.chunks(shelf.by_words("webhook retried"))[0]["text"] and len(shelf.by_words("webhook retried")) == 1
        # Told not to update any more.
        bridge.library.action({"action": "refresh", "folder": folder, "doc": by_name["webhooks"]["id"], "refresh": ""})
        assert shelf.due(time.time() + 30 * 24 * 3600) == []
    finally:
        bridge.close()
        server.shutdown()


def test_the_agent_searches_through_the_app_and_its_numbers_hold_through_the_turn(tmp_path):
    (tmp_path / "rules.md").write_text(RULES, encoding="utf-8")
    app, bridge, session = bridge_with_chat(tmp_path, {"project_library": True})
    sid, folder = session["id"], str(tmp_path)
    process = FakeProcess()
    bridge.processes[sid] = process

    def ask(kind, **payload):
        count = len(process.written)
        bridge.receive(sid, {"type": kind, "payload": {"id": kind + str(count), **payload}})
        spin_until(app, lambda: len(process.written) > count, timeout=30)
        assert process.written[-1]["type"] == "answer" and process.written[-1]["id"] == kind + str(count)
        return process.written[-1]["value"]
    try:
        # What a chat's engine is told when it starts: the documents that are ready, by name.
        assert bridge.library.brief(session) == {"docs": []}
        bridge.library.action({"action": "add", "folder": folder, "paths": [str(tmp_path / "rules.md")]})
        wait_ready(app, bridge, folder, 1)
        assert bridge.library.brief(session) == {"docs": [{"name": "rules.md", "pages": 1}]}
        assert bridge.library.brief({**session, "temporary": True}) is None
        session["status"] = "running"
        bridge.receive(sid, {"type": "tool_call", "payload": {"name": "library_search", "args": {"query": "return days"}, "call_id": "s1"}})
        first = ask("library_search", query="how many days for a return", limit=2)
        assert first["documents"] == 1 and [row["n"] for row in first["passages"]] == [1, 2][:len(first["passages"])]
        assert first["passages"][0]["document"] == "rules.md" and "14 calendar days" in first["passages"][0]["text"]
        # A second search in the same turn: a passage found again keeps its number, a new one gets the next.
        second = ask("library_search", query="warranty battery return", limit=4)
        numbers = {row["text"]: row["n"] for row in second["passages"]}
        assert numbers[first["passages"][0]["text"]] == 1 and sorted(numbers.values()) == list(range(1, len(numbers) + 1))
        # The passages are kept on the answer being written, for the page to show the cited ones.
        answer = session["messages"][-1]
        assert [source["n"] for source in answer["sources"]] == list(range(1, len(answer["sources"]) + 1))
        assert answer["sources"][0]["name"] == "rules.md" and answer["sources"][0]["quote"].startswith("A return is accepted")
        assert ask("library_list")["documents"] == [{"name": "rules.md", "pages": 1, "status": "ready"}]
        assert "The warranty lasts two years" in ask("library_read", document="rules", page=1)["text"]
        assert "error" in ask("library_read", document="rules", page=9)
        # The next turn counts from one again.
        bridge.receive(sid, {"type": "content", "payload": "A return is accepted within 14 days [1]."})
        bridge.receive(sid, {"type": "turn_finished"})
        session["status"] = "running"
        bridge.receive(sid, {"type": "tool_call", "payload": {"name": "library_search", "args": {"query": "warranty"}, "call_id": "s2"}})
        assert [row["n"] for row in ask("library_search", query="warranty", limit=1)["passages"]] == [1]
        assert len(session["messages"][-2]["sources"]) >= 2  # the earlier answer keeps its own
        # Off, or a chat without a project: the tool says so instead of searching.
        bridge.settings.values["project_library"] = False
        assert "error" in ask("library_search", query="warranty")
    finally:
        bridge.close()


def test_the_agents_tools_say_what_was_found_and_how_to_cite_it():
    from langchain_core.tools import StructuredTool
    from sim_gui.engine.desktop_tools import DesktopTools

    class Worker:
        def __init__(self):
            self.asked, self.reply = [], None

        def request(self, kind, payload, timeout=60):
            self.asked.append((kind, payload))
            return self.reply

    class Stub:
        worker = Worker()
        options = {"library": {"docs": [{"name": "rules.md", "pages": 1}, {"name": "contract.docx", "pages": 48}]}}
        has_tools = True
    search, read, listing = (tool.func for tool in DesktopTools.library_tools(Stub, StructuredTool))
    Stub.worker.reply = {"query": "return days", "documents": 2, "passages": [
        {"n": 1, "document": "rules.md", "page": 3, "heading": "Returns", "text": "Within 14 days."},
        {"n": 4, "document": "contract.docx", "page": None, "heading": "", "text": "The supplier pays."}]}
    text = search("return days", 2)
    assert Stub.worker.asked[-1] == ("library_search", {"query": "return days", "limit": 2})
    assert "[1] rules.md · page 3 · Returns\nWithin 14 days." in text and "[4] contract.docx\nThe supplier pays." in text
    assert "2 passages from 2 documents" in text and text.rstrip().endswith("with these numbers.")
    Stub.worker.reply = {"query": "x", "documents": 0, "passages": []}
    assert search("zebra").startswith("Nothing in the library matches")
    assert search(" ").startswith("Error")
    Stub.worker.reply = {"error": "This chat has no project library"}
    assert search("zebra") == "Error: This chat has no project library"
    Stub.worker.reply = None
    assert listing() == "Error: the desktop app did not answer."
    Stub.worker.reply = {"name": "rules.md", "page": 2, "pages": 5, "text": "Page two."}
    assert read("rules", 2) == "rules.md · page 2 of 5\n\nPage two."
    Stub.worker.reply = {"documents": [{"name": "rules.md", "pages": 1, "status": "ready"}, {"name": "big.pdf", "pages": 0, "status": "parsing"}]}
    assert listing() == "- rules.md (1 pages)\n- big.pdf [parsing]"
    # The system prompt names the documents, so the agent knows there is something to search.
    hint = DesktopTools.library_hint(Stub)
    assert "- rules.md (1 pages)\n- contract.docx (48 pages)" in hint and "library_search" in hint and "[n]" in hint
    Stub.options = {"library": {"docs": []}}
    assert DesktopTools.library_hint(Stub) == ""
    Stub.options = {"library": None}
    assert DesktopTools.library_hint(Stub) == ""


def test_the_real_engine_searches_the_library_through_the_app(tmp_path, api):  # noqa: F811
    """The engine itself offers the library's tools, tells the model which documents there are, and
    asks the app for the passages; reading the library needs no approval."""
    def main(messages):
        if not any(message.get("role") == "tool" for message in messages):
            return "library_search", {"query": "how many days for a return"}
        return None
    api.main_script = main
    client = Client(tmp_path, api, mode="agent", permission="default",
                    extra_options={"library": {"docs": [{"name": "rules.md", "pages": 1}, {"name": "contract.docx", "pages": 48}]}})
    try:
        client.send(type="send", text="How long do I have to return it?", planning=False)
        request = client.until("library_search", timeout=90)["payload"]
        assert request["query"] == "how many days for a return" and request["limit"] == 6
        client.send(type="answer", id=request["id"], value={"query": request["query"], "documents": 1, "passages": [
            {"n": 1, "document": "rules.md", "page": 1, "heading": "Returns", "text": "A return is accepted within 14 calendar days."}]})
        client.until("turn_finished", timeout=90)
        result = next(event["payload"]["content"] for event in client.seen
                      if event["type"] == "tool_result" and event["payload"].get("name") == "library_search")
        assert "[1] rules.md · page 1 · Returns\nA return is accepted within 14 calendar days." in result
        assert not [event for event in client.seen if event["type"] == "question"]  # reading asks nobody
        first = api.requests[0]
        offered = {tool["function"]["name"] for tool in first.get("tools") or []}
        assert {"library_search", "library_read", "library_list"} <= offered
        system = "\n".join(str(message.get("content")) for message in first["messages"] if message["role"] == "system")
        assert "This project has a library" in system and "- rules.md (1 pages)\n- contract.docx (48 pages)" in system
    finally:
        client.close()


def test_a_new_document_reaches_the_agent_and_the_chat_is_not_read_anew(tmp_path, api):  # noqa: F811
    """The list in the system prompt stays as the chat began with it; what came since goes with the user's message."""
    api.main_script = lambda messages: None
    client = Client(tmp_path, api, mode="agent", permission="default", extra_options={"library": {"docs": [{"name": "rules.md", "pages": 1}]}})
    came = {"new": [{"name": "prices.pdf", "pages": 3}], "gone": []}
    try:
        for text, changes in (("one", None), ("two", came), ("three", came), ("four", {"new": [], "gone": ["rules.md"]})):
            client.send(type="send", text=text, planning=False, library=changes)
            client.until("turn_finished", timeout=90)
            client.seen.clear()
        requests = [request["messages"] for request in api.requests if request["messages"][-1]["role"] == "user"]
        assert len(requests) == 4
        for before, after in zip(requests, requests[1:]):
            assert after[:len(before)] == before
        one, two, three, four = (str(messages[-1]["content"]) for messages in requests)
        assert "library_changes" not in one + three and two.endswith("two")
        assert "- prices.pdf (3 pages)" in two and "rules.md" not in two
        assert "No longer in it:\n- prices.pdf\n- rules.md" in four and "(3 pages)" not in four
    finally:
        client.close()


def test_a_chat_keeps_the_list_it_began_with(tmp_path, monkeypatch):
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, bridge, session = bridge_with_chat(tmp_path, {"project_library": True})
    sid, folder = session["id"], str(tmp_path)

    def add(name):
        (tmp_path / name).write_text(RULES.replace("14", str(len(name))), encoding="utf-8")
        bridge.library.action({"action": "add", "folder": folder, "paths": [str(tmp_path / name)]})
        wait_ready(app, bridge, folder, len(bridge.library.shelf(folder).docs()))

    def send(text):
        bridge.send_message({"id": sid, "text": text})
        process = bridge.processes[sid]
        sent = process.outbox[-1]
        bridge.receive(sid, {"type": "turn_finished"})
        session["status"] = "idle"
        return process, sent["library"], [row["name"] for row in (session["options"]["library"] or {})["docs"]]
    try:
        session["messages"].clear()
        first, changes, listed = send("before any document")
        assert changes is None and listed == []
        add("rules.md")
        process, changes, listed = send("the first one brings the tools")
        assert process is not first and changes is None and listed == ["rules.md"]
        add("prices.md")
        for text in ("a second one", "and another message"):
            again, changes, listed = send(text)
            assert again is process and listed == ["rules.md"] and changes == {"new": [{"name": "prices.md", "pages": 1}], "gone": []}
        for row in bridge.library.shelf(folder).docs():
            bridge.library.action({"action": "remove", "folder": folder, "doc": row["id"]})
        again, changes, listed = send("all are gone")
        assert again is process and listed == ["rules.md"] and changes == {"new": [], "gone": ["rules.md"]}
        # A chat that begins now has none.
        assert bridge.library.listed({**session, "messages": []}) == {"docs": []}
    finally:
        bridge.close()


def test_a_big_library_brings_no_false_news(tmp_path, monkeypatch):
    app, bridge, session = bridge_with_chat(tmp_path, {"project_library": True})
    doc = lambda name, pages=1, status="ready": {"id": name, "kind": "text", "source": "F:/" + name, "chunks": pages, "name": name, "pages": pages, "status": status}  # noqa: E731
    rows = [doc(f"{n}.md") for n in range(75)]
    monkeypatch.setattr(bridge.library, "shelf", lambda folder: type("Shelf", (), {"docs": staticmethod(lambda: rows)}))
    monkeypatch.setattr("sim_gui.library_hub.library.folder_key", lambda folder: ".")
    (bridge.settings.directory / "library").mkdir(exist_ok=True)
    try:
        now = bridge.library.listed({**session, "messages": [], "options": {}})
        assert len(now["docs"]) == 60 and bridge.library.news(session, now) is None
        # A chat from before knew of sixty at most: the others are no news either.
        session["options"] = {"library": {"docs": now["docs"]}}
        old = bridge.library.listed(session)
        assert old["docs"] == now["docs"] and bridge.library.news(session, old) is None
        rows.append(doc("new.md", 2))
        rows.append(doc("being read.md", 0, "parsing"))
        for listed in (now, old):
            assert bridge.library.news(session, listed) == {"new": [{"name": "new.md", "pages": 2}], "gone": []}
        rows[0]["status"] = "parsing"  # a page fetched again is not gone
        assert bridge.library.news(session, now)["gone"] == []
    finally:
        bridge.close()


def test_adding_a_file_again_leaves_no_second_copy(tmp_path):
    # The same folder picked again copied each file the library had once more, and kept the copies.
    from sim_gui.services import library
    shelf = library.Shelf(tmp_path / "shelf")
    source = tmp_path / "notes.md"
    source.write_text("# Notes\n\nText.", encoding="utf-8")
    shelf.add_file(source)
    with pytest.raises(ValueError):
        shelf.add_file(source)
    assert len(list(shelf.files.iterdir())) == 1
