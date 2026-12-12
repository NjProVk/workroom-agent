"""What the agent adds at an answer's end for the user: a suggested next message and a choice.
Taken out of the answer, kept on it; marks inside code stay as written."""
from __future__ import annotations

from sim_gui.services import answer_extras
from sim_gui.services.store import apply_event
from test_qt_bridge import bridge_with_chat


def test_the_marks_are_taken_out_and_kept_apart():
    text = ("Готово, тесты добавлены.\n\n<choices><question>Что дальше?</question><option>Запустить тесты</option>"
            "<option>Оставить как есть</option></choices>\n<suggest>Запусти   тесты</suggest>")
    clean, suggestion, choices = answer_extras.take(text)
    assert clean == "Готово, тесты добавлены."
    assert suggestion == "Запусти тесты"
    assert choices == {"question": "Что дальше?", "options": ["Запустить тесты", "Оставить как есть"]}
    # In code a mark is an example, not a mark: left as written.
    code = "Пример:\n```\n<suggest>не трогать</suggest>\n```"
    assert answer_extras.take(code) == (code, "", None)
    # One option is not a choice; more than four are cut to four; the last block counts.
    assert answer_extras.take("<choices><option>Одно</option></choices>")[2] is None
    many = "<choices>" + "".join(f"<option>{n}</option>" for n in range(6)) + "</choices>"
    assert answer_extras.take(many)[2]["options"] == ["0", "1", "2", "3"]
    assert answer_extras.take("<suggest>первое</suggest> и <suggest>второе</suggest>")[1] == "второе"


def test_a_finished_answer_keeps_its_suggestion_and_choice(tmp_path):
    app, bridge, session = bridge_with_chat(tmp_path)
    try:
        apply_event(session, {"type": "content", "payload": "Сделал отчёт.\n<suggest>Покажи отчёт</suggest>\n"
                                                            "<choices><option>Таблицей</option><option>Текстом</option></choices>"})
        bridge.receive(session["id"], {"type": "turn_finished"})
        answer = session["messages"][-1]
        assert answer["blocks"][0]["text"] == "Сделал отчёт."
        assert answer["suggestion"] == "Покажи отчёт" and answer["choices"]["options"] == ["Таблицей", "Текстом"]
    finally:
        bridge.close()


def test_the_agent_is_told_how_to_write_each_mark():
    assert "<suggest>" in answer_extras.SUGGEST_NOTE and "<choices>" in answer_extras.CHOICES_NOTE
    assert "<option>" in answer_extras.CHOICES_NOTE and "user's language" in answer_extras.SUGGEST_NOTE
