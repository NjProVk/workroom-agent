"""CLI entry point for agent_sim."""
from __future__ import annotations
import argparse
import asyncio
import json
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
from agent_sim.core import fetch_model_info, set_files_base_path
from agent_sim.core.debug import debug, debug_span, is_debug, set_debug
from agent_sim.core.i18n import t

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # named in an annotation only; imported where it is used
    from agent_sim.core.run_control import RunControl


def parse_args():
    parser = argparse.ArgumentParser(description="Agent Sim — CLI AI agent (LangChain + ChromaDB)")
    parser.add_argument("--context-compression", dest="context_compression_enabled",
        action=argparse.BooleanOptionalAction, default=None,
        help="Automatically summarize large context and replace large tool results with file previews. Default: config.ini, off.")
    parser.add_argument("--full-tools-and-skills", action=argparse.BooleanOptionalAction, default=None,
        help="Send full connected tool schemas and skill descriptions. Disable to use deferred schemas and a budgeted skill catalogue. Default: config.ini, on.")
    parser.add_argument("--external-access", dest="external_access_mode", choices=("ask", "allow", "deny"), default=None,
        help="Outside-sandbox path policy. ask supports permanent per-tool a grants; allow/deny always permit/refuse external paths. Default: config.ini, ask.")
    parser.add_argument(
        "--mode",
        choices=list_models(),
        default="agent",
        help="Model: agent, orchestrator, chat, debug. Custom models in models/ auto-discovered.",
    )
    parser.add_argument(
        "--rag",
        action="store_true",
        help="Enable RAG search tool (agent mode only)",
    )
    parser.add_argument(
        "--mcp",
        action="store_true",
        help="Enable MCP servers (agent/orchestrator modes). Tools require y/n unless in allow list.",
    )
    parser.add_argument(
        "--mcp-no-confirm",
        action="store_true",
        dest="mcp_no_confirm",
        help="Do not ask y/n for MCP tool calls this run (all allowed for session).",
    )
    parser.add_argument(
        "--pick-model",
        action="store_true",
        help="Interactive model picker from Ollama (arrows + Enter)",
    )
    parser.add_argument(
        "--think",
        action="store_true",
        help="Enable extended thinking mode (Qwen3, DeepSeek R1, etc.)",
    )
    parser.add_argument(
        "--no-think",
        action="store_true",
        help="Disable thinking mode (default for most models)",
    )
    parser.add_argument(
        "--single",
        default="",
        help="Execute message command",
    )
    parser.add_argument(
        "--tools-memory",
        action="store_true",
        dest="tools_memory",
        help="Enable remembering and querying past tool calls across conversation turns.",
    )
    parser.add_argument(
        "--persistent-memory",
        action="store_true",
        dest="persistent_memory",
        help=(
            "Keep a session journal of thoughts, tool calls and results, "
            "and auto-inject it into every agent turn. "
            "Separate from --tools-memory (that one only adds the recall_past_tools tool)."
        ),
    )
    parser.add_argument(
        "--debug",
        "-v",
        action="store_true",
        dest="debug",
        help="Timed logs for startup, each MCP server, and tool/LLM steps (stderr). "
             "Use this when the agent sits 30s+ with no output.",
    )
    parser.add_argument(
        "--pick-mcp",
        action="store_true",
        dest="pick_mcp",
        help="Interactive MCP server picker for this run only (does not edit mcp_servers.json).",
    )
    parser.add_argument(
        "--mcp-only",
        nargs="+",
        default=[],
        metavar="NAME",
        dest="mcp_only",
        help="Enable only these MCP servers this run (comma or space). File unchanged.",
    )
    parser.add_argument(
        "--mcp-skip",
        nargs="+",
        default=[],
        metavar="NAME",
        dest="mcp_skip",
        help="Skip these MCP servers this run. File unchanged.",
    )
    parser.add_argument(
        "--deep-research",
        action="store_true",
        dest="deep_research",
        help="Enable deep research mode with more comprehensive analysis and multi-step reasoning.",
    )
    parser.add_argument(
        "--skills",
        action="store_true",
        dest="skills",
        help="Enable skills catalog + load_skill tool (default from config, usually on).",
    )
    parser.add_argument(
        "--no-skills",
        action="store_true",
        dest="no_skills",
        help="Disable skills for this run.",
    )
    parser.add_argument(
        "--plan-read",
        action="store_true",
        dest="plan_read",
        help=(
            "Agent mode: during planning, allow read-only file tools "
            "(list_directory, read_file, grep_search, find_files, get_file_stats). "
            "Default from config (usually off)."
        ),
    )
    parser.add_argument(
        "--no-plan-read",
        action="store_true",
        dest="no_plan_read",
        help="Disable planning-phase file reads for this run.",
    )
    parser.add_argument(
        "--write-allow",
        action="append",
        default=[],
        metavar="DIR",
        help=(
            "Allow write_file/edit_file under DIR (and subfolders) without y/n confirm. "
            "Repeatable. Handy for orchestrator bulk writes. "
            "In chat: /write-allow <path> or /write-allow-project"
        ),
    )
    parser.add_argument(
        "--cmd-allow",
        action="append",
        default=[],
        metavar="CMD",
        help=(
            "Allow console command name without y/n (e.g. node, npm, cd). Repeatable. "
            "Use --cmd-allow-all for every console command. "
            "In chat: /cmd-allow node npm  or  /cmd-allow-all"
        ),
    )
    parser.add_argument(
        "--cmd-allow-all",
        action="store_true",
        dest="cmd_allow_all",
        help="Allow ALL console commands without y/n confirmation.",
    )

    subparsers = parser.add_subparsers(dest="command", help="Commands")
    subparsers.add_parser("chat", help="Run chat loop (default)")

    rag_parser = subparsers.add_parser("rag", help="RAG database management")
    rag_sub = rag_parser.add_subparsers(dest="rag_cmd", required=True)
    rag_sub.add_parser("list", help="List documents in RAG")
    rag_sub.add_parser("edit", help="Open the desktop RAG editor")
    search_p = rag_sub.add_parser("search", help="Preview RAG retrieval")
    search_p.add_argument("query")
    search_p.add_argument("-k", type=int, default=None)
    update_p = rag_sub.add_parser("update", help="Replace an existing document from a file")
    update_p.add_argument("doc_id")
    update_p.add_argument("path")
    ingest_p = rag_sub.add_parser("ingest", help="Ingest a file into RAG")
    ingest_p.add_argument("path", help="File path to ingest")
    delete_p = rag_sub.add_parser("delete", help="Delete document by id or filename")
    delete_p.add_argument("id_or_name", help="Document ID or filename")

    mcp_parser = subparsers.add_parser("mcp", help="MCP allow list and config")
    mcp_sub = mcp_parser.add_subparsers(dest="mcp_cmd", help="MCP subcommands")
    allow_p = mcp_sub.add_parser("allow", help="Edit MCP allow list (no y/n for listed tools)")
    allow_sub = allow_p.add_subparsers(dest="allow_cmd", required=True)
    allow_sub.add_parser("list", help="Show tools in allow list")
    allow_sub.add_parser("edit", help="Open allow list file in default editor")
    add_p = allow_sub.add_parser("add", help="Add tool to allow list")
    add_p.add_argument("tool_name", help="Tool name (e.g. read_file or server/tool_name)")
    rem_p = allow_sub.add_parser("remove", help="Remove tool from allow list")
    rem_p.add_argument("tool_name", help="Tool name to remove")
    mcp_sub.add_parser("servers", help="Show path to mcp_servers.json and current config")

    skills_parser = subparsers.add_parser("skills", help="Manage agent skills (SKILL.md packs)")
    skills_sub = skills_parser.add_subparsers(dest="skills_cmd", required=True)
    skills_sub.add_parser("list", help="List installed skills")
    show_p = skills_sub.add_parser("show", help="Show skill details / body")
    show_p.add_argument("name", help="Skill name")
    install_p = skills_sub.add_parser("install", help="Install skill from local path or GitHub URL")
    install_p.add_argument("source", help="Local directory or GitHub URL")
    install_p.add_argument(
        "--user",
        action="store_true",
        help="Install into ~/.agent_sim/skills/ (default: project skills/)",
    )
    install_p.add_argument("--name", dest="skill_name", default=None, help="Override folder name")
    uninstall_p = skills_sub.add_parser("uninstall", help="Remove an installed skill")
    uninstall_p.add_argument("name", help="Skill name")
    uninstall_p.add_argument(
        "--user",
        action="store_true",
        dest="user",
        help="Only remove from ~/.agent_sim/skills/",
    )
    skills_sub.add_parser("path", help="Show skills search directories")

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

    if use_think is None:
        use_think = get_settings().use_think
    if use_skills is None:
        use_skills = get_settings().skills_enabled
    if plan_read is None:
        plan_read = get_settings().plan_read

    if mode is None:
        print("[Agent Sim] " + t("console.loadingMode", mode=mode_name), flush=True)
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
        return only_between_answers(text) if response is None and control.running else response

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

    model_info = f" (model: {control.model_name})"
    ctx_info = f" [ctx {control.ctx_limit}]" if control.ctx_limit else ""
    think_info = " [think]" if use_think else ""
    mcp_info = " + MCP" if mcp_tools and mode_name in ("agent", "orchestrator") else ""
    tm_info = " + tools-mem" if tools_memory else ""
    pm_info = " + persist-mem" if persistent_memory else ""
    dbg_info = " [debug]" if is_debug() else ""
    skills_info = ""
    if mode_name in ("agent", "orchestrator"):
        skills_info = " + Skills" if use_skills else " [no-skills]"
    plan_read_info = " + plan-read" if mode_name == "agent" and plan_read else ""
    print(
        f"[Agent Sim] Mode: {mode_name}"
        + (" + RAG" if use_rag and mode_name == "agent" else "")
        + mcp_info
        + tm_info
        + pm_info
        + skills_info
        + plan_read_info
        + model_info
        + ctx_info
        + think_info
        + dbg_info
    )
    from agent_sim.core.project_path import shown_folder
    print("[Agent Sim] " + t("console.folder", path=shown_folder()))
    print(
        "Type a message and Enter.\n"
        + t("keys.hint") + "\n"
        "/help for commands.\n"
    )

    session = build_idle_session(completer=SlashCommandCompleter())

    async def _handle_user_text(user_input: str) -> bool:
        """Return False to exit loop."""
        response = control.handle_runtime_command(user_input)
        if response is not None:
            print(response)
            return True
        if user_input.lower() in ("exit", "quit", "/exit", "/quit"):
            print("Bye.")
            return False

        if user_input.startswith("/"):
            from agent_sim.ui.slash_commands import handle_slash
            return handle_slash(user_input, mode, mode_name, cmd_skills_list)

        print("\nAssistant:")
        try:
            from agent_sim.core.working_memory import tap_stream

            await run_turn(tap_stream(mode.stream(user_input), mode), session, control)
        except Exception as e:
            print(f"\nError: {e}")
            if mode_name == "debug":
                import traceback
                traceback.print_exc()
        return True

    if single_message:
        await _handle_user_text(single_message)
        return mode, control

    draft, waiting, asked_to_leave = "", [], 0.0
    while True:
        if waiting:  # sent after the agent's last step: it goes now, as it would have then
            user_input, waiting = "\n\n".join(waiting), []
            print(f"\nYou: {user_input}")
        else:
            try:
                prompt_text = HTML("<b><ansicyan>You:</ansicyan></b> ")
                user_input = await session.prompt_async(
                    prompt_text,
                    bottom_toolbar=control.toolbar_parts,
                    default=draft,
                )
                user_input, draft = user_input.strip(), ""
            except EOFError:
                print("\nBye.")
                break
            except KeyboardInterrupt:
                draft, now = "", time.monotonic()
                if now - asked_to_leave < LEAVE_AGAIN:
                    print("Bye.")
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

    return mode, control


