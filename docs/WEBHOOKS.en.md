# Workroom Agent: webhooks and the server mode

A webhook starts the agent from outside: a script, CI or a monitoring job posts a message (and
files, such as a log) to the webhook's address, and the agent works on it in the webhook's folder,
by the webhook's own instructions. Then the app can commit and push with Git, run a command, notify
the notification channels and stop the chat's engine.

Example: a scraper an AI wrote breaks because the site changed its markup. The scraper's error
handler posts the error and its log to a webhook whose instructions say *"read the log, find what
changed on the page, fix the selectors, run the scraper once, push the fix"*. The agent does it; the
webhook commits and pushes, runs `python scraper.py --once`, and the phone gets the report.

## Settings → Webhooks

- **Webhook server on**, **Listen on** (`127.0.0.1` for this computer only, `0.0.0.0` for others —
  put it behind HTTPS, for example a reverse proxy), **Port** (8787), **Public address** (how others
  reach it; used in the addresses shown and in answer links).
- Each webhook: a **name**, the **folder** to work in, its **instructions** (a system prompt for
  what to do with what arrives), the **permission mode** (accept edits, full access, ask before
  changes, plan only), a **model** (the app's by default), and what happens **when the agent is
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

## The server mode

On a server (no screen), run the app without a window:

```sh
./start.sh --server            # macOS, Linux
.venv\Scripts\python.exe main.py --server
```

It prints the webhooks' addresses and the notification channels, starts the webhook server even if
Settings leave it off, and stops with Ctrl+C or SIGTERM (every chat's engine with it). Set the
webhooks and channels up first in the desktop app on the same data folder (`--data-dir`), or copy
that folder to the server. Approvals from a run go to the two-way channels (ntfy, Matrix, Zulip,
Telegram, your own server); chats are kept in the data folder as usual.
