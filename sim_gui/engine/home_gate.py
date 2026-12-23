"""The lock on a whole project (Settings -> Locks) at the agent's tools: what needs the network.

The web tools, notifications and other computers are refused; a command that needs the network asks the
user, each time and whatever the mode, and only that one command goes out. What was not foreseen is
refused by the app's relay (sim_gui/home_desk.py), and the reason comes with the command's result.
Which model may work here is held where requests leave (lock_exit.py)."""
from __future__ import annotations

from pathlib import Path
import re
import subprocess

from agent_sim.core.i18n import t
from agent_sim.core.tool_meta import get_tool_meta
from agent_sim.core.command_split import split_top_level as _split_top_level
from sim_gui.engine.network_paths import foreign, host_of
from sim_gui.engine.program_calls import HELP, SHELLS, inline, leading, of_command, words_of
from sim_gui.engine.program_gate import COMMANDS, MACHINES, READERS, ProgramGate, aside, machines_of, own_name

CLOSED = ("The user closed this project: nothing leaves it but for the addresses they listed in Settings -> Locks. {what} Do not try to reach "
          "the network another way; go on without it, and say in your answer what you would need and why.")
REFUSED = {"web_search": "The web search is switched off here.", "send_notification": "Messages to the user's channels are switched off here.",
           "research_brief": "The web research is switched off here."}
# Programs that fetch or send without an address in the command line.
FETCHES = re.compile(r"(?i)(?:^|[\s;&|(/\\])(?:(?:npm|pnpm|yarn|bun)(?:\.cmd|\.exe)?\s+(?:i|install|ci|add|update|upgrade|publish|audit|outdated|create|dlx|exec|view|login)\b|"
                     r"(?:npx|bunx|uvx|pipx)(?:\.cmd|\.exe)?\s|(?:pip[\d.]*|uv\s+pip)(?:\.exe)?\s+(?:install|download|index|search)|python[\d.]*\s+-m\s+pip\s+(?:install|download)|"
                     r"uv\s+(?:sync|add|lock|publish|tool)|poetry\s+(?:install|add|update|publish)|cargo\s+(?:install|add|fetch|update|publish|search)|"
                     r"go\s+(?:get|install|mod\s+(?:download|tidy))|gem\s+install|bundle\s+install|composer\s+(?:install|require|update)|dotnet\s+(?:restore|add)|"
                     r"docker\s+(?:pull|push|login|search)|brew\s+(?:install|update|upgrade)|apt(?:-get)?\s+(?:install|update|upgrade)|winget\s|choco\s|"
                     r"gh\s|curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod|start-bitstransfer|rclone|aws\s|gcloud\s|az\s)")
# Programs that take work out or let others in, whatever address stands beside them: with any words, or
# only with one of these.
GOES = {name: frozenset() for name in """cloudflared ngrok localtunnel lt devtunnel zrok bore frpc tailscale zerotier-cli croc wormhole syncthing rustdesk anydesk
onedrive vercel netlify wrangler firebase heroku fly flyctl railway surge doctl gist pscp psftp plink winscp bcp send-mailmessage twine azcopy gsutil s3cmd s5cmd
helm ansible ansible-playbook ansible-pull ansible-galaxy ansible-console""".split()}
GOES |= {name: frozenset(words.split()) for name, words in {
    "adb": "push connect install sync pair", "kubectl": "cp apply create replace delete patch edit get describe logs exec run attach port-forward proxy rollout scale debug",
    "terraform": "init get plan apply destroy import refresh login push", "tofu": "init get plan apply destroy import refresh login push", "pulumi": "up preview destroy refresh login import",
    "svn": "commit ci checkout co update up import export switch", "hg": "push pull clone incoming outgoing", "ollama": "pull push", "hf": "upload download", "huggingface-cli": "upload download",
    "code": "tunnel --remote --folder-uri --install-extension", "cursor": "tunnel --remote --folder-uri --install-extension"}.items()}
GOES["oc"] = GOES["kubectl"] | {"rsync", "login"}
GIT = re.compile(r"(?i)(?:^|[\s;&|(])git(?:\s+-C\s+(\"[^\"]+\"|\S+))?[^;&|]*?\s(fetch|pull|push|clone|ls-remote|submodule\s+(?:update|add))\b")


