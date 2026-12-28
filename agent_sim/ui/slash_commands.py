"""The console's slash commands between turns (/help, /set-project, /dump, /skill ...).

The commands the live input also takes (/compact, /permissions, /vision ...) are in
core/chat_commands.py. Everything the user reads comes from the translations (core/i18n.py).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from agent_sim.core.i18n import t

# The command and the key of its description; the descriptions are translated when shown.
COMMANDS = {
    "/recall-session": "cmd.recallSession",
    "/recall-all": "cmd.recallAll",
    "/compact": "cmd.compact",
    "/rewind": "cmd.rewind",
    "/permissions": "cmd.permissions",
    "/plan": "cmd.plan",
    "/stats": "cmd.stats",
    "/cost": "cmd.cost",
    "/subagents": "cmd.subagents",
    "/mcp": "cmd.mcp",
    "/ui": "cmd.ui",
    "/vision": "cmd.vision",
    "/stop-tool": "cmd.stopTool",
    "/set-project": "cmd.setProject",
    "/write-allow": "cmd.writeAllow",
    "/write-allow-project": "cmd.writeAllowProject",
    "/write-allow-list": "cmd.writeAllowList",
    "/write-allow-clear": "cmd.writeAllowClear",
    "/cmd-allow": "cmd.cmdAllow",
    "/cmd-allow-all": "cmd.cmdAllowAll",
    "/cmd-allow-list": "cmd.cmdAllowList",
    "/cmd-allow-clear": "cmd.cmdAllowClear",
    "/cmd-allow-remove": "cmd.cmdAllowRemove",
    "/skills": "cmd.skills",
    "/skill": "cmd.skill",
    "/clear-console": "cmd.clearConsole",
    "/clear": "cmd.clear",
    "/dump": "cmd.dump",
    "/load": "cmd.load",
    "/recall": "cmd.recall",
    "/help": "cmd.help",
    "/exit": "cmd.exit",
}


SOME_FOLDER = "D:\\path\\to\\folder" if os.name == "nt" else "~/path/to/folder"


def described() -> dict[str, str]:
    """Each command with its description in the current language."""
    return {command: t(key) for command, key in COMMANDS.items()}


def say(key: str, **params) -> None:
    print(f"{t('system')} {t(key, **params)}")


def handle_slash(user_input: str, mode, mode_name: str, list_skills) -> bool:
    """Run a slash command. Always True: the console goes on (exit is handled before)."""
    parts = user_input.split(" ", 1)
    command = parts[0].lower()
    args = parts[1] if len(parts) > 1 else ""
    handler = _HANDLERS.get(command)
    if handler is None:
        say("cmd.unknown", command=command)
        return True
    handler(args, mode, mode_name, list_skills)
    return True


def only_between_answers(text: str) -> str | None:
    """What a person is told whose command has come while the agent works and waits for its answer; None for a message (it may
    well begin with a path)."""
    command = text.strip().split(maxsplit=1)[0].lower() if text.strip() else ""
    if command in COMMANDS or command in _HANDLERS or command in ("/exit", "/quit"):
        return f"{t('system')} {t('cmd.afterAnswer', command=command)}"
    return None


def _set_project(args, mode, mode_name, list_skills):
    from agent_sim.core import get_files_base_path, set_files_base_path
    args = args.strip().strip('"').strip("'")
    if not args:
        say("project.set", path=get_files_base_path())
        say("project.which", example=SOME_FOLDER)
        return
    try:
        target = set_files_base_path(args)
    except FileNotFoundError:
        say("permissions.noFolder", path=args)
        return
    except OSError as error:
        say("error", error=error)
        return
    say("project.set", path=target)
    say("project.sharedWithMcp")
    say("project.nextTurn")
    say("project.writeAllowHint")


def _write_allow(args, mode, mode_name, list_skills):
    args = args.strip().strip('"').strip("'")
    if not args:
        say("writeAllow.which", example=SOME_FOLDER)
        return
    from agent_sim.core.write_allow import add_write_allow
    try:
        root = add_write_allow(args)
    except (FileNotFoundError, NotADirectoryError, OSError) as error:
        say("error", error=error)
        return
    say("writeAllow.added", path=root)


def _write_allow_project(args, mode, mode_name, list_skills):
    from agent_sim.core import get_files_base_path
    from agent_sim.core.write_allow import add_write_allow
    try:
        root = add_write_allow(get_files_base_path())
    except (FileNotFoundError, NotADirectoryError, OSError) as error:
        say("error", error=error)
        return
    say("writeAllow.addedProject", path=root)


def _write_allow_list(args, mode, mode_name, list_skills):
    from agent_sim.core.write_allow import list_write_allow
    roots = list_write_allow()
    if not roots:
        say("writeAllow.empty")
        return
    say("writeAllow.list")
    for root in roots:
        print(f"  {root}")


def _write_allow_clear(args, mode, mode_name, list_skills):
    from agent_sim.core.write_allow import clear_write_allow
    clear_write_allow()
    say("writeAllow.cleared")


def _cmd_allow(args, mode, mode_name, list_skills):
    if not args:
        say("cmdAllow.which")
        return
    from agent_sim.core.cmd_allow import add_cmd_allow, list_cmd_allow
    added = add_cmd_allow(*args.split())
    say("cmdAllow.added", names=", ".join(added))
    say("cmdAllow.now", names=", ".join(list_cmd_allow()) or t("mcp.empty"))


def _cmd_allow_all(args, mode, mode_name, list_skills):
    from agent_sim.core.cmd_allow import allow_all_commands
    allow_all_commands(True)
    say("cmdAllow.all")


def _cmd_allow_list(args, mode, mode_name, list_skills):
    from agent_sim.core.cmd_allow import list_cmd_allow
    items = list_cmd_allow()
    if not items:
        say("cmdAllow.empty")
    elif items == ["*"]:
        say("cmdAllow.everything")
    else:
        print(f"{t('system')} Cmd-allow:")
        for name in items:
            print(f"  {name}")


def _cmd_allow_clear(args, mode, mode_name, list_skills):
    from agent_sim.core.cmd_allow import clear_cmd_allow
    clear_cmd_allow()
    say("cmdAllow.cleared")


def _cmd_allow_remove(args, mode, mode_name, list_skills):
    if not args:
        say("cmdAllow.whichRemove")
        return
    from agent_sim.core.cmd_allow import list_cmd_allow, remove_cmd_allow
    removed = remove_cmd_allow(*args.split())
    if removed:
        say("cmdAllow.removed", names=", ".join(removed))
    else:
        say("cmdAllow.nothingRemoved")
    say("cmdAllow.now", names=", ".join(list_cmd_allow()) or t("mcp.empty"))


def _clear_console(args, mode, mode_name, list_skills):
    os.system("cls" if os.name == "nt" else "clear")


def _clear(args, mode, mode_name, list_skills):
    mode._restored_session_context = ""
    mode._pending_skill_inject = ""
    if hasattr(mode, "memory"):
        mode.memory.clear()
    working = getattr(mode, "working_memory", None)
    if working is not None and hasattr(working, "clear"):
        working.clear()
    if hasattr(mode, "_past_tool_executions"):
        mode._past_tool_executions = []
    say("chat.cleared")


def _dump(args, mode, mode_name, list_skills):
    from agent_sim.core.session_io import dump_session, resolve_dump_path
    destination = resolve_dump_path(args)
    try:
        saved = dump_session(mode, destination, mode_name=mode_name,
                             model_name=getattr(mode, "_display_name", "") or "")
    except OSError as error:
        say("dump.failed", error=error)
        return
    count = len(mode.memory.get_all()) if hasattr(mode, "memory") else 0
    say("dump.saved", path=saved, count=count)


def _load(args, mode, mode_name, list_skills):
    from agent_sim.core.session_io import apply_dump_to_mode, load_dump_file
    if not args:
        say("load.which")
        return
    path = Path(args.strip().strip('"').strip("'")).expanduser()
    if not path.is_file():
        say("load.notFound", path=path)
        return
    try:
        stats = apply_dump_to_mode(mode, load_dump_file(path))
    except (OSError, ValueError, json.JSONDecodeError) as error:
        say("load.failed", error=error)
        return
    say("load.done", name=path.name, messages=stats["messages"], cycles=stats["tool_cycles"],
        memory=stats["working_memory"])
    say("load.goOn")


def _recall(args, mode, mode_name, list_skills):
    from agent_sim.core.session_io import recall_text_for_mode
    text = recall_text_for_mode(mode)
    empty = "empty" in text.lower() and "haven't used" in text.lower()
    if empty or "History of past tools is empty" in text:
        say("recall.nothing")
        return
    if hasattr(mode, "queue_inject"):
        # What the model reads stays English.
        mode.queue_inject("[SYSTEM MEMORY RESTORED]\n"
                          "The operator restored your working memory. Use it; do not call recall_past_tools.\n\n" + text)
    else:
        mode._pending_skill_inject = text  # type: ignore[attr-defined]
    say("recall.queued")


def _skills(args, mode, mode_name, list_skills):
    list_skills()


def _help(args, mode, mode_name, list_skills):
    print("\n" + t("help.title"))
    for command, description in described().items():
        print(f"  {command:<20} - {description}")
    print("\n" + t("help.more"))
    print("\n" + t("help.whileWorking"))
    print(t("help.whileWorkingList"))
    print()


def _skill(args, mode, mode_name, list_skills):
    """/skill use|install|uninstall."""
    from agent_sim.core.skills import SkillInstallError, clear_skills_cache, get_skill, install_skill, load_skill_body, uninstall

    parts = args.split(maxsplit=1)
    if not parts:
        say("skill.usage")
        return
    sub = parts[0].lower()
    rest = parts[1].strip() if len(parts) > 1 else ""
    if sub == "use":
        if not rest:
            say("skill.whichUse")
            return
        skill = get_skill(rest)
        if skill is None:
            say("skill.notFound", name=rest)
            return
        body = load_skill_body(rest)
        mode._pending_skill_inject = (f"[SYSTEM SKILL ACTIVATED: {skill.name}]\n"  # type: ignore[attr-defined]
                                      f"Follow these skill instructions for the next user message:\n\n{body}")
        say("skill.queued", name=skill.name)
        return
    if sub == "install":
        if not rest:
            say("skill.whichInstall")
            return
        user, source = False, rest
        if rest.startswith("--user "):
            user, source = True, rest[len("--user "):].strip()
        elif " --user" in rest:
            user, source = True, rest.replace(" --user", "").strip()
        try:
            installed = install_skill(source, user=user)
        except SkillInstallError as error:
            say("skill.installFailed", error=error)
            return
        clear_skills_cache()
        for skill in installed:
            say("skill.installed", name=skill.name, path=skill.path)
        return
    if sub == "uninstall":
        if not rest:
            say("skill.whichUninstall")
            return
        try:
            path = uninstall(rest)
        except SkillInstallError as error:
            say("error", error=error)
            return
        say("skill.removed", name=rest, path=path)
        return
    say("skill.unknown")


_HANDLERS = {
    "/set-project": _set_project, "/write-allow": _write_allow, "/write-allow-project": _write_allow_project,
    "/write-allow-list": _write_allow_list, "/write-allow-clear": _write_allow_clear, "/cmd-allow": _cmd_allow,
    "/cmd-allow-all": _cmd_allow_all, "/cmd-allow-list": _cmd_allow_list, "/cmd-allow-clear": _cmd_allow_clear,
    "/cmd-allow-remove": _cmd_allow_remove, "/clear-console": _clear_console, "/clear": _clear,
    "/dump": _dump, "/save": _dump, "/export": _dump, "/load": _load, "/restore": _load, "/import": _load,
    "/recall": _recall, "/memory": _recall, "/skills": _skills, "/skill": _skill, "/help": _help,
}
