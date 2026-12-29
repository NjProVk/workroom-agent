"""OpenAI-compatible client that preserves vendor reasoning through tool turns.

Older langchain-openai versions discard reasoning_content while parsing SSE.
Keep the raw fields on AI messages, including non-streamed planner replies.
"""
import os
from typing import Any

from pydantic import PrivateAttr
from langchain_core.messages import AIMessage, SystemMessage
from langchain_openai import ChatOpenAI as _ChatOpenAI

from agent_sim.core import claude, reasoning, refused_fields
from agent_sim.core.tool_call_parsing import CallPieces, plain_arguments
from agent_sim.core.vision import (
    VisionState, has_images, is_vision_unsupported_error,
    prepare_vision_messages, remove_vision_tools,
)

_REASONING_FIELDS = ("reasoning_content", "reasoning", "reasoning_details")
# (server, model) -> the request fields it refused (refused_fields.py), shared by every client of a
# process: a subagent or the planner does not learn them anew.
_REFUSED: dict[tuple[str, str], set[str]] = {}


def refused_by(url: str, model: str) -> set[str]:
    """The fields this model refused, by the address a request goes to."""
    return {field for (base, name), fields in _REFUSED.items() for field in fields
            if name == model and str(url).startswith(base.rstrip("/"))}


def _has_output(chunk) -> bool:
    """Whether a piece of the answer holds any of it: text, a call or reasoning. An empty first piece
    is not an answer yet, and a request that failed after it can be sent again."""
    message = chunk.message
    return bool(message.content or getattr(message, "tool_call_chunks", None)
                or any(message.additional_kwargs.get(key) for key in _REASONING_FIELDS))


