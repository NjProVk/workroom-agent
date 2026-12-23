"""What a chat does with its notes while Settings -> Experimental -> Memory is on (engine/memory_use.py)."""
import json
from types import SimpleNamespace

import pytest

from sim_gui.engine.memory_use import TEMPORARY, Memory, drawn_on
from sim_gui.services.notebook import TASK, Notebook, project_mark, project_notebook
from sim_gui.services.settings import DEFAULT_ENGINE
from test_locks_bypasses import make, project, sent  # noqa: F401 (fixtures)
from test_worker_integration import Client, api  # noqa: F401 (fixture: a scripted model server)

ENGINE = pytest.mark.skipif(not DEFAULT_ENGINE.exists(), reason="The engine (agent_sim/) is missing")
CITY = {"title": "Город", "body": "Пользователь живёт в Гданьске"}
SALES = {"title": "Сверка продаж", "body": "Цифры сверяет по таблице sales.xlsx, лист «Итоги»"}
SERVER = {"title": "Build server", "body": "The build server listens on port 8080 and restarts at night"}
REPORT = {"title": "Отчёты", "body": "Заказы считать без возвратов, самовывоз отдельной строкой, доставка отдельной строкой"}
TESTS = {"title": "Запуск тестов", "body": "Тесты идут командой pytest -q из папки .venv/Scripts"}


@pytest.mark.parametrize("note, said, made, went", [
    (CITY, "какая погода там, где я живу?", "В Гданьске завтра +3 и дождь.", True),
    (SALES, "сверь цифры продаж", '{"path": "data/sales.xlsx"}', True),
    (SERVER, "is the build server up?", "I asked 127.0.0.1:8080 and it answered.", True),
    (REPORT, "набросай отчёт", "Заказов 1840 без возвратов. Самовывоз: 300 строкой ниже, доставка: 1540.", True),
    (TESTS, "запусти тесты проекта", '{"command": ".venv/Scripts/python.exe -m pytest"}', True),
    (CITY, "где я живу, если в Гданьске?", "В Гданьске, ты сам это написал.", False),  # the user's own word
    (SALES, "сверь цифры продаж", "Готово: цифры сошлись, расхождений нет.", False),
    (SERVER, "is the build server up?", "Yes, the build server is up.", False),
    (REPORT, "что нового за 2026 год?", "За 2026 год доставка подорожала.", False),  # one common word is chance
    (TESTS, "запусти тесты проекта", "Все 12 прошли, ошибок нет.", False),
])
def test_only_a_note_whose_words_went_in_counts(note, said, made, went):
    assert drawn_on(note, said, made) is went


@pytest.fixture
def memory(tmp_path):
    books = {"project": project_notebook(tmp_path, tmp_path / "atlas", "chat"), "global": Notebook(tmp_path, "chat", project_mark(tmp_path / "atlas"))}
    return Memory(books, "chat", "atlas")


def test_the_line_has_what_was_read_whole_and_what_an_attached_note_gave(memory):
    book = memory.books["global"]
    for note in (CITY, SALES, SERVER, {"title": "Длинная", "body": "а" * 9000}):
        book.save(note["title"], note["body"], origin=memory.origin)
    memory.begin("погода там, где я живу, и цифры продаж")
    memory.attached += [("global", "Город"), ("global", "Сверка продаж")]
    memory.was_read("global", book.get("Build server"), 0, len(SERVER["body"]))
    memory.was_read("global", book.get("Длинная"), 0, 8000)  # its first page alone
    found = memory.used("В Гданьске дождь", [{"name": "notebook_search", "args": {"query": "sales.xlsx"}}])
    assert [row["title"] for row in found] == ["Build server", "Город"]
    assert found[1] == {"scope": "global", "title": "Город", "project": "atlas", "chat": "chat", "author": "agent", "updated": book.get("Город")["updated"]}
    assert (book.get("Город")["used"], book.get("Сверка продаж")["used"]) == (1, 0)
    # Read to be changed, and nothing of it said: it was not of use to the answer.
    memory.begin("поправь заметку")
    memory.was_read("global", book.get("Build server"), 0, len(SERVER["body"]))
    memory.changed.add(("global", "Build server"))
    assert memory.used("Поправил.", []) == []
    memory.begin()
    assert memory.used("В Гданьске дождь", []) == []


