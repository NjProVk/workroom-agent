"""Getting ready for a release: the translations tool, approvals in every language, text written
right to left."""
from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("locales_tool", ROOT / "scripts" / "locales.py")
locales = importlib.util.module_from_spec(spec)
spec.loader.exec_module(locales)


def write(folder, name, data):
    (folder / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


# -- The translations tool -------------------------------------------------------------------------
def test_the_tool_finds_what_a_language_lacks_and_takes_translations_back(tmp_path):
    source = tmp_path / "locales"
    source.mkdir()
    write(source, "en", {"languageName": "English", "hello": "Hello, {name}", "files": {"one": "file", "other": "files"},
                         "bye": "Bye", "errors": {"Not found": "Not found"}})
    write(source, "de", {"languageName": "Deutsch", "hello": "Hallo, {who}", "files": {"one": "Datei", "other": "Dateien"},
                         "errors": {"Not found": "Nicht gefunden"}, "old": "veraltet"})
    write(source, "pl", {"languageName": "Polski", "hello": "Cześć, {name}", "bye": "Pa",
                         "files": {"one": "plik", "other": "pliki"}, "errors": {"Not found": "Nie znaleziono"}})
    report = locales.check(source)
    assert report["en"] == []
    assert any("missing (1): bye" in line for line in report["de"])
    assert any("not in en.json (1): old" in line for line in report["de"])
    assert any("hello: placeholders" in line for line in report["de"])
    assert any("files: plural forms missing: few, many" in line for line in report["pl"])
    out = tmp_path / "todo"
    assert locales.missing(out, source) == {"de": 1}
    assert json.loads((out / "de.json").read_text(encoding="utf-8")) == {"bye": "Bye"}
    (out / "de.json").write_text(json.dumps({"bye": "Tschüss", "unknown": "x"}), encoding="utf-8")
    assert locales.merge(out, source) == {"de": 2}
    merged = json.loads((source / "de.json").read_text(encoding="utf-8"))
    assert merged["bye"] == "Tschüss" and "unknown" not in merged
    assert list(merged)[:5] == ["languageName", "hello", "files", "bye", "errors"]  # en.json's order


def test_every_shipped_language_is_complete():
    report = locales.check()
    assert len(report) >= 2 and {language: lines for language, lines in report.items() if lines} == {}
    names = {language: json.loads((locales.FOLDER / f"{language}.json").read_text(encoding="utf-8"))["languageName"]
             for language in report}
    assert names["en"] == "English" and names["ru"] == "Русский" and all(names.values())


# -- The page ------------------------------------------------------------------------------------------
playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from sim_gui.i18n import strings  # noqa: E402
from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402

DIFF = "--- /dev/null\n+++ b/result.txt\n@@ -0,0 +1 @@\n+GUI works"


def engine_card(language):
    """An approval as the engine writes it for the console, in the interface's language."""
    from agent_sim.core import i18n
    i18n.set_language(language)
    try:
        t = i18n.t
        return "\n".join([t("tool.writeFileTitle"), t("confirm.toolCall", name="write_file", id="w1"), "",
                          t("tool.writeFile", path="result.txt", preview=DIFF), "", t("confirm.legendOnce"),
                          t("confirm.legendAllow", scope=t("confirm.scopeTool")), t("confirm.legendReason")])
    finally:
        i18n.set_language("en")


def engine_text(language, key):
    from agent_sim.core import i18n
    i18n.set_language(language)
    try:
        return i18n.t(key)
    finally:
        i18n.set_language("en")


def ask(page, message, kind="tool_confirm"):  # noqa: F811
    from sim_gui.engine.turn_support import question_view
    view = question_view(message) if kind != "text" else None
    page.evaluate("""([message, view, kind]) => { const s = window.__fixture.session; s.status = 'waiting';
      s.question = { id: 'q-' + Date.now(), kind, message, view, default: true,
        call: { name: 'write_file', args: { path: 'result.txt', content: 'GUI works\\nsecond line' } } };
      window.__fixture.emit(); }""", [message, view, kind])


@pytest.mark.parametrize("language, title, tool, once", [
    ("de", "Datei schreiben (Diff)", "Werkzeug", "Einmal ausführen"),
    ("ru", None, None, None), ("zh", None, None, None), ("ar", None, None, None)])
def test_an_approval_is_the_engines_own_card_in_the_interface_language(page, language, title, tool, once):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    setting(page, language=language)
    card_text = engine_card(language)
    ask(page, card_text)
    card = page.locator('#question')
    lines = card_text.splitlines()
    expect(card.locator('.question-header')).to_contain_text(title or lines[0])
    facts = card.locator('.question-facts')
    if tool:
        expect(facts.locator('dt').first).to_have_text(tool)
    expect(facts).to_contain_text('write_file')
    expect(facts).to_contain_text('result.txt')
    # The change by itself; the key legend became the buttons' tips, the call's number is dropped.
    expect(card.locator('.question-diff > span')).to_have_text([strings(language)["hunkNewFile"], '+GUI works'])
    expect(card.locator('.question-body > p')).to_have_count(0)
    expect(card.locator('.question-body')).not_to_contain_text('#w1')
    expect(card.locator('details.question-engine')).to_have_count(0)
    tip = card.locator('[data-action="answer"][data-value="y"]').get_attribute("title")
    assert tip and (once is None or tip == once)
    # The engine's own question for a refusal's reason is in the same language.
    reason = engine_text(language, "confirm.reasonForAgent")
    ask(page, reason, kind="text")
    expect(card.locator('.question-body')).to_contain_text(reason)


def test_text_written_right_to_left_reads_that_way(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    assert page.locator('#prompt').get_attribute("dir") == "auto"
    page.evaluate("""() => { const s = window.__fixture.session; s.messages.push({ id: 'rtl', role: 'assistant', complete: true,
      blocks: [{ type: 'content', text: 'مرحبا بالعالم' }] }, { id: 'ltr', role: 'assistant', complete: true,
      blocks: [{ type: 'content', text: 'Hello world' }] }); window.__fixture.emit(); }""")
    paragraph = page.locator('.message[data-message="rtl"] .markdown p')
    expect(paragraph).to_have_count(1)
    assert paragraph.evaluate("(node) => getComputedStyle(node).direction") == "rtl"
    right = page.evaluate("""() => { const p = document.querySelector('.message[data-message="rtl"] .markdown p');
      const range = document.createRange(); range.selectNodeContents(p);
      return [range.getBoundingClientRect().right, p.getBoundingClientRect().right]; }""")
    assert abs(right[0] - right[1]) < 4  # Arabic sits at the right edge of its paragraph


# -- Skills called with a slash ---------------------------------------------------------------------------
def test_a_slash_names_a_skill_or_a_command():
    from sim_gui.services import skills
    assert skills.invocation("/review-code check src") == ("review-code", "check src", False)
    assert skills.invocation("/skill use review-code") == ("review-code", "", True)
    assert skills.invocation("/skill use goal now") == ("goal", "now", True)  # a skill named like a command
    assert skills.invocation("/compact") is None and skills.invocation("/goal x") is None
    assert skills.invocation("hello") is None and skills.invocation("/Bad_Name") is None


def test_a_skill_goes_with_the_message_that_calls_it(tmp_path, monkeypatch):
    from PySide6.QtCore import QCoreApplication
    from sim_gui.bridge import Bridge
    from sim_gui.services import skills
    from sim_gui.services.settings import Settings
    QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setattr(skills, "user_dir", lambda: tmp_path / "home")
    engine = tmp_path / "agent_sim"  # the app wants the engine folder by its name
    (engine / "core").mkdir(parents=True)
    (engine / "core" / "stream.py").write_text("", encoding="utf-8")
    (engine / "models" / "agent").mkdir(parents=True)
    (engine / "models" / "agent" / "run.py").write_text("", encoding="utf-8")
    folder = engine / "skills" / "review-code"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: review-code\ndescription: Review a change\n---\n# Review\nRead every changed file.\n",
                                     encoding="utf-8")
    project = tmp_path / "project"
    project.mkdir()
    settings = Settings(tmp_path / "data")
    settings.save({"default_project": str(project), "engine_path": str(engine), "skills_install_target": "user"})
    bridge = Bridge(settings)
    sent = []

    class Process:
        def send(self, command):
            sent.append(command)

    monkeypatch.setattr(bridge, "start_process", lambda session, options: Process())
    try:
        session = bridge.send_message({"text": "/review-code check src/app.py"})
        command = sent[-1]
        assert command["type"] == "send"  # a turn, not an engine command
        assert "[SKILL: review-code]" in command["text"] and "Read every changed file." in command["text"]
        assert "name: review-code" not in command["text"]  # the frontmatter stays out
        assert command["text"].endswith("User message:\ncheck src/app.py") and str(folder) in command["text"]
        assert session["messages"][-1]["text"] == "/review-code check src/app.py"
        assert session["messages"][-1]["skill"] == "review-code"
        bridge.processes.pop(session["id"], None)
        session["status"] = "idle"
        bridge.send_message({"id": session["id"], "text": "/skill use review-code"})
        assert sent[-1]["text"].endswith("Run the review-code skill.")
        with pytest.raises(ValueError, match="No skill is named"):
            bridge.send_message({"id": session["id"], "text": "/skill use nothing-like-it"})
        session["status"] = "idle"
        bridge.send_message({"id": session["id"], "text": "/stats"})
        assert sent[-1]["type"] == "command"  # the engine's own command keeps its name
        session["status"] = "idle"
        bridge.send_message({"id": session["id"], "text": "/not-a-skill"})
        assert sent[-1]["type"] == "command" and sent[-1]["text"] == "/not-a-skill"
    finally:
        bridge.close()


def test_the_slash_list_offers_the_installed_skills(page):  # noqa: F811
    page.evaluate("() => { window.__fixture.skillList = [{ name: 'python-review', description: 'Review Python changes', overridden: false }]; }")
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    prompt = page.locator('#prompt')
    prompt.fill('/py')
    prompt.dispatch_event('input')
    picker = page.locator('#command-picker')
    expect(picker).to_be_visible()
    row = picker.locator('[data-action="command-select"][data-value="/python-review "]')
    expect(row).to_have_count(1)
    expect(row.locator('.command-skill')).to_have_text('навык')
    expect(row.locator('small')).to_have_text('Review Python changes')
    prompt.fill('/skills')
    prompt.press('Enter')
    expect(page.locator('#settings-main')).to_contain_text('Навыки')
    assert not any(call["method"] == "send" for call in page.evaluate("window.__fixture.calls"))


# -- A waiting message sent now -----------------------------------------------------------------------------
def test_a_waiting_message_is_sent_now_and_cuts_the_reasoning(tmp_path):
    from test_worker_integration import FixtureAPI, Client
    from http.server import ThreadingHTTPServer
    import threading
    server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureAPI)
    server.requests, server.summaries, server.consults, server.auth, server.slow = [], [], [], [], False
    server.reasoning_script = lambda messages: ("answer", "All done.")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = Client(tmp_path, server, mode="agent", permission="bypassPermissions")
    try:
        client.send(type="send", text="Answer at once", planning=False, steering_wait=True)
        client.until("thinking", timeout=60)
        client.send(type="inject", text="Use port 8080", wait=True, id="w1")
        client.send(type="inject_now", id="w1")
        delivered = client.until("steering_delivered", timeout=30)["payload"]
        client.until("turn_finished", timeout=90)
        assert delivered == {"ids": ["w1"]}
        assert any(event["type"] == "tool_call" and event["payload"].get("name") == "user_steering" for event in client.seen)
        assert not any(event["type"] == "steering_left" for event in client.seen)
        assert any("Use port 8080" in json.dumps(request["messages"], ensure_ascii=False) for request in server.requests)
    finally:
        client.close()
        server.shutdown()
        server.server_close()


