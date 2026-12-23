"""Settings -> Locks -> Secrets, the card that asks where a value may go, and a secret's name in the chat.
Pictures for a look by eye go to $WORKROOM_SHOTS when that is set."""
import os
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page, preload  # noqa: F401,E402 (fixture)

ROOT = "#locks-root"


def shot(page, name):  # noqa: F811
    if os.environ.get("WORKROOM_SHOTS"):
        Path(os.environ["WORKROOM_SHOTS"]).mkdir(parents=True, exist_ok=True)
        page.wait_for_timeout(250)
        page.screenshot(path=str(Path(os.environ["WORKROOM_SHOTS"]) / f"{name}.png"))


def filled(page, words=2):  # noqa: F811
    page.evaluate("""(words) => {
      const row = (id, name, kind, more) => ({ id, name, kind, source: 'kept', from: '', everywhere: false, missing: false, start: '', way: 'whole', not_here: [], places: [], ...more });
      window.__fixture.secrets = { mode: 'all', words, rows: [
        row('s1', 'пароль магазина', 'password', { start: 'cu', places: ['host:db.shop.local', 'file:f:\\\\work\\\\atlas\\\\deploy\\\\production\\\\settings.local.json'], not_here: ['docs/history.md'] }),
        row('s2', 'логин магазина', 'login', { way: 'value' }),
        row('s3', 'токен GitHub', 'token', { source: 'env', from: 'GITHUB_TOKEN', start: 'gh', way: 'random' }),
        row('s4', 'пароль почты', 'password', { source: 'command', from: 'pass show mail/work', missing: true })] };
    }""", words)


def secrets(page):  # noqa: F811
    page.locator('[data-action="settings"]').first.click()
    page.locator('[data-action="settings-tab"][data-tab="locks"]').click()
    page.locator('#locks-tab-secrets').click()
    expect(page.locator(f'{ROOT} .settings-empty', has_text="…")).to_have_count(0)


def calls(page, method):  # noqa: F811
    return page.evaluate("(method) => window.__fixture.calls.filter((row) => row.method === method).map((row) => row.args)", method)


def test_adding_the_first_one(page):  # noqa: F811
    secrets(page)
    root = page.locator(ROOT)
    expect(root).to_contain_text("Секретов пока нет")  # with the locks off too: secrets do not need them
    page.locator('#secret-name').fill("PIN сервера")
    page.locator('#secret-value').fill("1234")
    assert page.locator('#secret-value').get_attribute("type") == "password"
    expect(page.locator('#secret-advice')).to_contain_text("слишком обычное")
    page.locator('[data-action="secret-save"]').click()
    expect(root.locator('.secret-row')).to_have_count(1)
    expect(root.locator('.secret-row')).to_contain_text("PIN сервера")
    sent = calls(page, "secrets_save")[-1]
    assert (sent["name"], sent["value"], sent["kind"], sent["source"], sent["secret"]) == ("PIN сервера", "1234", "password", "kept", "")
    assert page.locator('#secret-value').input_value() == "" and page.locator('#secret-name').input_value() == ""
    page.locator('[data-action="secret-save"]').click()
    expect(page.locator('.toast')).to_contain_text("Дай имя")