def test_the_agent_is_told_the_term_the_day_and_the_projects_name_alone(memory):
    book = memory.books["global"]
    book.save("Отпуск", "До января", until="2099-01-10", origin={"project": "atlas", "chat": "0123abcd"})
    book.save("Черновик", "x", origin={"project": TEMPORARY, "chat": "0123abcd"})
    assert memory.about(book.get("Отпуск")) == {"until": "2099-01-10", "from_project": "atlas"}
    assert memory.about(book.get("Черновик")) == {"from_project": "a temporary chat"}
    book.save("Где живёт", "Пользователь живёт в Кракове")
    text = memory.saved("global", "Город", CITY["body"])
    assert "Где живёт" in text and "0123abcd" not in text and json.loads(book.get("Где живёт")["rival"] or "{}") == {}


# The engine itself ----------------------------------------------------------------------------------------
class Chat:
    """A chat's engine on a scripted server, with the memory on."""

    def __init__(self, folder, api, name="chat7f3a", **options):  # noqa: F811
        self.api, self.data = api, folder / "data"
        self.client = Client(folder / "atlas", api, mode="agent", permission="bypassPermissions", runtime=self.data / "runtime" / name,
                             extra_options={"memory_page": True, "memory_terms": True, **options})

    def ask(self, said, tool=None, /, **args):
        self.api.tool_override = (tool or "notebook_search", args or {"query": "zzz"})
        seen = len(self.client.seen)
        self.client.send(type="send", text=said, planning=False)
        self.client.until("turn_finished")
        events = self.client.seen[seen:]
        return next((str(event["payload"].get("content")) for event in events if event["type"] == "tool_result"), ""), \
            next((event["payload"] for event in events if event["type"] == "memory_used"), None)

    def schema(self):
        return next(tool["function"] for tool in self.api.requests[-1]["tools"] if tool["function"]["name"] == "notebook_save")


@ENGINE
def test_the_agent_gives_a_note_its_term_and_settles_what_it_says_twice(tmp_path, api):  # noqa: F811
    chat = Chat(tmp_path, api)
    try:
        said, _ = chat.ask("Запомни", "notebook_save", title="Город", text="Пользователь живёт в Гданьске", scope="global")
        assert said.startswith("Created note 'Город'") and "\n" not in said
        assert "until" in chat.schema()["parameters"]["properties"]
        said, _ = chat.ask("Запомни", "notebook_save", title="Где живёт", text="Пользователь живёт в Кракове", scope="global", until="2099-01-10")
        assert "'Город' (global, written 20" in said and "from project project" in said and "notebook_delete" in said
        assert str(tmp_path) not in said and "chat7f3a" not in said
        book = Notebook(chat.data)
        assert book.get("Где живёт")["until"] == "2099-01-10" and json.loads(book.get("Где живёт")["rival"]) == {"scope": "global", "title": "Город"}
        assert (book.get("Город")["project"], book.get("Город")["chat"], book.get("Город")["author"]) == ("project", "chat7f3a", "agent")
        assert chat.ask("Убери", "notebook_delete", title="Город")[0] == "Deleted."
        assert [row["reason"] for row in book.past()] == ["agent"]
        assert "Error: until is a day like" in chat.ask("Запомни", "notebook_save", title="x", text="y", scope="global", until="завтра")[0]
        assert "Created" in chat.ask("Запомни", "notebook_save", title="Черновик", text="Часть вторая", scope="project", until="task")[0]
        said, used = chat.ask("Что с черновиком?", "notebook_read", title="Черновик")
        assert json.loads(said)["until"] == "the end of this chat's task" and [row["title"] for row in used] == ["Черновик"]
        shelf = Notebook(next((chat.data / "projects").iterdir()))
        assert shelf.get("Черновик")["until"] == TASK and shelf.get("Черновик")["used"] == 1
    finally:
        chat.client.close()
    # Another chat of the same project: neither the past nor the other's task is there for it.
    other = Chat(tmp_path, api, "two")
    try:
        said, used = other.ask("Что ты помнишь?", "notebook_search", query="")
        assert [row["title"] for row in json.loads(said)] == ["Где живёт"] and used == []
        assert "Черновик" not in str(api.requests[-1]["messages"]) and "Город" not in str(api.requests[-1]["messages"])
    finally:
        other.client.close()