class ChatOpenAI(_ChatOpenAI):
    # Repeats happen in model_retry, after a pause the reader sees; the client's own quick ones
    # would each count against a free model's limit.
    max_retries: int | None = 0
    _vision_state: VisionState = PrivateAttr(default_factory=VisionState)
    _subagent_policy: Any = PrivateAttr(default=None)
    _sent: frozenset = PrivateAttr(default=frozenset())  # the last request's field names

    @property
    def vision_available(self) -> bool:
        from agent_sim.core.config import get_settings

        enabled = self._vision_state.enabled_override
        if enabled is None:
            enabled = get_settings().vision_enabled
        return enabled and not self._vision_state.unavailable

    def set_vision_mode(self, mode: str) -> None:
        """Session override; on/auto explicitly allow probing a previously rejected server again."""
        if mode not in ("on", "off", "auto"):
            raise ValueError("vision mode must be on, off or auto")
        self._vision_state.enabled_override = None if mode == "auto" else mode == "on"
        if mode != "off":
            self._vision_state.unavailable = False

    def vision_status(self) -> str:
        configured = self._vision_state.enabled_override
        mode = "auto (config.ini)" if configured is None else ("on" if configured else "off")
        from agent_sim.core.i18n import t
        available = t("vision.available" if self.vision_available else "vision.off")
        reason = t("vision.refusedBefore") if self._vision_state.unavailable else ""
        return t("vision.clientStatus", available=available, mode=mode, reason=reason)

    def _recover_without_vision(self, exc, sent_images: bool) -> bool:
        if not sent_images or not is_vision_unsupported_error(exc):
            return False
        self._vision_state.unavailable = True
        from agent_sim.core.debug import debug

        debug("Image input rejected: disabling vision for this session and continuing with text.")
        from agent_sim.core.run_control import get_active_control
        listener = getattr(get_active_control(), "on_vision_refused", None)
        if listener is not None:
            listener()
        return True

    def _recover_without_field(self, exc) -> bool:
        """The server named a field it does not take: remembered, and the request goes without it."""
        known = _REFUSED.setdefault((str(self.openai_api_base or ""), self.model_name), set())
        if refused_fields.ONE_SYSTEM in self._sent and refused_fields.wants_one_system(exc):
            field = refused_fields.ONE_SYSTEM
        else:
            field = refused_fields.refused_field(exc, self._sent)
        if field is None or field in known:
            return False
        known.add(field)
        from agent_sim.core.debug import debug
        from agent_sim.core.run_control import get_active_control

        debug(f"The model server does not take `{field}`: sending the request without it.")
        listener = getattr(get_active_control(), "on_field_refused", None)
        if listener is not None and field in refused_fields.ADDED:
            listener(field)
        return True

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        from agent_sim.core import model_retry
        if self.streaming:  # _stream owns recovery and partial-output handling
            return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)
        tries, without_vision = 0, False
        while True:
            sent_images = self.vision_available and has_images(messages)
            try:
                return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)
            except Exception as exc:
                if not without_vision and self._recover_without_vision(exc, sent_images):
                    without_vision = True
                    continue
                if self._recover_without_field(exc):
                    continue
                model_retry.pause(exc, tries)
                tries += 1

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        from agent_sim.core import model_retry
        if self.streaming:
            return await super()._agenerate(messages, stop=stop, run_manager=run_manager, **kwargs)
        tries, without_vision = 0, False
        while True:
            sent_images = self.vision_available and has_images(messages)
            try:
                return await super()._agenerate(messages, stop=stop, run_manager=run_manager, **kwargs)
            except Exception as exc:
                if not without_vision and self._recover_without_vision(exc, sent_images):
                    without_vision = True
                    continue
                if self._recover_without_field(exc):
                    continue
                await model_retry.apause(exc, tries)
                tries += 1

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        from agent_sim.core import model_retry
        from agent_sim.core.tool_call_parsing import ToolCallStreamRepair
        tries, without_vision = 0, False
        while True:
            repair, pieces = ToolCallStreamRepair(kwargs.get("tools")), CallPieces()
            sent_images = self.vision_available and has_images(messages)
            emitted = False
            try:
                for chunk in super()._stream(messages, stop=stop, run_manager=run_manager, **kwargs):
                    emitted = emitted or _has_output(chunk)
                    yield from repair.feed(pieces.feed(chunk))
                yield from repair.finish()
                return
            except Exception as exc:
                # A server that refuses images is remembered even when part of the answer is out.
                recovered = not without_vision and self._recover_without_vision(exc, sent_images)
                if emitted:  # part of the answer is out: asking again would write it twice
                    raise
                if recovered:
                    without_vision = True
                    continue
                if self._recover_without_field(exc):
                    continue
                model_retry.pause(exc, tries)
                tries += 1

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        from agent_sim.core import model_retry
        from agent_sim.core.tool_call_parsing import ToolCallStreamRepair
        tries, without_vision = 0, False
        while True:
            repair, pieces = ToolCallStreamRepair(kwargs.get("tools")), CallPieces()
            sent_images = self.vision_available and has_images(messages)
            emitted = False
            try:
                async for chunk in super()._astream(messages, stop=stop, run_manager=run_manager, **kwargs):
                    emitted = emitted or _has_output(chunk)
                    for repaired in repair.feed(pieces.feed(chunk)):
                        yield repaired
                for repaired in repair.finish():
                    yield repaired
                return
            except Exception as exc:
                recovered = not without_vision and self._recover_without_vision(exc, sent_images)
                if emitted:
                    raise
                if recovered:
                    without_vision = True
                    continue
                if self._recover_without_field(exc):
                    continue
                await model_retry.apause(exc, tries)
                tries += 1

    def _convert_chunk_to_generation_chunk(self, chunk, *args, **kwargs):
        choices = chunk.get("choices") or chunk.get("chunk", {}).get("choices") or []
        plain_arguments((choices[0].get("delta") or {}).get("tool_calls") if choices else None)
        result = super()._convert_chunk_to_generation_chunk(chunk, *args, **kwargs)
        if result is not None and choices:
            delta = choices[0].get("delta") or {}
            for key in _REASONING_FIELDS:
                if key in delta:
                    result.message.additional_kwargs[key] = delta[key]
        if result is not None and (chunk.get("usage") or {}).get("cost") is not None:
            result.message.response_metadata["cost"] = chunk["usage"]["cost"]
        return result

    def _create_chat_result(self, response, *args, **kwargs):
        raw = response if isinstance(response, dict) else response.model_dump(warnings=False)
        for choice in raw.get("choices") or []:
            calls = (choice.get("message") or {}).get("tool_calls")
            if any(isinstance((call.get("function") or {}).get("arguments"), (dict, list)) for call in calls or []):
                plain_arguments(calls)
                response = raw
        result = super()._create_chat_result(response, *args, **kwargs)
        for generation, choice in zip(result.generations, raw.get("choices", [])):
            message = choice.get("message") or {}
            for key in _REASONING_FIELDS:
                if key in message:
                    generation.message.additional_kwargs[key] = message[key]
            if (raw.get("usage") or {}).get("cost") is not None:
                generation.message.response_metadata["cost"] = raw["usage"]["cost"]
        return result

    def _get_request_payload(self, input_, *, stop=None, **kwargs) -> dict[str, Any]:
        enabled = self.vision_available
        messages = prepare_vision_messages(self._convert_input(input_).to_messages(), enabled=enabled)
        refused = _REFUSED.get((str(self.openai_api_base or ""), self.model_name)) or set()
        more_systems = any(isinstance(message, SystemMessage) for message in messages[1:])
        if more_systems and refused_fields.ONE_SYSTEM in refused:
            messages, more_systems = _one_system(messages), False
        payload = super()._get_request_payload(messages, stop=stop, **kwargs)
        if not enabled:
            remove_vision_tools(payload)
        if self._subagent_policy is not None and not self._subagent_policy.enabled:
            from agent_sim.core.subagents import DELEGATION_TOOLS

            remove_vision_tools(payload, names=DELEGATION_TOOLS)
        for message, raw in zip(messages, payload.get("messages", [])):
            if isinstance(message, AIMessage):
                for key in _REASONING_FIELDS:
                    if key in message.additional_kwargs:
                        raw[key] = message.additional_kwargs[key]
                reasoning.put_back(raw, message, self)
        from agent_sim.core.prompt_cache import mark_payload
        mark_payload(payload, self.model_name, self.openai_api_base)
        if claude.is_anthropic(self.openai_api_base):
            # LangChain keeps extra_body separate until the SDK serializes the request.
            extra = dict(payload.get("extra_body") or {})
            claude.prepare_chat(payload)
            claude.prepare_chat(extra)
            payload["extra_body"] = extra
        if refused:
            refused_fields.drop(payload, refused)
            if isinstance(payload.get("extra_body"), dict):
                payload["extra_body"] = dict(payload["extra_body"])
                refused_fields.drop(payload["extra_body"], refused)
        self._sent = frozenset(payload) | frozenset(payload.get("extra_body") or {}) | frozenset(refused_fields.ADDED) \
            | ({refused_fields.ONE_SYSTEM} if more_systems else frozenset())
        # The SDK looks through every message and tool for files and dates to turn into JSON. These are
        # JSON already, and in a long chat that walk took longer than all the rest before the request:
        # they go around it, in the part of the body it adds as it is.
        if payload.get("messages"):
            ready = {key: payload.pop(key) for key in ("messages", "tools") if payload.get(key)}
            payload.update(messages=[], extra_body={**(payload.get("extra_body") or {}), **ready})
        return payload