def cmd_rag_list():
    from agent_sim.rag import RAGManager
    mgr = RAGManager()
    docs = mgr.list_documents()
    if not docs:
        print("No documents in RAG.")
        return
    for d in docs:
        print(f"  {d['doc_id']} | {d['filename']} | {d['chunk_count']} chunks")


def cmd_rag_ingest(path: str):
    from agent_sim.rag import RAGManager
    mgr = RAGManager()
    try:
        result = mgr.ingest(path)
        print(f"Ingested: {result['filename']} ({result['chunk_count']} chunks)")
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)


def cmd_rag_delete(id_or_name: str):
    from agent_sim.rag import RAGManager
    mgr = RAGManager()
    n = mgr.delete(id_or_name)
    print(f"Deleted {n} chunks.")


def cmd_mcp_allow_edit():
    from agent_sim.mcp_client import get_mcp_allow_list_path
    path = get_mcp_allow_list_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_file():
        path.write_text("", encoding="utf-8")
    if sys.platform == "win32":
        os.startfile(str(path))
    else:
        editor = os.environ.get("EDITOR", "nano")
        subprocess.run([editor, str(path)])
    print(f"Opened: {path}")


def cmd_mcp_allow_list():
    from agent_sim.mcp_client import load_mcp_allow_list
    items = sorted(load_mcp_allow_list())
    if not items:
        print("Allow list is empty. Add tools with: python -m agent_sim.main mcp allow add <tool_name>")
        return
    for name in items:
        print(f"  {name}")