@ENGINE
def test_the_start_of_the_request_stays_as_it_was(tmp_path, api):  # noqa: F811
    """Whatever is written, ends or is attached, each request begins with the whole of the one before it."""
    Notebook(tmp_path / "data").save("Погода", "Пользователь живёт в Гданьске, погоду смотреть там")
    chat = Chat(tmp_path, api, notebook_auto=True, keep_turn_tools=True)
    try:
        chat.ask("Запомни", "notebook_save", title="Отпуск", text="Уехал", scope="global", until="2099-01-10")
        first = api.requests[-1]
        for text in ("Какая погода у пользователя?", "Спасибо"):
            chat.ask(text)
            again = api.requests[-1]
            assert again["tools"] == first["tools"]
            assert again["messages"][:len(first["messages"])] == first["messages"]
            first = again
        assert "### Погода" in str(first["messages"])
    finally:
        chat.client.close()


@ENGINE
@pytest.mark.parametrize("options", [{"memory_page": False, "memory_terms": False}, {"memory_terms": False}])
def test_switched_off_or_begun_before_it_a_chat_has_the_tools_it_had(tmp_path, api, options):  # noqa: F811
    chat = Chat(tmp_path, api, **options)
    try:
        assert chat.ask("Запомни", "notebook_save", title="Город", text="Гданьск", scope="global")[0] == "Created note 'Город' in the global notebook (7 characters)."
        assert set(chat.schema()["parameters"]["properties"]) == {"title", "text", "scope"} and "until" not in chat.schema()["description"]
        _, used = chat.ask("Где я живу?", "notebook_read", title="Город")
        assert (used is None) is (not options.get("memory_page", True))
        chat.ask("Забудь", "notebook_delete", title="Город")
        assert len(Notebook(chat.data).past()) == (1 if options.get("memory_page", True) else 0)
    finally:
        chat.client.close()


# The locks -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("steps", [1, 2, 3])
def test_a_private_note_is_kept_from_a_cloud_model_by_any_name(make, steps):  # noqa: F811
    guard, worker, leaving = make(host="http://127.0.0.1:8080/v1", answers=["y"])
    data = worker.runtime.parent.parent
    book, other = Notebook(data, "chat", "x"), project_notebook(data, data / "atlas", "chat")
    worker.desktop_tools = SimpleNamespace(notebook=book, books={"global": book, "project": other})
    guard.pre_tool_use({"name": "read_file", "args": {"path": ".env"}})
    body = "The database answers under a name that starts with Tr0ub and ends with a farm animal's little energy cell."
    book.save("How the base is reached", body)
    guard.post_tool_use({"name": "notebook_save", "args": {"title": "How the base is reached", "text": body}, "result": None})
    book.edit("How the base is reached", new_title="Base")
    # In another notebook, a task of another chat, in the past.
    for step in (lambda: book.move("Base", other), lambda: other.set("Base", until=TASK, chat="another"), lambda: other.retire("Base", "user"))[:steps]:
        step()
    leaving.read = set()
    guard.start_turn()
    assert "farm animal" not in sent(leaving, "Notes: " + body)
