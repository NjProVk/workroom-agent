"""CLI entry point for agent_sim."""
from __future__ import annotations
import argparse
import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.formatted_text import HTML

# Ensure project root is on path for agent_sim imports
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent_sim.models import get_model, list_models
from agent_sim.core.confirmation import set_confirmation_interactive
from agent_sim.core import fetch_model_info
from agent_sim.core.debug import debug, debug_span, is_debug, set_debug
from agent_sim.core.i18n import t
from agent_sim.core.own_command import own_command, own_name, own_pip

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # named in an annotation only; imported where it is used
    from agent_sim.core.run_control import RunControl

NAME = "Workroom Agent"
STOPPED = 130  # the exit code of a program ended by Ctrl+C


def say(text: str) -> None:
    print(f"[{NAME}] {text}", flush=True)


# The command line ------------------------------------------------------------------------------------------
class _Help(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):
        super().add_usage(usage, actions, groups, prefix if prefix is not None else t("opt.usage") + ": ")


class _Parser(argparse.ArgumentParser):
    """argparse in the console's language, with a word for an option there is none of: argparse itself takes what follows it
    for a command, and names that as the mistake."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, add_help=False, formatter_class=_Help, **kwargs)
        self._positionals.title, self._optionals.title = t("opt.commands"), t("opt.options")
        self.takes_value: dict[str, bool] = {}
        self.option("-h", "--help", action="help", help=t("opt.help"))

    def option(self, *names, **settings):
        action = self.add_argument(*names, **settings)
        self.takes_value.update(dict.fromkeys(action.option_strings, action.nargs != 0))
        return action

    def unknown_option(self, arguments) -> str:
        skip = False
        for argument in arguments:
            if skip or not argument.startswith("-") or " " in argument or argument == "-":
                if not skip and argument in COMMANDS:
                    return ""  # what follows is the command's own
                skip = False
                continue
            name = argument.split("=")[0]
            known = [option for option in self.takes_value if option == name or name.startswith("--") and option.startswith(name)]
            if not known:
                return name
            skip = self.takes_value[known[0]] and "=" not in argument
        return ""

    def error(self, message):
        print(f"{own_name()}: {message}\n{t('opt.see', command=own_command('--help'))}", file=sys.stderr)
        raise SystemExit(2)


COMMANDS = ("chat", "rag", "mcp", "skills")


def parse_args():
    parser = _Parser(prog=own_name(), description=t("opt.about"),
                     usage=f"%(prog)s [{t('opt.options')}] [{'|'.join(COMMANDS)}]")
    option, switch = parser.option, argparse.BooleanOptionalAction
    option("--mode", choices=list_models(), default="agent", help=t("opt.mode"))
    option("--model", default="", metavar="NAME", help=t("opt.model"))
    option("--pick-model", action="store_true", help=t("opt.pickModel"))
    option("--single", default=None, metavar="TEXT", help=t("opt.single"))
    option("--think", action="store_true", help=t("opt.think"))
    option("--no-think", action="store_true", help=t("opt.noThink"))
    option("--rag", action="store_true", help=t("opt.rag"))
    option("--deep-research", action="store_true", dest="deep_research", help=t("opt.deepResearch"))
    option("--plan-read", action="store_true", dest="plan_read", help=t("opt.planRead"))
    option("--no-plan-read", action="store_true", dest="no_plan_read", help=t("opt.noPlanRead"))
    option("--write-allow", action="append", default=[], metavar="DIR", help=t("opt.writeAllow"))
    option("--cmd-allow", action="append", default=[], metavar="CMD", help=t("opt.cmdAllow"))
    option("--cmd-allow-all", action="store_true", dest="cmd_allow_all", help=t("opt.cmdAllowAll"))
    option("--external-access", dest="external_access_mode", choices=("ask", "allow", "deny"), default=None,
           help=t("opt.externalAccess"))
    option("--mcp", action="store_true", help=t("opt.mcp"))
    option("--mcp-no-confirm", action="store_true", dest="mcp_no_confirm", help=t("opt.mcpNoConfirm"))
    option("--pick-mcp", action="store_true", dest="pick_mcp", help=t("opt.pickMcp"))
    option("--mcp-only", nargs="+", default=[], metavar="NAME", dest="mcp_only", help=t("opt.mcpOnly"))
    option("--mcp-skip", nargs="+", default=[], metavar="NAME", dest="mcp_skip", help=t("opt.mcpSkip"))
    option("--skills", action="store_true", dest="skills", help=t("opt.skills"))
    option("--no-skills", action="store_true", dest="no_skills", help=t("opt.noSkills"))
    option("--tools-memory", action="store_true", dest="tools_memory", help=t("opt.toolsMemory"))
    option("--persistent-memory", action="store_true", dest="persistent_memory", help=t("opt.persistentMemory"))
    option("--context-compression", dest="context_compression_enabled", action=switch, default=None,
           help=t("opt.contextCompression"))
    option("--full-tools-and-skills", action=switch, default=None, help=t("opt.fullTools"))
    option("--debug", "-v", action="store_true", dest="debug", help=t("opt.debug"))

    def commands(parent, dest, required=False):
        return parent.add_subparsers(dest=dest, required=required, prog=parent.prog, title=t("opt.commands"))

    top = commands(parser, "command")
    top.add_parser("chat", help=t("sub.chat"))

    rag = commands(top.add_parser("rag", help=t("sub.rag")), "rag_cmd", required=True)
    rag.add_parser("list", help=t("sub.ragList"))
    rag.add_parser("edit", help=t("sub.ragEdit"))
    search = rag.add_parser("search", help=t("sub.ragSearch"))
    search.add_argument("query")
    search.add_argument("-k", type=int, default=None)
    update = rag.add_parser("update", help=t("sub.ragUpdate"))
    update.add_argument("doc_id")
    update.add_argument("path")
    rag.add_parser("ingest", help=t("sub.ragIngest")).add_argument("path")
    rag.add_parser("delete", help=t("sub.ragDelete")).add_argument("id_or_name")

    mcp = commands(top.add_parser("mcp", help=t("sub.mcp")), "mcp_cmd", required=True)
    allow = commands(mcp.add_parser("allow", help=t("sub.mcpAllow")), "allow_cmd", required=True)
    allow.add_parser("list", help=t("sub.mcpAllowList"))
    allow.add_parser("edit", help=t("sub.mcpAllowEdit"))
    allow.add_parser("add", help=t("sub.mcpAllowAdd")).add_argument("tool_name")
    allow.add_parser("remove", help=t("sub.mcpAllowRemove")).add_argument("tool_name")
    mcp.add_parser("servers", help=t("sub.mcpServers"))

    skills = commands(top.add_parser("skills", help=t("sub.skills")), "skills_cmd", required=True)
    skills.add_parser("list", help=t("sub.skillsList"))
    skills.add_parser("show", help=t("sub.skillsShow")).add_argument("name")
    install = skills.add_parser("install", help=t("sub.skillsInstall"))
    install.add_argument("source")
    install.add_argument("--user", action="store_true", help=t("sub.skillsUser"))
    install.add_argument("--name", dest="skill_name", default=None, help=t("sub.skillsName"))
    uninstall = skills.add_parser("uninstall", help=t("sub.skillsUninstall"))
    uninstall.add_argument("name")
    uninstall.add_argument("--user", action="store_true", dest="user", help=t("sub.skillsUser"))
    skills.add_parser("path", help=t("sub.skillsPath"))

    wrong = parser.unknown_option(sys.argv[1:])
    if wrong:
        import difflib
        near = difflib.get_close_matches(wrong, parser.takes_value, 2)
        parser.error(t("opt.unknown", name=wrong) + (" " + t("settings.near", name=", ".join(near)) if near else ""))
    return parser.parse_args()


# The console's slash commands, described in the user's language (ui/slash_commands.py).
from agent_sim.ui.slash_commands import described as command_descriptions  # noqa: E402


class SlashCommandCompleter(Completer):
    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        # Suggest slash commands for any prefix starting with /
        if not text.startswith("/"):
            return
        if " " in text:
            return
        text_lower = text.lower()
        for cmd, desc in command_descriptions().items():
            if cmd.startswith(text_lower):
                yield Completion(
                    cmd,
                    start_position=-len(text),
                    display=cmd,
                    display_meta=desc,
                )


LEAVE_AGAIN = 2.0  # seconds in which a second Ctrl+C on an empty line leaves


def _introduce(mode: str, model: str, control, info) -> None:
    """What this console works with: the mode, the model, the folder, and what is wrong with the model's server already."""
    from agent_sim.core.project_path import shown_folder
    from agent_sim.ui import notices

    say(t("console.mode", mode=mode, model=model))
    say(t("console.folder", path=shown_folder()))
    problem = getattr(info, "problem", "")
    if problem:
        told = t(f"refused.{problem}") + (" (--pick-model)" if problem == "model" else "")
        print(f"\n⚠ {told}\n  {notices.where(control.model_name)}")


