# Architecture

## Data flow

```text
Edge/Chrome window: local HTML/CSS/JS (fallback: Qt WebEngine)
              │ WebSocket 127.0.0.1 + token (Qt: QWebChannel): request / response / changed
              ▼
Python Bridge ────────────── SQLite: history and drafts
    │        └────────────── Settings + DPAPI
    │        └────────────── QThreadPool: files, Git, HTTP metadata
    │ JSONL over stdin/stdout
    ▼
QProcess: sim_gui.engine.worker, one per conversation
    ├── settings and permissions of this session only
    ├── prompt_bridge → question in the GUI → answer to stdin
    ├── RunControl → cancel / stop-tool / steering
    ├── AgentModel.stream → StreamEvent → GUI history
    ├── tap_stream → the engine's own log
    └── session_io → memory.json → resume after a restart
```

## Why each session has its own process

The engine holds global objects for settings, the active RunControl, the question handler, MCP, and the current project. Separate processes let the app use these APIs without changing the original CLI or mixing conversations. The adapter redirects the runtime path, output directories, and external access to a dedicated session folder.

Only the worker imports the engine. The main window does not import LangChain, Chroma, or the agent's tools. The interface continues to handle input while the model loads or a tool runs. Up to two idle processes stay alive so their sessions can resume quickly. The rest are released after their memory is saved. Active processes are never unloaded automatically.

## Protocol

One JSON record per line. The worker reserves `stdout` for the protocol. The original engine's regular output goes to `stderr` and appears in diagnostics.

Commands are `init`, `send`, `inject`, `cancel`, `stop_tool`, `end_pause`, `answer`, `permission`, `command`, `mcp_control`, `mcp_rules`, `subagent_cancel`, `shutdown`.

The original engine emits `thinking`, `thinking_done`, `tool_args`, `tool_call`, `tool_result`, `content`, `done`, `error`, `stats`, `status`, `cancelled`. The adapter also emits `ready`, `question`, `question_resolved`, `notice`, `telemetry`, `pause`, `tool_catalog`, `mcp_state`, `file_changes`, `subagent_status`, `subagent_event`, `turn_finished`, `worker_exit`.

AgentModel's `done` event contains a summary for memory, including tool traces. The GUI keeps the streamed `content` and tool cards on screen. `turn_finished` means the stream has been processed and the memory snapshot saved. It returns the session to `idle`.

A separate thread reads stdin. It can answer a blocking tool question, request cancellation, or pass on a clarification while the asyncio loop runs the turn. Questions have IDs so an old answer cannot resolve a new question.

## Access boundaries

WebChannel exposes only the Bridge object, with its `request` method and signals. The allowed operation names are explicitly listed. RPC provides no access to arbitrary Python code, shell commands, or engine objects.

Model-generated Markdown passes through DOMPurify. The CSP blocks network requests from the page, external scripts, forms, and remote images. The main page cannot navigate to arbitrary local files. Regular HTTP(S) links open in the system browser when the user clicks them.

The file viewer checks `Path.resolve()` and allows only approved paths inside the selected project. It rejects escapes through `..` or symlinks and enforces size limits. It never calls agent tools. Git runs with an argument array and `--no-ext-diff`. File names follow `--`.

`agent_sim` handles tool permissions. The GUI gives no approval when a question is closed, a failure occurs, or a timeout expires. The engine's file boundary does not sandbox the commands it runs at the OS level.

## Making changes

- New interface action: add a `data-action` handler in `frontend/app.js` and, if access to Python is needed, a separate allowed RPC operation in `bridge.py`.
- New setting: update `DEFAULTS`, validation, and, if needed, `ENGINE_KEYS` in `services/settings.py`. Add the field to the frontend and text to `frontend/locales`.
- New event: transform the history in `services/store.py` and render the block in the frontend.
- A part of the page that is drawn anew by itself (an event of the app, a late answer) gets its HTML through `Redraw.into` (`frontend/redraw.js`): the field somebody types in stays in the page, with its cursor, its selection and a word half composed. `innerHTML` would take it away.
- Long-running operation: use `Bridge.background` to keep the Qt main thread free.
- Add new tools and agent behaviors to the original `agent_sim`. The GUI continues to use the same engine.

The local Markdown libraries are pinned in `frontend/vendor/versions.json`, alongside their licenses. When updating them, keep the UI self-contained and rerun the sanitization tests.

## Streaming interface and extensions 0.2

`frontend/transcript.js` keeps message, group, and tool nodes by key. Stream packets update text and small headings. Open `<details>`, context that has already loaded, and images stay in place. Large outputs are stored separately through `Outputs` and delivered in pages. `ChangeTracker` snapshots define the session's initial state independently of Git HEAD.

The subagent adapter wraps the existing `_execute` and keeps the original logic for delegation, cancellation, and permission inheritance. LangChain callbacks and runtime hooks send text, reasoning, and tools to a separate transcript. Permission boundaries can only narrow, and the behavior for resolving questions is explicit. MCP policy filters the actual tool set before the subagent graph is built.

