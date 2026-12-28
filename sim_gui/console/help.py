"""workroom help: the commands on one screen, and more of one of them."""
from __future__ import annotations

from .text import said as plain, width, wrap

FIRST = (("workroom", "cliNew"), ('workroom "{text}"', "cliWith"), ('workroom run "{text}"', "cliRun"), ("workroom continue", "cliContinue"), ("workroom chats", "cliChats"),
         ("workroom check", "cliCheck"), ("workroom serve", "cliServe"), ("workroom help", "cliHelp"), ("workroom --version", "cliVersion"))
OPTIONS = {"run": (('--allow "{example}"', "cliAllow"), ("--allow edits", "cliAllowEdits"), ("--allow all", "cliAllowAll"), ("--timeout 10m", "cliTimeout"), ("--json", "cliJson")),
           "": (("--plain", "cliPlain"), ("--data-dir", "cliDataDir"))}
CODES = ((0, "cliCode0"), (1, "cliCode1"), (2, "cliCode2"), (3, "cliCode3"))


def told(words, command: str = "", room: int = 0) -> str:
    """room: columns there are; 0: nobody looks at it there, and the lines are as long as they are."""
    t, text = words, words("cliText")

    def lines(said: str, lead: str = "", under: int = 0) -> list[str]:
        """lead: what stands before the words; what has no room goes on under them, or under the lead when little is left beside it."""
        beside = width(lead) if room - width(lead) >= 24 else under
        return [lead + said] if not room else [plain(line) for line in wrap([(said, "")], room, [(lead, "")], [(" " * beside, "")])]

    def table(rows) -> list[str]:
        wide = max(width(name) for name, _about in rows)
        return [line for name, about in rows for line in lines(about, f"  {name}{' ' * (wide - width(name))}   ", 4)]
    if command == "run":
        rows = [(name.replace("{example}", "npm *"), t(key)) for name, key in OPTIONS["run"]]
        out = [f'workroom run "{text}"', *lines(t("cliRunMore"), "  "), "", *table(rows), "", *lines(t("cliPipe")), f'  git diff | workroom run "{t("cliPipeText")}" --json > result.json', "", t("cliCodes"),
               *table([(str(code), t(key)) for code, key in CODES])]
    else:
        out = ["Workroom Agent", "", *table([(name.replace("{text}", text), t(key)) for name, key in FIRST]), "", *table([(name, t(key)) for name, key in OPTIONS[""]]), "",
               *lines(t("cliInside")), *lines(t("cliMore", command="workroom help run"))]
    return "\n".join(out)