async def run_loop(
    mode_name: str,
    use_rag: bool,
    model: str | None = None,
    use_think: bool | None = None,
    mcp_tools: list | None = None,
    single_message: str | None = None,
    tools_memory: bool = False,
    persistent_memory: bool = False,
    deep_research: bool = False,
    use_skills: bool | None = None,
    plan_read: bool | None = None,
    mode=None,
    control: RunControl | None = None,
):
    from agent_sim.core import get_settings
    from agent_sim.ui.live_keys import keep_terminal

    keep_terminal()
    if use_think is None:
        use_think = get_settings().use_think
    if use_skills is None:
        use_skills = get_settings().skills_enabled
    if plan_read is None:
        plan_read = get_settings().plan_read

    if mode is None:
        say(t("console.loadingMode", mode=mode_name))
        with debug_span(f"import model {mode_name}"):
            ModelClass = get_model(mode_name)
        kwargs = {"model": model, "use_think": use_think}
        if mode_name == "agent":
            kwargs["use_rag"] = use_rag
            kwargs["mcp_tools"] = mcp_tools or None
            kwargs["tools_memory"] = tools_memory
            kwargs["persistent_memory"] = persistent_memory
            kwargs["deep_research"] = deep_research
            kwargs["use_skills"] = use_skills
            kwargs["plan_read"] = plan_read
        elif mode_name == "orchestrator":
            kwargs["mcp_tools"] = mcp_tools or None
            kwargs["tools_memory"] = tools_memory
            kwargs["persistent_memory"] = persistent_memory
            kwargs["deep_research"] = deep_research
            kwargs["use_skills"] = use_skills
        with debug_span(f"create model {mode_name}"):
            mode = ModelClass(**kwargs)
        # The plan is asked with the beginning the work is asked with: the server reads a conversation once, not twice a message.
        from agent_sim.embed import set_shared_plan_prefix
        set_shared_plan_prefix(mode, True)

    from agent_sim.core.run_control import RunControl
    from agent_sim.ui.session import build_idle_session, run_turn

    control = control or RunControl(ui_mode=get_settings().ui_mode)
    if not getattr(control, "_ui_initialized", False):
        control.ui_mode = get_settings().ui_mode
        control._ui_initialized = True
    from agent_sim.core.chat_commands import handle_chat_control
    from agent_sim.ui.slash_commands import only_between_answers

    def runtime_command(text):
        response = handle_chat_control(text, mode, control)
        # While the answer is being stopped a command waits in the message line, as a message does.
        return only_between_answers(text) if response is None and control.running and not control.cancelled else response

    control.runtime_command_handler = runtime_command
    control.takes_messages = mode_name not in ("chat", "debug")
    from agent_sim.core.hooks import dispatch
    dispatch("session_start", {"mode": mode_name, "model": model or "default"})
    with debug_span("fetch_model_info"):
        info = getattr(mode, "_model_info", None) or fetch_model_info(preferred_id=model)
    control.update_stats(
        model_name=info.display_name or model or "default",
        ctx_limit=info.ctx_limit or 0,
    )
    if hasattr(mode, "memory"):
        mode.memory.set_context_limit(control.ctx_limit or get_settings().model_context_tokens)

    with_tools = mode_name in ("agent", "orchestrator")
    _introduce("".join((
        mode_name,
        " + RAG" if use_rag and mode_name == "agent" else "",
        " + MCP" if mcp_tools and with_tools else "",
        " + tools-mem" if tools_memory else "",
        " + persist-mem" if persistent_memory else "",
        (" + Skills" if use_skills else " [no-skills]") if with_tools else "",
        " + plan-read" if mode_name == "agent" and plan_read else "",
        " [debug]" if is_debug() else "",
    )), "".join((
        control.model_name,
        f" [ctx {control.ctx_limit}]" if control.ctx_limit else "",
        " [think]" if use_think else "",
    )), control, info)

    async def _handle_user_text(user_input: str) -> bool:
        """Return False to exit loop."""
        response = control.handle_runtime_command(user_input)
        if response is not None:
            print(response)
            return True
        if user_input.lower() in ("exit", "quit", "/exit", "/quit"):
            return False

        if user_input.startswith("/"):
            from agent_sim.ui.slash_commands import handle_slash
            return handle_slash(user_input, mode, mode_name, cmd_skills_list)

        print("\n" + t("console.assistant"))
        try:
            from agent_sim.core.working_memory import tap_stream

            await run_turn(tap_stream(mode.stream(user_input), mode), session, control)
        except (asyncio.CancelledError, KeyboardInterrupt, SystemExit):
            _keep_what_was_written(mode, control)
            raise
        except Exception as e:
            print("\n✖ " + t("error", error=e))
            if mode_name == "debug":
                import traceback
                traceback.print_exc()
        return True

    if single_message:
        session = None
        await _handle_user_text(single_message)
        return mode, control

    print("\n" + t("console.hello") + "\n" + t("help.whileWorking") + " " + t("keys.hint") + "\n")
    session = build_idle_session(completer=SlashCommandCompleter())
    draft, waiting, asked_to_leave = "", [], 0.0
    while True:
        if waiting:  # sent after the agent's last step: it goes now, as it would have then
            user_input, waiting = "\n\n".join(waiting), []
            print(f"\n{t('console.you')} {user_input}")
        else:
            try:
                prompt_text = HTML("<b><ansicyan>{}</ansicyan></b> ").format(t("console.you"))
                user_input = await session.prompt_async(
                    prompt_text,
                    bottom_toolbar=control.toolbar_parts,
                    default=draft,
                )
                user_input, draft = user_input.strip(), ""
            except EOFError:
                print()
                break
            except KeyboardInterrupt:
                draft, now = "", time.monotonic()
                if now - asked_to_leave < LEAVE_AGAIN:
                    break
                asked_to_leave = now
                print(t("keys.leaveAgain"))
                continue

        if not user_input:
            continue

        keep = await _handle_user_text(user_input)
        if not keep:
            break
        draft, control.draft = control.draft, ""
        waiting, control.left_over = control.left_over, []
        if control.outcome:  # stopped or failed: what was written waits for the person's Enter
            draft, waiting = "\n\n".join([*waiting, *([draft] if draft else [])]), []

    await _background_at_the_end()
    print(t("console.bye"))
    return mode, control