def test_a_waiting_message_has_a_send_now_button(page):  # noqa: F811
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("""() => { const s = window.__fixture.session; s.status = 'running';
      s.messages.push({ id: 'wait-1', role: 'steering', text: 'use port 8080', attachments: [], pending: true });
      window.__fixture.emit(); }""")
    waiting = page.locator('.message.steering')
    waiting.hover()
    now = waiting.locator('[data-action="steering-now"]')
    expect(now).to_have_count(1)
    now.click()
    for _ in range(50):
        call = page.evaluate("() => window.__fixture.calls.filter((c) => c.method === 'steering_now').at(-1)?.args")
        if call:
            break
        page.wait_for_timeout(100)
    assert call == {"id": "fixture-session", "message_id": "wait-1"}
    expect(page.locator('.toast').last).to_contain_text('агент читает это сейчас')


# -- Animations of the user's own ------------------------------------------------------------------------
SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4" fill="#c66">'
       '<animate attributeName="r" values="2;4;2" dur="1s" repeatCount="indefinite"/></circle></svg>')


def test_an_animation_must_be_a_small_picture(tmp_path):
    import base64
    from sim_gui.services.settings import Settings
    settings = Settings(tmp_path)
    gif = "data:image/gif;base64," + base64.b64encode(b"GIF89a" + b"\x00" * 40).decode()
    saved = settings.save({"anim_thinking": gif, "anim_tool": "", "anim_size": 32})
    assert saved["anim_thinking"] == gif and saved["anim_size"] == 32
    for bad in ({"anim_tool": "data:text/html;base64,PGI+"}, {"anim_tool": "javascript:alert(1)"},
                {"anim_tool": "data:image/gif;base64," + "A" * 1_300_000}, {"anim_size": 200}):
        with pytest.raises(ValueError):
            settings.save(bad)


