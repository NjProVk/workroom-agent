"""The page while consoles look at the same chats: what is said and done there is seen here and the other way round, and a chat that is
deleted there does not stay open here."""
from __future__ import annotations

import threading

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402
from PySide6.QtCore import QObject, Qt, Signal  # noqa: E402

from sim_gui.console import link  # noqa: E402
from sim_gui.console.chats import Chats  # noqa: E402
from sim_gui.console_door import Door  # noqa: E402
from test_a_web_host import host  # noqa: F401,E402 (fixture)
from test_console_stats_page import send  # noqa: E402
from test_frontend import launch, page  # noqa: F401,E402 (fixture)
from test_qt_bridge import spin_until  # noqa: E402


def test_the_open_chat_that_goes_elsewhere_is_left(page):  # noqa: F811
    page.locator(".session-row").first.click()
    chat = page.evaluate("() => window.__fixture.session.id")
    expect(page.locator("#messages .message").first).to_be_visible()
    page.locator("#prompt").fill("недописанное")
    send(page, "session_gone", "another-chat")
    expect(page.locator("#messages .message").first).to_be_visible()  # that was not this one
    send(page, "session_gone", chat)
    expect(page.locator("#messages .message")).to_have_count(0)
    expect(page.locator(".toast")).to_contain_text("удалён из другого окна или терминала")
    expect(page.locator(".session-row.active")).to_have_count(0)
    assert page.evaluate("window.uiErrors") == []


class There(QObject):
    """Runs something on the app's own thread, for the check's."""
    asked = Signal(object)

    def __init__(self):
        super().__init__()
        self.asked.connect(lambda work: work(), Qt.ConnectionType.QueuedConnection)


def test_a_chat_begun_in_a_terminal_goes_on_in_the_window_and_back(host, tmp_path, monkeypatch):  # noqa: F811
    from sim_gui.engine.process import AgentProcess
    monkeypatch.setattr(AgentProcess, "start", lambda self: None)
    app, server, bridge = host
    bridge.settings.save({"language": "ru", "chat_titles": False})
    Door(bridge, bridge.settings.directory)
    there, finished, failures = There(), threading.Event(), []

    def drive():
        try:
            console, chats = link.Link(link.connect(bridge.settings.directory)), Chats()

            def news(until):
                while not until():
                    kind, value = console.inbox.get(timeout=20)
                    assert kind == "news" and chats.take(value) != "lost"
            console.wait("bootstrap", incremental=True)
            with playwright.sync_playwright() as pw:
                window = launch(pw).new_context(bypass_csp=True).new_page()
                window.goto(server.url)
                window.wait_for_function("window.agentSimReady === true")
                chats.show(console.wait("send", text="Почини скидку в корзине"))
                chat = chats.open["id"]
                row = window.locator(f'.session-row[data-id="{chat}"], .session-row:has([data-id="{chat}"])').first
                expect(row).to_contain_text("Почини скидку в корзине")
                row.click()
                expect(window.locator("#messages .message.user")).to_contain_text("Почини скидку в корзине")
                for words in ("Скидка бралась ", "дважды."):
                    there.asked.emit(lambda words=words: bridge.receive(chat, {"type": "content", "payload": words}))
                expect(window.locator("#messages .message.assistant")).to_contain_text("Скидка бралась дважды.")
                news(lambda: chats.open["messages"][-1].get("blocks", [{}])[-1].get("text") == "Скидка бралась дважды.")
                there.asked.emit(lambda: bridge.receive(chat, {"type": "question", "payload": {"id": "q", "kind": "text", "message": "Проверить старые заказы?"}}))
                expect(window.locator("#question")).to_contain_text("Проверить старые заказы?")
                news(lambda: chats.open.get("question"))
                there.asked.emit(lambda: bridge.receive(chat, {"type": "question_resolved", "payload": {"id": "q"}}))
                expect(window.locator("#question")).to_be_hidden()
                there.asked.emit(lambda: bridge.receive(chat, {"type": "turn_finished", "payload": None}))
                news(lambda: chats.open["status"] == "idle")
                console.wait("session_action", id=chat, action="rename", title="Скидка в корзине")
                expect(row).to_contain_text("Скидка в корзине")
                console.wait("session_action", id=chat, action="delete")
                expect(window.locator("#messages .message")).to_have_count(0)
                expect(window.locator(".toast")).to_contain_text("удалён из другого окна или терминала")
                assert window.evaluate("window.uiErrors") == []
                window.context.browser.close()
            console.close()
        except Exception as error:
            failures.append(error)
        finally:
            finished.set()
    threading.Thread(target=drive, daemon=True).start()
    spin_until(app, finished.is_set, timeout=120)
    assert not failures, failures