def cmd_mcp_allow_add(tool_name: str):
    from agent_sim.mcp_client import add_to_allow_list
    if add_to_allow_list(tool_name):
        print(f"Added '{tool_name}' to MCP allow list.")
    else:
        print(f"'{tool_name}' already in allow list or invalid.")


def cmd_mcp_allow_remove(tool_name: str):
    from agent_sim.mcp_client import remove_from_allow_list
    if remove_from_allow_list(tool_name):
        print(f"Removed '{tool_name}' from MCP allow list.")
    else:
        print(f"'{tool_name}' was not in allow list.")


def cmd_mcp_servers():
    from agent_sim.mcp_client.client import get_mcp_servers_config_path, load_mcp_servers_config
    path = get_mcp_servers_config_path()
    print(f"Config file: {path}")
    if not path.exists():
        print("File does not exist. Create mcp_servers.json to enable MCP. Example:")
        print('  {"math": {"transport": "stdio", "command": "python", "args": ["/path/to/math_server.py"]}}')
        return
    config = load_mcp_servers_config()
    for server_name, server_config in config.items():
        print(f"  {server_name}: {server_config}")


def cmd_skills_list():
    from agent_sim.core.skills import list_skills

    skills = list_skills()
    if not skills:
        print("No skills installed. Add a folder with SKILL.md or:")
        print("  python -m agent_sim.main skills install <path|github-url>")
        return
    for s in skills:
        flag = " [manual]" if s.disable_model_invocation else ""
        print(f"  {s.name}{flag}  ({s.source})  {s.path}")
        print(f"    {s.description}")