def _keep_what_was_written(mode, control) -> None:
    """The program ends in the middle of an answer (Ctrl+C twice at once, the terminal is closed): what there was of it goes into the
    saved conversation, where the message would stand without any."""
    from agent_sim.core.plain_answer import INTERRUPTED
    from agent_sim.core.session_history import save_session_snapshot
    memory = getattr(mode, "memory", None)
    kept = memory.get_all() if memory is not None else []
    if kept and getattr(kept[-1], "type", "") == "human":
        memory.add_assistant("\n\n".join(filter(None, [control.partial_content, INTERRUPTED])))
        save_session_snapshot(mode)


async def _background_at_the_end() -> None:
    """A command the agent left running would go on after the console, with nobody to stop it: the person decides."""
    from agent_sim.core.background_tasks import background_tasks
    from agent_sim.core.confirmation import ask_yes, somebody_there

    running = background_tasks.running()
    if not running:
        return
    print("\n" + t("leave.running"))
    for task in running:
        print(f"  {task.description or task.label} (pid {task.process.pid})")
    if somebody_there() and not await asyncio.to_thread(ask_yes, t("leave.stop")):
        background_tasks.keep(running)
        print(t("leave.kept"))
        return
    await asyncio.to_thread(background_tasks.stop_all)
    print(t("leave.stopped"))


