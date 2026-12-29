"""The user's y/n/a/r before a tool acts, and the agent's questions to the user.

What the user reads comes from the translations (agent_sim/locales, through i18n.t) when it is
shown, so an app that chooses the language after start-up still gets its own. What the model reads
back after a refusal is English.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import wraps
from contextlib import contextmanager
from contextvars import ContextVar
import threading
import json
from typing import Any, Callable

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt
from rich.text import Text

from agent_sim.core.i18n import t

console = Console()
_prompt_lock = threading.RLock()
_permission_lock = threading.RLock()
_session_allowed_tools: set[Callable[..., Any]] = set()
_session_scoped_calls: set[tuple[Callable[..., Any], str]] = set()
_active_prompts = 0

DENIED = "The user declined this action."
# After every refusal: it is about the result, not about the one tool that asked. Without this a
# model takes "declined" for an obstacle and writes the same file with a shell command.
NO_WORKAROUND = ("This is the user's decision, not an error. Do not get the same result another way: not with "
                 "another tool, a shell command, a script, a patch, a background task or a subagent. Go on with "
                 "the rest of the task without it; if the task cannot be done without it, tell the user what is "
                 "left undone or ask them how to proceed.")
# Facts a question carries for the host program beside its text: the local address a card can
# allow always ({"local_address": "host:port"}).
QUESTION_EXTRA: ContextVar[dict | None] = ContextVar("question_extra", default=None)


def ask_again(tools) -> None:
    """These tools were allowed for the session ("a" on a card), and are not any more: the next call asks."""
    with _permission_lock:
        _session_allowed_tools.difference_update([func for func in _session_allowed_tools if getattr(func, "_confirms", "") in tools])


def confirmation_active() -> bool:
    return _active_prompts > 0


@contextmanager
def prompt_transaction():
    """Keep the whole question/reason transaction separate from other tool output."""
    global _active_prompts
    from agent_sim.ui.console import suspend_stream_ui
    with _prompt_lock, suspend_stream_ui():
        _active_prompts += 1
        try:
            yield
        finally:
            _active_prompts -= 1


@dataclass(frozen=True)
class ConfirmationDecision:
    approved: bool
    reason: str = ""
    # The question never reached the user (a background subagent, a console that cannot ask):
    # the reason is the program's, not the user's.
    unasked: bool = False

    def __bool__(self) -> bool:
        return self.approved


def denial_message(decision, message: str) -> str:
    """What the model reads after a refusal: a plain n says the result is not wanted by any other
    way either; a reason (r) goes back to the model with it."""
    reason = getattr(decision, "reason", "").strip()
    if getattr(decision, "unasked", False):
        return f"The action was not carried out: {reason}" if reason else message
    if not reason:
        return f"{message}\n{NO_WORKAROUND}"
    return (f"{message}\nThe user's reason or instruction: {reason}\n"
            "The action was not carried out. Follow this instruction as you continue the original task. Do not "
            "repeat the refused call unchanged, and do not get its result another way unless the instruction "
            "asks for that.")


def text_of(value: str | None, **params) -> str:
    """A translation key (as in agent_sim/locales/en.json) in the current language; any other text as it is."""
    from agent_sim.core.i18n import table
    if value and value in table("en"):
        return t(value, **params)
    return value or ""


def _cancelled() -> bool:
    from agent_sim.core.tool_control import _current_tool_call
    from agent_sim.core.run_control import get_active_control

    call = _current_tool_call.get()
    control = get_active_control()
    return bool((call and call.stop_requested.is_set()) or (control and control.cancel.is_set()))


def _answer_words(key: str) -> set[str]:
    """The words that mean the answer in any of the console's languages, lower case."""
    from agent_sim.core.i18n import LANGUAGES, table
    words = ",".join(table(code).get(key, "") for code in LANGUAGES)
    return {word.strip().lower() for word in words.split(",") if word.strip()}


def normalize_answer(value: str) -> str:
    """y, n, a or r from what the user typed: the letters, or the words for them in their language."""
    value = str(value or "").strip().lower()
    if value in ("allowed", "allow", *_answer_words("confirm.wordsAllow")):
        return "a"
    if value in ("yes", *_answer_words("confirm.wordsYes")):
        return "y"
    if value in ("no", *_answer_words("confirm.wordsNo")):
        return "n"
    if value in ("reason", *_answer_words("confirm.wordsReason")):
        return "r"
    return value