def cmd_skills_show(name: str):
    from agent_sim.core.skills import get_skill, load_skill_body

    skill = get_skill(name)
    if skill is None:
        print(f"Skill not found: {name}")
        sys.exit(1)
    print(f"Name: {skill.name}")
    print(f"Source: {skill.source}")
    print(f"Path: {skill.path}")
    print(f"Disable model invocation: {skill.disable_model_invocation}")
    print(f"Description: {skill.description}")
    print("---")
    body = load_skill_body(name)
    try:
        print(body)
    except UnicodeEncodeError:
        sys.stdout.buffer.write((body + "\n").encode("utf-8", errors="replace"))


def cmd_skills_install(source: str, *, user: bool = False, name: str | None = None):
    from agent_sim.core.skills import SkillInstallError, install_skill

    try:
        installed = install_skill(source, user=user, name=name)
    except SkillInstallError as e:
        print(f"Error: {e}")
        sys.exit(1)
    for s in installed:
        where = "user" if user else "project"
        print(f"Installed '{s.name}' → {s.path} ({where})")


def cmd_skills_uninstall(name: str, *, user: bool | None = None):
    from agent_sim.core.skills import SkillInstallError, uninstall

    try:
        path = uninstall(name, user=user)
    except SkillInstallError as e:
        print(f"Error: {e}")
        sys.exit(1)
    print(f"Removed skill '{name}' from {path}")


