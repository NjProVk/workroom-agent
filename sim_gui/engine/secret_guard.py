"""Keys on their way into git (Settings -> Permissions, on as it comes).

What the agent writes into a file of a repository that git does not ignore, when it holds what looks
like a key, gets a notice in the chat: the file is fine on this computer, but a commit would take
the key along (an ignored file such as .env is where a key belongs, and says nothing). A commit or a
push of the agent's that would carry a key out asks the user first, full access or not: a key in a
commit stays in the history, and once pushed it is on someone else's server for good.

What looks like a key is what secret_mask hides from a cloud model: the well-known token formats and
values given to names such as PASSWORD; stand-ins (example, xxxx, placeholders) are not."""
from __future__ import annotations

import asyncio
import re
import shlex
import subprocess
from pathlib import Path

from sim_gui.engine import secret_mask
from sim_gui.services import named_secrets
from sim_gui.engine.turn_support import call_command

# What each of secret_mask.FORMATS is called on a card: names and marks, the same in every language.
LABELS = ["PRIVATE KEY", "AWS", "GitHub", "GitHub", "GitLab", "sk-…", "Slack", "Google API", "Stripe",
          "Telegram", "JWT", "Hugging Face", "npm", "PyPI", "SendGrid", "Bearer", "user:password@"]
assert len(LABELS) == len(secret_mask.FORMATS)
NAMED = "NAME=…"
WRITES = {"write_file", "edit_file", "multi_edit", "apply_patch"}
COMMANDS = {"run_command", "terminal_run"}
# git, its own options (-C folder among them), then commit or push.
GIT = re.compile(r"(?:^|[\s;&|(])git((?:\s+-C\s+(?:\"[^\"]+\"|'[^']+'|\S+)|\s+-c\s+\S+|\s+--?[\w-]+(?:=\S+)?)*)\s+(commit|push)\b(.*)")
FOLDER = re.compile(r"\s-C\s+(\"[^\"]+\"|'[^']+'|\S+)")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
READ_LIMIT = 8 * 1024 * 1024
SHOWN = 12


def found(text: str, mask=None, path="") -> list[tuple[int, str]]:
    """(line, what it looks like) for each key in text, by line. mask (secret_mask.Mask): the user's own
    secrets are found too, by their names, and the placeholders the agent writes in their place."""
    hits, spans = [], []
    if mask is not None:
        from agent_sim.core.i18n import t
        own = [(hit.start, hit.end, hit.secret.name) for hit in mask.named.look(text, path) if hit.hidden and hit.secret.kind != "login"]
        own += [(*match.span(), match[1]) for match in named_secrets.PLACEHOLDER.finditer(text)
                if match[1] in mask.named.by_name and mask.named.by_name[match[1]].kind != "login"]
        for start, end, name in own:
            spans.append((start, end))
            hits.append((text.count("\n", 0, start) + 1, f"{t('secret.secret')} · {mask.labels.get(name) or name}"))
    for (pattern, group), label in zip(secret_mask.FORMATS, LABELS):
        for match in pattern.finditer(text):
            value = match.group(group)
            if any(match.start(group) < right and left < match.end(group) for left, right in spans):
                continue
            if secret_mask.NOT_A_SECRET.search(value) or secret_mask.PLACEHOLDER.search(value):
                continue
            spans.append(match.span())
            hits.append((text.count("\n", 0, match.start()) + 1, label))
    for pattern, group in secret_mask.NAMED:
        for match in pattern.finditer(text):
            start, end = match.span(group)
            if any(start < right and left < end for left, right in spans) or not secret_mask.likely(match.group(group)):
                continue
            hits.append((text.count("\n", 0, start) + 1, NAMED))
    return sorted(set(hits))


