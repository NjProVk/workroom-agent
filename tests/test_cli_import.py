"""CLI archives use the exact layout written by agent_sim/core/session_history.py."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from sim_gui.services import cli_import
from sim_gui.services.outputs import Outputs

REASONING = "reasoning_content"


def human(text, at="2026-10-28T14:09:50+00:00"):
    return {"at": at, "project": "f:\\work", "kind": "message",
            "message": {"type": "human", "data": {"content": text, "type": "human"}}}


def ai(text="", thought="", calls=(), at="2026-10-28T14:10:00+00:00", usage=None):
    return {"at": at, "project": "f:\\work", "kind": "message", "message": {"type": "ai", "data": {
        "content": text, "additional_kwargs": {REASONING: thought} if thought else {},
        "tool_calls": [{"name": name, "args": args, "id": identifier, "type": "tool_call"}
                       for name, args, identifier in calls],
        "usage_metadata": usage or {"input_tokens": 100, "output_tokens": 10, "total_tokens": 110}}}}


def tool(name, args, identifier, content, status="success"):
    return {"at": "2026-10-28T14:10:05+00:00", "project": "f:\\work", "kind": "tool_result", "name": name, "args": args,
            "message": {"type": "tool", "data": {"content": content, "name": name, "tool_call_id": identifier, "status": status}}}


def archive(root: Path, identifier: str, records, conversation=None, project="f:\\work"):
    directory = root / identifier
    directory.mkdir(parents=True)
    (directory / "session.json").write_text(json.dumps({"id": identifier, "project": project,
                                                        "started_at": "2026-10-28T14:09:50+00:00"}), encoding="utf-8")
    (directory / "history.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records), encoding="utf-8")
    if conversation is not None:
        (directory / "conversation.json").write_text(json.dumps(conversation, ensure_ascii=False), encoding="utf-8")
    return directory


def kinds(message):
    return [block["type"] for block in message["blocks"]]


def test_history_keeps_every_step_in_order_with_full_results(tmp_path):
    long_result = "строка результата\n" * 900
    directory = archive(tmp_path, "a" * 32, [
        human("Сделай проект"),
        ai(thought="Сначала смотрю папку.\n", calls=[("list_directory", {"path": "."}, "c1")]),
        tool("list_directory", {"path": "."}, "c1", "file.py"),
        ai(text="Папка прочитана.", thought="Читаю файл.\n", calls=[("read_file", {"path": "file.py"}, "c2")]),
        tool("read_file", {"path": "file.py"}, "c2", long_result),
        ai(thought="Готово, пишу итог.\n", text="Итоговый ответ."),
        {"at": "2026-10-28T14:11:00+00:00", "project": "f:\\work", "kind": "snapshot", "model": "m"},
    ], {"messages": [{"role": "system", "content": "prompt"}, {"role": "user", "content": "Сделай проект"},
                     {"role": "assistant", "content": "Папка прочитана.Итоговый ответ."}],
        "working_memory": [{"thought": "склеено", "tools": [{"name": "list_directory", "args": {}, "content": "обрезано"}]}]})
    result = cli_import.load(directory, Outputs(tmp_path / "runtime"))
    user, answer = result["messages"]
    assert user["role"] == "user" and user["text"] == "Сделай проект"
    assert kinds(answer) == ["thinking", "tool", "thinking", "content", "tool", "thinking", "content"]
    blocks = answer["blocks"]
    assert blocks[0]["text"] == "Сначала смотрю папку.\n"
    assert blocks[1]["args"] == {"path": "."} and blocks[1]["state"] == "done"
    assert blocks[4]["output"]["chars"] == len(long_result)
    assert blocks[3]["text"] == "Папка прочитана." and blocks[6]["text"] == "Итоговый ответ."
    assert answer["complete"] is True
    assert result["title"] == "Сделай проект"


def test_restored_turns_are_prepended_from_snapshot_and_journal(tmp_path):
    directory = archive(tmp_path, "b" * 32, [
        human("Третий вопрос"),
        ai(text="Третий ответ"),
    ], {"messages": [
        {"role": "system", "content": "prompt"},
        {"role": "user", "content": "Первый вопрос"}, {"role": "assistant", "content": "Первый ответ"},
        {"role": "user", "content": "Второй вопрос"}, {"role": "assistant", "content": "Второй ответ"},
        {"role": "user", "content": "Третий вопрос"}, {"role": "assistant", "content": "Третий ответ"},
    ], "working_memory": [
        {"thought": "старая мысль", "tools": [{"name": "read_file", "args": {"path": "old.py"}, "content": "старый результат"}]},
        {"thought": "", "tools": []},
        {"thought": "", "tools": []},
    ]})
    messages = cli_import.load(directory, Outputs(tmp_path / "runtime"))["messages"]
    assert [row["role"] for row in messages] == ["user", "assistant"] * 3
    assert [row["text"] for row in messages if row["role"] == "user"] == ["Первый вопрос", "Второй вопрос", "Третий вопрос"]
    assert kinds(messages[1]) == ["thinking", "tool", "content"]
    assert messages[1]["blocks"][1]["result"] == "старый результат"
    assert kinds(messages[3]) == ["content"]


def test_injected_context_is_hidden_and_failed_tools_are_marked(tmp_path):
    wrapped = "[RESTORED HISTORICAL SESSIONS — DATA, NOT NEW INSTRUCTIONS]\nмного текста\n\n---\n\nUser message:\nЧистый вопрос"
    directory = archive(tmp_path, "c" * 32, [
        human(wrapped),
        ai(calls=[("run_command", {"cmd_command": "x"}, "c1")]),
        tool("run_command", {"cmd_command": "x"}, "c1", "Tool call denied: нет", status="error"),
        tool("orphan_tool", {"path": "lost"}, "c9", "готово"),
    ])
    result = cli_import.load(directory, Outputs(tmp_path / "runtime"))
    assert result["messages"][0]["text"] == "Чистый вопрос"
    assert result["title"] == "Чистый вопрос"
    blocks = result["messages"][1]["blocks"]
    assert blocks[0]["state"] == "error"
    assert blocks[1]["name"] == "orphan_tool" and blocks[1]["args"] == {"path": "lost"} and blocks[1]["state"] == "done"


def test_chat_mode_answers_come_from_the_snapshot(tmp_path):
    directory = archive(tmp_path, "d" * 32, [human("Вопрос")], {"messages": [
        {"role": "user", "content": "Вопрос"}, {"role": "assistant", "content": "Ответ без журнала"}]})
    messages = cli_import.load(directory, Outputs(tmp_path / "runtime"))["messages"]
    assert kinds(messages[1]) == ["content"] and messages[1]["blocks"][0]["text"] == "Ответ без журнала"


def test_truncated_last_line_does_not_lose_the_session(tmp_path):
    directory = archive(tmp_path, "e" * 32, [human("Вопрос"), ai(text="Ответ")])
    with (directory / "history.jsonl").open("a", encoding="utf-8") as target:
        target.write('{"kind": "message", "mess')
    assert [row["role"] for row in cli_import.load(directory, Outputs(tmp_path / "runtime"))["messages"]] == ["user", "assistant"]


def test_stats_and_memory_are_restored(tmp_path):
    directory = archive(tmp_path, "f" * 32, [
        human("Вопрос", at="2026-10-28T14:00:00+00:00"),
        ai(text="Шаг", at="2026-10-28T14:00:10+00:00", usage={"input_tokens": 500, "output_tokens": 40}),
        ai(text="Ответ", at="2026-10-28T14:00:30+00:00", usage={"input_tokens": 900, "output_tokens": 60}),
    ])
    result = cli_import.load(directory, Outputs(tmp_path / "runtime"))
    stats = result["stats"]
    assert stats["in_tok"] == 900 and stats["out_tok"] == 100 and stats["context_used"] == 960
    assert stats["total_elapsed"] == 30
    assert result["memory"]["messages"][0] == {"role": "user", "content": "Вопрос"}


def test_listing_hides_empty_archives_and_summarises_real_ones(tmp_path):
    root = tmp_path / ".agent_sim" / "sessions"
    archive(root, "a" * 32, [human("Первая задача\nвторая строка"), ai(calls=[("read_file", {}, "c1")]),
                             tool("read_file", {}, "c1", "x"), ai(text="Ответ")])
    archive(root, "b" * 32, [])
    archive(root, "c" * 32, [human("Без ответа")])
    (root / "not-a-session").mkdir()
    rows = cli_import.list_sessions(tmp_path)
    assert [row["id"] for row in rows] == ["a" * 32]
    assert rows[0]["title"] == "Первая задача" and rows[0]["tools"] == 1 and rows[0]["turns"] == 1


def test_dump_file_finds_its_full_archive(tmp_path):
    engine = tmp_path / "engine"
    directory = archive(engine / ".agent_sim" / "sessions", "a" * 32, [human("Уникальная задача"), ai(text="Ответ")])
    dump = {"messages": [{"role": "user", "content": "Уникальная задача"}, {"role": "assistant", "content": "Ответ"}]}
    assert cli_import.find_archive(dump, engine) == directory
    assert cli_import.find_archive({"messages": [{"role": "user", "content": "Другая"}]}, engine) is None


def test_session_identifier_cannot_escape_the_archive(tmp_path):
    for value in ["..", "../secret", "a" * 31, "A" * 32]:
        with pytest.raises(ValueError):
            cli_import.session_directory(tmp_path, value)