def test_my_animation_replaces_the_spinner_while_the_model_reasons(page, tmp_path):  # noqa: F811
    svg = tmp_path / "think.svg"
    svg.write_text(SVG, encoding="utf-8")
    page.locator('[data-action="settings"]').click()
    page.locator('[data-action="settings-tab"][data-tab="appearance"]').click()
    row = page.locator('[data-anim-row="thinking"]')
    expect(row.locator('.anim-preview .spinner')).to_have_count(1)
    row.locator('input[type="file"]').set_input_files(str(svg))
    expect(page.locator('[data-anim-row="thinking"] .anim-preview img')).to_have_count(1)
    expect(page.locator('[data-anim-row="thinking"] [data-action="anim-reset"]')).to_have_count(1)
    page.locator('#save-settings').click()
    for _ in range(50):
        saved = page.evaluate("() => window.__fixture.calls.filter((c) => c.method === 'save_settings').at(-1)?.args")
        if saved and saved.get("anim_thinking"):
            break
        page.wait_for_timeout(100)
    assert saved["anim_thinking"].startswith("data:image/svg+xml;base64,") and not saved["anim_tool"]
    expect(page.locator("html")).to_have_attribute("data-anim-thinking", re.compile(r".*"))
    # The chat is reasoning: the run status shows the animation, not the spinner.
    page.locator('[data-action="session"][data-id="fixture-session"]').click()
    page.evaluate("""() => { const s = window.__fixture.session; s.status = 'running';
      s.messages.push({ id: 'live', role: 'assistant', complete: false, blocks: [{ type: 'thinking', text: 'Hmm…' }] });
      window.__fixture.emit(); }""")
    spinner = page.locator('#run-status .spinner[data-anim="thinking"]')
    expect(spinner).to_have_count(1)
    style = spinner.evaluate("(node) => { const s = getComputedStyle(node); return [s.backgroundImage.slice(0, 30), s.width, s.borderTopWidth]; }")
    assert style[0].startswith('url("data:image/svg+xml') and style[1] == "18px" and style[2] == "0px"
    expect(page.locator('.sequence-status .spinner[data-anim="thinking"]').last).to_have_count(1)