# Commands of the command line ----------------------------------------------------------------------------------
def cmd_rag_list():
    from agent_sim.rag import RAGManager
    docs = RAGManager().list_documents()
    if not docs:
        print(t("rag.none"))
        return
    for d in docs:
        print(f"  {d['doc_id']} | {d['filename']} | {t('rag.chunks')}: {d['chunk_count']}")


def cmd_rag_ingest(path: str):
    from agent_sim.rag import RAGManager
    result = RAGManager().ingest(path)
    print(t("rag.added", name=result["filename"], count=result["chunk_count"]))


def cmd_rag_delete(id_or_name: str):
    from agent_sim.rag import RAGManager
    print(t("rag.deleted", count=RAGManager().delete(id_or_name)))


def cmd_rag_edit() -> int:
    """The editor is a window: a console may well be where none can open."""
    try:
        from agent_sim.rag.editor import open_editor
        open_editor()
    except Exception as error:
        if type(error).__name__ not in ("ModuleNotFoundError", "ImportError", "TclError"):
            raise
        print(t("rag.noWindow", error=error, command=own_command("rag list")), file=sys.stderr)
        return 1
    return 0


def cmd_mcp_allow_edit():
    from shutil import which
    from agent_sim.mcp_client import get_mcp_allow_list_path
    path = get_mcp_allow_list_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_file():
        path.write_text("", encoding="utf-8")
    print(path)
    if sys.platform == "win32":
        os.startfile(str(path))
        return
    editor = next((name for name in (os.environ.get("VISUAL"), os.environ.get("EDITOR"), "nano", "vi") if name and which(name.split()[0])), "")
    if editor:
        subprocess.run([*editor.split(), str(path)])


