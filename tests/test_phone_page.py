"""The page a phone opens (Settings -> Phone), in a real browser against the app's own server:
pairing by the code, the chats, an approval answered, a message written, the changes."""
from __future__ import annotations

import json
from pathlib import Path
import re
import socket

import pytest

from sim_gui.services.changes import ChangeTracker
from sim_gui.services.turns import digest
from test_qt_bridge import FakeProcess, bridge_with_chat

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import ARTIFACTS, launch  # noqa: E402


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def served(tmp_path):
    """The app with its phone page on, and a browser the size of a phone. The browser's waits hold
    this thread, so the server's requests are answered on its own threads here."""
    app, bridge, session = bridge_with_chat(tmp_path, {"language": "ru"})
    port = free_port()
    bridge.update_configuration({"phone_page": True, "phone_port": port})

    def direct(payload, timeout=30):
        try:
            return bridge.phone.handle(payload)
        except ValueError as exc:
            return 400, {"error": str(exc)}, ""
    bridge.phone.call = direct
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with playwright.sync_playwright() as pw:
        browser = launch(pw)
        context = browser.new_context(viewport={"width": 390, "height": 800}, device_scale_factor=2, is_mobile=True, has_touch=True,
                                      user_agent="Mozilla/5.0 (Linux; Android 14; Pixel 8 Build/UQ1A) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36")
        page = context.new_page()
        problems = []
        page.on("console", lambda message: problems.append(message.text) if message.type == "error" else None)
        page.on("pageerror", lambda error: problems.append(str(error)))
        yield bridge, session, page, f"http://127.0.0.1:{port}/", problems
        browser.close()
    bridge.close()


