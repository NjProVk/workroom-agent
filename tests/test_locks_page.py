"""The page: Settings -> Locks, a file's menu, the marks of closed files, the agent's cards about them."""
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from test_frontend import page  # noqa: F401,E402 (fixture)

SHOTS = Path(__file__).resolve().parents[1] / ".test-artifacts" / "locks"
RULES = [("/.env", "user", "ask", 1), ("config/", ".aiignore", "ask", 4), ("*.pem", "user", "nobody", 0), ("docs/contract.pdf", "user", "own", 1)]


def shot(page, name):  # noqa: F811
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.wait_for_timeout(250)
    page.screenshot(path=str(SHOTS / f"{name}.png"))


def filled(page, home=False):  # noqa: F811
    page.evaluate("""([rules, home]) => {
      window.__fixture.settings.locks_enabled = true;
      window.__fixture.send('settings', window.__fixture.settings);
      window.__fixture.locks = { next: 10, others: true, files: [".env", "config/keys.yml", "docs/contract.pdf"],
        rules: rules.map(([rule, source, who, met], n) => ({ id: source === "user" ? "r" + n : "", rule, source, who, programs: true, hide: false, met })),
        waiting: [{ file: ".aiignore", gone: ["secrets/"], excepted: [] }], suggestions: ["deploy/id_rsa", "server.key"],
        home_lock: { on: home, hosts: home ? ["git.home.lan", "192.168.1.20:8080"] : [] },
        servers: [{ host: "localhost:11434", model: "qwen3:30b", word: "", own: true }, { host: "localhost:4000", model: "gpt-5.2", word: "", own: false }] };
      const at = (minutes) => new Date(Date.now() - minutes * 60000).toISOString();
      window.__fixture.lockJournal = [["cloud model", "cat .env", "refused"], ["cloud model", "python -c \\"print(open('.env').read())\\"", "again"],
        ["agent", "registry.npmjs.org:443", "declined"], ["app", "api.github.com", "sent"], ["own model", ".env", "read"], ["cloud model", "api.example.com", "cut"]]
        .map(([who, target, result], n) => ({ n: 50 - n, at: at(n * 9 + 2), who, target, result, kind: ".env", ...(result === "sent" ? { size: 812 } : {}) }));
    }""", [RULES, home])


def settings(page):  # noqa: F811
    page.locator('[data-action="settings"]').first.click()
    page.locator('[data-action="settings-tab"][data-tab="locks"]').click()