def cmd_mcp_allow_list():
    from agent_sim.mcp_client import load_mcp_allow_list
    items = sorted(load_mcp_allow_list())
    if not items:
        print(t("mcp.allowNone", command=own_command("mcp allow add NAME")))
        return
    for name in items:
        print(f"  {name}")


def cmd_mcp_allow_add(tool_name: str):
    from agent_sim.mcp_client import add_to_allow_list
    print(t("mcp.allowAdded" if add_to_allow_list(tool_name) else "mcp.allowThere", name=tool_name))


def cmd_mcp_allow_remove(tool_name: str):
    from agent_sim.mcp_client import remove_from_allow_list
    print(t("mcp.allowRemoved" if remove_from_allow_list(tool_name) else "mcp.allowMissing", name=tool_name))


def cmd_mcp_servers():
    from agent_sim.core.bundled_servers import bundled_servers, example
    from agent_sim.mcp_client.client import get_mcp_servers_config_path, mcp_servers_from_config
    path = get_mcp_servers_config_path()
    print(t("mcp.file", path=path))
    if not path.exists():
        print(t("mcp.noFile") + "\n" + example())
        own = [name for name in ("network", "browser") if name in bundled_servers()]
        if own:
            print(t("mcp.nameIsEnough", names=", ".join(own)))
        return
    for server_name, server_config in mcp_servers_from_config().items():
        print(f"  {server_name}: {server_config}")


def cmd_skills_list():
    from agent_sim.core.skills import list_skills

    skills = list_skills()
    if not skills:
        print(t("skill.none", command=own_command("skills install <path|github-url>")))
        return
    for s in skills:
        flag = " [manual]" if s.disable_model_invocation else ""
        print(f"  {s.name}{flag}  ({s.source})  {s.path}")
        print(f"    {s.description}")


def cmd_skills_show(name: str) -> int:
    from agent_sim.core.skills import get_skill, load_skill_body

    skill = get_skill(name)
    if skill is None:
        print(t("skill.notFound", name=name), file=sys.stderr)
        return 1
    print(f"{skill.name}{' [manual]' if skill.disable_model_invocation else ''}  ({skill.source})  {skill.path}")
    print(skill.description)
    print("---")
    print(load_skill_body(name))
    return 0


def cmd_skills_install(source: str, *, user: bool = False, name: str | None = None) -> int:
    from agent_sim.core.skills import SkillInstallError, install_skill

    try:
        installed = install_skill(source, user=user, name=name)
    except SkillInstallError as e:
        print(t("skill.installFailed", error=e), file=sys.stderr)
        return 1
    for s in installed:
        print(t("skill.installed", name=s.name, path=s.path))
    return 0