def cmd_skills_path():
    from agent_sim.core.skills.registry import skills_search_paths

    for root, source in skills_search_paths():
        exists = "ok" if root.is_dir() else "missing"
        print(f"  [{source}] {root}  ({exists})")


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


def main():
    args = parse_args()
    apply_runtime_options(args)
    set_debug(bool(getattr(args, "debug", False)))
    from agent_sim.core.child_env import programs_from_path_only
    programs_from_path_only()
    if args.command == "rag":
        from agent_sim.rag import RAGManager

        if args.rag_cmd == "list":
            cmd_rag_list()
        elif args.rag_cmd == "ingest":
            cmd_rag_ingest(args.path)
        elif args.rag_cmd == "delete":
            cmd_rag_delete(args.id_or_name)
        elif args.rag_cmd == "edit":
            from agent_sim.rag.editor import open_editor

            open_editor()
        elif args.rag_cmd == "search":
            print("\n\n".join(RAGManager().search(args.query, k=args.k)) or "No results.")
        elif args.rag_cmd == "update":
            result = RAGManager().update_from_file(args.doc_id, args.path)
            print(f"Updated: {result['filename']} ({result['chunk_count']} chunks)")
    elif args.command == "mcp":
        if args.mcp_cmd == "allow":
            if args.allow_cmd == "list":
                cmd_mcp_allow_list()
            elif args.allow_cmd == "edit":
                cmd_mcp_allow_edit()
            elif args.allow_cmd == "add":
                cmd_mcp_allow_add(args.tool_name)
            elif args.allow_cmd == "remove":
                cmd_mcp_allow_remove(args.tool_name)
        elif args.mcp_cmd == "servers":
            cmd_mcp_servers()
    elif args.command == "skills":
        if args.skills_cmd == "list":
            cmd_skills_list()
        elif args.skills_cmd == "show":
            cmd_skills_show(args.name)
        elif args.skills_cmd == "install":
            cmd_skills_install(
                args.source,
                user=getattr(args, "user", False),
                name=getattr(args, "skill_name", None),
            )
        elif args.skills_cmd == "uninstall":
            user_flag = True if getattr(args, "user", False) else None
            cmd_skills_uninstall(args.name, user=user_flag)
        elif args.skills_cmd == "path":
            cmd_skills_path()
    else:
        set_confirmation_interactive(True)
        set_debug(bool(getattr(args, "debug", False)))
        if is_debug():
            from agent_sim.core import get_settings as _gs

            _s = _gs()
            debug(f"mode={args.mode} host={_s.ollama_host} model={_s.model}")

        model = None
        if getattr(args, "pick_model", False):
            from agent_sim.ui.model_picker import pick_model_interactive

            model = pick_model_interactive()
            if model is None:
                sys.exit(1)

        use_think = getattr(args, "think", False) if getattr(args, "think", False) else (
            False if getattr(args, "no_think", False) else None
        )

        # questionary.ask() uses asyncio.run — must run BEFORE our event loop starts
        pick_mcp = bool(getattr(args, "pick_mcp", False))
        mcp_only = list(getattr(args, "mcp_only", None) or [])
        mcp_skip = list(getattr(args, "mcp_skip", None) or [])
        want_mcp = bool(getattr(args, "mcp", False) or pick_mcp or mcp_only or mcp_skip)
        mcp_enabled = mcp_only or None
        mcp_skipped = mcp_skip or None

        if pick_mcp and args.mode in ("agent", "orchestrator"):
            from agent_sim.mcp_client.client import list_mcp_server_names, split_mcp_names
            from agent_sim.ui.mcp_picker import pick_mcp_servers_interactive

            names = list_mcp_server_names()
            if mcp_only:
                only_set = {n.lower() for n in split_mcp_names(mcp_only)}
                names = [n for n in names if n.lower() in only_set]
            selected = pick_mcp_servers_interactive(names)
            if selected is None:
                print("[MCP] Picker cancelled — MCP disabled for this run.")
                want_mcp = False
            else:
                mcp_enabled = selected
                print(f"[MCP] This run: {', '.join(selected) if selected else '(none)'}")

        async def run_everything():
            from agent_sim.core.run_control import RunControl

            mcp_tools = None
            if want_mcp and args.mode in ("agent", "orchestrator"):
                try:
                    from agent_sim.mcp_client.client import get_mcp_tools
                    no_confirm = getattr(args, "mcp_no_confirm", False)
                    with debug_span("load MCP tools"):
                        mcp_tools = await get_mcp_tools(
                            require_confirmation=not no_confirm,
                            enabled=mcp_enabled,
                            skipped=mcp_skipped,
                        )
                    if not mcp_tools:
                        print("[Agent Sim] MCP enabled but no tools loaded (check mcp_servers.json / --pick-mcp).")
                except ImportError as e:
                    print(f"[Agent Sim] MCP requested but langchain-mcp-adapters not installed: {e}")
                except Exception as e:
                    print(f"[Agent Sim] MCP failed to load (chat continues without those tools): {e}")
                    mcp_tools = []

            single_msg = getattr(args, "single", None)
            if single_msg and Path(single_msg).is_file():
                single_msg = Path(single_msg).read_text(encoding="utf-8")

            if getattr(args, "no_skills", False):
                use_skills = False
            elif getattr(args, "skills", False):
                use_skills = True
            else:
                use_skills = None  # from config

            if getattr(args, "no_plan_read", False):
                plan_read = False
            elif getattr(args, "plan_read", False):
                plan_read = True
            else:
                plan_read = None  # from config

            for allow_dir in getattr(args, "write_allow", None) or []:
                try:
                    from agent_sim.core.write_allow import add_write_allow

                    root = add_write_allow(allow_dir)
                    print(f"[Agent Sim] Write-allow: {root}")
                except (FileNotFoundError, NotADirectoryError, OSError) as e:
                    print(f"[Agent Sim] --write-allow failed for {allow_dir!r}: {e}")

            if getattr(args, "cmd_allow_all", False):
                from agent_sim.core.cmd_allow import allow_all_commands

                allow_all_commands(True)
                print("[Agent Sim] Cmd-allow: ALL console commands (no y/n)")
            for cmd_name in getattr(args, "cmd_allow", None) or []:
                from agent_sim.core.cmd_allow import add_cmd_allow, list_cmd_allow

                added = add_cmd_allow(cmd_name)
                if added:
                    print(f"[Agent Sim] Cmd-allow +: {', '.join(added)}")
            if (getattr(args, "cmd_allow", None) or []) and not getattr(args, "cmd_allow_all", False):
                from agent_sim.core.cmd_allow import list_cmd_allow

                print(f"[Agent Sim] Cmd-allow list: {', '.join(list_cmd_allow())}")

            # /set-project moves this console alone: the folder it tells its MCP servers of is kept in its own session.
            from agent_sim.core import paths, tool_results
            paths.configure(own_project=tool_results.get_session_dir(create=False) / "project.txt")
            control = RunControl()
            mode = None

            if single_msg:
                print("[*] " + t("console.startTask"))
                mode, control = await run_loop(
                    args.mode,
                    args.rag,
                    model=model,
                    use_think=use_think,
                    mcp_tools=mcp_tools,
                    single_message=single_msg,
                    tools_memory=getattr(args, "tools_memory", False),
                    persistent_memory=getattr(args, "persistent_memory", False),
                    deep_research=getattr(args, "deep_research", False),
                    use_skills=use_skills,
                    plan_read=plan_read,
                    mode=mode,
                    control=control,
                )
                print("\n[*] " + t("console.startTaskDone") + "\n")

            await run_loop(
                args.mode,
                args.rag,
                model=model,
                use_think=use_think,
                mcp_tools=mcp_tools,
                single_message=None,
                tools_memory=getattr(args, "tools_memory", False),
                persistent_memory=getattr(args, "persistent_memory", False),
                deep_research=getattr(args, "deep_research", False),
                use_skills=use_skills,
                plan_read=plan_read,
                mode=mode,
                control=control,
            )

        asyncio.run(run_everything())


if __name__ == "__main__":
    main()
