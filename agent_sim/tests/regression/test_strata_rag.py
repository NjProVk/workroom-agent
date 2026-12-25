"""Offline regression coverage; never opens the user's configured RAG database.

pytest --confcutdir=tests/regression tests/regression -q
The older tests/conftest.py imports a removed MCPToolWrapper; it is unrelated here.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parent))

from agent_sim.core import config


@pytest.fixture
def settings(monkeypatch):
    value = config.Settings(api_provider="strata", ollama_host="http://localhost:8080",
                            api_key="test-key", reasoning_effort="low")
    monkeypatch.setattr(config, "get_settings", lambda: value)
    monkeypatch.setattr("agent_sim.rag.manager.get_settings", lambda: value)
    monkeypatch.setattr("agent_sim.core.get_settings", lambda: value)
    return value


def test_strata_profile_and_separate_embeddings(settings):
    assert config.get_api_provider() == "strata"
    assert config.llm_base_url() == "http://localhost:8080/v1"
    assert config.llm_api_key() == "test-key"
    assert config.build_chat_extra_body(True) == {"reasoning_effort": "low"}
    assert config.build_chat_extra_body(False) == {"reasoning_effort": "none"}
    assert config.embedding_base_url() == "http://localhost:11434"
    settings.embed_host = "http://embedding-host:11434/"
    assert config.embedding_base_url() == "http://embedding-host:11434"


@pytest.mark.parametrize("provider,host", [("llamacpp", "http://localhost:8080/v1"),
                                         ("auto", "http://localhost:8080/v1")])
def test_llama_profile_stays_compatible(settings, provider, host):
    settings.api_provider, settings.ollama_host = provider, host
    assert config.build_chat_extra_body(True)["reasoning"] is True
    assert config.build_chat_extra_body(False)["chat_template_kwargs"]["enable_thinking"] is False
    assert config.llm_api_key() == "sk-no-key-required"


def test_openrouter_profile_stays_compatible(settings):
    settings.api_provider = "auto"
    settings.ollama_host = "https://openrouter.ai/api/v1"
    body = config.build_chat_extra_body(True, session_id="session-test")
    # The depth chosen in Settings ("low" here); it used to be "high" whatever was chosen.
    assert body["reasoning"] == {"effort": "low"}
    assert body["prompt_cache_key"] == "session-test"
    assert config.llm_api_key() == "test-key"


def test_environment_overrides_ini(monkeypatch, tmp_path):
    ini = tmp_path / "config.ini"
    ini.write_text("[agent_sim]\napi_provider=llamacpp\napi_key=key%literal\n", encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_PATHS", [ini])
    monkeypatch.setenv("AGENT_SIM_API_PROVIDER", "strata")
    config.get_settings.cache_clear()
    try:
        assert config.get_settings().api_provider == "strata"
        assert config.get_settings().api_key == "key%literal"
    finally:
        config.get_settings.cache_clear()


def test_lazy_discovery_and_rag_construction():
    code = """
