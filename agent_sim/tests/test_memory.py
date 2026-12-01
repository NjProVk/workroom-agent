"""
Unit tests for chat memory module.
"""
import pytest
from agent_sim.core.memory import ChatMemory, SystemMessage, UserMessage, AssistantMessage


class TestChatMemory:
    """Tests for ChatMemory class."""

    def test_memory_initialization(self):
        """Test that memory is initialized correctly."""
        memory = ChatMemory()
        
        assert memory.get_messages_for_llm() == []
        assert len(memory._messages) == 0

    def test_add_message(self, sample_messages):
        """Test adding messages to memory."""
        memory = ChatMemory()
        
        for msg in sample_messages:
            memory.add_message(msg)
        
        assert len(memory._messages) == len(sample_messages)
        assert memory.get_messages_for_llm() == sample_messages

    def test_system_messages_persist(self, sample_messages):
        """Test that system messages are always preserved."""
        memory = ChatMemory()
        
        # Add messages including system message
        for msg in sample_messages:
            memory.add_message(msg)
        
        # Add many more messages
        for i in range(50):
            memory.add_message(UserMessage(content=f"User message {i}"))
            memory.add_message(AssistantMessage(content=f"Assistant message {i}"))
        
        messages = memory.get_messages_for_llm()
        
        # System message should be at the start
        assert isinstance(messages[0], SystemMessage)
        assert messages[0].content == "You are a helpful assistant."

    def test_clear_memory(self, sample_messages):
        """Test clearing memory."""
        memory = ChatMemory()
        
        # Add messages
        for msg in sample_messages:
            memory.add_message(msg)
        
        assert len(memory._messages) == len(sample_messages)
        
        # Clearing keeps the system prompt and drops the conversation.
        memory.clear()

        assert [m.type for m in memory.get_messages_for_llm()] == ["system"]

    def test_clear_preserves_system_messages(self, sample_messages):
        """Test that clear preserves system messages."""
        memory = ChatMemory()
        
        # Add messages including system
        for msg in sample_messages:
            memory.add_message(msg)
        
        # Add more messages
        for i in range(10):
            memory.add_message(UserMessage(content=f"User {i}"))
            memory.add_message(AssistantMessage(content=f"Assistant {i}"))
        
        # Clear memory
        memory.clear()
        
        # System messages should be preserved
        messages = memory.get_messages_for_llm()
        assert len(messages) == 1  # Only system message
        assert isinstance(messages[0], SystemMessage)

    def test_memory_with_different_message_types(self):
        """Test memory with different message types."""
        memory = ChatMemory()
        
        # Add different types of messages
        memory.add_message(SystemMessage(content="System prompt"))
        memory.add_message(UserMessage(content="User input"))
        memory.add_message(AssistantMessage(content="Assistant response"))
        memory.add_message(UserMessage(content="Another user input"))
        
        messages = memory.get_messages_for_llm()
        
        assert len(messages) == 4
        assert isinstance(messages[0], SystemMessage)
        assert isinstance(messages[1], UserMessage)
        assert isinstance(messages[2], AssistantMessage)
        assert isinstance(messages[3], UserMessage)

    def test_memory_order_preservation(self):
        """Test that message order is preserved."""
        memory = ChatMemory()
        
        # Add messages in specific order
        memory.add_message(UserMessage(content="First"))
        memory.add_message(AssistantMessage(content="Second"))
        memory.add_message(UserMessage(content="Third"))
        memory.add_message(AssistantMessage(content="Fourth"))
        
        messages = memory.get_messages_for_llm()
        
        assert messages[0].content == "First"
        assert messages[1].content == "Second"
        assert messages[2].content == "Third"
        assert messages[3].content == "Fourth"

    def test_memory_empty_initialization(self):
        """Test memory initialization with empty state."""
        memory = ChatMemory()
        
        # Should start empty
        assert memory.get_messages_for_llm() == []
        assert len(memory._messages) == 0

    def test_memory_add_multiple_system_messages(self):
        """Test adding multiple system messages."""
        memory = ChatMemory()
        
        # Add multiple system messages
        memory.add_message(SystemMessage(content="System 1"))
        memory.add_message(SystemMessage(content="System 2"))
        memory.add_message(SystemMessage(content="System 3"))
        
        messages = memory.get_messages_for_llm()
        
        # All system messages should be preserved
        assert len(messages) == 3
        for msg in messages:
            assert isinstance(msg, SystemMessage)


class TestSystemMessage:
    """Tests for SystemMessage class."""

    def test_system_message_creation(self):
        """Test creating a system message."""
        msg = SystemMessage(content="You are a helpful assistant.")
        
        assert msg.content == "You are a helpful assistant."
        assert msg.type == "system"

    def test_system_message_equality(self):
        """Test system message equality."""
        msg1 = SystemMessage(content="Test")
        msg2 = SystemMessage(content="Test")
        msg3 = SystemMessage(content="Different")
        
        assert msg1 == msg2
        assert msg1 != msg3


class TestUserMessage:
    """Tests for UserMessage class."""

    def test_user_message_creation(self):
        """Test creating a user message."""
        msg = UserMessage(content="Hello, how are you?")
        
        assert msg.content == "Hello, how are you?"
        assert msg.type == "human"  # LangChain's name for a user message

    def test_user_message_with_name(self):
        """Test creating a user message with name."""
        msg = UserMessage(content="Hello", name="User")
        
        assert msg.content == "Hello"
        assert msg.name == "User"


class TestAssistantMessage:
    """Tests for AssistantMessage class."""

    def test_assistant_message_creation(self):
        """Test creating an assistant message."""
        msg = AssistantMessage(content="I'm doing well!")
        
        assert msg.content == "I'm doing well!"
        assert msg.type == "ai"  # LangChain's name for an assistant message

    def test_assistant_message_with_name(self):
        """Test creating an assistant message with name."""
        msg = AssistantMessage(content="Hello", name="Assistant")
        
        assert msg.content == "Hello"
        assert msg.name == "Assistant"
