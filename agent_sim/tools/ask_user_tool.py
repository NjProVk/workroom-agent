"""ask_user: the agent stops and asks the person, then goes on with the answer.

Built into the engine: an agent that cannot ask has to guess. The host shows the question —
the window as a card, the console as a prompt, a phone through the notification channels — and
the offered options as one-tap answers; any other text still counts. A subagent never asks
(core/subagents.py), and a background agent gets an empty answer from ask_text.

An MCP server with a tool of the same name (the engine's earlier way to ask) is not loaded twice:
the MCP manager leaves it out while this one is there.
"""
from __future__ import annotations

import asyncio

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

DESCRIPTION = """PAUSE AND ASK THE HUMAN USER A QUESTION; wait for the answer.

Use it when:
1. AMBIGUITY: information is missing and there are several possible paths.
2. DESTRUCTIVE ACTIONS: you are about to delete files, change databases or run dangerous commands.
3. PREFERENCES: you need to know how the user wants something styled, named or configured.
4. CHECKPOINTS: a major part of a complex plan is done and needs the user's check before you go on.

Do not guess what the user wants: when unsure, ask. Keep the question short and clear, and say
briefly why you need it.

If the result starts with "SYSTEM EVENT: The user refused" or "cancelled", accept it: do not ask
the same question again; decide yourself from the context you have, or stop and ask for new
instructions in the chat."""


class AskUserArgs(BaseModel):
    question: str = Field(description='The exact, clear question for the user. Example: "Should I delete the old config file?"')
    reason: str = Field(default="", description='Why you need this. Example: "An old config might conflict with the new one."')
    options: list[str] | None = Field(
        default=None,
        description='When the answer is one of a few choices, list them (2-6 short answers, each under 60 characters), '
                    'e.g. ["Delete it", "Keep it", "Rename it to config.old"]. The user picks one with a single tap or '
                    'types their own answer. Leave it out for open questions.')


class AskUserPlaces(AskUserArgs):
    on_page: bool = Field(
        default=False,
        description="The answer is a place on the page in your browser: the user can point at it there.")
    on_screen: bool = Field(
        default=False,
        description="The answer is on the user's screen, in any program: they can select it, and you get a picture.")


def ask_user(question: str, reason: str = "", options: list[str] | None = None, on_page: bool = False, on_screen: bool = False) -> str:
    from agent_sim.core.confirmation import QUESTION_EXTRA, ask_text
    from agent_sim.core.permissions import check_tool_permission

    permission = check_tool_permission("ask_user", {"question": question, "reason": reason, "options": options})
    if permission.behavior == "deny":
        return f"Tool call denied: {permission.reason}"
    message = f"{reason}\n\n{question}" if str(reason or "").strip() else str(question)
    # A host with a page to point at, or a screen to select on, offers it on the question's card; for any other it is a question like the rest.
    places = {name: True for name, asked in (("on_page", on_page), ("on_screen", on_screen)) if asked}
    token = QUESTION_EXTRA.set({**(QUESTION_EXTRA.get() or {}), **places})
    try:
        answer = ask_text(message, options)
    except (KeyboardInterrupt, EOFError):
        return "SYSTEM EVENT: The user cancelled the question. Continue according to the user's existing instructions."
    finally:
        QUESTION_EXTRA.reset(token)
    if not str(answer or "").strip():
        return "SYSTEM EVENT: The user refused to answer. Do not ask the same question again; continue using available information."
    if answer.startswith("SYSTEM EVENT:"):
        return answer  # the host answered for an absent user (the question timed out)
    return f"User replied: {answer}"


def offer_places(there: bool) -> None:
    """For a host with a page to point at and a screen to select on. It says so before the agent is made, and the same for
    the whole of a chat: another description would cost the model server its cache of the conversation."""
    ask_user_tool.args_schema = AskUserPlaces if there else AskUserArgs


async def _ask_user_async(question: str, reason: str = "", options: list[str] | None = None, on_page: bool = False, on_screen: bool = False) -> str:
    # The wait for the user runs in a thread, so the event loop is not held up.
    return await asyncio.to_thread(ask_user, question, reason, options, on_page, on_screen)


ask_user_tool = StructuredTool(name="ask_user", description=DESCRIPTION, args_schema=AskUserArgs,
                               func=ask_user, coroutine=_ask_user_async)