def test_the_page_is_empty_until_it_is_switched_on(page):  # noqa: F811
    settings(page)
    root = page.locator('#locks-root')
    expect(root).to_contain_text('Облачная модель никогда не увидит содержимое')
    expect(root.locator('.locks-table')).to_have_count(0)
    page.locator('#locks-enabled').click()
    expect(root).to_contain_text('Закрыто в проекте atlas')
    expect(root).to_contain_text('server.key')
    page.locator('[data-action="lock-suggested"]').click()
    expect(root.locator('tbody code')).to_have_text(['/deploy/id_rsa/', '/server.key'])
    page.locator('#lock-new').fill('*.pem')
    page.locator('#lock-new').press('Enter')
    expect(root.locator('tbody tr')).to_have_count(3)
    expect(page.locator('#lock-new')).to_be_focused()
    page.locator('#lock-new').fill('!x')
    page.locator('[data-action="lock-add"]').click()
    expect(root.locator('.field-wrong')).to_contain_text('без ! и #')  # at the field, which keeps what was typed
    expect(page.locator('#lock-new')).to_be_focused()
    expect(page.locator('#lock-new')).to_have_value('!x')
    # To open a file to models is asked about, and a double click opens none of the next ones.
    box = root.locator('[data-action="lock-remove"]').first.bounding_box()
    page.mouse.dblclick(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    question = page.locator('.settings-confirm')
    expect(question).to_contain_text('Открыть /deploy/id_rsa/ для ИИ?')
    expect(question).to_contain_text('облачные тоже')
    question.get_by_role('button', name='Отмена').click()
    expect(root.locator('tbody tr')).to_have_count(3)
    root.locator('[data-action="lock-remove"]').first.click()
    question.get_by_role('button', name='Открыть').click()
    expect(root.locator('tbody tr')).to_have_count(2)
    expect(page.locator('#toasts')).to_contain_text('Открыто для ИИ: /deploy/id_rsa/')


def test_the_page_with_a_list(page):  # noqa: F811
    filled(page)
    settings(page)
    root = page.locator('#locks-root')
    expect(root.locator('.locks-table').first.locator('tbody tr')).to_have_count(4)
    shot(page, "settings-light")
    row = root.locator('.locks-table').first.locator('tbody tr').nth(2)
    row.locator('[data-locks-programs]').click()
    expect(row.locator('[data-locks-programs]')).not_to_be_checked()
    assert page.evaluate("window.__fixture.locks.rules[2].programs") is False
    root.locator('#lock-path').fill('CONFIG~1/keys.yml')
    root.locator('#lock-path').press('Enter')
    expect(root).to_contain_text('Закрыт строкой config/ из .aiignore')
    expect(root).to_contain_text('config/keys.yml')
    root.locator('[data-action="lock-accept"][data-keep]').click()
    expect(root.locator('.locks-box.warn')).to_have_count(0)
    expect(root.locator('.journal tbody tr')).to_have_count(6)
    root.locator('#lock-search').fill('npmjs')
    expect(root.locator('.journal tbody tr')).to_have_count(1)
    expect(root.locator('#lock-search')).to_be_focused()


def test_a_closed_project(page):  # noqa: F811
    filled(page)
    settings(page)
    root = page.locator('#locks-root')
    page.locator('#locks-home').click()
    page.locator('#lock-host').fill('git.home.lan')
    page.locator('[data-action="lock-host-add"]').click()
    expect(root.locator('.locks-host code')).to_have_text(['git.home.lan'])
    expect(root).to_contain_text('из папки ушло: 0 Б')
    page.locator('#locks-home').scroll_into_view_if_needed()
    shot(page, "project-light")


def test_a_file_menu_closes_and_opens(page):  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    page.locator('[data-action="toggle-details"]').first.click()
    page.locator('[data-action="details-tab"][data-tab="files"]').click()
    row = page.locator('.file-row[data-path="README.md"]')
    row.click(button="right")
    item = page.locator('#popover [data-action="lock-file"]')
    expect(item).to_contain_text('Закрыть от ИИ')
    item.click()
    page.locator('.settings-confirm [data-confirm="yes"]').click()  # the first lock switches them on
    expect(page.locator('#lock-chips')).to_contain_text('Закрыто файлов: 1')
    expect(row.locator('.lock-mark')).to_be_visible()
    row.click(button="right")
    shot(page, "menu-light")
    page.locator('#popover [data-action="unlock-file"]').click()
    expect(row.locator('.lock-mark')).to_have_count(0)


CARDS = {
    "lock": ("Прочитать .env?", [["Файл", ".env"], ["Модель", "qwen3:30b, на твоих машинах"]], ["Один раз", "На этот чат", "Отказать"]),
    "lock_again": ("Агент снова пытается открыть .env", [["Вызов", "python -c \"print(open('.env').read())\""]], ["Остановить", "Продолжить без файла"]),
    "lock_rules": ("Изменить .aiignore?", [["Вызов", "echo >> .aiignore"]], ["Один раз", "Отказать"]),
    "lock_script": ("Запустить peek.py? Он открывает .env", [["$", "python peek.py"]], ["Отказать", "Один раз"]),
    "lock_add": ("Дописать в закрытый .env?", [["Файл", ".env"], ["Строки", "A=1\nB=2"]], ["Дописать", "Дописывать в этом чате", "Отказать"]),
    "lock_net": ("Выпустить эту команду в сеть?", [["$", "npm install"], ["Куда", "registry.npmjs.org"]], ["Один раз", "Отказать"]),
}


@pytest.mark.parametrize("kind", CARDS)
def test_the_cards(page, kind):  # noqa: F811
    title, rows, buttons = CARDS[kind]
    filled(page)
    page.evaluate("() => { window.__fixture.session.locks_read = ['.env']; }")
    page.locator('[data-action="session"]').first.click()
    page.evaluate("""([kind, title, rows]) => { const s = window.__fixture.session; s.status = 'waiting';
      const last = s.messages.at(-1);
      last.blocks.push({ type: 'notice', key: 'lockRefused', text: '', detail: '.env · cat .env' }, { type: 'notice', key: 'lockCut', text: '', detail: '.env' });
      s.question = { id: 'q-' + kind, kind, message: title, view: { title, rows, notes: ['Пояснение к карточке.'], args: 0, options: {} } };
      window.__fixture.emit(); }""", [kind, title, rows])
    card = page.locator('#question')
    expect(card.locator('.question-header')).to_have_text(title)
    expect(card.locator('.question-actions button')).to_have_text(buttons)
    assert ("question-warn" in card.get_attribute("class")) is (kind in {"lock_again", "lock_script"})
    expect(page.locator('.lock-notice')).to_have_count(2)
    expect(page.locator('#lock-chips')).to_contain_text('Только свои модели')
    shot(page, f"card-{kind}")


def test_the_card_of_added_lines_shows_every_one_and_warns_of_a_change(page):  # noqa: F811
    page.locator('[data-action="session"]').first.click()
    lines = "\n".join(f"NAME_{n}={'x' * 40}" for n in range(40))

    def card(**more):
        page.evaluate("""([lines, more]) => { const s = window.__fixture.session; s.status = 'waiting';
          s.question = { id: 'q-' + Math.random(), kind: 'lock_add', purpose: 'lock_add', message: 'Дописать?', taken: [], care: [], ...more,
            view: { title: 'Дописать?', rows: [['Файл', '.env'], ['Строки (40)', lines]], notes: [], args: 1, options: {} } };
          window.__fixture.emit(); }""", [lines, more])
        return page.locator('#question')
    question = card()
    rows = question.locator('.question-arg.whole dd')
    assert rows.evaluate("(node) => node.scrollHeight - node.clientHeight") <= 1 and "NAME_39=" in rows.inner_text()
    # A name that is there already is replaced: no word for the whole chat, and a warning's look.
    expect(card(taken=["NAME_1"]).locator('.question-actions button')).to_have_text(["Заменить", "Отказать"])
    assert "question-warn" in question.get_attribute("class")
    expect(card(care=["PATH"]).locator('.question-actions button')).to_have_text(["Дописать", "Отказать"])


def test_a_closed_file_is_sent_after_a_question(page):  # noqa: F811
    page.evaluate("""() => { window.__sent = []; window.__fixture.refuseSend = (args) => { window.__sent.push(!!args.locks_agreed);
      return args.locks_agreed ? '' : 'lockedFiles: .env, config/keys.yml'; }; }""")
    page.locator('#prompt').fill('Что в этих файлах?')
    page.locator('#send-button').click()
    box = page.locator('.settings-confirm')
    expect(box).to_contain_text('.env, config/keys.yml')
    box.locator('[data-confirm="yes"]').click()
    page.wait_for_function("window.__sent.length === 2")
    assert page.evaluate("window.__sent") == [False, True]


@pytest.mark.parametrize("theme, size", [("dark", (1440, 940)), ("light", (1000, 620)), ("dark", (1000, 620))])
def test_how_it_looks(page, theme, size):  # noqa: F811
    page.set_viewport_size({"width": size[0], "height": size[1]})
    filled(page, home=True)
    page.evaluate("(theme) => { document.documentElement.dataset.theme = theme; }", theme)
    page.locator('[data-action="session"]').first.click()
    shot(page, f"chat-{theme}-{size[0]}")
    settings(page)
    expect(page.locator('.journal tbody tr')).to_have_count(6)
    page.evaluate("(theme) => { document.documentElement.dataset.theme = theme; }", theme)
    shot(page, f"settings-{theme}-{size[0]}")
    for number, name in enumerate(("#lock-path", "#lock-host", ".journal")):
        page.locator(name).first.scroll_into_view_if_needed()
        shot(page, f"settings-{theme}-{size[0]}-{number}")
    wide = page.evaluate("() => { const m = document.querySelector('.settings-main'); return m.scrollWidth - m.clientWidth; }")
    assert wide <= 1  # nothing pushes the page sideways: a wide table scrolls by itself


@pytest.mark.parametrize("language", ["ar", "de", "bn"])
def test_other_languages(page, language):  # noqa: F811
    """Long words and right to left: no string is missing and nothing pushes the page sideways."""
    filled(page, home=True)
    page.evaluate("(language) => { window.__fixture.settings.language = language; window.__fixture.send('settings', window.__fixture.settings); }", language)
    settings(page)
    expect(page.locator('.journal tbody tr')).to_have_count(6)
    assert page.evaluate("document.documentElement.lang") == language
    assert not page.evaluate("() => [...document.querySelectorAll('#locks-root *')].some((e) => !e.children.length && /^lock[A-Z]\\w+$/.test(e.textContent.trim()))")
    shot(page, f"settings-{language}")
    page.locator('#lock-host').scroll_into_view_if_needed()
    shot(page, f"settings-{language}-1")
    assert page.evaluate("() => { const m = document.querySelector('.settings-main'); return m.scrollWidth - m.clientWidth; }") <= 1


def test_the_strict_mode_stands_with_the_locks_and_is_kept_at_once(page):  # noqa: F811
    filled(page)
    settings(page)
    strict = page.locator('#toggle-locks_strict')
    expect(strict).not_to_be_checked()
    expect(page.locator('#locks-panel .setting-toggle', has=strict)).to_contain_text('Строгие замки')
    strict.check()
    page.wait_for_function("window.__fixture.calls.some((row) => row.method === 'save_settings' && row.args.locks_strict === true)")
    strict.scroll_into_view_if_needed()
    shot(page, "strict-light")
