"""How an answer ended, for every mode, and the whole turn of a mode without tools (chat, debug)."""
from __future__ import annotations

from agent_sim.core.stream import StreamEvent

# What the history keeps of a turn that ended without the answer it should have (the reader is told in
# their own language).
ENDED_NOTES = {
    "empty": "[The answer is empty: the model wrote no text.]",
    "content_filter": "[No answer: the model server's content filter withheld it.]",
    "length": "[The answer was cut off at the model's output limit.]",
    "too_long": "[No answer: the conversation is longer than the model's context.]",
}
INTERRUPTED = "[Interrupted by user — partial results kept in memory.]"
HOW_ENDED = {"length": "length", "max_tokens": "length", "content_filter": "content_filter", "safety": "content_filter",
             "refusal": "content_filter"}


def how_ended(message) -> str:
    metadata = getattr(message, "response_metadata", None) or {}
    return HOW_ENDED.get(str(metadata.get("finish_reason") or metadata.get("stop_reason") or "").lower(), "")


async def plain_answer(mode, messages, each):
    """The model's answer to these messages as events. each(chunk): what of a chunk is shown as thinking. The turn stops when it
    is asked to. What came of the answer is kept in the history as it was written; where nothing came, a note says why, so that
    no message there stays without an answer."""
    from agent_sim.core.model_retry import words
    from agent_sim.core.run_control import get_active_control, until_stopped
    from agent_sim.core.subagents import named_limit, too_long

    control, written, ended, failed = get_active_control(), "", "", None
    try:
        async for chunk in until_stopped(mode._llm.astream(messages), control):
            ended = how_ended(chunk) or ended
            text = chunk.content if isinstance(chunk.content, str) else ""
            shown = each(chunk)
            if shown:
                yield StreamEvent(type="thinking", payload=shown)
            if text:
                written += text
                yield StreamEvent(type="content", payload=text)
    except Exception as error:
        failed = error
    if control is not None and control.cancel.is_set():
        mode.memory.add_assistant(written or INTERRUPTED)
        yield StreamEvent(type="cancelled", payload=written)
    elif failed is not None and too_long(failed):
        mode.memory.add_assistant(ENDED_NOTES["too_long"])
        limit = named_limit(failed) or getattr(control, "ctx_limit", 0)
        yield StreamEvent(type="ended", payload={"reason": "too_long", "limit": limit, "detail": str(failed)})
    elif failed is not None:
        mode.memory.add_assistant(written or f"[Error: {words(failed)}]")
        yield StreamEvent(type="error", payload=words(failed))
    else:
        if not written.strip():
            ended = ended if ended == "content_filter" else "empty"
        elif ended != "length":
            ended = ""
        mode.memory.add_assistant("\n\n".join(filter(None, [written, ENDED_NOTES.get(ended, "")])))
        if ended:
            yield StreamEvent(type="ended", payload={"reason": ended})
        yield StreamEvent(type="done", payload=written)