import sys
from agent_sim.models import list_models
from agent_sim.rag import RAGManager
assert 'agent' in list_models()
assert 'orchestrator' in list_models()
RAGManager()
assert not any(x in sys.modules for x in ('chromadb', 'torch', 'transformers', 'langchain_ollama'))
assert 'agent_sim.models.agent.run' not in sys.modules
"""
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT.parent,
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr


def test_all_modes_use_selected_provider_and_chat_loop_starts(settings, monkeypatch):
    from agent_sim.models import get_model, list_models
    from agent_sim.core.model_info import ModelInfo
    from agent_sim.core.memory import ChatMemory

    info = ModelInfo(model_id="strata", display_name="strata", n_ctx=262144)
    instances = {}
    for name in list_models():
        cls = get_model(name)
        with patch("agent_sim.core.model_info.fetch_model_info", return_value=info), \
             patch("agent_sim.models.orchestrator.run.fetch_model_info", return_value=info):
            kwargs = {"use_skills": False} if name in ("agent", "orchestrator") else {}
            instances[name] = cls(model="strata", use_think=True, **kwargs)
        llms = ([instances[name]._enhancer._llm, instances[name]._planner._agent_llm,
                 instances[name]._planner._json_llm, instances[name]._developer._llm,
                 instances[name]._reviewer._llm] if name == "orchestrator" else [instances[name]._llm])
        for llm in llms:
            assert llm.extra_body == {"reasoning_effort": "low"}
            assert str(llm.openai_api_base) == "http://localhost:8080/v1"

    class Session:
        async def prompt_async(self, *args, **kwargs):
            return "/exit"

    from agent_sim import main
    monkeypatch.setattr("agent_sim.ui.session.build_idle_session", lambda **kwargs: Session())
    monkeypatch.setattr(main, "fetch_model_info", lambda **kwargs: info)
    _, control = asyncio.run(main.run_loop("agent", False, mode=instances["agent"], use_skills=False))
    assert control.model_name == "strata"
    assert ChatMemory.get_history_placeholder().variable_name == "chat_history"


def test_strata_stream_preserves_thinking_tool_calls_and_followup(settings):
    import httpx
    from agent_sim.core.chat_client import ChatOpenAI
    from agent_sim.core.llm_stream import extract_reasoning_delta
    from langchain_core.messages import HumanMessage, ToolMessage

    requests = []

    def handle(request):
        payload = json.loads(request.content)
        requests.append(payload)
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-key"
        if len(requests) == 1:
            deltas = [
                {"role": "assistant", "content": "", "reasoning_content": "Need "},
                {"reasoning_content": "context."},
                {"tool_calls": [{"index": 0, "id": "call_test", "type": "function",
                                 "function": {"name": "lookup", "arguments": '{"query":'}}]},
                {"tool_calls": [{"index": 0, "function": {"arguments": '"config"}'}}]},
            ]
            finish = "tool_calls"
        else:
            assistant = payload["messages"][1]
            assert assistant["reasoning_content"] == "Need context."
            assert assistant["tool_calls"][0]["function"]["name"] == "lookup"
            assert payload["messages"][2]["tool_call_id"] == "call_test"
            deltas, finish = [{"role": "assistant", "content": "Found it."}], "stop"
        events = [{"id": "chat-test", "object": "chat.completion.chunk", "model": "strata",
                   "choices": [{"index": 0, "delta": delta, "finish_reason": None}]} for delta in deltas]
        events.append({"id": "chat-test", "object": "chat.completion.chunk", "model": "strata",
                       "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]})
        events.append({"id": "chat-test", "object": "chat.completion.chunk", "model": "strata",
                       "choices": [], "usage": {"prompt_tokens": 20, "completion_tokens": 8, "total_tokens": 28}})
        content = "".join("data: " + json.dumps(event) + "\n\n" for event in events) + "data: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=content)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            llm = ChatOpenAI(model="strata", base_url=config.llm_base_url(), api_key=config.llm_api_key(),
                             extra_body=config.build_chat_extra_body(True), stream_usage=True,
                             http_async_client=client)
            bound = llm.bind_tools([{"type": "function", "function": {"name": "lookup",
                                  "description": "lookup", "parameters": {"type": "object", "properties": {"query": {"type": "string"}}}}}])
            messages = [HumanMessage(content="Find config")]
            chunks = [chunk async for chunk in bound.astream(messages)]
            assert "".join(extract_reasoning_delta(c) for c in chunks) == "Need context."
            combined = chunks[0]
            for chunk in chunks[1:]:
                combined += chunk
            assert combined.tool_calls[0]["args"] == {"query": "config"}
            assert combined.usage_metadata["input_tokens"] == 20
            followup = messages + [combined, ToolMessage(content="config.ini", tool_call_id="call_test")]
            answer = [chunk async for chunk in bound.astream(followup)]
            assert "".join(c.content for c in answer) == "Found it."

    asyncio.run(run())
    assert requests[0]["reasoning_effort"] == "low"
    assert "chat_template_kwargs" not in requests[0]


def test_non_stream_reasoning_and_anthropic_block_parsing(settings):
    from agent_sim.core.chat_client import ChatOpenAI
    from agent_sim.core.llm_stream import extract_reasoning_delta
    from types import SimpleNamespace

    llm = ChatOpenAI(model="strata", api_key="test", base_url="http://localhost:8080/v1")
    result = llm._create_chat_result({"choices": [{"message": {"role": "assistant", "content": "answer",
                    "reasoning_content": "reason"}, "finish_reason": "stop"}]})
    assert extract_reasoning_delta(result.generations[0].message) == "reason"
    assert extract_reasoning_delta(SimpleNamespace(content=[{"type": "thinking", "thinking": "block"}])) == "block"


class Embeddings:
    fail = False

    def embed_query(self, text):
        if self.fail:
            raise RuntimeError("embedding server unavailable")
        return [(n + 1) / 256 for n in hashlib.sha256(text.encode()).digest()[:8]]

    def embed_documents(self, texts):
        return [self.embed_query(text) for text in texts]


@pytest.fixture
def manager(tmp_path):
    from agent_sim.rag import RAGManager

    return RAGManager(persist_path=tmp_path / "chroma", embeddings=Embeddings(),
                      chunk_size=120, chunk_overlap=20)


def test_document_crud_and_reopen(manager):
    text = "# Пример\n\n" + "Document content, spaces and paragraphs.\n\n" * 12
    added = manager.add_text(text, "guide.md", "Guide")
    assert added["chunk_count"] > 1
    assert manager.get_document(added["doc_id"])["text"] == text
    assert manager.list_documents()[0]["title"] == "Guide"
    updated = manager.update_text(added["doc_id"], "New text", filename="new.md")
    assert updated["doc_id"] == added["doc_id"]
    assert manager._chunks.count() == updated["chunk_count"] == 1
    from agent_sim.rag import RAGManager

    reopened = RAGManager(persist_path=manager._path)
    assert reopened.get_document(added["doc_id"])["text"] == "New text"
    assert reopened._embedding_instance is None
    assert reopened.delete(added["doc_id"]) == 1
    assert reopened.list_documents() == []
    assert reopened._embedding_instance is None


def test_reingest_updates_instead_of_duplicating(manager, tmp_path):
    path = tmp_path / "doc.md"
    path.write_text("first revision", encoding="utf-8")
    first = manager.ingest(str(path))
    path.write_text("second revision", encoding="utf-8")
    second = manager.ingest(str(path))
    assert first["doc_id"] == second["doc_id"]
    assert len(manager.list_documents()) == 1
    assert manager.get_document(first["doc_id"])["text"] == "second revision"


@pytest.mark.parametrize("text,encoding", [
    ("privet: привет мир!!\r\n", "cp1251"),  # an even number of bytes: once read as UTF-16
    ("Список дел: купить хлеб, позвонить маме.\r\n", "cp1251"),
    ("Café menu, naïve résumé!\r\n", "cp1252"),
    ("Größe und Übung für Bären", "cp1252"),
    ("café", "cp1252"),  # once read as Windows-1251: "cafй"
    ("Notes with a byte-order mark", "utf-16"),
    ("Notes saved as UTF-16 without one", "utf-16-le"),
    ("Заметки в UTF-8", "utf-8"),
    ("Заметки в UTF-8 с BOM", "utf-8-sig"),
])
def test_rag_reads_legacy_and_utf16_files_as_their_own_text(tmp_path, text, encoding):
    from agent_sim.rag.loaders import read_text

    path = tmp_path / "notes.txt"
    path.write_bytes(text.encode(encoding))
    assert read_text(path) == text


def test_rag_import_skips_files_over_the_size_limit(manager, tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_SIM_RAG_MAX_FILE_MB", "0.001")  # about a kilobyte
    dump = tmp_path / "dump.json"
    dump.write_text("x" * 5000, encoding="utf-8")
    with pytest.raises(ValueError, match="too large to index"):
        manager.ingest(str(dump))
    note = tmp_path / "note.md"
    note.write_text("small note", encoding="utf-8")
    assert manager.ingest(str(note))["chunk_count"] == 1
    monkeypatch.setenv("AGENT_SIM_RAG_MAX_FILE_MB", "0")  # no limit
    assert manager.ingest(str(dump))["chunk_count"] >= 1


def test_rag_finds_documents_by_metadata_without_reading_every_chunk(manager, tmp_path):
    path = tmp_path / "guide.md"
    path.write_text("first revision", encoding="utf-8")
    first = manager.ingest(str(path))
    other = manager.add_text("another document", "other.md")

    class Watched:
        """The chunk collection, refusing a read of all chunks' metadata."""

        def __init__(self, inner):
            self.inner = inner

        def __getattr__(self, name):
            return getattr(self.inner, name)

        def get(self, *args, **kwargs):
            assert args or kwargs.get("where") or kwargs.get("ids"), "read every chunk's metadata"
            return self.inner.get(*args, **kwargs)

    manager._chunks_instance = Watched(manager._chunks)
    path.write_text("second revision", encoding="utf-8")
    assert manager.ingest(str(path))["doc_id"] == first["doc_id"]
    assert manager.get_document(first["doc_id"])["text"] == "second revision"
    assert manager.get_document("other.md")["doc_id"] == other["doc_id"]
    assert manager.update_text("other.md", "edited")["doc_id"] == other["doc_id"]
    assert manager.documents_for_source(path)[0]["doc_id"] == first["doc_id"]
    assert manager.delete("other.md") == 1
    with pytest.raises(KeyError):
        manager.get_document(other["doc_id"])