class ToolStopped(Exception):
    """Ctrl+K on a question: this call is stopped, and the turn goes on."""


def somebody_there() -> bool:
    """Whether a person sits at the console: a line of a script or of a pipe is not one."""
    from agent_sim.ui.live_keys import at_terminal
    return at_terminal()


class _Asked(Prompt):
    """A question of the console, answered on a line of its own that Ctrl+C leaves at once."""

    @classmethod
    def get_input(cls, console, prompt, password, stream=None):
        if not somebody_there():
            return console.input(prompt, password=password, stream=stream)
        from agent_sim.ui.live_keys import read_line
        return read_line(prompt, console)


class _ActionPrompt(_Asked):
    def on_validate_error(self, value, error):
        """Rich itself says it in English only."""
        key = "tui.typeAllow" if "a" in self.choices else "tui.type" if "r" in self.choices else ""
        self.console.print(t(key) if key else " / ".join(self.choices), markup=False)

    def process_response(self, value: str) -> str:
        return super().process_response(normalize_answer(value))


def _let_the_keyboard_rest() -> None:
    """The question is on the screen: what is being typed was not meant for it."""
    from agent_sim.ui.console import question_shown
    question_shown(_cancelled)


def _stop_turn() -> None:
    """Ctrl+C on a question: the answer is no, and the turn stops with it."""
    from agent_sim.core.run_control import get_active_control
    control = get_active_control()
    if control is not None and control.running:
        control.request_cancel()


def _stop_call() -> None:
    from agent_sim.core.tool_control import _current_tool_call
    call = _current_tool_call.get()
    if call is not None:
        call.request_stop("The user stopped the tool (Ctrl+K).")


def confirm_action(message: str, title: str | None = None, default: bool = True,
                   is_allowed=None, allow_session: Callable[[], None] | None = None,
                   session_scope: str | None = None,
                   color: str = "yellow", prompt_kind: str | None = None) -> ConfirmationDecision:
    with prompt_transaction():
        if _cancelled():
            return ConfirmationDecision(False)
        # A preceding queued question may have granted 'a' while we waited.
        if is_allowed is not None and is_allowed():
            return ConfirmationDecision(True)
        from agent_sim.core.tool_control import _current_tool_call
        call = _current_tool_call.get()
        if call is not None:
            message = f"{t('confirm.toolCall', name=call.name, id=call.call_id)}\n\n{message}"
        return _confirm_action(message, title or t("confirm.title"), default, is_allowed, allow_session,
                               session_scope or t("confirm.scopeTool"), color, prompt_kind)


