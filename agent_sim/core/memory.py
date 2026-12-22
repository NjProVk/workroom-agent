"""Chat history with token-based compaction and preserved requirements."""
from __future__ import annotations
from typing import TYPE_CHECKING, Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from .config import get_settings

if TYPE_CHECKING:  # named in an annotation only; imported where it is used
    from langchain_core.prompts import MessagesPlaceholder

# Aliases for older tests / fixtures
UserMessage = HumanMessage
AssistantMessage = AIMessage


class ChatMemory:
    """Keep conversation history until a token budget triggers a real summary."""

    def __init__(self, system_prompt: str | None = None):
        self._messages: list[BaseMessage] = []
        self._context_token_limit: int | None = None
        self.last_compaction = None
        if system_prompt:
            self._messages.append(SystemMessage(content=system_prompt))

    def add_user(self, content: str) -> None:
        message = HumanMessage(content=content)
        self._messages.append(message)
        from agent_sim.core.session_history import record_message
        record_message(message)

    def add_assistant(self, content: str) -> None:
        self._messages.append(AIMessage(content=content))

    def add_message(self, message: BaseMessage) -> None:
        self._messages.append(message)

    def keep_last_user_as(self, sent: BaseMessage) -> bool:
        """The latest user message as a request sent it: the same message with what the turn put at
        its end (its plan, the working memory). The history then holds what the model server read,
        so the next request starts with this one and the server's cache serves all of it. Nothing
        changes unless the history ends with that message and the sent one only adds to it."""
        if not self._messages or not isinstance(self._messages[-1], HumanMessage) or not isinstance(sent, HumanMessage):
            return False
        current = self._messages[-1]
        old, new = current.content, sent.content
        grows = (isinstance(old, str) and isinstance(new, str) and new.startswith(old)) or \
            (isinstance(old, list) and isinstance(new, list) and new[:len(old)] == old)
        if grows and new != old:
            self._messages[-1] = current.model_copy(update={"content": new})
        return grows

    def get_messages_for_llm(self) -> list[BaseMessage]:
        """Compact by token count; never silently discard the older message pairs."""
        if getattr(get_settings(), "context_compression_enabled", False):
            self.compact(force=False)
        return list(self._messages)

    def set_context_limit(self, tokens: int | None) -> None:
        """Use the active model's advertised context limit without network lookups."""
        self._context_token_limit = int(tokens) if tokens and int(tokens) > 0 else None

    def compact(self, *, force: bool = True, trigger: str = ""):
        """Without the model: old tool results cleared, a summary built by code."""
        from agent_sim.core.summarize import compact_messages

        result = compact_messages(self._messages, ctx_limit=self._context_token_limit, force=force, trigger=trigger)
        if result.compacted:
            self._messages = result.messages
            self.last_compaction = result
        return result

    async def acompact(self, model=None, *, force: bool = True, instructions: str = "", trigger: str = "",
                       overhead: int = 0):
        """With the model writing the summary; falls back to compact()'s summary on failure."""
        from agent_sim.core.summarize import compact_memory

        result = await compact_memory(self, model, ctx_limit=self._context_token_limit, force=force,
                                      instructions=instructions, trigger=trigger, overhead=overhead)
        if result.compacted:
            self.last_compaction = result
        return result

    def get_all(self) -> list[BaseMessage]:
        return list(self._messages)

    def restore(self, messages: list[BaseMessage], compaction=None) -> None:
        """The history as get_all() gave it earlier, with the compaction there was then."""
        self._messages = list(messages)
        self.last_compaction = compaction

    def clear(self) -> None:
        from agent_sim.core.summarize import SUMMARY_NAME, _clear_read_cache

        system_msgs = [m for m in self._messages if isinstance(m, SystemMessage) and m.name != SUMMARY_NAME]
        self._messages = system_msgs
        self.last_compaction = None
        _clear_read_cache()

    def to_dict_list(self) -> list[dict[str, Any]]:
        """Convert to list of dicts for serialization."""
        out = []
        for m in self._messages:
            if isinstance(m, HumanMessage):
                out.append({"role": "user", "content": m.content})
            elif isinstance(m, AIMessage):
                item = {"role": "assistant", "content": m.content}
                if m.tool_calls:
                    item["tool_calls"] = m.tool_calls
                if m.additional_kwargs:
                    item["additional_kwargs"] = m.additional_kwargs
                out.append(item)
            elif isinstance(m, ToolMessage):
                out.append({"role": "tool", "content": m.content, "name": m.name,
                            "tool_call_id": m.tool_call_id, "status": m.status})
            elif isinstance(m, SystemMessage):
                item = {"role": "system", "content": m.content}
                if m.name:
                    item["name"] = m.name
                out.append(item)
        return out

    def replace_conversation(
        self,
        items: list[dict[str, Any]],
        *,
        keep_system: bool = True,
    ) -> int:
        """Load dumped messages. By default keep the live system prompt."""
        from agent_sim.core.summarize import SUMMARY_NAME, _clear_read_cache

        system_msgs = [m for m in self._messages if isinstance(m, SystemMessage) and m.name != SUMMARY_NAME] if keep_system else []
        rest: list[BaseMessage] = []
        for item in items or []:
            if not isinstance(item, dict):
                continue
            role = str(item.get("role") or "").lower()
            content = item.get("content", "")
            if not isinstance(content, (str, list)):
                content = str(content)
            if role == "system":
                name = item.get("name")
                if keep_system and name != SUMMARY_NAME:
                    continue
                rest.append(SystemMessage(content=content, name=name))
            elif role in ("user", "human"):
                rest.append(HumanMessage(content=content))
            elif role in ("assistant", "ai"):
                rest.append(AIMessage(content=content, tool_calls=item.get("tool_calls") or [],
                                      additional_kwargs=item.get("additional_kwargs") or {}))
            elif role == "tool" and item.get("tool_call_id"):
                rest.append(ToolMessage(content=content, tool_call_id=item["tool_call_id"],
                                        name=item.get("name"), status=item.get("status", "success")))
        self._messages = system_msgs + rest
        self.last_compaction = None
        _clear_read_cache()
        return len(rest)

    @staticmethod
    def get_history_placeholder() -> MessagesPlaceholder:
        """Return MessagesPlaceholder for use in prompts."""
        from langchain_core.prompts import MessagesPlaceholder

        return MessagesPlaceholder(variable_name="chat_history")
