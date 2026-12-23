"""The pages of Settings about the app itself: what they hide until it is needed, what they fill in for the user and
what they say when something is missing."""
from __future__ import annotations

import pytest

from sim_gui.services import notifications

TOKEN = "123456789:" + "A" * 35


def message(number, chat, name, kind="private", **more):
    return {"update_id": number, "message": {"chat": {"id": chat, "type": kind, "first_name": name, **more}, "text": "/start"}}


def test_who_wrote_to_the_bot_is_found_with_one_request(monkeypatch):
    asked = []

    def updates(token, offset, timeout=20, api=""):
        asked.append((offset, timeout))
        return rows

    monkeypatch.setattr(notifications, "updates", updates)
    rows = [message(1, 42, "Ann", username="ann"), message(2, -7, "Team", "group"), message(3, 43, "Bob"), message(4, 42, "Ann", username="ann")]
    assert notifications.private_chats(TOKEN) == {"ok": True, "chats": [{"id": "42", "name": "Ann @ann"}, {"id": "43", "name": "Bob"}]}
    assert asked == [(0, 0)]  # nothing is marked as read, and it does not wait
    rows = []
    assert notifications.private_chats(TOKEN)["code"] == "telegramFindNone"
    assert notifications.private_chats("")["code"] == "telegramFindToken" and len(asked) == 2

    def refused(*_args, **_more):
        raise ConnectionError("Telegram: Unauthorized")
    monkeypatch.setattr(notifications, "updates", refused)
    assert notifications.private_chats(TOKEN)["code"] == "notifyBadToken"


def test_a_failed_test_message_says_what_to_do():
    assert notifications.send("", "", "x")["code"] == "notifyNotSet"
    assert notifications._code("Bad Request: chat not found") == {"code": "notifyNoChat"}
    assert notifications._code("Too Many Requests: retry after 5") == {}


pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)
from test_interface_additions import setting  # noqa: E402


def tab(page, name):  # noqa: F811
    if not page.locator(".settings-modal").count():
        page.locator('[data-action="settings"]').first.click()
    page.locator(f"#settings-tab-{name}").click()


def test_telegram_shows_its_fields_when_it_is_on_and_finds_the_chat(page):  # noqa: F811
    tab(page, "notifications")
    chat = page.locator("#setting-telegram_chat_id")
    expect(chat).to_be_hidden()
    page.locator('[data-setting="notifications_enabled"]').check()
    expect(chat).to_be_visible()
    page.locator('[data-action="notify-test"]').click()
    expect(page.locator("#notify-result")).to_have_text("Впиши токен бота и ID чата выше, потом проверь ещё раз.")
    find, said = page.locator('[data-action="telegram-find"]'), page.locator("#telegram-found")
    find.click()
    expect(said).to_contain_text("отправь /start")
    page.evaluate("window.__fixture.telegramFound = { ok: true, chats: [{ id: '42', name: 'Ann' }, { id: '43', name: '<b>Bob</b>' }] }")
    find.click()
    expect(chat).to_have_value("")  # several people: the user says who
    said.locator("button", has_text="<b>Bob</b>").click()
    expect(chat).to_have_value("43")
    page.evaluate("window.__fixture.telegramFound = { ok: true, chats: [{ id: '42', name: 'Ann' }] }")
    find.click()
    expect(chat).to_have_value("42")
    expect(said).to_contain_text("Ann")
    # A setting that is out of sight is shown when the search leads to it.
    page.locator('[data-setting="notifications_enabled"]').uncheck()
    page.locator("#settings-search").fill("ID чата")
    page.locator(".settings-hit", has_text="ID чата в Telegram").first.click()
    expect(chat).to_be_visible()


def test_what_few_need_is_folded_and_found_by_the_search(page):  # noqa: F811
    tab(page, "general")
    expect(page.locator("#setting-engine_path")).to_be_hidden()
    page.locator("#settings-search").fill("Папка движка")
    page.locator(".settings-hit").first.click()
    expect(page.locator("#setting-engine_path")).to_be_visible()


def test_the_tray_opens_any_page_and_says_when_there_are_no_tasks(page):  # noqa: F811
    tab(page, "tray")
    page.locator('[data-action="tray-add"]').click()
    page.locator('[data-tray="action"]').select_option("settings", force=True)
    listed = page.evaluate("""[...document.querySelectorAll('[data-tray="value"] option')].map((n) => n.value)""")
    assert listed == page.evaluate("""[...document.querySelectorAll('#settings-nav-tabs [data-tab]')].map((n) => n.dataset.tab)""")
    page.locator('[data-tray="action"]').select_option("task", force=True)
    expect(page.locator(".tray-item")).to_contain_text("Задач по расписанию пока нет")
    page.locator('.tray-item [data-tab="schedules"]').click()
    expect(page.locator("#settings-tab-schedules")).to_have_attribute("aria-selected", "true")


def test_a_profile_needs_a_name(page):  # noqa: F811
    tab(page, "profiles")
    page.locator('[data-action="profile-save"]').click()
    expect(page.locator("#profile-name-error")).to_have_text("Впиши название профиля.")


def test_the_chart_keeps_its_letters_on_a_wide_page(page):  # noqa: F811
    days = [{"day": f"2026-11-{day:02d}", "turns": 1, "read": 6000, "written": 300, "seconds": 40, "cached": 0, "fresh": 0} for day in range(1, 31)]
    page.evaluate("(stats) => { window.__fixture.stats = stats; }", {"days": 30, "from": "", "to": "", "by_day": days, "by_model": [], "longest": [], "chats": [],
                  "total": {"chats": 1, "turns": 30, "read": 1, "written": 1, "seconds": 1, "calls": 1, "cached": 0, "fresh": 0, "lost": 0}})
    heights = []
    for width in (1000, 2560):
        page.set_viewport_size({"width": width, "height": 900})
        tab(page, "statistics")
        if width > 1500:
            page.locator("#settings-maximize").click()
        expect(page.locator(".stats-bar")).to_have_count(30)
        heights.append(page.evaluate("document.querySelector('.stats-chart .tick').getBoundingClientRect().height"))
        card, last = page.locator(".stats-card").first.bounding_box(), page.locator(".stats-bar").last.bounding_box()
        assert last["x"] + last["width"] <= card["x"] + card["width"]
        assert page.locator(".stats-chart .labels text").first.bounding_box()["y"] < page.locator(".stats-legend").bounding_box()["y"]
    assert heights[0] == heights[1]


def test_a_page_opened_by_a_link_is_in_sight_in_the_list_too(page):  # noqa: F811
    page.set_viewport_size({"width": 1100, "height": 620})
    page.keyboard.press("Control+,")
    page.locator('[data-action="settings-tab"][data-tab="hooks"]').click()
    page.locator('#settings-nav-tabs').evaluate("(list) => { list.scrollTop = 0; for (let box = list; box && box.id !== 'modal-root'; box = box.parentElement) box.scrollTop = 0; }")
    link = page.locator('#settings-main [data-action="settings-tab"][data-tab="webhooks"], #settings-main [data-tab="webhooks"]').first
    link.click()
    seen = page.evaluate("""() => { const tab = document.querySelector('#settings-nav-tabs .active'), box = tab.getBoundingClientRect(),
      foot = document.querySelector('.settings-modal .modal-footer, .settings-footer')?.getBoundingClientRect().top ?? innerHeight;
      return [tab.dataset.tab, box.top > 0 && box.bottom <= foot + 1]; }""")
    assert seen == ["webhooks", True]
