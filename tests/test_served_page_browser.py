"""The page of workroom serve in a real browser: it comes in by the code of its address, stays through a reload, asks for a code when it has none; and
the clipboard, links and files are the browser's own, while a path is asked for in words."""
from __future__ import annotations

import json
import socket
import threading

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from sim_gui.app import FRONTEND  # noqa: E402
from sim_gui.page_server import SHUNNED  # noqa: E402
from sim_gui.served_page import Served  # noqa: E402
from test_a_web_host import host  # noqa: F401,E402 (fixture)
from test_frontend import launch  # noqa: E402
from test_qt_bridge import bridge_with_chat, spin_until  # noqa: E402
from test_viewers import another  # noqa: E402
from test_viewers_page import There  # noqa: E402


class Line:
    """In place of `ssh -L`: a port of the browser's computer that leads to one of the app's, until it is cut."""
    def __init__(self, there: int):
        self.there, self.open, self.listening = there, [], None
        self.port = 0
        while self.port in {0, *SHUNNED}:
            with socket.socket() as free:
                free.bind(("127.0.0.1", 0))
                self.port = free.getsockname()[1]
        self.mend()

    def mend(self):
        self.listening = socket.create_server(("127.0.0.1", self.port))
        threading.Thread(target=self.accept, args=(self.listening,), daemon=True).start()

    def accept(self, listening):
        while True:
            try:
                near, _ = listening.accept()
                far = socket.create_connection(("127.0.0.1", self.there))
            except OSError:
                return
            self.open += [near, far]
            for one, other in ((near, far), (far, near)):
                threading.Thread(target=self.carry, args=(one, other), daemon=True).start()

    @staticmethod
    def carry(one, other):
        try:
            while data := one.recv(1 << 16):
                other.sendall(data)
        except OSError:
            pass
        for end in (one, other):
            try:
                end.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def cut(self):
        self.listening.close()
        for one in self.open:
            try:
                one.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self.open = []


@pytest.fixture
def drive(tmp_path):
    """drive(work): work(context, served, bridge, there) runs beside the app, whose events go on here."""
    app, bridge, session = bridge_with_chat(tmp_path)
    bridge.settings.save({"language": "ru", "setup_done": True, "chat_titles": False})
    served, there = Served(bridge, FRONTEND, port=0), There()

    def go(work):
        finished, failures = threading.Event(), []

        def beside():
            try:
                with playwright.sync_playwright() as pw:
                    browser = launch(pw)
                    context = browser.new_context(permissions=["clipboard-read", "clipboard-write"])  # with the page's own policy
                    work(context, served, bridge, there, session)
                    browser.close()
            except BaseException as error:
                failures.append(error)
            finally:
                finished.set()
        threading.Thread(target=beside, daemon=True).start()
        spin_until(app, finished.is_set, timeout=180)
        if failures:
            raise failures[0]
    yield go
    served.close()
    bridge.close()


def code_of(served):
    return served.door.current()


def ready(page):
    expect(page.locator(".app-shell")).to_be_visible(timeout=30_000)
    expect(page.locator("#prompt")).to_be_enabled()


def test_the_page_comes_in_by_its_address_and_stays_through_a_reload(drive):
    def work(context, served, bridge, _there, session):
        page = context.new_page()
        address = f"http://127.0.0.1:{served.port}/#{code_of(served)}"
        page.goto(address)
        ready(page)
        assert page.url == f"http://127.0.0.1:{served.port}/"  # the code is no part of a bookmark
        expect(page.locator(".session-row").first).to_be_visible()
        page.reload()
        ready(page)
        # Another browser with the same address is asked for the code that is good now.
        other = context.browser.new_context().new_page()
        other.goto(address)
        expect(other.locator("#served-enter")).to_be_visible()
        expect(other.locator("#served-wrong")).to_be_visible()
        expect(other.locator(".app-shell")).to_be_hidden()
        other.locator("#served-code").fill("no")
        other.locator("#served-enter button").click()
        expect(other.locator("#served-enter")).to_be_visible()
        other.locator("#served-code").fill(code_of(served).upper().replace("-", ""))
        other.locator("#served-code").press("Enter")
        ready(other)
        assert len(served.visitors) == 2
        for one in (page, other):
            assert one.evaluate("window.uiErrors") == []
    drive(work)


