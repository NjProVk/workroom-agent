"""A chat as a document to read or send: Markdown or a single self-contained HTML page.

Who said what stays clear: the user, the agent, the user's words sent while the agent worked,
messages the app sent by itself, tool calls with their arguments and results, subagents.
The HTML page carries its own copy of the Markdown renderer (marked + DOMPurify), so it opens
anywhere without the internet; without scripts it still shows every message as plain text.
"""
from __future__ import annotations

from datetime import datetime
import html
import json
from pathlib import Path, PureWindowsPath
import re

from .. import i18n
from . import points

TOOL_LIMIT = 20000
ARGS_LIMIT = 6000
VENDOR = Path(__file__).resolve().parents[1] / "frontend" / "vendor"
THUMB = re.compile(r"data:image/jpeg;base64,[A-Za-z0-9+/=]{1,400000}")


def _clip(text, limit, labels):
    text = str(text or "")
    if len(text) <= limit:
        return text
    return text[:limit] + "\n… " + labels["cut"].format(count=len(text) - limit)


def _args(args, labels):
    if not args:
        return ""
    try:
        text = json.dumps(args, ensure_ascii=False, indent=2)
    except (TypeError, ValueError):
        text = str(args)
    return _clip(text, ARGS_LIMIT, labels)


def _fence(text, language=""):
    """A code fence longer than any run of backticks inside, so nothing breaks out of it."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}{language}\n{text}\n{fence}"


def _date(value):
    try:
        return datetime.fromisoformat(str(value)).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return str(value or "")


def _time(message):
    """The local time a message was sent; an older chat has none."""
    if not message.get("at"):
        return ""
    try:
        return datetime.fromisoformat(str(message["at"])).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return ""


def _usage(message):
    """What the turn read and wrote, in tokens; a bookmark mark."""
    parts = []
    usage = message.get("usage") or {}
    if usage.get("read") or usage.get("written"):
        parts.append(f"{'' if usage.get('exact') else '~'}{usage.get('read') or 0} → {usage.get('written') or 0} tok")
    if message.get("bookmark"):
        parts.append("🔖")
    return parts


def _role(message, labels):
    if message["role"] == "steering":
        return "🗣", labels["steering"]
    if message["role"] == "user":
        return ("⚙", labels["automatic"]) if message.get("automatic") else ("👤", labels["user"])
    return "🤖", labels["agent"]


def _state(block, labels):
    return labels.get("state_" + str(block.get("state") or "done"), str(block.get("state") or ""))


def _header(session, labels):
    # The folder's name alone: what stands above it names the user and their disks, and a chat is saved to be shown to others.
    rows = [(labels["project"], labels["temporary"] if session.get("temporary") else PureWindowsPath(session.get("project") or "").name)]
    model = (session.get("options") or {}).get("model")
    if model:
        rows.append((labels["model"], model))
    rows += [(labels["created"], _date(session.get("created"))), (labels["updated"], _date(session.get("updated"))),
             (labels["exported"], datetime.now().strftime("%Y-%m-%d %H:%M"))]
    return rows


# --------------------------------------------------------------------------------------- Markdown

def _markdown_messages(messages, labels, level):
    out = []
    hashes = "#" * level
    for message in messages:
        sign, who = _role(message, labels)
        if message["role"] in {"user", "steering"}:
            out.append(f"{hashes} {sign} {who}" + (f" · {_time(message)}" if _time(message) else "") + "\n")
            out.append(str(message.get("text") or "").strip() + "\n")
            files = [row.get("path", "") for row in message.get("attachments") or []]
            files += [row.get("name", "") for row in message.get("images") or []]
            if files:
                out.append(f"*{labels['attachments']}:* " + ", ".join(f"`{name}`" for name in files if name) + "\n")
            if message.get("points"):
                out.append("\n".join(points.lines(message)) + "\n")
            continue
        suffix = [_time(message)] if _time(message) else []
        if message.get("elapsed"):
            suffix.append(f"{round(message['elapsed'])} {labels['seconds']}")
        suffix += _usage(message)
        if message.get("cancelled"):
            suffix.append(labels["interrupted"])
        out.append(f"{hashes} {sign} {who}" + (" · " + " · ".join(suffix) if suffix else "") + "\n")
        for block in message.get("blocks") or []:
            kind = block.get("type")
            if kind == "content" and str(block.get("text") or "").strip():
                out.append(str(block["text"]).strip() + "\n")
            elif kind == "thinking" and str(block.get("text") or "").strip():
                out.append(f"<details><summary>💭 {labels['thinking']}</summary>\n\n"
                           + "\n".join("> " + line for line in str(block["text"]).strip().splitlines()) + "\n\n</details>\n")
            elif kind == "tool":
                body = [f"<details><summary>🔧 {labels['tool']}: <code>{html.escape(str(block.get('name') or 'tool'))}</code>"
                        f" — {html.escape(_state(block, labels))}</summary>\n"]
                arguments = _args(block.get("args"), labels)
                if arguments:
                    body.append(f"**{labels['arguments']}**\n\n" + _fence(arguments, "json") + "\n")
                result = _clip(block.get("result"), TOOL_LIMIT, labels).strip()
                if result:
                    body.append(f"**{labels['result']}**\n\n" + _fence(result, "text") + "\n")
                body.append("</details>\n")
                out.append("\n".join(body))
            elif kind == "notice":
                text = str(block.get("detail") or block.get("text") or "").strip()
                label = notice_label(labels, block)
                if label or text:
                    out.append(f"> ℹ️ {' — '.join(part for part in (label, text) if part)}\n")
            elif kind == "error":
                out.append(f"> ⚠️ **{labels['error']}:** {str(block.get('text') or '').strip()}\n")
    return out


def to_markdown(session: dict, labels: dict) -> str:
    out = [f"# {session.get('title') or labels['untitled']}\n"]
    if session.get("description"):
        out.append(str(session["description"]).strip() + "\n")
    out.append("\n".join(f"- **{key}:** {value}" for key, value in _header(session, labels) if value) + "\n")
    out.append("---\n")
    out += _markdown_messages(session.get("messages") or [], labels, 2)
    agents = [agent for agent in (session.get("subagents") or {}).values() if agent.get("messages")]
    if agents:
        out.append(f"---\n\n## {labels['subagents']}\n")
        for agent in agents:
            out.append(f"### {labels['subagent']}: {agent.get('name') or agent.get('id')}"
                       + (f" ({agent['status']})" if agent.get("status") else "") + "\n")
            out += _markdown_messages(agent["messages"], labels, 4)
    return "\n".join(out).rstrip() + "\n"


# ------------------------------------------------------------------------------------------- HTML

STYLE = """
:root { --bg:#f7f4ee; --card:#fffdf9; --ink:#2b2620; --muted:#71685c; --line:#e4ddd1; --user:#ecf1fb; --user-line:#c9d6ef;
  --agent:#fffdf9; --tool:#f3efe7; --code:#f1ece3; --accent:#a9502a; --warn:#b3261e; --auto:#f4f0e6; }
@media (prefers-color-scheme: dark) { :root { --bg:#191714; --card:#211e1a; --ink:#ece6dc; --muted:#a39886; --line:#37322b;
  --user:#1f2a3b; --user-line:#33476a; --agent:#211e1a; --tool:#2a2621; --code:#2d2924; --accent:#e08a5f; --warn:#f2867c; --auto:#262219; } }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font:15px/1.6 "Segoe UI", system-ui, sans-serif; }
main { max-width: 900px; margin: 0 auto; padding: 32px 20px 80px; }
h1 { font-size: 26px; margin: 0 0 6px; }
.meta { color: var(--muted); font-size: 13px; margin: 0 0 28px; display: grid; gap: 2px; }
.meta b { color: var(--ink); font-weight: 600; }
.msg { border: 1px solid var(--line); border-radius: 12px; padding: 12px 16px; margin: 14px 0; background: var(--agent); }
.msg.user { background: var(--user); border-color: var(--user-line); margin-inline-start: 12%; }
.msg.steering { background: var(--user); border-color: var(--user-line); border-style: dashed; margin-inline-start: 12%; }
.msg.automatic { background: var(--auto); border-style: dashed; margin-inline-start: 12%; }
.who { font-size: 12px; font-weight: 700; letter-spacing: .02em; text-transform: uppercase; color: var(--muted); margin-bottom: 6px; display:flex; gap:8px; }
.msg.user .who, .msg.steering .who { color: var(--accent); }
.text { white-space: pre-wrap; word-wrap: break-word; }
.md.rendered { white-space: normal; }
.md.rendered > :first-child { margin-top: 0; } .md.rendered > :last-child { margin-bottom: 0; }
pre, code { font-family: Consolas, "Cascadia Mono", monospace; font-size: 13px; }
pre { background: var(--code); border-radius: 8px; padding: 10px 12px; overflow-x: auto; white-space: pre-wrap; word-break: break-word; }
:not(pre) > code { background: var(--code); border-radius: 4px; padding: 1px 4px; }
details { background: var(--tool); border: 1px solid var(--line); border-radius: 8px; padding: 6px 10px; margin: 8px 0; }
details > summary { cursor: pointer; color: var(--muted); font-size: 13px; }
details[open] > summary { margin-bottom: 6px; }
.label { font-size: 12px; color: var(--muted); margin: 8px 0 2px; }
.notice { color: var(--muted); font-size: 13px; font-style: italic; margin: 6px 0; }
.error { color: var(--warn); font-size: 13px; margin: 6px 0; }
.files { color: var(--muted); font-size: 12px; margin-top: 6px; }
.thumbs img { max-height: 120px; border-radius: 6px; margin-block: 6px 0; margin-inline: 0 6px; border: 1px solid var(--line); }
h2.sub { margin-top: 40px; font-size: 18px; } h3.sub { font-size: 16px; margin: 26px 0 4px; }
table { border-collapse: collapse; } th, td { border: 1px solid var(--line); padding: 4px 8px; }
a { color: var(--accent); }
/* Words read by their own letters, whatever the language of the page (its `dir`); code from left to right. */
h1, .text, .md :is(p, li, td, th):not([dir]) { unicode-bidi: plaintext; }
h1, .md :is(li, td, th), .md li > p { text-align: -webkit-match-parent; }
.md [dir] { text-align: start; } .md td[dir], .md th[dir] { text-align: -webkit-match-parent; }
pre { direction: ltr; text-align: start; } code { unicode-bidi: plaintext; }
"""

RENDER = """
(function () {
  if (!window.marked || !window.DOMPurify) return;
  document.querySelectorAll(".md").forEach(function (node) {
    node.innerHTML = DOMPurify.sanitize(marked.parse(node.textContent, { gfm: true, breaks: true }));
    node.classList.add("rendered");
    node.querySelectorAll("p, h1, h2, h3, h4, h5, h6, ul, ol, blockquote, table, td, th, li").forEach(function (part) {
      // A bullet stays on its list's side: a line of it is told its way by a mark that nobody sees.
      if (part.localName === "li") part.prepend(way(part) === "rtl" ? "\\u200f" : "\\u200e");
      else part.dir = way(part);
    });
  });
  // As in the app (frontend/way.js): from right to left when a third of the letters outside code are of such a script.
  function way(part) {
    var copy = part.cloneNode(true);
    copy.querySelectorAll("pre, code").forEach(function (code) { code.remove(); });
    var theirs = (copy.textContent.match(/[\\u0590-\\u08ff\\ufb1d-\\ufdff\\ufe70-\\ufeff]/g) || []).length;
    return theirs && theirs * 3 >= (copy.textContent.match(/\\p{L}/gu) || []).length ? "rtl" : "ltr";
  }
})();
"""


def _script(name):
    try:
        return (VENDOR / name).read_text(encoding="utf-8").replace("</script", "<\\/script")
    except OSError:
        return ""


def _html_messages(messages, labels):
    out = []
    e = html.escape
    for message in messages:
        sign, who = _role(message, labels)
        if message["role"] in {"user", "steering"}:
            kind = "automatic" if message.get("automatic") else message["role"]
            parts = [f'<section class="msg {kind}"><div class="who">{sign} {e(who)}'
                     + (f"<span>{e(_time(message))}</span>" if _time(message) else "") + "</div>",
                     f'<div class="text">{e(points.said(message).strip())}</div>']
            files = [row.get("path", "") for row in message.get("attachments") or []]
            if files:
                parts.append(f'<div class="files">{e(labels["attachments"])}: ' + ", ".join(f"<code>{e(name)}</code>" for name in files) + "</div>")
            thumbs = [row for row in [*(message.get("images") or []), *points.pictures(message)] if THUMB.fullmatch(str(row.get("thumb") or ""))]
            if thumbs:
                parts.append('<div class="thumbs">' + "".join(f'<img src="{row["thumb"]}" alt="{e(str(row.get("name") or ""))}">' for row in thumbs) + "</div>")
            out.append("".join(parts) + "</section>")
            continue
        suffix = [_time(message)] if _time(message) else []
        if message.get("elapsed"):
            suffix.append(f"{round(message['elapsed'])} {labels['seconds']}")
        suffix += _usage(message)
        if message.get("cancelled"):
            suffix.append(labels["interrupted"])
        parts = [f'<section class="msg agent"><div class="who">{sign} {e(who)}'
                 + (f"<span>{' · '.join(f'<bdi>{e(part)}</bdi>' for part in suffix)}</span>" if suffix else "") + "</div>"]
        for block in message.get("blocks") or []:
            kind = block.get("type")
            if kind == "content" and str(block.get("text") or "").strip():
                parts.append(f'<div class="md text">{e(str(block["text"]).strip())}</div>')
            elif kind == "thinking" and str(block.get("text") or "").strip():
                parts.append(f'<details><summary>💭 {e(labels["thinking"])}</summary><div class="text">{e(str(block["text"]).strip())}</div></details>')
            elif kind == "tool":
                body = [f'<details><summary>🔧 {e(labels["tool"])}: <code>{e(str(block.get("name") or "tool"))}</code> — {e(_state(block, labels))}</summary>']
                arguments = _args(block.get("args"), labels)
                if arguments:
                    body.append(f'<div class="label">{e(labels["arguments"])}</div><pre>{e(arguments)}</pre>')
                result = _clip(block.get("result"), TOOL_LIMIT, labels).strip()
                if result:
                    body.append(f'<div class="label">{e(labels["result"])}</div><pre>{e(result)}</pre>')
                parts.append("".join(body) + "</details>")
            elif kind == "notice":
                text = str(block.get("detail") or block.get("text") or "").strip()
                label = notice_label(labels, block)
                if label or text:
                    parts.append(f'<div class="notice">ℹ️ {e(" — ".join(part for part in (label, text) if part))}</div>')
            elif kind == "error":
                parts.append(f'<div class="error">⚠️ <b>{e(labels["error"])}:</b> {e(str(block.get("text") or "").strip())}</div>')
        out.append("".join(parts) + "</section>")
    return out


def to_html(session: dict, labels: dict, language: str = "ru") -> str:
    e = html.escape
    title = session.get("title") or labels["untitled"]
    meta = "".join(f"<div><b>{e(key)}:</b> <bdi>{e(str(value))}</bdi></div>" for key, value in _header(session, labels) if value)
    body = [f"<h1>{e(title)}</h1>"]
    if session.get("description"):
        body.append(f'<p class="text">{e(str(session["description"]).strip())}</p>')
    body.append(f'<div class="meta">{meta}</div>')
    body += _html_messages(session.get("messages") or [], labels)
    agents = [agent for agent in (session.get("subagents") or {}).values() if agent.get("messages")]
    if agents:
        body.append(f'<h2 class="sub">{e(labels["subagents"])}</h2>')
        for agent in agents:
            body.append(f'<h3 class="sub">{e(labels["subagent"])}: <bdi>{e(str(agent.get("name") or agent.get("id")))}</bdi>'
                        + (f" ({e(str(agent['status']))})" if agent.get("status") else "") + "</h3>")
            body += _html_messages(agent["messages"], labels)
    return (f'<!doctype html>\n<html lang="{e(language)}" dir="{i18n.direction(language)}"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1"><title>{e(title)}</title>'
            f"<style>{STYLE}</style></head><body><main>{''.join(body)}</main>"
            f"<script>{_script('marked.js')}</script><script>{_script('purify.js')}</script><script>{RENDER}</script>"
            "</body></html>\n")


def labels_from(text) -> dict:
    """The words of the document in the interface language; text(key) reads the locale."""
    keys = {"user": "exportUser", "agent": "exportAgent", "steering": "exportSteering", "automatic": "exportAutomatic",
            "tool": "exportTool", "arguments": "exportArguments", "result": "exportResult", "thinking": "exportThinking",
            "subagents": "exportSubagents", "subagent": "exportSubagent", "error": "exportError",
            "attachments": "exportAttachments", "project": "exportProject", "temporary": "temporaryFolder", "model": "exportModel",
            "created": "exportCreated", "updated": "exportUpdated", "exported": "exportExported",
            "cut": "exportCut", "seconds": "secondsShort", "interrupted": "interrupted", "untitled": "untitled",
            "state_done": "exportStateDone", "state_error": "exportStateError", "state_running": "exportStateRunning",
            "state_interrupted": "exportStateInterrupted"}
    labels = {name: text(key) for name, key in keys.items()}
    labels["notices"] = {key: text(key) for key in ("backgroundDone", "backgroundStopped", "questionTimedOut", "thinkingStopped",
                                                    "telegramAnswered", "telegramApprovedNotice", "telegramDeniedNotice",
                                                    "retryScheduled", "fallbackStarted", "fallbackEnded", "turnReverted",
                                                    "goalAchieved", "goalFailed", "goalCleared", "goalNotYet", "goalUnclear",
                                                    "goalResumed", "goalPaused_stopped", "goalPaused_error",
                                                    "goalPaused_stalled", "goalPaused_limit", "goalPaused_unclear",
                                                    "hookFailed", "hookFeedback", "modelRetryLimit", "modelRetryBusy",
                                                    "modelRetryOffline", "modelRetryGaveUp", "modelRetryLong",
                                                    "lockCut", "lockCutOwn", "lockRefused", "lockRead")}
    return labels


def notice_label(labels, block):
    """A notice's words in the export's language, with its numbers (a wait, a try) put in."""
    label = labels["notices"].get(block.get("key") or "", "")
    for name, value in (block.get("params") or {}).items():
        label = label.replace("{" + str(name) + "}", str(value))
    return label
