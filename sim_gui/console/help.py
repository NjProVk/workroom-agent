"""workroom help: the commands on one screen, and more of one of them."""
from __future__ import annotations

from .text import width

FIRST = (("workroom", "cliNew"), ('workroom "{text}"', "cliWith"), ('workroom run "{text}"', "cliRun"), ("workroom continue", "cliContinue"), ("workroom chats", "cliChats"),
         ("workroom check", "cliCheck"), ("workroom serve", "cliServe"), ("workroom help", "cliHelp"), ("workroom --version", "cliVersion"))
OPTIONS = {"run": (('--allow "{example}"', "cliAllow"), ("--allow edits", "cliAllowEdits"), ("--allow all", "cliAllowAll"), ("--timeout 10m", "cliTimeout"), ("--json", "cliJson")),
           "": (("--plain", "cliPlain"), ("--data-dir", "cliDataDir"))}
CODES = ((0, "cliCode0"), (1, "cliCode1"), (2, "cliCode2"), (3, "cliCode3"))


def told(words, command: str = "") -> str:
    t, text = words, words("cliText")

    def table(rows, lead: str = "  ") -> list[str]:
        wide = max(width(name) for name, _about in rows)
        return [f"{lead}{name}{' ' * (wide - width(name))}   {about}" for name, about in rows]
    if command == "run":
        rows = [(name.replace("{example}", "npm *"), t(key)) for name, key in OPTIONS["run"]]
        return "\n".join([f'workroom run "{text}"', "  " + t("cliRunMore"), "", *table(rows), "", t("cliPipe"), f'  git diff | workroom run "{t("cliPipeText")}" --json > result.json', "", t("cliCodes"), *table([(str(code), t(key)) for code, key in CODES])])
    rows = [(name.replace("{text}", text), t(key)) for name, key in FIRST]
    out = ["Workroom Agent", "", *table(rows), "", *table([(name, t(key)) for name, key in OPTIONS[""]]), "", t("cliInside"), t("cliMore", command="workroom help run")]
    return "\n".join(out)