def test_what_is_of_the_browsers_computer_and_what_of_the_apps(drive, tmp_path):
    def work(context, served, bridge, there, session):
        page = context.new_page()
        page.goto(f"http://127.0.0.1:{served.port}/#{code_of(served)}")
        ready(page)
        page.locator(".session-row").first.click()
        expect(page.locator("#messages .message").first).to_be_visible()
        # The clipboard is this browser's: what the page copies by a button of its own, too.
        page.locator("#messages .message").first.hover()
        page.locator('#messages [data-action="copy-message"]').first.click(force=True)
        expect(page.locator(".toast").first).to_be_visible()
        copied = page.evaluate("navigator.clipboard.readText()")
        assert copied and copied in page.locator("#messages").inner_text()
        page.locator("#prompt").fill("скопируй меня")
        page.locator("#prompt").press("Control+A")
        page.locator("#prompt").press("Control+C")
        assert page.evaluate("navigator.clipboard.readText()") == "скопируй меня"
        page.locator("#prompt").fill("")
        # A file to attach is chosen here, and goes with its words.
        (tmp_path / "заметка.txt").write_text("Скидка одна.", encoding="utf-8")
        with page.expect_file_chooser() as chooser:  # at once: the other thing it offers is a picture of the screen, and that is the other computer's
            page.locator('[data-action="add-menu"]').first.click()
        chooser.value.set_files(str(tmp_path / "заметка.txt"))
        expect(page.locator(".dropped-chip")).to_contain_text("заметка.txt")
        # Where the app would open a window of its system's, the path is written.
        page.locator('[data-action="session-menu"]:visible').first.click()
        page.locator('[data-action="export"]:visible').first.click()
        field = page.locator("#served-path")
        expect(field).to_be_visible()
        assert field.input_value().endswith(".md")
        field.fill(str(tmp_path / "разговор.md"))
        field.press("Enter")
        expect(page.locator(".toast", has_text="Сохранено")).to_be_visible()
        assert (tmp_path / "разговор.md").is_file()
        # A file that is there is written over only on the user's word; "no" leads back to the path.
        (tmp_path / "разговор.md").write_text("mine", encoding="utf-8")
        page.locator('[data-action="session-menu"]:visible').first.click()
        page.locator('[data-action="export"]:visible').first.click()
        field.fill(str(tmp_path / "разговор"))
        field.press("Enter")
        expect(page.locator(".settings-confirm")).to_contain_text("разговор.md уже есть. Записать поверх?")
        page.locator('[data-confirm="no"]').click()
        expect(field).to_have_value(str(tmp_path / "разговор"))
        assert (tmp_path / "разговор.md").read_text(encoding="utf-8") == "mine"
        field.press("Enter")
        page.get_by_role("button", name="Записать поверх").click()
        expect(page.locator(".settings-confirm")).to_have_count(0)
        page.wait_for_timeout(700)
        assert (tmp_path / "разговор.md").read_text(encoding="utf-8") != "mine"
        assert page.evaluate("window.uiErrors") == []
    drive(work)


def test_the_folder_and_the_open_chat_are_there_after_a_reload(drive, tmp_path):
    """A browser is reloaded any day: who sat in a chat goes on in it, and a new chat begins where `workroom serve` was typed."""
    shop, other = tmp_path / "shop", tmp_path / "other"
    shop.mkdir()
    other.mkdir()

    def work(context, served, bridge, there, session):
        served.folder = str(shop)
        page = context.new_page()
        page.goto(f"http://127.0.0.1:{served.port}/#{code_of(served)}")
        ready(page)
        where = page.locator("#composer-project")
        expect(where).to_contain_text("shop")
        where.click()
        page.locator('[data-action="project"]:visible').first.click()
        field = page.locator("#served-path")
        expect(field).to_have_value(str(shop))
        field.fill(str(tmp_path / "othr"))
        field.press("Enter")
        # A slip is told of in place, and what was typed is there to be mended.
        expect(page.locator(".served-path [role=alert]")).to_contain_text("Такой папки нет: ")
        expect(field).to_have_value(str(tmp_path / "othr"))
        field.fill(str(other))
        field.press("Enter")
        expect(where).to_contain_text("other")
        page.reload()
        ready(page)
        expect(where).to_contain_text("other")
        # The chat that is open.
        page.locator(".session-row").first.click()
        expect(page.locator("#messages .message").first).to_be_visible()
        page.reload()
        ready(page)
        expect(page.locator("#messages .message").first).to_be_visible()
        expect(page.locator(".session-row.active")).to_have_count(1)
        assert page.evaluate("document.activeElement.id") == "prompt"
        # Left for a new one, it stays left; and one that is gone meanwhile is not looked for.
        page.locator('[data-action="new"]:visible').first.click()
        expect(page.locator("#messages .message")).to_have_count(0)
        page.reload()
        ready(page)
        expect(page.locator(".session-row.active")).to_have_count(0)
        page.locator(".session-row").first.click()
        expect(page.locator("#messages .message").first).to_be_visible()
        page.goto("about:blank")
        done = threading.Event()
        there.asked.emit(lambda: (bridge.request(json.dumps({"id": "0", "method": "session_action", "args": {"id": session["id"], "action": "delete"}})), done.set()))
        assert done.wait(20)
        page.goto(f"http://127.0.0.1:{served.port}/")
        ready(page)
        expect(page.locator("#messages .message")).to_have_count(0)
        expect(page.locator(".toast")).to_have_count(0)
        assert page.evaluate("window.uiErrors") == []
    drive(work)