def _confirm_action(message, title, default, is_allowed, allow_session, session_scope, color, prompt_kind):
    """y once, n refuse, a allow this tool for the session, r refuse with a reason."""
    from agent_sim.ui.prompt_bridge import request
    from agent_sim.core.permissions import get_permission_context

    if get_permission_context().avoid_permission_prompts:
        return ConfirmationDecision(False, "A background subagent cannot ask the user for permission.", unasked=True)

    choices = ["y", "n", "a", "r"] if allow_session else ["y", "n", "r"]
    legend = t("confirm.legendOnce")
    if allow_session:
        legend += "\n" + t("confirm.legendAllow", scope=session_scope)
    legend += "\n" + t("confirm.legendReason")

    def decide(answer, read_reason):
        if _cancelled():
            return ConfirmationDecision(False)
        # bool results remain compatible with live /mcp allow and older prompt handlers.
        if isinstance(answer, bool):
            return ConfirmationDecision(answer)
        choice = normalize_answer(str(answer or ("y" if default else "n")))
        if choice == "a" and allow_session is not None:
            allow_session()
            return ConfirmationDecision(True)
        if choice == "r":
            reason = read_reason().strip()
            return ConfirmationDecision(False, reason)
        return ConfirmationDecision(choice == "y")

    try:
        handled, answer = request(prompt_kind or ("tool_confirm" if allow_session else "confirm"),
                                  f"{title}\n{message}\n\n{legend}", default, check=is_allowed)
        if handled:
            def read_reason():
                # The host hears what this typed question is for: the reason of a refusal, not a
                # question of the agent's.
                token = QUESTION_EXTRA.set({"purpose": "deny_reason"})
                try:
                    _, reason = request("text", t("confirm.reasonForAgent"))
                finally:
                    QUESTION_EXTRA.reset(token)
                return str(reason or "")
            return decide(answer, read_reason)
        there = somebody_there()
        default = default and there  # an empty line of a script is no consent
        from agent_sim.ui.console import suspend_stream_ui

        # Keep classic's Live/key reader suspended for both the choice and its reason.
        with _prompt_lock, suspend_stream_ui():
            console.print(Panel(Text(message), title=Text(title, style=color), border_style=color))
            console.print(legend, markup=False)
            _let_the_keyboard_rest()
            try:
                answer = _ActionPrompt.ask(t("confirm.ask"), choices=choices, default="y" if default else "n",
                                           console=console)
            except EOFError:
                if there:
                    raise
                console.print("\n" + t("confirm.nobody"), markup=False)
                return ConfirmationDecision(False, "nobody is at this console to answer the question. Do what can be done "
                                                   "without it, and say what is left undone.", unasked=True)
            return decide(answer, lambda: _Asked.ask(t("confirm.reason"), default="", console=console))
    except KeyboardInterrupt:
        _stop_turn()
        return ConfirmationDecision(False)
    except ToolStopped:
        _stop_call()
        return ConfirmationDecision(False)
    except EOFError:
        return ConfirmationDecision(False)
    except OSError as exc:
        return ConfirmationDecision(False, f"The confirmation could not be shown: {exc}", unasked=True)


def ask_yes(question: str) -> bool:
    """A yes or no of the console's own, between two turns; an empty line, Ctrl+C and Ctrl+D mean yes."""
    with prompt_transaction():
        _let_the_keyboard_rest()
        try:
            return _ActionPrompt.ask(question, choices=["y", "n"], default="y", console=console) != "n"
        except (EOFError, KeyboardInterrupt, ToolStopped):
            return True


def ask_text(message: str, options=None) -> str:
    """options: the answers the agent offers; a host shows them as buttons (the default value of
    a text question carries them), the console as a numbered list. Any other text still counts."""
    with prompt_transaction():
        return _ask_text(message, clean_options(options))


def clean_options(options) -> list[str]:
    if not isinstance(options, (list, tuple)):
        return []
    result = []
    for option in options:
        text = " ".join(str(option or "").split())[:120]
        if text and text not in result:
            result.append(text)
    return result[:8]


def _ask_text(message: str, options=()) -> str:
    from agent_sim.ui.prompt_bridge import request
    from agent_sim.core.permissions import get_permission_context

    if get_permission_context().avoid_permission_prompts:
        return ""

    handled, answer = request("text", message, list(options) or None)
    if handled:
        return str(answer or "")
    from agent_sim.ui.console import suspend_stream_ui

    with suspend_stream_ui():
        console.print(Panel(Text(message), title=t("confirm.agentQuestion"), border_style="green"))
        for number, option in enumerate(options, 1):
            console.print(f"  {number}. {option}", markup=False)
        _let_the_keyboard_rest()
        try:
            answer = _Asked.ask(t("confirm.answerPrompt"), console=console)
        except EOFError:
            if somebody_there():
                return ""
            console.print("\n" + t("confirm.nobody"), markup=False)
            return ("SYSTEM EVENT: Nobody is at this console to answer. Go on with what you know, choose the careful way where it "
                    "matters, and say what you assumed.")
        except ToolStopped:
            _stop_call()
            return ""
        except KeyboardInterrupt:
            _stop_turn()
            return ""
        if answer.strip().isdigit() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1]
        return answer


# Whether a confirmation is asked at all (True in the console).
CONFIRMATION_INTERACTIVE: bool = True


def set_confirmation_interactive(value: bool) -> None:
    """Turn the interactive confirmation on or off."""
    global CONFIRMATION_INTERACTIVE
    CONFIRMATION_INTERACTIVE = value