def test_failed_update_keeps_original(manager):
    first = manager.add_text("keep original", "important.md")
    manager._embeddings.fail = True
    with pytest.raises(RuntimeError, match="unavailable"):
        manager.update_text(first["doc_id"], "replacement")
    assert manager.get_document(first["doc_id"])["text"] == "keep original"
    assert manager._chunks.count() == first["chunk_count"]


def test_legacy_database_can_be_edited(manager):
    manager._chunks.add(ids=["legacy-vector-1", "legacy-vector-2"],
                        documents=["Alpha bravo charlie", "charlie delta echo"],
                        metadatas=[{"doc_id": "legacy", "filename": "old.txt"}] * 2,
                        embeddings=manager._embeddings.embed_documents(["Alpha", "charlie"]))
    doc = manager.get_document("legacy")
    assert doc["reconstructed"] is True
    assert doc["text"] == "Alpha bravo charlie delta echo"
    manager.update_text("legacy", "Edited legacy content")
    assert manager.get_document("legacy")["reconstructed"] is False
    assert manager._chunks.count() == 1


def test_filename_ambiguity_is_safe(manager):
    first = manager.add_text("first", "same.md")
    manager.add_text("second", "same.md")
    with pytest.raises(ValueError, match="Several"):
        manager.update_text("same.md", "replacement")
    assert manager.delete(first["doc_id"]) == 1
    assert len(manager.list_documents()) == 1