def _one_system(messages: list) -> list:
    """The later system messages at the end of the first one."""
    systems = [message for message in messages if isinstance(message, SystemMessage)]
    if all(isinstance(message.content, str) for message in systems):
        content = "\n\n".join(message.content for message in systems)
    else:
        content = [block for message in systems for block in
                   ([{"type": "text", "text": message.content}] if isinstance(message.content, str) else message.content)]
    return [systems[0].model_copy(update={"content": content}),
            *(message for message in messages if not isinstance(message, SystemMessage))]


def wait_for_silent_models() -> None:
    """How long a stream may stay silent (a long prompt being read, thinking) before the step is given up: the library's own two
    minutes cut off local servers. An app may set it first."""
    from agent_sim.core.config import get_settings
    os.environ.setdefault("LANGCHAIN_OPENAI_STREAM_CHUNK_TIMEOUT_S",
                          str(max(0, int(getattr(get_settings(), "model_silence_timeout", 600) or 0))))


def _told_of_when_refused(settings) -> None:
    """The generation parameters the person set: one the server refuses is left out of the requests, and they hear of it
    (_recover_without_field)."""
    from agent_sim.core import sampling
    refused_fields.ADDED.update(key for key in sampling.FIELDS if key in settings.model_fields_set and getattr(settings, key) is not None)


def create_agent_model(model: str, extra_body: dict, *, own_sampling: bool = True, **more) -> ChatOpenAI:
    """The client of the modes with tools. own_sampling: the generation parameters come from the engine's own settings; an app that
    puts its own into each request turns it off."""
    from agent_sim.core import sampling
    from agent_sim.core.config import get_settings, llm_api_key, llm_base_url

    wait_for_silent_models()
    settings = get_settings()
    fields = {**sampling.AGENT, "extra_body": extra_body}
    if own_sampling:
        fields = sampling.for_agent(settings, extra_body)
        _told_of_when_refused(settings)
    return ChatOpenAI(model=model, base_url=llm_base_url(), api_key=llm_api_key(host=settings.ollama_host), stream_usage=True,
                      **fields, **more)


def create_chat_model(model: str, use_think: bool = False):
    """Shared backend selection for chat/debug (agent has a vision subclass)."""
    from agent_sim.core.config import (
        build_chat_extra_body, get_api_provider, get_settings, llm_api_key, llm_base_url,
    )
    from agent_sim.core.sampling import from_settings, joined

    settings = get_settings()
    fields = from_settings(settings)  # temperature and the rest from config.ini / AGENT_SIM_*
    _told_of_when_refused(settings)
    wait_for_silent_models()
    if get_api_provider() == "ollama":
        from langchain_ollama import ChatOllama

        names = {"temperature": "temperature", "top_p": "top_p", "top_k": "top_k",
                 "repetition_penalty": "repeat_penalty", "seed": "seed", "max_tokens": "num_predict"}
        options = {names[key]: value for key, value in fields.items() if key in names}
        return ChatOllama(model=model, base_url=settings.ollama_host, reasoning=use_think, **options)
    temperature = fields.pop("temperature", None)
    return ChatOpenAI(
        model=model, base_url=llm_base_url(), api_key=llm_api_key(), stream_usage=True,
        extra_body=joined(build_chat_extra_body(use_think), fields),
        **({"temperature": temperature} if temperature is not None else {}),
    )