def git(folder: Path, *args, limit=READ_LIMIT) -> str | None:
    """git's output in folder, cut at limit; None when git is not there or the folder is no repository."""
    try:
        process = subprocess.Popen(["git", "-C", str(folder), *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   stdin=subprocess.DEVNULL)
    except OSError:
        return None
    try:
        data = process.stdout.read(limit)
    finally:
        process.stdout.close()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
    if process.returncode not in (0, None, -9, 1) and not data:
        return None
    return data.decode("utf-8", "replace")


def added(diff: str, mask=None) -> list[tuple[str, int, str]]:
    """(file, line, what it looks like) for the keys in the lines a diff or a log -p adds."""
    hits, path, line = [], "", 0
    for row in diff.splitlines():
        if row.startswith("+++ "):
            path = row[4:].removeprefix("b/").strip()
            continue
        hunk = HUNK.match(row)
        if hunk:
            line = int(hunk.group(1))
            continue
        if row.startswith("+"):
            hits += [(path, line, label) for _, label in found(row[1:], mask, path)]
            line += 1
        elif row.startswith(" "):
            line += 1
    return hits


class SecretGuard:
    def __init__(self, worker, project, mask=None):
        self.worker, self.mask = worker, mask
        self.project = Path(project)

    def pre_tool_use(self, payload):
        name, args = str(payload.get("name") or ""), dict(payload.get("args") or {})
        if name in WRITES:
            self.written(name, args)
            return None
        if name not in COMMANDS:
            return None
        command = call_command({"args": args}) or ""
        match = GIT.search(command)
        if not match:
            return None
        folder = self.folder(args.get("cwd"), match.group(1))
        verb = match.group(2)
        work = lambda: self.leaving(folder, verb, command, match.group(3))  # noqa: E731
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return work()
        return asyncio.to_thread(work)

    # A file the agent writes ---------------------------------------------------------------------
    def written(self, name, args):
        path = str(args.get("path") or "")
        if name == "apply_patch":
            text = "\n".join(row[1:] for row in str(args.get("patch") or args.get("input") or "").splitlines()
                             if row.startswith("+") and not row.startswith("+++"))
        elif name == "multi_edit":
            text = "\n".join(str(edit.get("new_string") or "") for edit in args.get("edits") or [] if isinstance(edit, dict))
        else:
            text = str(args.get("content" if name == "write_file" else "new_string") or "")
        hits, before = found(text, self.mask, path), str(args.get("old_string") or "")
        if name == "edit_file" and before:  # what stood there already is no news
            known = {label for _line, label in found(before, self.mask, path)}
            hits = [row for row in hits if row[1] not in known]
        if not hits or (path and not self.tracked(path)):
            return
        lines = name == "write_file"
        shown = list(dict.fromkeys(f"{path}:{line} · {label}" if lines else f"{path} · {label}" for line, label in hits))
        self.worker.event("notice", {"key": "secretWritten", "detail": ", ".join(shown[:3]) + (" …" if len(shown) > 3 else "")})

    def tracked(self, path) -> bool:
        """Whether a file is in a repository that does not ignore it (a commit could take it)."""
        target = Path(path) if Path(path).is_absolute() else self.project / path
        folder = target.parent
        while not folder.exists() and folder != folder.parent:
            folder = folder.parent
        root = git(folder, "rev-parse", "--show-toplevel")
        if not root or not root.strip():
            return False
        try:
            ignored = subprocess.run(["git", "-C", root.strip(), "check-ignore", "-q", str(target)],
                                     capture_output=True, timeout=10).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
        return not ignored

    # A commit or a push ------------------------------------------------------------------------
    def folder(self, cwd, options):
        base = self.project if not cwd else (Path(cwd) if Path(cwd).is_absolute() else self.project / cwd)
        named = FOLDER.search(options or "")
        if named:
            value = named.group(1)
            try:
                value = shlex.split(value)[0]
            except ValueError:
                value = value.strip("\"'")
            base = Path(value) if Path(value).is_absolute() else base / value
        return base

    def leaving(self, folder, verb, command, rest):
        if verb == "commit":
            everything = bool(re.search(r"\bgit\b[^;&|]*\sadd\b", command)) or bool(re.search(r"(?:^|\s)-(?:a|[a-z]*a[a-z]*m?)\b|--all\b", rest))
            hits = added(git(folder, "diff", "--cached", "-U0", "--no-color", "--no-ext-diff") or "", self.mask)
            if everything:
                hits = added(git(folder, "diff", "HEAD", "-U0", "--no-color", "--no-ext-diff") or "", self.mask) + self.untracked(folder)
        else:
            hits = added(git(folder, "log", "-p", "-U0", "--no-color", "--no-ext-diff", "HEAD", "--not", "--remotes") or "", self.mask)
        hits = list(dict.fromkeys(hits))
        if not hits:
            return None
        from agent_sim.core.i18n import t
        rows = [f"{path}:{line}: {label}" for path, line, label in hits[:SHOWN]]
        if len(hits) > SHOWN:
            rows.append(f"… +{len(hits) - SHOWN}")
        message = "\n".join([t("secret.pushTitle" if verb == "push" else "secret.commitTitle"), t("secret.intro"), *rows])
        answer = self.worker.question("secret", message)
        if answer is True or str(answer or "").lower() in {"y", "a"}:
            return {"behavior": "allow", "reason": "The user let it go with what looks like a key."}
        listed = ", ".join(f"{path}:{line} ({label})" for path, line, label in hits[:SHOWN])
        return {"behavior": "deny", "reason": (
            f"The user stopped this {verb}: it would carry what looks like a key into git ({listed}). Move the key out of "
            "the tracked file into an ignored one (such as .env, listed in .gitignore) and read it from there, take it "
            f"out of what is staged (or of the commit, if it is already in one), then {verb} again.")}

    def untracked(self, folder):
        """The keys in files git add would take that git does not know yet (not the ignored ones)."""
        names = (git(folder, "ls-files", "--others", "--exclude-standard", "-z") or "").split("\0")
        hits = []
        for name in [name for name in names if name][:200]:
            path = Path(folder) / name
            try:
                if path.stat().st_size > 1024 * 1024:
                    continue
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            hits += [(name, line, label) for line, label in found(text, self.mask, name)]
        return hits