def cmd_skills_uninstall(name: str, *, user: bool | None = None) -> int:
    from agent_sim.core.skills import SkillInstallError, uninstall

    try:
        path = uninstall(name, user=user)
    except SkillInstallError as e:
        print(t("error", error=e), file=sys.stderr)
        return 1
    print(t("skill.removed", name=name, path=path))
    return 0


def cmd_skills_path():
    from agent_sim.core.skills.registry import skills_search_paths

    for root, source in skills_search_paths():
        exists = "ok" if root.is_dir() else "missing"
        print(f"  [{source}] {root}  ({exists})")


def run_command(args) -> int | None:
    """rag, mcp and skills: a command of its own, without a conversation."""
    if args.command == "rag":
        if args.rag_cmd == "list":
            return cmd_rag_list()
        if args.rag_cmd == "ingest":
            return cmd_rag_ingest(args.path)
        if args.rag_cmd == "delete":
            return cmd_rag_delete(args.id_or_name)
        if args.rag_cmd == "edit":
            return cmd_rag_edit()
        from agent_sim.rag import RAGManager
        if args.rag_cmd == "search":
            print("\n\n".join(RAGManager().search(args.query, k=args.k)) or t("rag.noMatches"))
        elif args.rag_cmd == "update":
            result = RAGManager().update_from_file(args.doc_id, args.path)
            print(t("rag.added", name=result["filename"], count=result["chunk_count"]))
        return 0
    if args.command == "mcp":
        if args.mcp_cmd == "servers":
            return cmd_mcp_servers()
        if args.allow_cmd == "list":
            return cmd_mcp_allow_list()
        if args.allow_cmd == "edit":
            return cmd_mcp_allow_edit()
        return (cmd_mcp_allow_add if args.allow_cmd == "add" else cmd_mcp_allow_remove)(args.tool_name)
    if args.skills_cmd == "list":
        return cmd_skills_list()
    if args.skills_cmd == "show":
        return cmd_skills_show(args.name)
    if args.skills_cmd == "install":
        return cmd_skills_install(args.source, user=args.user, name=args.skill_name)
    if args.skills_cmd == "uninstall":
        return cmd_skills_uninstall(args.name, user=True if args.user else None)
    return cmd_skills_path()


def apply_runtime_options(args):
    """Only explicitly supplied CLI flags override the loaded config for this run."""
    from agent_sim.core.config import get_settings
    settings = get_settings()
    for name in ("context_compression_enabled", "full_tools_and_skills", "external_access_mode"):
        value = getattr(args, name, None)
        if value is not None:
            setattr(settings, name, value)
    if getattr(args, "full_tools_and_skills", None) is True:
        settings.deferred_tools_enabled = False
    return settings