def test_the_window_over_an_app_without_a_screen(host, tmp_path, monkeypatch):  # noqa: F811
    """The app's own window, opened at the computer over an app that an SSH line has started: the path is written, and what is copied reaches the
    clipboard of the window's program."""
    from sim_gui import web_host
    app, server, bridge = host
    kept, opened = [], []
    monkeypatch.setattr(bridge, "blind", lambda: True)
    monkeypatch.setattr(web_host, "save_window_state", lambda _folder, state: kept.append(state))
    monkeypatch.setattr(bridge, "open_outside", lambda target: opened.append(target.toString()))
    bridge.settings.save({"language": "ru", "setup_done": True})
    chat = another(bridge, {"project": str(tmp_path)}, "Скидка")
    chat["messages"].append({"id": "a", "role": "assistant", "complete": True, "blocks": [{"type": "content", "text": "Готово: https://example.com/doc"}]})
    finished, failures = threading.Event(), []

    def drive():
        try:
            with playwright.sync_playwright() as pw:
                browser = launch(pw)
                window = browser.new_context(permissions=["clipboard-read", "clipboard-write"]).new_page()
                window.goto(server.url)
                ready(window)
                window.locator(".session-row").first.click()
                expect(window.locator("#messages .message").first).to_be_visible()
                window.locator('#messages [data-action="copy-message"]').first.click(force=True)
                expect(window.locator(".toast").first).to_be_visible()
                assert window.evaluate("navigator.clipboard.readText()")
                window.locator('[data-action="session-menu"]:visible').first.click()
                window.locator('[data-action="export"]:visible').first.click()
                expect(window.locator("#served-path")).to_be_visible()
                window.locator('[data-confirm="no"]').click()  # thought better of it
                expect(window.locator("#served-path")).to_have_count(0)
                # A link opens in the browser of whoever sits there, by the app; and where the window stands is the app's to keep.
                window.locator("#messages .message.assistant a").first.click()
                window.wait_for_timeout(2500)
                assert opened == ["https://example.com/doc"] and kept
                assert window.evaluate("window.uiErrors") == []
                browser.close()
        except BaseException as error:
            failures.append(error)
        finally:
            finished.set()
    threading.Thread(target=drive, daemon=True).start()
    spin_until(app, finished.is_set, timeout=120)
    if failures:
        raise failures[0]


def test_a_line_that_was_cut_is_found_again(drive):
    def work(context, served, _bridge, there, session):
        page, line = context.new_page(), Line(served.port)
        page.goto(f"http://127.0.0.1:{line.port}/#{code_of(served)}")
        ready(page)
        page.locator("#prompt").fill("не дописано")
        line.cut()
        expect(page.locator("#lost-bar")).to_contain_text("Связь с другим компьютером прервалась")
        line.mend()
        expect(page.locator("#lost-bar")).to_be_hidden(timeout=20_000)
        page.locator(".session-row").first.click()
        expect(page.locator("#messages .message").first).to_be_visible()
        assert page.evaluate("window.uiErrors") == []
        page.go_back()  # and nothing of the code is left in the history either
        assert "#" not in page.url
        line.cut()
    drive(work)