def test_the_list(page):  # noqa: F811
    filled(page)
    secrets(page)
    rows = page.locator('.secret-row')
    expect(rows).to_have_count(4)
    expect(rows.nth(0)).to_contain_text("cu••••••")
    expect(rows.nth(0)).to_contain_text("db.shop.local")
    expect(rows.nth(2)).to_contain_text("Переменная GITHUB_TOKEN")
    expect(rows.nth(3).locator('.secret-missing')).to_contain_text("Значение не найдено")
    shot(page, "secrets-light")
    rows.nth(0).locator('[data-action="secret-show"]').click()
    expect(rows.nth(0).locator('.secret-value')).to_have_text("cupcake_now")
    page.locator('#locks-tab-locks').click()
    page.locator('#locks-tab-secrets').click()
    expect(rows.nth(0).locator('.secret-value')).to_have_text("cu••••••")  # what was shown does not stay
    rows.nth(0).locator('[data-action="secret-forget"]').first.click()
    expect(rows.nth(0)).not_to_contain_text("db.shop.local")
    rows.nth(0).locator('[data-secret-everywhere]').check()
    expect(rows.nth(0)).to_contain_text("Скрывается везде")
    page.locator('[data-action="secret-move"]').click()
    expect(rows).to_have_count(5)
    rows.nth(4).locator('[data-action="secret-remove"]').click()
    page.locator('.settings-confirm [data-confirm="yes"]').click()
    expect(rows).to_have_count(4)


def test_changing_one(page):  # noqa: F811
    filled(page, 0)
    secrets(page)
    page.locator('.secret-row').nth(2).locator('[data-action="secret-edit"]').click()
    expect(page.locator('#secret-value')).to_have_value("GITHUB_TOKEN")  # a variable's name is no secret
    expect(page.locator('.secret-form')).to_have_count(1)
    page.locator('#secret-name').fill("токен")
    page.locator('[data-action="secret-save"]').click()
    expect(page.locator('.secret-row').nth(2)).to_contain_text("токен")
    assert calls(page, "secrets_save")[-1]["secret"] == "s3"
    page.locator('.secret-row').nth(0).locator('[data-action="secret-edit"]').click()
    expect(page.locator('#secret-value')).to_have_value("")
    expect(page.locator('#secret-value')).to_have_attribute("placeholder", "Оставь пустым, чтобы не менять")
    page.locator('[data-action="secret-cancel"]').click()
    expect(page.locator('.secret-row')).to_have_count(4)


def test_the_apps_own_lists_and_nothing_sticks_out(page):  # noqa: F811
    filled(page)
    for width, height in ((1440, 1000), (820, 900), (520, 860)):
        page.set_viewport_size({"width": width, "height": height})
        if not page.locator(ROOT).count():
            secrets(page)
        expect(page.locator('.secret-form .inline-select-trigger')).to_have_count(2)
        page.locator('#secret-path').fill("src/config.py")
        page.locator('[data-action="secret-look"]').click()
        expect(page.locator('.secret-code')).to_be_visible()
        # No part is wider than the page, no control lies over another.
        assert page.evaluate("""() => { const root = document.getElementById('locks-root'), box = root.getBoundingClientRect();
          return [...root.querySelectorAll('*')].filter((node) => !node.closest('.secret-code > *, .secret-marks code') && node.offsetWidth && getComputedStyle(node).position !== 'absolute')
            .filter((node) => { const own = node.getBoundingClientRect(); return own.right > box.right + 1 || own.left < box.left - 1; }).map((node) => node.className || node.tagName); }""") == []
        assert page.evaluate("""() => { const parts = [...document.querySelectorAll('.secret-form > *')].map((node) => node.getBoundingClientRect());
          return parts.some((a, i) => parts.some((b, j) => i < j && a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1)); }""") is False


def test_found_in_the_project(page):  # noqa: F811
    filled(page, 0)
    secrets(page)
    page.locator('[data-action="secret-find"]').click()
    expect(page.locator('.secret-found label')).to_have_count(2)
    page.locator('[data-secret-pick="1"]').uncheck()
    page.locator('[data-action="secret-take"]').click()
    expect(page.locator('.secret-row')).to_have_count(5)
    assert [row["name"] for row in calls(page, "secrets_take")[-1]["picks"]] == ["SMTP_PASSWORD"]