def goes_out(command, depth=0) -> bool:
    """Whether one of GOES is started. By the program's place in the line, not by its name in a text or a file's."""
    for stage in _split_top_level(command):
        program, rest, _started = leading(words_of(stage))
        if depth < 3 and program in SHELLS and any(goes_out(payload, depth + 1) for payload in inline(program, stage, rest)):
            return True
        verbs = GOES.get(program)
        if verbs is not None and not (rest and set(rest) <= HELP) and (not verbs or verbs & set(rest)):
            return True
    return False


class HomeGate(ProgramGate):
    """The way to the app and the ends of calls are the program's gate's; the questions are its own."""

    def __init__(self, worker, access):
        super().__init__(worker, access)
        self.again = set()  # commands the relay refused something to: asked about the next time

    def pre_tool_use(self, payload):
        name, args = str(payload.get("name") or ""), dict(payload.get("args") or {})
        if self.worker.locks is None or not self.worker.locks.locks.home_lock["on"]:
            return None
        if name in REFUSED:
            return self.closed(REFUSED[name])
        meta = get_tool_meta(name)
        if name not in COMMANDS and name not in {"ssh_connect", "read_pages", "start_session"} and not meta.is_mcp:
            return None
        return aside(lambda: self.judge_call(str(payload.get("tool_call_id") or ""), name, args, meta))

    @staticmethod
    def closed(what):
        return {"behavior": "deny", "reason": CLOSED.format(what=what)}

    def lets_out(self, address) -> bool:
        return self.worker.locks.locks.lets_out(address)

    def judge_call(self, call, name, args, meta):
        if name == "ssh_connect":
            host = f"{args.get('hostname')}:{args.get('port') or 22}"
            return None if self.lets_out(host) else self.closed(f"{host} is not one of them.")
        if name == "read_pages":
            outside = [str(url) for url in args.get("urls") or [] if not self.lets_out(str(url))]
            return self.closed(f"{outside[0]} is not one of them.") if outside else None
        if name == "start_session":
            folder = str(args.get("project") or args.get("folder") or "")
            same = not folder or Path(folder).resolve() == Path(self.worker.project).resolve()
            return None if same else self.closed("A session in another folder would take this project's work out of it.")
        if own_name(name) in MACHINES:
            return self.to_machines(call, name, args)
        if name not in COMMANDS:
            self.ask("gate", {"call": call, "tool": name, "use": "mcp", "agent": self.agent()}, 10)
            self.open[call] = self.agent()
            return None
        command = str(args.get(COMMANDS[name]) or "")
        env = args.get("env") if isinstance(args.get("env"), dict) else {}
        # Folders of other computers have no address and go past the relay. Without a folder of its own the reader
        # of commands does not look for the script a command runs, so such a computer is not asked before the user.
        hosts = list(dict.fromkeys(map(host_of, foreign("\n".join([command, *map(str, env.values())]), self.worker.project))))
        folder = Path(self.worker.project) / str(args.get("cwd") or "") if all(map(self.lets_out, hosts)) else None
        named = of_command(command, folder, env=env)
        addresses = [row["text"] if not row["port"] else f"{row['text']}:{row['port']}" for row in named.addresses]
        addresses += [host for host in hosts if host not in addresses]
        told = self.ask("gate", {"call": call, "tool": name, "use": "console", "agent": self.agent(), "addresses": addresses}, 10)
        if told is None:
            return self.closed("The app did not answer whether this may go out.")
        self.open[call] = command
        outside, remote = told.get("outside") or [], self.git_goes(command, args)
        needs = outside or named.proxy or named.around and not addresses or named.blind or remote or command in self.again or goes_out(command) \
            or not addresses and FETCHES.search(command)
        if not needs:
            return None
        where = ", ".join(outside[:5] or remote[:5])
        yes = self.word(command, where)
        self.ask("asked", {"call": call, "tool": name, "agent": self.agent(), "target": where or command[:300], "yes": yes})
        self.again.discard(command)
        if yes:
            return {"behavior": "allow", "reason": "The user let this one command out."}
        self.end(call, ran=False)
        return self.closed("The user did not let this command out to the network.")

    def to_machines(self, call, name, args):
        """The user's other machines are outside, and the way there passes no relay: each call is asked about."""
        given, gate = machines_of(own_name(name), args) or [], getattr(self.worker, "device_gate", None)
        known = {row["id"]: str(row.get("address") or "").rpartition("@")[2] for row in gate.machines(own_name(name), args)} if gate is not None else {}
        outside = [known.get(item) or item for item in given if item != "local" and not (known.get(item) and self.lets_out(known[item]))]
        if not outside:
            return None
        from sim_gui.engine.lock_guard import said_yes
        where, title = ", ".join(outside[:5]), t("lock.netTitle")
        if gate is not None:
            title = gate.card(own_name(name), args, gate.machines(own_name(name), args))[0]  # what the call does comes under it (worker.question)
        lines = [title, *([] if gate is not None else [f"{t('lock.netWhere')}: {where}"]), t("lock.netNote")]
        yes = self.worker.attended and said_yes(self.worker.question("lock_net", "\n".join(lines), extra={"purpose": "lock_net"}))
        self.ask("asked", {"call": call, "tool": name, "agent": self.agent(), "target": where, "yes": yes})
        return {"behavior": "allow", "reason": "The user let this one call out."} if yes else self.closed("The user did not let this go to another machine.")

    def git_goes(self, command, args) -> list[str]:
        """The remotes outside the list that a git command would talk to."""
        found = GIT.search(command)
        if found is None:
            return []
        if found.group(2).lower() == "clone":
            return ["git clone"] if not of_command(command).addresses and not foreign(command, self.worker.project) else []
        closed = [host for host in map(host_of, foreign(found.group(1) or "", self.worker.project)) if not self.lets_out(host)]
        if closed:
            return closed  # git -C \\server\share: not looked at before the user is asked
        folder = Path(self.worker.project, str(args.get("cwd") or ""), (found.group(1) or "").strip('"'))
        try:
            listed = subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", str(folder), "remote", "-v"], capture_output=True, text=True, timeout=10,
                                    stdin=subprocess.DEVNULL).stdout
        except (OSError, subprocess.SubprocessError):
            return ["git"]
        hosts = set()
        for line in listed.splitlines():
            url = (line.split("\t") + [""])[1].split(" ")[0]
            folders = foreign(url, self.worker.project)
            if folders:
                hosts.update(map(host_of, folders))
                continue
            match = re.match(r"(?:\w+://)?(?:[^@/]+@)?(\[[^\]]+\]|[^:/]+)(?::(\d+))?", url)
            if match and not Path(url).exists():
                hosts.add(match.group(1) + (f":{match.group(2)}" if match.group(2) else ""))
        return sorted(host for host in hosts if not self.lets_out(host))

    def word(self, command, where) -> bool:
        from sim_gui.engine.lock_guard import said_yes
        if not self.worker.attended:
            return False
        message = "\n".join([t("lock.netTitle"), f"{t('lock.netWhere')}: {where or t('lock.netAnywhere')}", t("lock.netNote")])
        return said_yes(self.worker.question("lock_net", message, extra={"purpose": "lock_net"}))

    def post_tool_use(self, payload):
        name, call = str(payload.get("name") or ""), str(getattr(payload.get("result"), "tool_call_id", "") or "")
        if call not in self.open and name not in READERS:
            return None
        return aside(lambda: self.end(call, ["console", "mcp"] if name in READERS else ["console"] if name in COMMANDS else ["mcp", "network", "browser"]))

    def end(self, call, uses=(), ran=True):
        command = self.open.pop(call, None)
        refused = (self.ask("ended", {"call": call, "uses": list(uses)}, 10) or {}).get("refused") or []
        if not refused or not ran:
            return None
        if command and "console" in uses:
            self.again.add(command)
        return {"note": f"[While this ran, the app refused it the network ({', '.join(refused)}): the user closed this project. "
                        + ("If the task cannot go on without it, run the same command again: the user is asked then.]" if "console" in uses else
                           "Only the user adds an address, in Settings -> Locks.]")}