def test_a_phone_pairs_reads_a_chat_answers_and_writes(served):
    bridge, session, page, address, problems = served
    sid = session["id"]

    class Engine(FakeProcess):
        stopped = 0

        def stop_turn(self):
            self.stopped += 1
    process = Engine()
    bridge.processes[sid] = process
    project = Path(session["project"])
    (project / "cart.py").write_text("def total(p):\n    return sum(p)\n", encoding="utf-8")
    ChangeTracker(str(project), bridge.settings.directory / "runtime" / sid)
    (project / "cart.py").write_text("def total(p, d=0):\n    return sum(p) - d\n", encoding="utf-8")
    session["status"] = "running"
    bridge.receive(sid, {"type": "tool_call", "payload": {"name": "read_file", "args": {"path": str(project / "cart.py")}, "call_id": "a"}})
    bridge.receive(sid, {"type": "tool_result", "payload": {"name": "read_file", "call_id": "a", "content": "ok"}})
    bridge.receive(sid, {"type": "tool_call", "payload": {"name": "run_command", "args": {"command": "git push origin review"}, "call_id": "b"}})
    bridge.receive(sid, {"type": "question", "payload": {"id": "q1", "kind": "confirm", "message": "Run?", "view": {
        "title": "Разрешить команду?", "rows": [["Команда", "git push origin review"]], "notes": [], "options": {}}}})

    page.goto(address)
    # Not paired: the page asks for the code, in the app's language, and says when it is wrong.
    expect(page.locator(".pair p").first).to_contain_text("Введи код с экрана компьютера")
    assert page.evaluate("document.documentElement.lang") == "ru"
    code = bridge.phone.action({"action": "code"})["code"]
    page.locator("input.code").fill("000000" if code != "000000" else "111111")
    page.locator(".pair button").click()
    expect(page.locator(".pair .error")).to_have_text("Код не подошёл.")
    page.screenshot(path=str(ARTIFACTS / "phone-pair.png"))
    page.locator("input.code").fill(code)
    page.locator(".pair button").click()
    # Paired: the chats, the one that waits first.
    row = page.locator(".row")
    expect(row).to_have_count(1)
    expect(row.locator("strong")).to_have_text("Parser fix")
    expect(row.locator("small")).to_contain_text("ждёт тебя: Разрешить команду?")
    expect(page.locator("#title")).to_have_text("Чаты")
    assert bridge.settings.values["protected_phone_devices"][0]["name"] == "Pixel 8"
    page.screenshot(path=str(ARTIFACTS / "phone-chats.png"))
    row.click()
    # The chat: what was asked, the steps, and the approval with its command.
    expect(page.locator("#title")).to_have_text("Parser fix")
    expect(page.locator(".asked p")).to_have_text("fix the parser")
    expect(page.locator(".step")).to_have_count(2)
    expect(page.locator(".step").nth(0)).to_contain_text("read_file")
    expect(page.locator(".step").nth(0)).to_contain_text("cart.py")
    expect(page.locator(".ask strong")).to_have_text("Разрешить команду?")
    expect(page.locator(".ask .fact code")).to_have_text("git push origin review")
    page.screenshot(path=str(ARTIFACTS / "phone-chat.png"))
    page.locator(".ask .buttons button.primary").click()
    # Answered: the card waits for the agent to take the answer, with nothing more to press.
    expect(page.locator(".ask button")).to_have_count(0)
    expect(page.locator(".ask small").last).to_have_text("Отправлено")
    assert process.written[-1] == {"type": "answer", "id": "q1", "value": "y"}
    assert [row for row in process.written if row["type"] == "answer"] == [{"type": "answer", "id": "q1", "value": "y"}]
    bridge.receive(sid, {"type": "question_resolved", "payload": {"id": "q1"}})
    expect(page.locator(".ask")).to_have_count(0)
    # A question with answers to pick: a tap sends the answer (a button of the same name once took
    # the function's place, and nothing was sent).
    bridge.receive(sid, {"type": "question", "payload": {"id": "q2", "kind": "text", "message": "Which branch?",
                                                         "options": ["main", "review"]}})
    expect(page.locator(".ask > button", has_text="review")).to_be_visible()
    page.locator(".ask > button", has_text="review").click()
    page.wait_for_function("true")
    expect(page.locator(".ask small").last).to_have_text("Отправлено")
    assert process.written[-1] == {"type": "answer", "id": "q2", "value": "review"}
    bridge.receive(sid, {"type": "question_resolved", "payload": {"id": "q2"}})
    expect(page.locator(".ask")).to_have_count(0)
    # A message to the agent while it works, and the turn stopped from the phone.
    page.locator(".dock textarea").fill("и запусти тесты")
    page.locator(".dock .write button").click()
    expect(page.locator("#toast")).to_have_text("Отправлено")
    assert process.written[-1]["type"] == "inject" and process.written[-1]["text"] == "и запусти тесты"
    page.locator(".dock button.danger").click()
    page.wait_for_function("true")
    expect(page.locator(".dock button.danger")).to_be_visible()
    assert process.stopped == 1
    # The answer shows when it is written, and the state follows the turn.
    bridge.receive(sid, {"type": "tool_result", "payload": {"name": "run_command", "call_id": "b", "content": "pushed"}})
    bridge.receive(sid, {"type": "content", "payload": "Ветка отправлена:\n\n```bash\ngit push origin review\n```\n\nТесты прошли."})
    bridge.receive(sid, {"type": "turn_finished"})
    # Its code set apart from its words, all of it as text.
    expect(page.locator(".answer .text p")).to_have_text(["Ветка отправлена:", "Тесты прошли."])
    expect(page.locator(".answer .text pre")).to_have_text("git push origin review")
    expect(page.locator("#note")).to_have_text("готово")
    expect(page.locator(".dock button.danger")).to_be_disabled()  # nothing to stop: its place stays
    # The changes, file by file, and back to the chat and the list.
    page.locator(".dock .dock-row button").first.click()
    expect(page.locator("#title")).to_have_text("Изменения · 1")
    expect(page.locator(".file-name strong")).to_have_text("cart.py")
    expect(page.locator(".diff .remove").first).to_have_text("-def total(p):")
    expect(page.locator(".diff .add").first).to_have_text("+def total(p, d=0):")
    # Where it stands is said in words, as in the window, in a band apart from the code.
    place = page.locator(".diff .place").first
    expect(place).to_have_text(re.compile(r"^Строк[аи] \d"))
    assert "@@" not in page.locator(".diff").first.inner_text() and place.evaluate("(node) => parseFloat(getComputedStyle(node).marginBottom)") >= 6
    expect(page.locator(".dock button.danger")).to_have_count(0)  # this turn changed no file with the file tools
    page.screenshot(path=str(ARTIFACTS / "phone-changes.png"))
    page.locator("#back").click()
    expect(page.locator("#title")).to_have_text("Parser fix")
    # The turn's file put back from the phone: the button goes with it (pressed again, it would put back
    # an earlier turn), and the chat says which files went back.
    backup = bridge.settings.directory / "runtime" / sid / "core" / "file-history" / "cart.py.1"
    backup.parent.mkdir(parents=True, exist_ok=True)
    backup.write_text("def total(p):\n    return sum(p)\n", encoding="utf-8")
    session["messages"][-1]["turn_files"] = [{"path": str(project / "cart.py"), "backup": str(backup),
                                              "after_hash": digest((project / "cart.py").read_bytes())}]
    page.locator(".dock .dock-row button").first.click()
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator(".dock button.danger").click()
    expect(page.locator("#toast")).to_have_text("Файлы возвращены")
    expect(page.locator(".dock button.danger")).to_have_count(0)
    assert (project / "cart.py").read_text(encoding="utf-8") == "def total(p):\n    return sum(p)\n"
    page.locator("#back").click()
    expect(page.locator(".notice")).to_have_text("Файлы возвращены: cart.py")
    page.locator("#back").click()
    expect(page.locator(".row small")).to_contain_text("готово")
    # Opened again later, the phone is still let in: no code is asked.
    page.reload()
    expect(page.locator(".row")).to_have_count(1)
    # Set to look only: nothing to write with, nothing to press.
    bridge.update_configuration({"phone_view_only": True})
    bridge.phone.call = lambda payload, timeout=30: bridge.phone.handle(payload)
    page.locator(".row").click()
    expect(page.locator(".notice")).to_be_visible()
    expect(page.locator(".dock textarea")).to_have_count(0)
    expect(page.locator("#note")).to_have_text("готово")
    # Access taken back on the computer: the page is at the code again.
    bridge.phone.action({"action": "revoke", "id": bridge.settings.values["protected_phone_devices"][0]["id"]})
    expect(page.locator("input.code")).to_be_visible()
    # The page's own rules were never broken (no inline script or style was refused), nothing failed but
    # the requests the app refused on purpose.
    assert not [text for text in problems if "Content Security Policy" in text or "Refused" in text], problems
    assert not [text for text in problems if "status of 40" not in text], problems