def test_search_sources_dedup_budget_and_offline_keyword_fallback(manager, settings):
    settings.rag_max_context_chars = 650
    first = manager.add_text("UniqueIdentifier config update settings. " * 10, "api.md")
    manager.add_text("UniqueIdentifier config update settings. " * 10, "duplicate.md")
    result = manager.search("UniqueIdentifier", k=6)
    assert result and any(first["doc_id"] in chunk for chunk in result)
    assert "Source:" in result[0] and "chunk:" in result[0]
    assert sum(map(len, result)) <= 650
    bodies = [chunk.split("---\n", 1)[1] for chunk in result]
    assert len(set(bodies)) == len(bodies)
    manager._embeddings.fail = True
    assert manager.search("UniqueIdentifier")
    with pytest.raises(RuntimeError):
        manager.search("absentidentifier")


def test_editor_save_load_search_delete(manager, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from agent_sim.rag.editor import RAGEditor

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    editor = RAGEditor(root, manager)

    def ready():
        deadline = time.monotonic() + 20
        while editor.busy and time.monotonic() < deadline:
            root.update()
            time.sleep(0.01)
        root.update()
        assert not editor.busy

    try:
        ready()
        editor.text.insert("1.0", "EditorIdentifier documentation")
        editor.save()
        ready()
        assert editor.current_id
        assert manager.get_document(editor.current_id)["text"] == "EditorIdentifier documentation"
        editor.query.set("EditorIdentifier")
        editor.search()
        ready()
        assert "EditorIdentifier" in editor.results.get("1.0", "end")
        monkeypatch.setattr("agent_sim.rag.editor.messagebox.askyesno", lambda *a, **k: True)
        editor.delete()
        ready()
        assert manager.list_documents() == []
    finally:
        editor.worker.shutdown(wait=True)
        root.destroy()