For a recognized stdio browser-mcp server (the copy in `mcp-servers/browser`, or the user's own: a `server.py` beside its `browser_mcp` package), the only change is to the launch command inside the GUI process. It uses the same configured Python through `engine/browser_server.py`. The existing `Session` still owns the browser. The local HTTP relay binds to `127.0.0.1` and requires the generated token from the manifest in the session folder. Python makes the network request and keeps the token out of JavaScript. The GUI receives page frames as raster data URLs, so remote HTML stays outside the WebChannel context. Actions that make changes use the original session lock. Passive frames keep coming while a navigation tool runs.

## Streaming data flow

The main cost of streaming is the work done per frame, so that work scales with how much has changed, regardless of conversation length.

`Bridge.publish_dirty` sends the page a `session_delta` with the changed session fields and the tail of the latest message. `tail_delta` only checks the latest block and unfinished tools. Text arrives as `{"append": ...}`. Subagents are sent the same way and only when they change. Python explicitly marks cleared fields: `question`, `pause`, and `activity` arrive as `null`. A full `session` is sent after user actions that change the history.

The page applies the delta in `applyTail`. If the counters disagree, it requests `get_session`, and the response becomes the new baseline on the Python side. For a chat that is offscreen, Python sends only `session_summary` and sends it only when the sidebar row changes.

The chat itself goes to the page through `page_view.py`: what can be seen when it opens. A finished step carries its name, state, times, and the arguments its row shows; `held`, a number that changes only with its words, stands for the rest, and the page asks for them with `chat_step` when the step is opened. A subagent comes without its transcript until the page asks with `subagent_messages`; from then on its deltas come too. Code that reads a step's result, arguments, or thought on the page must be ready for `held`.

`transcript.js` splits the reply's Markdown at `stableBoundary`. The next token cannot change anything before the boundary, so that part is built once. On each frame, `marked` and DOMPurify process only the tail. The boundary never falls inside a code block or before a continuation of a list, block quote, or table. When the reply is complete, the full text is built once. A collapsed tool group's rows are created when it first opens.

`Store.save_later` serializes the session on the Qt thread while that thread owns the object. A separate thread commits to SQLite using its own connection. `Store.delete` and `Store.close` wait for the queue.

## Importing CLI sessions

The engine's `conversation.json` stores model memory as one user message and one combined reply per turn. `working_memory` combines a turn's reasoning and truncates the results. Only `history.jsonl` has a step-by-step record of the conversation.

`services/cli_import.py` builds a chat from the log and replays its entries through `apply_event`, so imported chats have the same blocks as live chats. The snapshot covers what the log lacks, including turns from an earlier session (`/load`, `/recall-session`) and replies from modes that do not log individual steps. It matches the user message text with the `User message:` marker removed. A thread pool does the parsing, and the Qt thread writes the result to SQLite.

## Tool catalog

Only the loaded engine knows which tools are available. `Bridge.start_probe` starts a short-lived process without a session, fetches `tool_catalog`, and stops it. The result is stored in `tool_catalog.json`, and live sessions update the same cache. The probe makes no model requests, so it works while the model server is off.

## Workspaces

Folders other than the working folder are passed to the process as `workspace_folders`. The worker adds them to `additional_working_directories`, using the same mechanism as `/permissions add-dir`. Subagents inherit the list. Changing the folders restarts the process on the next turn.

Before each turn, `Worker.context_notes` collects material to append to the system message, including workspace folders, project instructions, notebook rules and titles, and the rule about explanations before tool calls. `Worker.attachments` adds material that changes from turn to turn, such as related notes and tool results from the previous reply, to the user message itself. That keeps the start of the prompt stable, and each insertion enters the history once. Titles are sorted so a new note does not shift the start of the prompt and invalidate local models' prefix cache.

## Window and rendering

`web_host.py` opens the page in an Edge or Chrome app window. Measurements showed that Qt WebEngine in software mode takes 700 ms to show a dialog at 4K. In GPU mode it leaks a frame-sized texture on every frame (D3D11, Vulkan, OpenGL, widget and QML, Qt 6.10 and 6.12). The page's frame counters stayed at 60 despite the noticeable delay. Measure responsiveness from real input to pixels with `tests/qt_latency_runner.py` and `tests/browser_latency_runner.py`.

Bridge is transport-independent. The page gets one object with `request`, `response`, and `changed`. The browser uses a WebSocket, where the first character of the message (`r` or `c`) selects the channel. Qt uses QWebChannel. `ThreadingHTTPServer` serves static assets on `127.0.0.1`, and the saved theme is inserted into `index.html`. The token travels in the URL fragment and stays out of requests. The socket only accepts that token and its own page's origin. `open_url` opens links in the regular browser.

File pickers still use Qt. `DialogOwner` makes them children of the browser window so Windows opens them in front. Python exits if the socket closes and no new connection appears within 4 seconds, giving the page time to reload without stopping the app.

In the fallback Qt window, continuous CSS animations are expensive. A smooth spinner repainted a layer every frame and reduced the frame rate from 60 to 30 frames per second. The `.spinner` therefore animates in steps, and the sidebar activity indicator is static.