def paired(served):
    """The phone let in, with the one chat open."""
    bridge, session, page, address, problems = served
    page.goto(address)
    page.locator("input.code").fill(bridge.phone.action({"action": "code"})["code"])
    page.locator(".pair button").click()
    page.locator(".row").click()
    expect(page.locator("#title")).to_have_text("Parser fix")


def middle(node):
    box = node.bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def test_a_second_touch_where_stop_was_opens_nothing(served):
    """The turn has ended meanwhile, by that touch or by itself: "Changes" keeps its half, and is not under the finger."""
    bridge, session, page, address, problems = served

    class Engine(FakeProcess):
        def stop_turn(self):
            bridge.receive(session["id"], {"type": "turn_finished"})
    bridge.processes[session["id"]] = Engine()
    session["status"] = "running"
    bridge.receive(session["id"], {"type": "tool_call", "payload": {"name": "run_command", "args": {"command": "pytest"}, "call_id": "a"}})
    paired(served)
    stop, changes = page.locator('.dock [data-action="stop"]'), page.locator('.dock [data-action="changes"]')
    expect(stop).to_be_enabled()
    (x, y), half = middle(stop), changes.bounding_box()
    page.touchscreen.tap(x, y)
    expect(stop).to_be_disabled()
    for pause in (0, 300, 1300):
        page.wait_for_timeout(pause)
        page.touchscreen.tap(x, y)
    expect(page.locator("#title")).to_have_text("Parser fix")
    assert changes.bounding_box() == half