def test_a_file_as_the_model_sees_it(page):  # noqa: F811
    filled(page, 0)
    secrets(page)
    page.locator('#secret-path').fill("src/config.py")
    page.locator('#secret-path').press("Enter")
    code = page.locator('.secret-code')
    expect(code.locator('.secret-spot.masked')).to_have_count(3)
    expect(code.locator('.secret-spot.missed')).to_have_count(2)
    expect(code.locator('.secret-gap')).to_have_count(1)
    code.locator('.secret-spot.doubt').click()
    expect(page.locator('.secret-fix')).to_contain_text("значение стоит здесь целиком")
    page.locator('.secret-fix').scroll_into_view_if_needed()
    shot(page, "eyes-light")
    page.locator('[data-action="secret-fix"][data-how="line"]').click()
    expect(page.locator('.secret-row').first).to_contain_text("a … b")
    assert calls(page, "secrets_excuse")[-1]["line"] == "a \0 b"
    code.locator('.secret-spot.missed').first.click()
    page.locator('[data-action="secret-fix"][data-how="everywhere"]').click()
    expect(page.locator('.secret-row').first).to_contain_text("Скрывается везде")


@pytest.mark.parametrize("keep", [True, False])
def test_the_card(page, keep):  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    page.evaluate("""(keep) => { const s = window.__fixture.session; s.status = 'waiting';
      s.messages.at(-1).blocks.push({ type: 'notice', key: 'secretsNamed', text: '', detail: 'пароль магазина ×2, логин магазина' },
        { type: 'content', text: 'Подключаюсь с паролем [[SECRET:пароль_магазина]], [ссылка](https://x.test/?a=[[SECRET:pin]]) и `[[SECRET_3f9a12cd]]`.' });
      s.question = { id: 'q', kind: 'secret_use', keep, message: 'x', view: { title: 'Подставить секрет в этот вызов?', rows: [['Секрет', 'логин магазина, пароль магазина'], ['Куда', 'db.shop.local'],
        ['$', 'mysql -h db.shop.local -u [[SECRET:логин_магазина]] -p[[SECRET:пароль_магазина]] shop']], notes: ['Модель значения не видит.'], args: 0, options: {} } };
      window.__fixture.emit(); }""", keep)
    expect(page.locator('#question .question-actions button')).to_have_text(["Подставить", "Всегда сюда", "Отказать"] if keep else ["Подставить", "Отказать"])
    expect(page.locator('.lock-notice', has_text="Скрыто от модели — пароль магазина ×2")).to_have_count(1)
    names = page.locator('.secret-name')
    expect(names.first).to_have_text("пароль магазина")
    assert page.locator('.secret-name', has_text="•••").count() == 1
    shot(page, f"card-{keep}")


LANGUAGES = ["ar", "de", "zh"]


@pytest.mark.parametrize("look", ["dark-1440", "dark-520", "light-820", *LANGUAGES])
def test_pictures(page, look):  # noqa: F811
    if not os.environ.get("WORKROOM_SHOTS"):
        pytest.skip("pictures are made on request")
    filled(page)
    theme, _dash, width = look.partition("-")
    page.set_viewport_size({"width": int(width or 1100), "height": 1000})
    if look in LANGUAGES:
        page.evaluate("(language) => { window.__fixture.settings.language = language; window.__fixture.send('settings', window.__fixture.settings); }", look)
        page.wait_for_timeout(500)
    secrets(page)
    if theme in {"dark", "light"}:
        page.evaluate("(theme) => document.documentElement.dataset.theme = theme", theme)
    page.locator('#secret-path').fill("src/config.py")
    page.locator('[data-action="secret-look"]').click()
    expect(page.locator('.secret-code')).to_be_visible()
    page.locator('.locks-tabs').scroll_into_view_if_needed()
    shot(page, f"{look}-1")
    page.locator('.secret-form').scroll_into_view_if_needed()
    page.locator('.secret-form .inline-select-trigger').first.click()
    shot(page, f"{look}-2")
    page.keyboard.press("Escape")
    page.locator('.secret-legend').scroll_into_view_if_needed()
    shot(page, f"{look}-3")