def require_confirmation(
    message: str | None = None,
    *,
    title: str = "confirm.actionTitle",
    deny_result: str = DENIED,
    skip_if: Callable[[dict[str, Any]], bool] | None = None,
    tool: str | None = None,
    shown: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    whole: tuple[str, ...] = (),
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """
    Decorator: y/n/a/r before the function runs; 'a' answers are kept in memory only.

    Args:
        message: What the user reads: a translation key or text; {name} is filled from the
            function's argument of that name.
        title: The question's title: a translation key or text.
        deny_result: What the model reads when the user refuses (n): English.
        skip_if: True for the bound arguments skips the question (the write-allow list, say).
        shown: The arguments as the user should read them in the message (a default the call will
            really get instead of an empty value); the call itself keeps its own.
        tool: The tool this confirms, when the decorated function is a helper of it
            (edit_file confirms through _edit_confirmed): permission rules, modes such as
            acceptEdits, and the runtime's grant for the call all name the tool.
        whole: The arguments the question shows as they are, however long: the change of a file, which its
            tool has cut by a measure of its own. What is left out here would be approved unseen.
    """
    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        tool_name = func._confirms = tool or func.__name__

        def allowed() -> bool:
            with _permission_lock:
                return func in _session_allowed_tools

        def allow_session() -> None:
            with _permission_lock:
                _session_allowed_tools.add(func)

        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            import inspect
            from agent_sim.core.permissions import allowing, check_tool_permission, get_permission_context, is_call_granted
            sig = inspect.signature(func)
            bound = sig.bind(*args, **kwargs)
            bound.apply_defaults()
            ctx = dict(bound.arguments)
            permission = check_tool_permission(tool_name, ctx)
            if permission.behavior == "deny":
                # A rule or the mode refused it, not the user at a card.
                get_permission_context().denial_count += 1
                return f"Tool call denied: {permission.reason}"
            if is_call_granted(tool_name, ctx) or (permission.behavior == "allow" and permission.explicit):
                return func(*args, **kwargs)
            # 'a' for normal file editing means the tool for this session, as
            # advertised in the menu. Other destructive tools stay argument-scoped.
            from agent_sim.core.tool_meta import get_tool_meta
            destructive = (get_tool_meta(tool_name).destructive and
                           tool_name not in {"write_file", "edit_file", "create_directory"})
            fingerprint = json.dumps(ctx, sort_keys=True, ensure_ascii=False, default=str)

            def allowed_here():
                if permission.behavior == "ask" and permission.explicit:
                    return False
                if allowing(get_permission_context().allow_rules, tool_name, ctx) and check_tool_permission(tool_name, ctx).behavior == "allow":
                    return True  # by a rule that came while this one waited: "until the end of the chat" on the card before it
                with _permission_lock:
                    return (func, fingerprint) in _session_scoped_calls if destructive else allowed()

            def allow_here():
                if destructive:
                    with _permission_lock:
                        _session_scoped_calls.add((func, fingerprint))
                else:
                    allow_session()

            if (not CONFIRMATION_INTERACTIVE and not permission.explicit) or allowed_here():
                return func(*args, **kwargs)

            if skip_if is not None and not (permission.behavior == "ask" and permission.explicit):
                try:
                    if skip_if(ctx):
                        return func(*args, **kwargs)
                except Exception:
                    pass

            def _fmt(name: str, v: Any) -> str:
                s = str(v)
                if len(s) <= 320 or name in whole:
                    return s
                return s[:320] + "\n" + t("confirm.truncated", total=len(s))

            msg = text_of(message) or t("confirm.runTool", name=tool_name)
            told = ctx
            if shown is not None:
                try:
                    told = shown(dict(ctx))
                except Exception:
                    told = ctx
            for k, v in told.items():
                msg = msg.replace("{" + k + "}", _fmt(k, v))

            options = {"session_scope": t("confirm.scopeCall")} if destructive else {}
            token = QUESTION_EXTRA.set({**(QUESTION_EXTRA.get() or {}), "same_call": True}) if destructive else None  # its "a" is worth little
            try:
                decision = confirm_action(msg, title=text_of(title), is_allowed=allowed_here,
                                          allow_session=allow_here, **options)
            finally:
                if token is not None:
                    QUESTION_EXTRA.reset(token)
            if not decision:
                return denial_message(decision, deny_result)
            return func(*args, **kwargs)
        return wrapper
    return decorator
