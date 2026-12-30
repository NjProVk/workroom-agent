# Workroom Agent: webhooks and the server mode

A webhook starts the agent, or a whole scheme, from outside: a script, CI or a monitoring job posts
a message (and files, such as a log) to the webhook's address, and the agent works on it in the
webhook's folder, by the webhook's own instructions. Then the app can commit and push with Git, run a
command, notify the notification channels and stop the chat's engine. A webhook can run one of your
[schemes](SCHEMES.en.md) instead: several agents, each with its own role, model and tools.

Example: a scraper an AI wrote breaks because the site changed its markup. The scraper's error
handler posts the error and its log to a webhook whose instructions say *"read the log, find what
changed on the page, fix the selectors, run the scraper once, push the fix"*. The agent does it; the
webhook commits and pushes, runs `python scraper.py --once`, and the phone gets the report.

## Settings → Webhooks

- **Receive webhooks**, **Who can reach it** (this computer only, every network this computer is in, or
  another address; for others put it behind HTTPS, for example a reverse proxy), **Port** (8787), **Public address** (how others
  reach it; used in the addresses shown and in answer links).
- Each webhook: a **name**, the **folder** to work in, its **instructions** (a system prompt for
  what to do with what arrives), the **permission mode** (accept edits, full access, ask before
  changes, view only), a **model** (the app's by default), and what happens **when the agent is
  done**: Git (nothing, commit, commit and push), a command to run, tell the channels, stop the engine.
- A webhook's **token** is shown once, when it is made, with a ready `curl` line. The app keeps only
  an encrypted copy; lost it? Edit the webhook and make a new one.

## The API

```
POST /hooks/<id>
Authorization: Bearer <token>          (or X-Workroom-Token: <token>, or ?token=<token>)
Content-Type: application/json

{
  "message": "The scraper broke: no .price on the page",
  "files": [{"name": "run.log", "content": "..."},
            {"name": "page.png", "content": "<base64>", "base64": true}],
  "data": {"url": "https://example.com/catalog", "exit_code": 1},
  "wait": false,
  "timeout": 600
}
```

- `message` (or a plain-text body), `files` (up to 20; saved in `<folder>/.workroom/incoming/<run>/`,
  which Git never sees: the folder ignores itself), `data` (any JSON, shown to the agent as is).
- Answer `202`: `{"ok": true, "chat_id": "...", "status_url": ".../runs/<chat_id>"}`. With
  `"wait": true` the answer comes when the agent is done (at most `timeout` seconds), as the status.
- `GET /runs/<chat_id>` with the same token: `{"status": "running" | "done" | "failed", "answer": "...",
  "after": [{"step": "git commit", "ok": true, "output": "..."}], "started": ..., "finished": ...}`.
  With the honest summary on (Settings → Agent) the answer has `facts` too, from the app's own
  record of the turn: `text` (the line shown under the answer), `level` (`ok`, `warn` or `bad`), `state`
  (`checked`, `failed`, `stale`: checked before the last edit, `unchecked`, `unknown`, `running`, `undone`
  or `cut`), `also` (further states), and the `checks`, `edits`, `undone` and `running` themselves.
- At most four webhook runs work at once; a fifth gets `429`. A wrong token or webhook gets `404`.
- `GET /health` answers `{"ok": true}`.

### Answers from your own server

The **generic webhook** notification channel (Settings → Notifications) sends approvals and the
agent's questions to your URL with an `answer` part:

```json
"answer": {"url": "https://agent.example.com/answer", "token": "…", "key": "ab12",
           "choices": [{"label": "✅ Approve", "value": "y"}, {"label": "❌ Deny", "value": "n"}], "free_text": false}
```

Post `{"token": "…", "value": "y"}` to that URL to answer. Each token answers its question once.

## A scheme instead of the agent

**What a call runs** in a webhook's settings picks the agent (with the fields below it) or one of the
schemes. A scheme works in its own folder, with its own blocks, the checks it runs before it calls the
task done, and its own steps after the work (Git, commands, notifications), so the webhook's folder,
model and steps after the work are not used. What a call brings (the message, the files, the data),
with the webhook's instructions, becomes the scheme's task; the files are saved in the scheme's folder,
in `.workroom/incoming/`.

Example: a parser runs on a server, and its error handler posts the error and its log when it breaks.
The webhook runs the scheme *Parser repair*, which works on a clone of the parser's repository:

- **Fixer** (the start block) reads the log and the code, finds what changed on the site and fixes the
  parser; **Reviewer** (the main block) reads the change and sends it back with notes until it holds.
- **Checks**: `python parser.py --once`, so the scheme only calls the task done when the parser runs.
- **After the work**: commit and push, then a command that puts the fix on the server, such as
  `ssh parser-host "cd /srv/parser && git pull && systemctl restart parser"`, and a message to your
  phone through the notification channels: the service went down, what was wrong, what was changed.
- **Run without me** on, so a block's question goes to the block before it instead of waiting for you.
- A **permission mode** that lets the run go on (approvals still follow it), or a two-way notification
  channel, such as Telegram, to approve its commands from your phone.

The call and its answer are the same as for the agent; `chat_id` is the run's id, and `status_url`
follows the scheme until it is done, with the results of its checks and of its steps after the work in
`after`.

## The server mode

On a server (no screen), run the app without a window:

```sh
./start.sh --server            # macOS, Linux
.venv\Scripts\python.exe main.py --server
```

It needs no screen and none of the libraries of a desktop: on a bare Debian or Ubuntu
`sudo apt install libglib2.0-0 libgssapi-krb5-2 libbrotli1` is enough. The app itself has to be installed whole (`./setup.sh`, not
`--console`).

It prints the webhooks' addresses and the notification channels, starts the webhook server even if
Settings leave it off, and stops with Ctrl+C or SIGTERM (every chat's engine with it). Set the
webhooks and channels up first in the desktop app on the same data folder (`--data-dir`), or copy
that folder to the server. Approvals from a run go to the two-way channels (ntfy, Matrix, Zulip,
Telegram, your own server); chats are kept in the data folder as usual.