def test_what_a_phone_is_told_does_not_lie_over_its_buttons(served):
    bridge, session, page, address, problems = served
    bridge.processes[session["id"]] = FakeProcess()
    session["status"] = "running"
    paired(served)
    page.locator(".dock textarea").fill("и запусти тесты")
    page.locator('.dock [data-action="send"]').click()
    told = page.locator("#toast")
    expect(told).to_have_text("Отправлено")
    box = told.bounding_box()
    assert box["y"] + box["height"] <= page.locator(".dock").bounding_box()["y"]
    page.locator('.dock [data-action="stop"]').click(timeout=2000)  # nothing in the way


def test_a_question_that_has_just_come_takes_no_touch(served):
    """Neither the first one, to a finger on its way elsewhere, nor the next, which stands where the answered one stood."""
    bridge, session, page, address, problems = served
    process = bridge.processes[session["id"]] = FakeProcess()
    session["status"] = "running"
    ask = lambda name: bridge.receive(session["id"], {"type": "question", "payload": {"id": name, "kind": "confirm", "message": "Run?", "view": {  # noqa: E731
        "title": "Разрешить команду?", "rows": [["$", "git push " + name]], "notes": [], "options": {}}}})
    answered = lambda: [row["id"] for row in process.written if row["type"] == "answer"]  # noqa: E731
    paired(served)
    ask("one")
    yes = page.locator(".ask .primary")
    page.wait_for_selector(".ask .primary")  # at once: expect() looks again a second later only
    x, y = middle(yes)
    page.touchscreen.tap(x, y)
    page.wait_for_timeout(200)
    assert answered() == []
    expect(yes).to_be_enabled()
    page.touchscreen.tap(x, y)
    expect(page.locator(".ask small").last).to_have_text("Отправлено")
    bridge.receive(session["id"], {"type": "question_resolved", "payload": {"id": "one"}})
    ask("two")
    page.wait_for_selector('.ask .fact code:text-is("git push two")')
    page.touchscreen.tap(x, y)
    page.wait_for_timeout(200)
    assert answered() == ["one"]


def test_the_changes_say_which_files_go_back(served):
    """The page shows the whole chat's changes, "Revert this turn" puts back the last turn's files: they stand first, and the
    button names them."""
    bridge, session, page, address, problems = served
    project = Path(session["project"])
    for name in ("a_first.py", "cart.py", "order.py", "zip.py"):
        (project / name).write_text("x = 1\n", encoding="utf-8")
    ChangeTracker(str(project), bridge.settings.directory / "runtime" / session["id"])
    for name in ("a_first.py", "cart.py", "order.py", "zip.py"):
        (project / name).write_text("x = 20\n", encoding="utf-8")  # of another length: the two may be written in one tick of the disk's clock
    answer = {"id": "a9", "role": "assistant", "complete": True, "blocks": [{"type": "content", "text": "Done."}]}
    session["messages"].append(answer)
    paired(served)
    names, headings, revert = page.locator(".file-name strong"), page.locator("main > h2"), page.locator('.dock [data-action="revert"]')

    def changes(*files):
        answer["turn_files"] = [{"path": str(project / name), "backup": "", "after_hash": "h"} for name in files]
        page.locator('.dock [data-action="changes"]').click()
    changes()
    expect(page.locator("#title")).to_have_text("Изменения · 4")
    expect(headings).to_have_count(0)
    expect(revert).to_have_count(0)
    page.locator("#back").click()
    changes("cart.py")
    expect(headings).to_have_text(["Файлы этого хода", "Раньше в этом чате"])
    expect(names).to_have_text(["cart.py", "a_first.py", "order.py", "zip.py"])
    expect(revert).to_have_text("Откатить этот ход: cart.py")
    expect(page.locator("#title")).to_have_text("Изменения")
    page.locator("#back").click()
    changes("zip.py", "cart.py", "order.py")
    expect(names).to_have_text(["cart.py", "order.py", "zip.py", "a_first.py"])
    expect(revert).to_have_text("Откатить этот ход: cart.py, order.py +1")


