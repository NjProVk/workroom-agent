"""
Pytest configuration and shared fixtures for agent_sim tests.
"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from pathlib import Path
import tempfile
import os


from agent_sim.core.config import Settings, get_settings
from agent_sim.core.memory import ChatMemory, SystemMessage, UserMessage, AssistantMessage


@pytest.fixture
def temp_dir():
    """Create a temporary directory for test files."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def mock_settings(monkeypatch):
    """Create mock settings with test values."""
    monkeypatch.setenv("AGENT_SIM_OLLAMA_HOST", "http://test-ollama:11434")
    monkeypatch.setenv("AGENT_SIM_MODEL", "test-model")
    monkeypatch.setenv("AGENT_SIM_CONTEXT_WINDOW", "20")
    monkeypatch.setenv("AGENT_SIM_MAX_OUTPUT_TOKENS", "4096")
    monkeypatch.setenv("AGENT_SIM_ENABLE_RAG", "true")
    monkeypatch.setenv("AGENT_SIM_ENABLE_MCP", "true")
    monkeypatch.setenv("AGENT_SIM_ENABLE_THINK", "false")
    monkeypatch.setenv("AGENT_SIM_CONFIRMATION_INTERACTIVE", "false")
    
    # Clear any cached settings
    if hasattr(get_settings, '_instance'):
        delattr(get_settings, '_instance')
    
    return get_settings()


@pytest.fixture
def mock_chroma_db(temp_dir):
    """Create a mock ChromaDB instance for testing."""
    # Create a temporary directory for the test database
    db_path = temp_dir / "test_chroma_db"
    db_path.mkdir()
    
    with patch('agent_sim.rag.manager.Chroma') as mock_chroma:
        mock_instance = MagicMock()
        mock_instance.persist_directory = str(db_path)
        mock_instance.get.return_value = {"ids": ["doc1"], "metadatas": [{"name": "test_doc"}]}
        mock_instance.count.return_value = 1
        mock_chroma.return_value = mock_instance
        yield mock_instance


@pytest.fixture
def mock_ollama_embeddings():
    """Mock OllamaEmbeddings for testing."""
    with patch('agent_sim.rag.manager.OllamaEmbeddings') as mock_embeddings:
        mock_embeddings.return_value.embed_query.return_value = [0.1] * 768
        mock_embeddings.return_value.embed_documents.return_value = [[0.1] * 768]
        yield mock_embeddings


@pytest.fixture
def mock_tool_use_context():
    """Create a mock ToolUseContext for testing."""
    context = MagicMock()
    context.max_output_tokens = 4096
    context.model = "test-model"
    context.tool_use_context = {}
    yield context


@pytest.fixture
def mock_llm():
    """Create a mock LLM for testing."""
    mock = AsyncMock()
    mock.ainvoke.return_value = MagicMock(content="Test response")
    mock.stream.return_value = iter([MagicMock(content="Test response")])
    yield mock


@pytest.fixture
def mock_confirmation_dialog(monkeypatch):
    """Mock the confirmation dialog."""
    with patch('agent_sim.core.confirmation.Confirm.ask') as mock_ask:
        mock_ask.return_value = True  # Always confirm
        yield mock_ask


@pytest.fixture
def sample_documents():
    """Sample documents for RAG testing."""
    return [
        "This is a sample document about Python programming.",
        "Another document about machine learning and AI.",
        "A third document about web development and APIs."
    ]


@pytest.fixture
def sample_messages():
    """Sample chat messages for memory testing."""
    return [
        SystemMessage(content="You are a helpful assistant."),
        UserMessage(content="Hello, how are you?"),
        AssistantMessage(content="I'm doing well, thank you for asking!"),
        UserMessage(content="Can you help me with Python?"),
        AssistantMessage(content="Of course! What do you need help with?"),
    ]


@pytest.fixture
def mock_mcp_tool():
    """Create a mock MCP tool for testing."""
    tool = MagicMock()
    tool.name = "test_tool"
    tool.description = "A test tool"
    tool.args_schema = {"type": "object", "properties": {}}
    tool.return_type = str
    yield tool
