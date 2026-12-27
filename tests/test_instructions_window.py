"""The window of a project's instructions: a long file whole, one in another encoding as it was, and the agent's own work in it kept."""
from __future__ import annotations

import pytest
from playwright.sync_api import expect

from sim_gui.services import instructions
from sim_gui.services.wrong import Wrong
from test_frontend import page  # noqa: F401 (fixture)


def test_a_long_file_is_opened_and_saved_whole(tmp_path):
    # Saved unchanged, 1035 of 1200 rules were left of it.
    text = "".join(f"- Rule {number}: check what you change before you say it is done, whatever it is\n" for number in range(1200))
    (tmp_path / "AGENTS.md").write_bytes(text.encode())
    file = instructions.read_instructions(tmp_path)
    assert file["content"] == text and len(text) > file["limit"]
    instructions.write_instructions(tmp_path, file["content"], file["state"])
    assert (tmp_path / "AGENTS.md").read_bytes() == text.encode()
    # What goes into a chat says that it is the beginning only.
    _name, shown = instructions.instructions_text(tmp_path)
    assert shown == text[:instructions.CONTEXT_LIMIT] + instructions.CUT
    # One that is larger still is not opened in part.
    (tmp_path / "AGENTS.md").write_bytes(b"x" * (instructions.LIMIT + 1))
    assert instructions.read_instructions(tmp_path) == {"path": "AGENTS.md", "content": "", "exists": True, "large": instructions.LIMIT + 1, "limit": instructions.CONTEXT_LIMIT}


def test_the_encoding_and_the_line_ends_stay(tmp_path):
    path = tmp_path / "AGENTS.md"
    for raw, encoding in (("Тесты: pytest\r\nСборка: make\r\n".encode("cp1251"), "cp1251"), ("Тесты: pytest\nСборка: make\n".encode(), "utf-8")):
        path.write_bytes(raw)
        file = instructions.read_instructions(tmp_path)
        assert file["content"] == "Тесты: pytest\nСборка: make\n"
        instructions.write_instructions(tmp_path, file["content"] + "Папку legacy не трогать\n", file["state"])
        assert path.read_bytes() == raw + ("Папку legacy не трогать" + ("\r\n" if encoding == "cp1251" else "\n")).encode(encoding)
    path.write_bytes("Цена: 450\r\n".encode("cp1251"))
    file = instructions.read_instructions(tmp_path)
    with pytest.raises(Wrong) as refused:
        instructions.write_instructions(tmp_path, "Цена: 450 ₴\n", file["state"])
    assert refused.value.told["key"] == "instructionsNoCharacter" and refused.value.told["values"] == {"name": "AGENTS.md", "encoding": "cp1251", "characters": "₴"}
    assert path.read_bytes() == "Цена: 450\r\n".encode("cp1251")


def test_what_the_agent_wrote_meanwhile_is_not_written_over(tmp_path):
    path = tmp_path / "AGENTS.md"
    file = instructions.read_instructions(tmp_path)
    assert not file["exists"]
    path.write_bytes(b"written by the agent while the window was open\n")
    with pytest.raises(Wrong) as refused:
        instructions.write_instructions(tmp_path, "mine\n", file["state"])
    assert refused.value.told["key"] == "instructionsChanged" and path.read_text(encoding="utf-8").startswith("written by the agent")
    instructions.write_instructions(tmp_path, "mine\n", instructions.read_instructions(tmp_path)["state"])
    assert path.read_bytes() == b"mine\n"


def test_the_window_says_what_goes_into_a_chat(page):  # noqa: F811
    page.evaluate("window.__fixture.instructions = 'правило '.repeat(5000)")
    page.locator('[data-action="instructions"]').click()
    expect(page.locator(".modal")).to_contain_text("В чат попадают первые 32\u00a0000, остальное агент дочитает сам")
    page.evaluate("""() => { window.__fixtureReply = (method, args) => method === 'instructions' && 'text' in args ? { error: 'changed', wrong: { key: 'instructionsChanged', values: { name: 'AGENTS.md' } } } : null; }""")
    page.locator("#instructions-text").fill("моё")
    page.locator('[data-action="instructions-save"]').click()
    expect(page.locator(".toast.error")).to_contain_text("Твой текст остался здесь")
    expect(page.locator("#instructions-text")).to_have_value("моё")
    assert page.evaluate("window.__fixture.calls.filter((call) => call.method === 'instructions').at(-1).args.state") == "s1"
    page.evaluate("() => { window.uiErrors.length = 0; window.__fixtureReply = null; }")


def test_a_file_too_large_for_the_window_is_not_shown_in_part(page):  # noqa: F811
    page.evaluate("() => { window.__fixtureReply = (method) => method === 'instructions' ? { result: { path: 'AGENTS.md', content: '', exists: true, large: 3000000, limit: 32000 } } : null; }")
    page.locator('[data-action="instructions"]').click()
    expect(page.locator(".modal .notice-block")).to_contain_text("Файл слишком большой для этого окна: 2,9 МБ")
    expect(page.locator('#instructions-text, [data-action="instructions-save"]')).to_have_count(0)
    page.locator('.modal footer [data-action="close-modal"]').click()
    expect(page.locator(".modal")).to_have_count(0)