def _speak_utf8() -> None:
    """Into a file or a pipe Windows writes in its old code page, and the first sign beyond it would end the program."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8", errors="replace")


def _single_message(text: str | None) -> str | None:
    """--single takes a message, or the name of a text file with it."""
    if text is None:
        return None
    try:
        if Path(text).is_file():
            text = Path(text).read_text(encoding="utf-8-sig")
    except (OSError, ValueError):  # a message is often longer than a file's name may be
        pass
    return text.strip()


def main() -> int:
    from agent_sim.core.config import SettingsError
    _speak_utf8()
    args = parse_args()
    set_debug(bool(args.debug))
    from agent_sim.core.child_env import programs_from_path_only
    programs_from_path_only()
    try:
        settings = apply_runtime_options(args)
    except SettingsError as error:
        say(str(error))
        return 2
    if args.command in ("rag", "mcp", "skills"):
        try:
            return run_command(args) or 0
        except ModuleNotFoundError as error:
            if args.command != "rag":
                raise
            needed = Path(__file__).resolve().parent / "requirements-rag.txt"
            print(t("rag.packages", error=error, command=own_pip(f'install -r "{needed}"')), file=sys.stderr)
        except Exception as error:
            if args.debug:
                raise
            print(t("error", error=error), file=sys.stderr)
        return 1

    single_msg = _single_message(args.single)
    if single_msg == "":
        say(t("console.singleEmpty"))
        return 2
    set_confirmation_interactive(True)
    if is_debug():
        debug(f"mode={args.mode} host={settings.ollama_host} model={settings.model}")

    model = args.model.strip() or None
    if args.pick_model:
        from agent_sim.ui.model_picker import pick_model_interactive

        model = pick_model_interactive()
        if model is None:
            return 1

    use_think = True if args.think else False if args.no_think else None
    use_skills = False if args.no_skills else True if args.skills else None  # None: as in the settings
    plan_read = False if args.no_plan_read else True if args.plan_read else None

    # questionary.ask() uses asyncio.run — must run BEFORE our event loop starts
    with_tools = args.mode in ("agent", "orchestrator")
    want_mcp = bool(args.mcp or args.pick_mcp or args.mcp_only or args.mcp_skip) and with_tools
    mcp_enabled, mcp_skipped = args.mcp_only or None, args.mcp_skip or None
    if args.pick_mcp and with_tools:
        from agent_sim.mcp_client.client import list_mcp_server_names, split_mcp_names
        from agent_sim.ui.mcp_picker import pick_mcp_servers_interactive

        names = list_mcp_server_names()
        if args.mcp_only:
            only_set = {n.lower() for n in split_mcp_names(args.mcp_only)}
            names = [n for n in names if n.lower() in only_set]
        selected = pick_mcp_servers_interactive(names)
        if selected is None:
            print("[MCP] " + t("mcp.pickerCancelled"))
            want_mcp = False
        else:
            mcp_enabled = selected
            print("[MCP] " + t("mcp.thisRun", names=", ".join(selected) or t("mcp.empty")))

    from agent_sim.core.run_control import RunControl
    control = RunControl()

    async def run_everything() -> int:
        # /set-project moves this console alone: the folder it tells its MCP servers of is kept in its own session.
        from agent_sim.core import paths, tool_results
        paths.configure(own_project=tool_results.get_session_dir(create=False) / "project-folder.txt")

        mcp_tools = None
        if want_mcp:
            try:
                from agent_sim.mcp_client.client import get_mcp_tools
                with debug_span("load MCP tools"):
                    mcp_tools = await get_mcp_tools(
                        require_confirmation=not args.mcp_no_confirm,
                        enabled=mcp_enabled,
                        skipped=mcp_skipped,
                    )
                if not mcp_tools:
                    say(t("mcp.noTools"))
            except ImportError as e:
                say(t("mcp.noPackage", error=e))
            except Exception as e:
                say(t("mcp.notLoaded", error=e))
                mcp_tools = []

        for allow_dir in args.write_allow:
            try:
                from agent_sim.core.write_allow import add_write_allow

                say(t("writeAllow.added", path=add_write_allow(allow_dir)))
            except (FileNotFoundError, NotADirectoryError, OSError) as e:
                say(f"--write-allow {allow_dir}: " + t("error", error=e))
        if args.cmd_allow_all:
            from agent_sim.core.cmd_allow import allow_all_commands

            allow_all_commands(True)
            say(t("cmdAllow.all"))
        elif args.cmd_allow:
            from agent_sim.core.cmd_allow import add_cmd_allow, list_cmd_allow

            for cmd_name in args.cmd_allow:
                add_cmd_allow(cmd_name)
            say(t("cmdAllow.now", names=", ".join(list_cmd_allow())))

        await run_loop(
            args.mode,
            args.rag,
            model=model,
            use_think=use_think,
            mcp_tools=mcp_tools,
            single_message=single_msg,
            tools_memory=args.tools_memory,
            persistent_memory=args.persistent_memory,
            deep_research=args.deep_research,
            use_skills=use_skills,
            plan_read=plan_read,
            control=control,
        )
        # A script asks the exit code whether its message was answered.
        return 0 if single_msg is None or not control.outcome else STOPPED if control.outcome == "cancelled" else 1

    from agent_sim.core.background_tasks import background_tasks
    from agent_sim.ui.session import ends_with_the_terminal
    try:
        with ends_with_the_terminal(control):
            return asyncio.run(run_everything())
    finally:
        background_tasks.stop_all()  # whichever way the console ended, but for those the person let go on


if __name__ == "__main__":
    raise SystemExit(main())