def test_a_phones_text_stays_with_its_chat_until_the_computer_has_it(served):
    bridge, session, page, address, problems = served
    other = bridge.store.create(session["project"], {})
    other.update(title="Another chat", messages=[{"id": "m9", "role": "user", "text": "hello", "attachments": [], "images": []}])
    bridge.sessions[other["id"]] = other
    page.goto(address)
    page.locator("input.code").fill(bridge.phone.action({"action": "code"})["code"])
    page.locator(".pair button").click()

    def chat(title):
        page.locator(".row", has_text=title).click()
        expect(page.locator("#title")).to_have_text(title)
    field = page.locator("#dock textarea")
    chat("Parser fix")
    field.fill("for the parser")
    page.locator("#back").click()
    chat("Another chat")
    expect(field).to_have_value("")
    page.locator("#back").click()
    chat("Parser fix")
    expect(field).to_have_value("for the parser")
    # The computer does not answer: the text stays in the field.
    page.route("**/api/send", lambda route: route.abort())
    page.locator("#dock button.primary").click()
    expect(page.locator("#toast")).to_be_visible()
    expect(field).to_have_value("for the parser")
    page.unroute("**/api/send")
    sent = []
    bridge.send_message = lambda args: sent.append(args["text"])
    page.locator("#dock button.primary").click()
    expect(field).to_have_value("")
    assert sent == ["for the parser"]


def test_a_phones_typed_answer_stays_until_the_computer_has_it(served):
    bridge, session, page, address, problems = served
    bridge.processes[session["id"]] = FakeProcess()
    session["status"] = "running"
    bridge.receive(session["id"], {"type": "question", "payload": {"id": "q1", "kind": "text", "message": "Which port?"}})
    page.goto(address)
    page.locator("input.code").fill(bridge.phone.action({"action": "code"})["code"])
    page.locator(".pair button").click()
    page.locator(".row").click()
    page.locator(".ask input").fill("port 8080, please")
    page.route("**/api/answer", lambda route: route.abort())
    page.locator(".ask button.primary").click()
    expect(page.locator("#toast")).to_be_visible()
    expect(page.locator(".ask input")).to_have_value("port 8080, please")


def test_a_question_in_a_language_read_from_right_to_left(served):
    """The engine's words on a phone, as in the window: a phrase that begins with a file's name is read the way of its
    language, and a name inside it keeps its dot in front."""
    from test_mirror_page import seen
    bridge, session, page, address, problems = served
    said = json.loads((Path(__file__).parents[1] / "agent_sim/locales/ur.json").read_text(encoding="utf-8"))
    title = said["lock.scriptTitle"].format(file="peek.py", name=".env")
    bridge.update_configuration({"language": "ur"})
    bridge.processes[session["id"]] = FakeProcess()
    session["status"] = "running"
    bridge.receive(session["id"], {"type": "question", "payload": {"id": "q1", "kind": "confirm", "message": title, "view": {
        "title": title, "rows": [["$", "python peek.py (1)"]], "notes": [said["lock.readTitle"].format(name=".env")], "options": {}}}})
    page.goto(address)
    page.locator("input.code").fill(bridge.phone.action({"action": "code"})["code"])
    page.locator(".pair button").click()
    page.locator(".row").click()
    expect(page.locator(".ask")).to_be_visible()
    shown = lambda where: "".join(one for one in seen(page.locator(where)) if one not in "\u200f\u2066\u2067\u2068\u2069")  # noqa: E731
    assert shown(".ask strong").endswith("peek.py") and " .env " in shown(".ask strong")
    assert " .env " in shown(".ask p")
    assert shown(".ask .fact code") == "python peek.py (1)"
    page.screenshot(path=str(ARTIFACTS / "phone-urdu.png"))
