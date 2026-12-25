# Workroom Agent — detailed user guide

For an overview, installation, and first launch, see the [README](../README.md). This guide covers the app section by section.

A local Python desktop app for the existing `agent_sim` engine. It has light and dark themes, a sidebar for workspaces and chats, and a tabbed work area. Use your own engine, models, and API.

The GUI uses the console project directly. It contains no copy of the agent logic and leaves the project's `config.ini`, `mcp_servers.json`, `.runtime_project`, and source files intact.

![The Workroom Agent main screen](screenshots/home.png)

## Launch

A release build starts like any other app: from the Start menu or `Workroom Agent.exe` on Windows, from Applications on macOS, and as the AppImage or `./workroom-agent` on Linux. Which file to download for which system is in the [README](../README.md#download).

From a clone of the repository, run **`setup.bat`** once (`./setup.sh` on macOS and Linux), then **`start.bat`** (`./start.sh`). The engine is in this repository's `agent_sim` folder, so nothing else has to be downloaded. On Windows the app opens in a single window without a console, using `pythonw.exe`: the `start.bat` window flashes briefly and closes. **Settings → About → Make the shortcut** puts shortcuts on the desktop and in the Start menu that open the app window directly. When the app runs without a console, everything it prints goes to `agent-sim.log` in the data folder. If startup fails, the reason appears in a message box and in `agent-sim-start-error.log` next to `main.py`. To see the output as it happens, start the app with **`start-console.bat`**.

Or run it from PowerShell in the repository folder:

```powershell
.\.venv\Scripts\python.exe main.py
```

A different engine or project at launch:

```powershell
.\.venv\Scripts\python.exe main.py --engine-path "D:\projects\agent_sim" --project "D:\work\my-project"
```

`--data-dir "D:\agent-sim-data"` lets you choose a separate data folder, for example for an independent test profile.

## First session

1. In **Settings → Connection**, check the server's address and choose a model: a click on the field asks the server for its list. “Test connection” tries what is written there without saving it. On first launch, the GUI reads them from `agent_sim/config.ini` and `AGENT_SIM_*`.
2. Create a workspace with the folder button in the sidebar, or choose a folder below the composer.
3. Choose a model and permission mode, describe the task, and press Enter.
4. Tool approvals and the agent's questions appear right above the composer.
5. The right panel button opens session and Git changes, files, statistics, subagents, and the built-in MCP browser.

## Workspaces

A workspace has a name, one or more folders, and its own chats. Workspaces appear in a tree in the sidebar. The arrow collapses a workspace, `+` opens a new chat in it, and right-clicking or selecting `⋯` opens the edit and delete options.

The first folder is the main folder and is where new chats start. To use a different folder, select it below the composer. The agent has access to every folder in the workspace. They are added to the engine's working directories and listed in the context. Deleting a workspace leaves its chats and folders on disk. Chats without a workspace appear under “Recent sessions.” To move a chat, use its menu.

In a git project, new chats can work on a branch of their own (**Settings → Agent → Where new chats in a git project work**): each chat on its own branch, or a workspace's chats on one shared branch. The branch lives in a separate folder (a git worktree in the app's data folder), so parallel chats never mix and the project's own working copy stays as you left it; files git ignores (dependencies, `.env`) are not in it. The chat's header shows the branch, and its menu merges the branch into the project (a conflict leaves the project as it was) or deletes it with its folder. Schemes and webhooks have the same switch for each run.

## Importing sessions from the console

**Import session** lists searchable console sessions, so you can find them from the app. **Choose file…** accepts `conversation.json`, `history.jsonl`, a `/dump` dump, and a Desktop export.

The import reads the step-by-step `history.jsonl` log because `conversation.json` only contains compacted memory, with one user message and one combined reply per turn. The import restores reasoning, text between steps, tool calls with their full arguments and results, errors, tokens, and working time. Blocks are grouped just as they are in a new chat. For a `/dump` dump, the log is found automatically in the engine archive.

Turns restored from an earlier session come from the snapshot and the `working_memory` log. The CLI truncates the results there to 8,000 characters and combines each turn's reasoning. Internal markers such as `[RESTORED HISTORICAL SESSIONS…]` are hidden in user messages, while the model still receives them.

You can continue a chat after import. To update sessions imported with an older version of the app, import them again.

## Working in a chat

- **Editing and deleting.** Hover over a message to reveal its buttons, or right-click for the same actions. After an edit, the next turn's context is rebuilt from the visible history.
- **Send again.** In the editor for your own message, this button removes everything after the message and runs the turn again.
- **Continue generating.** This button appears on a reply that was interrupted, for example by a lost connection. The reply continues in the same message and keeps the part already received.
- **Code.** Code blocks have a copy button. You can view rendered `svg` and `html` blocks.
- **Images.** Paste with Ctrl+V or drag an image into the window. You can add up to six PNG, JPEG, GIF, or WebP files. Large images are resized to 2,048 px. The file is saved in the session folder, the agent views it with `view_image`, and the chat shows a thumbnail. “Vision” turns on automatically if it was off.
- **Drag and drop files.** Drag or paste files into the window with Ctrl+V, up to eight at 20 MB each. Files can come from any folder, including when the chat uses a temporary folder. The page reads the file and the app copies it into the chat's folder (`runtime/<id>/core/attachments`), leaving the original in place. A text file of up to 200,000 characters goes into the message in full. For larger or binary files, the message includes the path to the copy so the agent can open it with its tools. The “+” button attaches project files and takes a screenshot.
- **New chat from here.** Use the branch button on a message or the same action in its context menu. Branching from a reply includes all history through that reply. Branching from your own message includes the preceding history and puts that message in the composer for you to edit and send. A branch from the latest reply gets the engine memory as is. A branch from an earlier point rebuilds it from the visible history. Full tool results are copied. The original chat stays as it was, and the new one is named “… · branch.”
- **Message times.** Your message shows when you sent it. A reply shows when it started and how long it took (“14:32 · 2 min 13 s”). Messages from earlier days also show the date. Times appear in Markdown and HTML exports and in search. You can hide them in **Settings → Appearance**. Messages written before this version have no times.
- **Chat titles** (**Settings → Agent**, “The model names the chat,” on). The model writes a short title at the start of its first answer, and the app takes that line out before you see it. This takes no request of its own and leaves the server's cache as it is. If there is no topic yet, such as after a greeting, the app asks again with your next messages, three times in all. Changing or resending the first message names the chat anew. A title you gave the chat yourself is never replaced.
- **New answer in another chat.** When a turn finishes in a chat that is offscreen, a dot appears next to it in the chat list. Opening the chat clears the dot. You can turn it off in **Settings → Appearance**.
- **Tokens beside an answer.** Next to the reply time, the app shows how many tokens the turn read in its last request and how many it wrote, for example “45.2K → 830 tokens,” as counted by the server. “≈” marks an estimate when the server did not supply a count. The counts also appear in exports. You can turn them off in the same settings.
- **Cache beside an answer** (**Settings → Appearance → Server cache**, on). Next to the tokens, “cache 41K · reread 3.4K” shows how much the server took from its cache in the first request of the turn and how much it reread over the whole turn. The tooltip breaks it down by request. If the server discarded more than the threshold it had cached after the previous request (8,000 tokens by default), the badge is highlighted and gives a likely cause. Possible causes include a change of model, tool set, system prompt, or slot, compaction or editing of history, another chat or subagent taking the cache, or a restart. New content such as your message and tool results does not count as a loss. The counts come from `timings.cache_n`/`prompt_n` for llama.cpp and `prompt_tokens_details.cached_tokens` for OpenAI-style servers. Servers that do not provide them have no badge.
- **Avoid rereading the prompt** (**Settings → Agent → Server cache**). A server with a cache (llama.cpp with one slot) can reuse the conversation as long as the start of the request stays the same. Four switches keep it stable, and each can also restore the earlier behavior:
  - **Plan with the same prompt and tools** (on). The planning request uses the same system prompt, tools, and history as the working request. The instruction to make a plan goes at the end, after your message. Planning used to have its own prompt and tools, so the server read the entire conversation twice on every turn. Now it only reads the new tail. Engine rules disallow writes during planning before hooks or approval cards run. The agent can read files if “Read while planning” is on and cannot perform other actions.
  - **A fixed tool list** (on and applies when “Full tool schemas” is off). The agent calls tools found with `tool_search` through `use_tool(name, arguments)`. The request's tool list and the deferred tool names in the system prompt stay fixed. The chat shows it as a call to the tool itself. Permissions and hooks use the tool's name.
  - **Permission mode in the system prompt** (off). When they change, “View only” mode and the list of tools currently requiring approval go to the agent with your message (`<permission_state>`). So does the instruction that planning is off for the turn. This once went in the system prompt, so changing the mode or toggling “Plan first” made the server reread everything.
  - **Note titles in the system prompt** (off). See “Memory.”
- **Chat cache on the server's disk** (**Settings → Connection**, off). This works only with llama.cpp started with `--slot-save-path FOLDER`. Before a subagent or another chat takes a slot, the current chat's cache is saved to a file on the server (`POST /slots/<id>?action=save`, one `agentsim-<chat>.bin` file per chat). It is loaded back before that chat's next request (`action=restore`), so the server can skip rereading the conversation. Subagent caches are not saved. The minimum cache size to save is 8,000 tokens and can be changed. The server can reread a short conversation faster. The app tracks slot owners across all chats in `slot-cache.json` in the data folder. Everything happens inside the shared model request queue. The app knows the slot if “llama.cpp slots” is enabled or the server has one slot. If a server does not support this, the app reports it and stops asking. Files stay on the server and are large, from hundreds of MB to several GB for a long conversation. Deleting a chat does not delete its file. The turn timeline shows the load in its own “Chat cache from the server's disk” bar. The cache badge's tooltip shows how many tokens were loaded.
- **Your own model in one press** (the “Model” step of the first-run setup, and **Settings → Model servers**). The app looks at the graphics card, the memory and the disks and offers an engine, a model and a folder; “Download and start” does the rest. The engine is tried before the model is downloaded, so a build that does not run here costs little, and another one is offered. A download goes on after a break, a pause or closing the app, and every file is compared with its SHA-256. Then the model is started, asked for an answer and a tool call, and chosen for new chats. “Change” opens the engine (llama.cpp, KoboldCpp, Ollama, a program you have, or an archive by its address), its version and build, the model, the folders and the sources (a mirror of Hugging Face, your own list of models, a key). Besides the models offered, any GGUF model on Hugging Face can be found there by name or address: only the files of the chosen build are downloaded, together with its n-gram table when the build comes without one. If something fails, the card says why and what to do next. What was downloaded stands lower on the same page: update an engine or go back to the version before, delete, or move the folders. LM Studio and Strata are installed from their own sites.
- **Model servers the app starts** (**Settings → Model servers**). A profile starts a server on this computer: the app runs its command, shows whether the server answers, keeps what it prints, and stops it when the app closes, unless the profile says to leave it running; a profile can also start with the app. For llama.cpp, Strata, Ollama, LM Studio, KoboldCpp and vLLM you pick a ready setting (one chat with the whole context, several chats and subagents, little video memory, processor only), the program, the model and the context, and the app writes the command, shown as it will run; “Write the command myself” gives it to you, for another engine or another version. The program and the models are looked for on this computer: where the profile says, on PATH and where installers put them; a model is then picked from a list: Strata's own models by its family and build, Ollama's models, GGUF files from LM Studio, Hugging Face, llama.cpp's cache and the folders the profiles use, and Hugging Face's models for vLLM. Most models that see pictures keep that part in a separate `mmproj` file: the app finds it beside the model and says when it is missing. “Use for chats” puts the profile's address into **Settings → Connection**. Profiles stay on this computer and are never carried in a settings file.
- **Answer again.** The button on the latest reply writes a new reply from the same request. The old one remains available as a variant (**Settings → Appearance**, “Keep earlier answers,” on). Use ‹ 2/3 › to browse variants. The chat continues from the one on screen, and the engine memory is rebuilt for it. File edits from earlier variants stay on disk.
- **Visuals in answers** (**Settings → Agent**, on). The agent can draw a mockup, a diagram, options side by side or a small chart right in its answer, in your theme's colours. Buttons in a visual put a reply into the composer, after what you have typed; you send it. A visual runs in a sandbox and can reach neither the app nor the internet. The eye button switches it to its code. Every request carries about 130 tokens for this; the drawing rules come only when the agent draws.
- **Media in answers** (**Settings → Appearance**, on). When the agent names an image, a GIF, a video or a sound in its answer (`![what it shows](path)`), the chat draws it where it stands. A path is absolute or relative to the project. Point at a picture and a magnifier appears; a click opens it in the middle of the window, and a click there, on the picture or beside it, or Esc closes it. A button above a picture larger than the window shows it in full size. With “Play GIFs in the chat” off, a GIF stays on its first frame until you open it. A file on the web is not loaded by the page at all: the app fetches it, and by default only after your click, because an address written by a model can carry data it was tricked into leaking. “Media from the web” sets this to always or never. A file is told by its contents, not by its name, so only real media is shown.
- **Agent task list.** The collapsible list above the composer shows what the agent last recorded with `todo_write`, with a progress ring, the current task, and check marks. It appears while work remains. You can turn it off in the same settings.
- **Outline of a long chat.** The strip on the right appears from six messages onward. It shows requests, errors, bookmarks, and goals, with a box around the visible part. Click to jump to a message. You can turn it off in the same settings.
- **Two chats side by side** (same settings, 520 px wide). Right-click a chat in the list and choose “Open beside.” The live chat appears on the right, with its own composer and stop control. “Make it the main chat” swaps the two. Right-click a subagent tab to open it beside the chat.
- **“Ask about this.”** Select part of a message and a button appears above it. Click to quote the selection in the composer (`> …`). You can turn this off in **Settings → Appearance → In the chat**.
- **File paths are links.** A path in `code` (`src/app.py`, `src/app.py:42`, `.env`) or a relative link in a reply opens the file at the relevant line in the side panel. If the chat changed the file, its changes open in the “Changes” tab. `console.log` and `process.env` do not become links. You can turn this off in the same settings.
- **Keys in the chat.** `Alt+↑` and `Alt+↓` go to the previous or next message. `Ctrl+Tab` and `Ctrl+Shift+Tab` cycle through the tabs above the chat. Change them in **Settings → Keyboard shortcuts**, or turn them off in **Appearance → In the chat**.
- **Order of tabs above the chat.** Drag a tab to another position in its group (at the edge, pinned, or the others). The app remembers the order. You can turn this off in the same settings.
- **Voice input** (**Settings → Voice**, off). Press the microphone button by the composer to speak. The recording time appears above the button. Press it again to put the recognized text in the composer, or press `Esc` to cancel. The recording (WAV, 16 kHz, mono) goes only to the speech recognition server set in Settings, either whisper.cpp (`whisper-server -m ggml-small.bin --port 8178`, address `http://127.0.0.1:8178/inference`) or OpenAI-style (`…/v1/audio/transcriptions`, such as faster-whisper-server, speaches, or LocalAI). The app skips browser speech recognition because Edge sends audio to Microsoft's cloud. The usual address is filled in when you choose the program, and “Try the microphone” checks everything before you save. You can send recognized text immediately.
- **Reading answers aloud** (**Settings → Voice**, off). A button under an answer reads it, and a second press stops; code, links and tables are skipped. System voices speak on this computer without a server, and a browser's online voices are not used. Or name a speech server with an OpenAI-style address (`…/v1/audio/speech`, such as Kokoro-FastAPI, openedai-speech, or LocalAI): the text goes only there, piece by piece. “Listen to the voice” lets you hear it first. Each new answer can be read at once.
- **Bookmarks.** Use the bookmark button on a message or in its context menu to mark it. A bar appears on its left. The bookmark button in the chat header opens this chat's bookmarks; “Bookmarks and notes” at the bottom of the sidebar opens those of the project or of all chats. Click a bookmark to open the chat at that message.
- **Notes.** Select text in a chat and press “To notes” beside it or in the context menu, or write your own in the window “Bookmarks and notes”. A note stays in its project until you press “Only in …” under it and so show it in all projects. The chat's name under a note leads back to its message; the note stays even if the chat is deleted. No model sees your notes: “To the message” puts one into the message field as a quotation, and only so does it reach a model.
- **Command palette** (`Ctrl+Shift+P`). Search for any action, including a new chat, search, planning, permission mode, changing a model, exporting, archive, context compaction, trash, and memory, or for any setting. Use the arrow keys to select and Enter to run. Settings open on their own tab with the item highlighted.
- **Keyboard shortcuts** (`F1`). All shortcuts appear on one page. Change the palette and cheat sheet shortcuts in **Settings → Keyboard shortcuts**. F1–F12 can be used without Ctrl.
- **Up arrow.** In an empty composer, this recalls earlier messages in the chat, newest first. ↓ goes the other way, as in a terminal. Text you have typed is kept. Turn it off in **Settings → General**.
- **Stop thinking.** While the model is reasoning, this button appears below the composer. A subagent tab has its own button, which only affects that subagent. The main agent's button only affects the main agent. The reply stream stops, the turn continues, and the reasoning so far stays in the chat. Set how to continue in **Settings → Agent → Stopping a reasoning**:
  - **Auto** (default). Uses “Complete the reasoning” when reasoning comes inside the reply in `<think>` (llama.cpp), and “Send the model a message” otherwise.
  - **Complete the reasoning.** The same model reply goes back with its reasoning closed and a final phrase in the model's voice (“The user stopped my reasoning…”). The model continues that reply by answering or calling a tool. The server already has the content in its cache and does not reread it. The server must be able to continue the last model message. llama.cpp can do this unless started with `--no-prefill-assistant`.
  - **Send the model a message.** A message goes at the end of the conversation with the reasoning so far and a request to act now. You can change the text in Settings. `{reasoning}` is the placeholder for the reasoning. The conversation up to that point stays in the server cache.
  - **Turn off reasoning.** Sends a message and disables reasoning, as in earlier versions. Servers that put the reasoning level at the start of the prompt (Strata, gpt-oss) then reread the entire context. The first three options keep the request settings the same.
- **Subsessions.** The agent can start a separate session with `start_session`, like asking a colleague for help. It writes a detailed assignment. The default folder is the same as the chat's, or one of the workspace folders. Starting a session asks for approval like any other action. The new session has a ↳ icon in the list. Use “Open session” on the call to open it. `session_status` shows the agent the session's status and latest reply.
- **Subagents in the background** (**Settings → Subagents**, “Allow subagents in the background,” on). When off, `delegate_task` and `continue_subagent` have no `background` parameter. The main agent always waits for the subagent, even if its definition asks to run in the background. For a single-slot local model, the two streams still take turns. Calls to other models (`call_model`) still go to their own servers.
- **The chat's console** (**Settings → Console**, on). The console button in the top bar (or ``Ctrl+` ``) opens the “Console” tab. This is the chat's live shell (PowerShell on Windows, otherwise pwsh or bash) and keeps its folder, variables, and activated environment between commands. Press `Enter` to run, `Shift+Enter` for a new line, `↑`/`↓` for earlier commands, `Ctrl+C` to stop (the shell restarts and keeps the folder), and `Ctrl+L` to clear. While a command runs, the line goes to its input, for example if a program asks for something. The agent:
  - sees the commands you ran since the previous message and their output with your next message (`<terminal_activity>`, up to 6,000 characters, newest commands first). You can turn this off.
  - runs commands there with `terminal_run`. Each command needs approval, just like `run_command`. Its commands are marked “agent,” and the tab appears without stealing focus. A command can run for up to 600 seconds, after which the console restarts.
  - reads the entire console with `terminal_read`.
  The console is available in a new chat before its first message. It opens in the selected folder. The first message attaches that console to the new chat and sends the agent whatever you ran in it. Agent console tools have a separate switch, “The agent may work in the console.” Stopping a turn also stops the agent's console command. Deleting a chat closes its console.
- **Right-click.** Input fields offer cut, copy, paste, and select all. Selected text can be copied.
- **Subagents.** Each gets a tab next to **Code**. Click × to close it and restore it from the row above the chat. When a subagent is using a tool, its tab header shows “Stop current tool: name.” This stops that call alone. You can write a reason, which the subagent gets as the call's result before it continues without the tool. “Cancel” stops the entire subagent. “Answer now” asks the subagent for its answer at once: the tool it is running is stopped, further tool calls are refused, and it writes its report from what it has. Its task is not cancelled.
- **Write to a subagent while it works** (**Settings → Subagents**, on). A field appears under each subagent's transcript: in its tab, in the Subagents panel and beside the chat. What you write waits for that subagent's current step to end (a tool call finishes, or the model stops writing) and then joins the subagent's own conversation at its end, the way a message to the main agent does while it works; nothing before it is rewritten, so the model server keeps its cache. Reasoning is not cut off: to bring the end of the step closer, use “Stop thinking” or “Stop the tool” in the subagent's tab. A subagent already writing its report gets your message with that draft and goes on instead of finishing. Until the subagent has the message it stands under the transcript with “Take back”; one the subagent never read (it finished, was stopped, or ran out of time or model calls) stays there marked as not delivered. A finished subagent takes no messages, and the field says so. Your messages use none of the subagent's model calls. The main agent reads in the subagent's result that you wrote to it. It works for a subagent the agent waits for, one in the background and another model called as a subagent; a model without tools gets your message after its answer, in the same conversation. Switch it off if a model handles a message in the middle of its report badly: the field goes away.
- **Sessions.** The context menu offers the name and description, pinning, archive, export, move to a workspace, delete, and “Use.”
- **Multiple chats at once.** Ctrl-click selects a chat, and Shift-click selects the range up to the last selected chat. While anything is selected, a regular click also selects. A bar above the list lets you archive or unarchive, pin, move to a workspace, move to Trash (with confirmation), select all visible chats, or clear the selection (also with Esc). A message explains if a running chat cannot be moved to Trash.
- **Trash.** A deleted session goes to Trash, available from the trash button above the session list, along with its engine folder and draft. Restore it with one click. After 30 days (**Settings → General**), it is deleted permanently. The chat database is copied daily into `backups` in the data folder, with seven copies kept. For each copy, the Trash window shows which chats are missing from both the list and Trash and lets you restore them. The engine memory for those chats is rebuilt from their messages.
- **Export.** Export Markdown to read or share, a self-contained HTML page that opens offline in any browser (it renders Markdown with built-in copies of marked and DOMPurify), or JSON to import back later. The document identifies the user, the agent, messages sent during agent work, and automatic messages. Tool calls include arguments and results (long results are truncated to 20,000 characters). Subagents appear in a separate section.
- **Search all chats.** `Ctrl+K` searches names and content, including your messages, agent replies, tool calls with arguments and results, and subagent conversations. All query words must appear in the same place, regardless of case. Click a result to open the session and highlight the matching message.
- **Search filters.** Below the search field (`Ctrl+K`), “Bookmarks” limits results to marked messages, “Tool errors” limits them to failed calls, and you can also filter by period (today, 7 days, 30 days) and project folder. Filters work with an empty query, for example to find all tool errors from the last week.
- **Turn limit** (**Settings → Agent**, off). After a set time (30 minutes) or number of main-agent tool calls (100), an approval card, Telegram buttons, and a notification ask what to do before the next call. Choose “Go on,” “Stop the turn,” or “Answer now, without tools.” “Go on” gives the agent the same allowance again. Typing your own reply also tells it to go on, with your words passed to the agent. The same settings control how long to wait and what to do without an answer.
- **Loop guard** (same settings, on). If the same tool runs repeatedly with the same arguments, the third call prompts the agent to change its approach. On the fifth, the turn pauses and asks you. If you do not answer in five minutes, the agent is told that it is probably stuck in a loop. It stops calling tools and explains what it tried and where it got stuck. For a subagent, the repeated call is simply denied. You can change the counts and the timeout.
- **Goal: `/goal condition`**. The agent starts working on the condition immediately and continues turn after turn. A check after each turn looks at whether the goal was met. If work remains, the agent is told what is missing and continues on its own. This message is marked “Toward the goal.” If the goal is reached or cannot be reached, it is cleared, the chat records why, and you get a notification.
  - `/goal` shows progress: the condition, time, turns, checks, and what the latest check said. `/goal clear` (also `stop`, `off`, `reset`, `none`, or `cancel`) clears it. A new `/goal` replaces the previous one. Each chat has one goal, which survives restarting the app.
  - The goal panel above the composer shows the condition, state, and latest check. Click for details, use × to clear the goal, or choose “Continue” to resume.
  - The goal pauses until your next message if a turn is stopped or fails, the agent makes no tool calls for several consecutive turns (3), the turn limit is reached (30, or 0 for no limit), or the check gets no answer three times. While background commands or subagents are running, the check waits for a turn after which nothing is running.
  - **Who checks** (**Settings → Agent → Goal**). By default, the chat model checks. Its latest request goes out again with the same settings and tools, followed by its reply and the question of whether the goal was met. It answers in JSON with reached, not reached, or unreachable, and the reason. A server with the conversation in cache reads only the question. The question does not enter chat memory. For a fresh view, choose a model from “Other models,” which receives the conversation as text.
  - The check sees only the chat and cannot run commands, so use a condition it can verify from the output, such as “`npm test` passes and the other tests are untouched.”
- **Scheduled tasks** (**Settings → Schedule**). A prompt runs automatically once at a date and time, every day, on selected weekdays, or every N minutes (at least five). Each run can use a new chat in a selected or temporary folder, or a selected chat. If that chat is busy, the task waits for the turn to finish. The message is marked “Scheduled: name,” and the chat on screen does not change. Each task has a switch, “Run now,” and its previous and next run times. Scheduling works while the app is open. Missed runs are not made up. There is a master switch in the same settings.
- **Large tool results.** A tool result too large for the model is saved whole to a file in the chat's own folder, and the agent gets its start and the file's path, so it reads the rest in parts. With automatic compaction off, a result comes whole up to about 20,000 tokens (a quarter of a smaller context window), a larger one shows that much of its start, one batch of calls takes at most half the context, and results that do not fit into what is left of the context are shown shorter. With compaction on, a result over 50,000 characters leaves a short preview. The chat shows you the full result either way.
- **What compaction keeps.** Pin a message from its buttons or its menu (“Keep when compacting”), and every summary carries it word for word; a chat holds up to 30 pinned messages, and together they take at most an eighth of the context. In **Settings → Agent**, “What compaction keeps” is your standing word on what a summary keeps in full and what it shortens; `/compact` followed by text says it for one compaction. The summary has a section for leads (things noticed and not yet followed up) and lists the files where large results are saved. The messages a summary replaces are saved in full in the chat's folder (on by default), and the agent is told where to search them.
- **Background command readiness.** `run_command` takes `wait_for`, a case-insensitive regular expression for text the server prints when ready, such as `Listening on|ready in`, and `wait_timeout` (60 seconds by default, at most 600). The command starts in the background and the call waits for the matching line. It returns `ready: true` with the match and the end of the output, or `ready: false` with a reason if the command exited early or timed out. If the command fails just after a match, for example when the shell repeats the command text in an error, the result is also `ready: false`. The agent can proceed without guessing how long to wait or polling the output.
- **Background commands.** While the session has agent commands in the background, a “background: N” badge appears below the composer. It opens a list with status, time, exit code, output, and a “Stop” button. The agent learns about stops immediately or with your next message. Quitting the app while background commands run asks for confirmation because they stop with the engine. When the agent says in a few words what a command is for (“Dev server for the site”), those words head it in the chat, in this list and on the approval card; the command itself is always shown too.
- **Unanswered question.** If you do not answer a question from `ask_user` within the chosen time (**Settings → Agent**, ten minutes by default, at least one minute, or “Wait for the answer”), the question clears and the agent continues. At the end, it tells you what it assumed. A countdown appears on the question card. Action approvals are handled separately.
- **Telegram notifications** (**Settings → Notifications**, off by default). You need your bot token from @BotFather and the chat ID. The agent gets `send_notification` (plain text, Telegram Markdown or HTML, falling back to plain text when markup fails) and instructions to message you before an action that needs approval, before a question, and at the end of a long task. The prompt lists the tools currently requiring approval. If the agent has not sent a notice, the app notifies you when a question or approval appears. The app sends the message and encrypts the token like an API key. It stays out of the agent, page, and chats. “Send a test” checks the setup.
- **Questions with options.** `ask_user` takes `options`, two to six short answers. They appear as buttons on the question card, with keys 1–9 when focus is outside the composer. You can still type a custom answer. In Telegram, they appear as buttons below the message. The agent is prompted to offer options when there is a choice among several answers.
- **Replies from Telegram** (same settings, “Answer the agent's questions from Telegram,” on). An agent question (`ask_user`) arrives as a message you can reply to, or with option buttons. Your reply goes to the agent. The chat shows “Answered from Telegram,” and your phone gets “✅ The answer went to the agent.” If only one question is pending, a normal message works too. Use `/skip` or `-` to skip, `/status` for pending questions, and `/help` (or `/start`) for help. Commands do not count as answers. Only messages from the configured chat are accepted while the question is open. Old messages and answers to closed questions do not reach the agent. Use the numeric ID of your private chat with the bot. The app polls the bot only while a question is waiting.
- **Approvals from Telegram** (same settings, “Approve actions from Telegram,” on). An action approval arrives with “✅ Approve” and “❌ Deny,” along with the action details (command, path, or tool). A button only applies to its own open card and only works when you press it in the private bot chat. Answering in the app removes the buttons from your phone. An old button reports that the question is already closed. Text cannot grant approval. If the app window is in front, the message is sent after 30 seconds and only if you have not already answered.
- **Windows notifications** (**Settings → Notifications**, on). While the window is minimized or in the background, “Done: chat” shows the start of the reply and the turn duration. “Your agent has a question” or “Approval needed” stays visible until dismissed. Clicking a notification opens the chat. There are switches for each kind, “With sound” (off), and “Show a test.” They come from the app itself, under its name and logo, not from the browser that draws the window.
- **Messaging while the agent works.** By default your message waits for the end of the current step without interrupting reasoning. It goes to the agent after the next tool call, or immediately during planning. If the agent is already writing its final reply, your message starts the next turn. To restore the earlier behavior that interrupts immediately, go to **Settings → Agent**.
- **Take the message back.** While a message sent during agent work waits for the step to end, it has a “waiting for the agent's step to finish” label and a “Take the message back” button. That button removes the message from the chat and returns it to the composer before the agent can receive it. If the agent already picked it up, the message stays and the app reports that it is too late. Both buttons, “Take back” and “Send now,” are on the message itself, and a message taken back brings its pictures and files with it.
- **Drafts in the chat list.** If a chat has unsent text, a pencil appears next to it in the list, except while that chat is open. Turn it off in **Settings → Appearance**.
- **Turn files and undo.** A reply from a turn that changed files with write or edit tools, including calls by its subagents, has a “This turn's files” button. The changes card links to the latest turn's files. The window lists the files and shows their diffs against the state before the turn. Click “Revert this turn” twice to restore the copies the engine took before writing and remove files created by the turn. It also reverts later turns with edits, and the window says how many. The app checks the whole plan first. If something else changed a file after the agent, such as a command, your editor, or you, it does not start the revert or overwrite anything. Changes from console commands are not copied or reverted by this mechanism. The agent is told that the files were restored.
- **Reverting changes from commands** (**Settings → Agent → File changes**, “Copy files before console commands,” on). Before `run_command`, the app snapshots the project files in a hidden Git repository inside the chat's engine folder (`runtime/<id>/core/shadow.git`). It leaves the project's `.git` alone, and the project does not need a repository of its own. After the command, the app saves the previous contents of changed files. “Revert this turn” can then restore changes made by a formatter, generator, `git checkout`, or another command, remove files it created, and restore files it deleted. Git must be installed. Background commands are not tracked. Folders with more than 20,000 files, excluding `node_modules`, `.venv`, `build`, and similar folders, are not copied.
- **Review edits hunk by hunk** (same settings, off). Before `write_file`, `edit_file`, or `multi_edit` changes a project file, a card shows the diff split into hunks. You can select or clear each hunk and add a comment for the agent. Only accepted hunks are written, and the agent learns which were rejected. “Accept all” applies the whole edit, and “Reject all” denies it. This applies only to the main agent. By default the card also appears in full access mode.
- **Lost connection to the model server** (**Settings → Connection**, on). If a network or server issue interrupts the turn (no connection, reset, timeout, or 5xx error), it continues automatically after 10 seconds and makes up to three attempts. You can change the count and delay. Each attempt is marked in the interrupted reply. The completion notification waits.
- **Fallback model** (same settings, “None” by default). If the attempts run out, the chat continues the turn on a selected profile from “Other models,” using its address, model, provider, and key. The key stays out of the page. The app checks the main server once a minute. When it responds, the next turn uses it and the chat shows a note.
- **Context breakdown** (the Statistics panel) is the built-in `context-breakdown` extension in `sim_gui/builtin_extensions`. It runs in the same sandbox as your extensions and sees only the chat's context, status, and statistics. Disable it in **Settings → Extensions** (“Built-in”). It shows messages and how many are tool results, built-in and MCP tool schemas, the system prompt, the skill catalog, memory files (project instructions and notes, and the notebook), the space reserved for automatic compaction, and free space. It shows both a bar and rows, with expandable lists of tools and memory files. Deferred tools awaiting `tool_search` appear separately because they do not count toward context. The engine estimates the breakdown after each turn and adjusts it using the server's replies. “Count exactly” uses the model server's tokenizer (`/tokenize` on llama.cpp and Strata). “Compact now” is there too.
- **Extensions** (**Settings → Extensions**). The built-in extensions (“Context breakdown” and “Turn timeline”) start enabled. You can switch them off, but you cannot remove them. To add your own block, put `extension.json` and `block.js` in `extensions/<id>` inside the data folder. Specify one or more locations in the manifest: `activity` for the Statistics panel, `panel` for the side panel's Extensions tab (which can be pinned), `tab` for a tab next to **Code**, or `composer` for a line under the composer. A block can ask to open its tab (`AgentSim.openTab()`) and draws only in its own titled frame. It runs in an isolated window (`extension.html`) with no network or access to the app, token, or files. It receives only the data listed in its manifest (`session`, `stats`, `context`, `tools`, `changes`, `messages`, `server`, `timeline`). Settings shows exactly what it receives, with conversation access highlighted. Turn a new extension on with its switch. The app can perform three actions for a block's buttons in the current chat: count the context again, count it exactly, or compact it. The manifest must list the allowed actions (`actions`), which appear in Settings under “Can: …”. A block may offer several views of the same thing (`views`), and you pick one on its card in Settings. There are three examples (`context-bars`, `tool-usage`, and `context-line`, a line under the composer that opens its own tab when clicked), plus “Copy the documentation for an AI.” The format is described in [docs/EXTENSIONS.en.md](EXTENSIONS.en.md) so another AI can write a block.
- **Do not shrink the context between messages** (**Settings → Agent**, on). In `agent` mode a finished turn stays in the history whole: its tool calls, their results and the reply, without reasoning. It survives an engine restart. The agent sees what it really did and what the tools returned, and the model server finds the conversation in its cache; the context grows faster, so compaction helps in long chats. With the setting off, only the final text remains and the context shrinks at the next message, but after a few turns that read “asked, done” a model may start to report work it never did. A reply that came without a single tool call is marked **no tool calls**.
- **Settings window.** Resize it from the lower-right corner or maximize it with the title-bar button or a double-click on the title bar. The app remembers its size. Tabs are grouped under App, Model, Agent, and Tools.
- **Search settings.** The field above the tabs (`Ctrl+F` in the Settings window) searches names, descriptions, and tabs. Select a result to open the tab and highlight the setting. A setting that differs from the default is marked “changed” and has a “reset” button. The tooltip shows the default, which comes from the app or the engine's `config.ini`.
- **Point and fix.** “Point” in the browser panel shows the agent what to change. The element under the pointer is outlined and named; a click puts a numbered mark on it with a field for what to change. Arrow keys go to the block around, inside, and to the neighbours, `Shift`+click adds another place to the same mark, `Ctrl`+click clicks on the site itself. Marks can be on different pages; they wait at the message field and go to the agent as one message, with your message as the general words. The agent gets each place with its selector, HTML, styles, the CSS files and lines, and a picture when the model sees pictures. What was typed into fields is never read, and a picture that shows it stays with you. When a turn has changed files, the answer shows each place before and after, with a button that puts the files back; a page of this computer is loaded anew for that, another site's page is not. Not needed? **Settings → Browser** puts the button away.
- **Show it once.** “Record” in the browser panel writes down what you do on the pages: what you open, press, write, and choose, in words, beside the page. “Stop” ends it; a red strip says all the while that a recording goes on. Then say in a few words what you did (“downloaded the invoice for last month”): the model looks at the steps once and marks what was not part of it, and what changes each time. It is not shown what you typed. All of it can be done by hand instead. A step put aside comes back with a click. From then on the action is a button in **Actions** (the sidebar), a schedule, or a command such as `/invoice`, and the app repeats it by itself without a model, in a tab of its own.
  - **What changes.** A step can write what was shown, a date that moves (this month, last month, yesterday), what you say at the start, the next line of a file, a value from **Secrets**, or ask you each time.
  - **Passwords, keys, PINs, one-time codes, and card numbers are not recorded.** They are known by the field's kind and name and by the look of what is written. A password that is one of your Secrets is taken from there; any other is asked for at the computer each time.
  - **The site has changed.** After each step the app checks that the same thing came of it as when it was shown. When a place is not surely the same, it stops and asks, with a picture: “This looks like it now. Is that it?” The question is in the chat, in the Actions window, in Telegram, and in every channel that can answer. A “yes” is remembered; with “No, I will show it” you click the place yourself. “Try by yourself first, ask if it does not work” (on the action, off) lets it take what looks alike without asking. A page of another site than the one that was shown gets nothing until you have said that it is the same site; a password is then typed by you once more. What was typed on a page, and frames of other sites, are covered in every picture.
  - **Before it pays, sends, deletes, or agrees to terms it asks**, whoever started it and whatever the permissions, and says on which site, who began the run, and what was given to it. It knows such steps by the words on the button, by what goes to the site, and by the shield on a step; steps that send something come with the shield pressed. A button can be called anything, so look the shields over. Only a button answers, never words, and never from a group chat. The “I am not a robot” check is for you to pass. Some sites forbid automatic actions: look at their rules.
  - **The agent** can list the actions, start one (with your approval, as for any call), and read the steps in plain words to describe them or to write a script in any language. **A file** carries an action to another computer, without secrets, folders, pictures, or anything you typed; one from somebody else runs only after you have looked at its steps and addresses.
  - **Files** go to the folder you chose, or to Downloads. Another kind of file than was shown, a program, a document with macros, or a file of instructions for agents is put there only if you say so.
  - **While you record, the tab is yours.** The agent goes on in a tab of its own.
  - Not needed? **Settings → Browser** puts it away.
- **Lists of a page** open in the panel itself: the browser draws them in a window of its own, which the panel's picture does not have.
- **Tabs above the chat.** Browser tabs and Changes stay at a fixed side of the row while it scrolls, either on the left after **Code** or on the right edge. Choose the side under **Settings → Appearance → Tabs above the chat**, or right-click the tab. Right-click a subagent or extension tab and choose “Pin on the left” or “Pin on the right” to keep it from scrolling and remove its close button. “Unpin” returns it to the scrolling row. Subagents are pinned by name across all chats. The same settings show pinned items and let you unpin them.
- **Changes in a tab.** The frame button in the “Changes” panel or on an open file diff opens Changes in a tab above the chat. The left side lists session or Git files with line counts, and the right side shows the selected diff at full width. The list tracks new changes, and the open diff refreshes when the file changes. If “Open changes in a tab” is on (**Settings → Appearance**), “View changes” also opens that tab. It stays open when you switch chats and shows the new chat's changes.
- **A separate KV cache for each chat** (**Settings → Connection**, “llama.cpp slots,” off). Each chat keeps a server slot (`id_slot` in the request). Subagents take free slots first, then slots from chats that have not been opened recently. When all slots are occupied, the chat opened least recently gives up its slot. Start `llama-server -np 4` for multiple slots. Unless the server is started with `--kv-unified`, each slot gets `ctx-size / np` of the context. The app asks the server how many slots it has (`/props` → `total_slots` or `/slots`), regardless of the provider name. A server that does not report slots, such as Strata, still receives requests as before. “Context breakdown” shows the slot number.
- **Window size.** The app reopens where you closed it, at the same size. A maximized window reopens maximized. The saved bounds are checked against connected monitors. The window is at least 640×420, no larger than the screen, and fully on it. If its monitor is disconnected, it moves to the center of the main screen.

## Asking about the screen

Press `Ctrl+Alt+S` in any program, or choose “Ask about the screen” in the tray icon's menu. The screen darkens a little:

- **Click** takes the window under the pointer, which is lit up beforehand. The wheel, or the up and down arrows, go from the window to a part of it and back.
- **Drag** takes a rectangle, **Enter** the whole screen, **Esc** or a right-click cancels. `Tab` goes from window to window without a mouse.

A small card appears beside what you selected. Type a question, or press “What is this?”, “How do I fix it?”, “Translate”, or “Copy the text” (the text also goes to the clipboard). The answer is written right there. “Continue in the chat” opens the conversation in the app; closing the card stops an answer still being written.

- **What is seen.** The screen is looked at only when you press the key. The picture is kept in the chat's folder and nowhere else. If you asked nothing, nothing is kept.
- **Where it goes.** If the model is not on your own computer or network, the card asks before the first picture goes to that server and remembers a yes. Passwords and keys in a picture are not hidden: placeholders and locks work on text. **Settings → Keyboard shortcuts** lists the servers you agreed to and can ask again.
- **Who looks.** The model of a new chat. If it cannot see pictures, the model chosen under **Settings → Keyboard shortcuts → Who looks at the screen** does, one of “Other models.”
- **What it may do.** It is a temporary chat whose tools only read until you open it in the app.
- **The key.** Change it or turn it off in **Settings → Keyboard shortcuts**. If another program holds it, or it types a letter in one of your keyboard layouts (`Ctrl+Alt` is `AltGr`), the app says so and offers a free one.
- **Games.** In a game that has the whole screen to itself, the picture is taken at once and the card waits until you leave the game.
- **Wayland and macOS.** The system asks what to take. It also gives the key: assign one in its keyboard settings to `python main.py --screen`; the command is shown in **Settings → Keyboard shortcuts**.

The “+” beside the message field puts such a picture into the message you are writing.

## Statistics and panels

**Statistics across all chats** (**Settings → Statistics**. Disable the page in **Appearance → In the chat**). View the last 7, 30, or 90 days of turns, tokens read and written, time, the share of prompts served from cache, and how much cache was lost. The daily chart shows tokens read and written, time, turns, or cache, with tooltips on the bars. The per-model table shows turns, tokens, time, tok/s across the whole turn, and cache. The page lists the longest turns and the chats that used the most tokens. Click to open the chat at that reply. It counts the main agent and uses data already stored with each reply. For older replies recorded before token tracking, it counts only time. Starting with this version, each reply records its model. Older replies use the chat's model.

**Turn timeline** is a built-in extension with its own tab above the chat; it can be switched off in **Settings → Extensions**. First it says in words why the turn took this long: what it waited for the longest, and which step was the longest. Under it is one bar in which every second of the turn is counted once, so the shares make 100%. Below, the turn is shown in one of two views, picked in **Settings → Extensions**:

- **Simple**, the usual one, lists the turn's steps: the name, how long it took, and a bar at its place in time. Short steps in a row are one line. Open it, or a subagent, to see what is inside, and go back by the path above the list. “Longest” sorts the steps by their length. Drag across the times to look closer at a part. A pale bar ran beside something else and did not hold the turn up.
- **Detailed** gives the agent and each subagent a strip of its own. A step wide enough to read is a block with its name; many short ones together are a wave, where the taller a colour, the more time it took. Click a wave, or drag across a part, to zoom in until each step has its name; Ctrl+scroll, `+`, `−` and the arrow keys work too. A long wait for you is drawn shorter than it was, with its real length written over it. Marks over a strip show failed tools and a lost server cache. Under the strips are the longest steps of the part you see, and how much of each agent's prompts came from the server's cache.

Both views tell when the server lost its cache and why: that is when it read again what it had read a request before. The turns of the chat are listed at the side with their question, day and length. The pause after a server's refusal (429 and the like) is named as such. In a turn of more than 600 steps the short steps of its beginning are recorded together, and no second is lost.

Below the composer, the app shows a context usage ring, tokens, and speed. Click to open statistics for context, working time, speed, input and output tokens, tool calls, and file changes. Working time includes waits for tools and approvals. Speed is calculated only from generation time, excluding tool waits and prompt reading.

If Strata is the model server, a “Model server” section appears below using its `/metrics`. It shows the current phase (reading the prompt with a percentage and bar, reasoning, or writing the reply), generation and prompt-reading speeds, draft acceptance and cache hit rates, GPU load, video memory, CPU, RAM, and a speed chart. The status line below the composer also shows the phase. During a turn, the data updates every 1.5 seconds. Servers without `/metrics` are polled infrequently and have no panel.

The “Auto” provider queries `/health`. If it returns `"service": "strata"`, the engine uses Strata behavior and sends `reasoning_effort` (low/medium/high, or `none` for no reasoning). Otherwise an address with `/v1` is treated as llama.cpp, as before. The activity panel shows the selected provider and reasoning level.

**Generation settings** live on the **Settings → Generation** tab. At the top are presets (“Server default,” “Precise,” “Balanced,” and “Creative,” which change only temperature, top-p, top-k, and min-p) and a summary of what goes into each request. Below are “Randomness,” “Repetition,” and “Length and repeatability” cards. Each setting has a slider with its exact value and an “own value” switch. While it is off, the parameter is not sent and the row shows the server's value in gray (from `/props` for llama.cpp and Strata). You can add other JSON fields under “Advanced.” The app validates them as you type. `messages`, `model`, `tools`, and `stream` cannot be changed. The configured values go into the body of every model request, including the main turn, planning, subagents, and continuation after “Stop thinking.” They override the engine's values. The repetition penalty is sent as both `repetition_penalty` and `repeat_penalty`, the llama.cpp name. Changes apply from the next message without an engine restart.

“One model request at a time” (**Settings → Connection**, on by default) queues generation from all chats, subagents, and turn phases to the same server through a shared lock file in the data folder. While a request waits, “Waiting for the model to be free” appears below the composer. Model lists and status checks do not wait in that queue.

The app reads the context size from the model server when a session starts. For llama.cpp and Strata, it uses `/props` or `/slots` for the actual allocated context, rather than `n_ctx_train` from the model list. Other servers use `/v1/models`, and Ollama uses `/api/show`.

The chat follows the latest content until you scroll up and resumes following when you return to the bottom. Expanding calls, loading images, or growing the composer does not break this behavior.

You can view rendered `svg` and `html` code blocks. The button next to “Copy” shows the result in place of the code, with animations and scripts enabled. Rendering takes place in an isolated frame (`sandbox="allow-scripts"` without a shared origin). It cannot access the app window, its token, or local HTTP services. It can load only HTTPS resources.

The **Mode** menu below the composer holds the “Plan first” and “Deep research” switches (in `agent` mode) and the chat's system prompt; the number on its button counts what is switched on there: research and a chosen system prompt. “Plan first” toggles a separate planning phase from the next message without an engine restart. The plan appears as a separate `planning` step among the tool calls. The number under **Settings → Agent** remains the fallback, and you can disable automatic detection there.

When a reply is ready, everything before the final text (intermediate text, reasoning, and calls) collapses into “Work · time · N calls.” Click to expand. Use × to dismiss the changed-files card and the button in the chat header to bring it back.

The pin button moves the current panel tab beside the chat. You can pin multiple tabs and use the arrow in each header to move it to the left or right of the chat.

## Tools, MCP, and permissions

**Settings → Tools** shows all tools with descriptions, search, and switches. The app fetches and caches the list from the engine in the background without creating a chat. The engine responds even when the model server is off.

**Settings → Locks:**

- **Files.** Files and folders closed to AI. A cloud model never sees their content, a model of your own only if you allow it. Every request is checked before it is sent, not only the agent's tools ([docs/LOCKS.en.md](LOCKS.en.md)). An agent can still add lines to a closed `.env` without seeing it: a card shows you each of them.
- **Secrets.** Write a login, a password or a token down once, under a name of its own. The model sees only the name, but can use the value: the app puts it in place and asks you first. It does not matter where the text comes from: a file, a command, a server over SSH, a page. A value you have not written down here is not hidden. In a tool's answer on your own screen the name stands in its place too, and a click on it shows the value (one switch there turns this off). A chat saved to a file has the names, never the values. See a file as the model does: shows what will be hidden in a file and what stays, and lets you correct it.

**Settings → Devices** (off until you switch it on):

- **Adding.** A server over SSH, with your own keys and nothing installed on it; a computer nearby, by the same six digits on both screens; a phone, by a QR code (Termux on Android, iSH on iPhone); a computer on another network, by a command with a pairing line or by the code it shows. The agent can ask to add one too, from a screenshot for example, and you decide.
- **What the agent does there.** It runs a command on one device or on a whole label (“check all web”), follows long ones, reads, writes and copies files. Each call shows a card with the exact devices, in Full access too; a device's own page can switch that off for chats with Full access. These cards are answered at the computer only, not from the phone page or a channel. A device switched off in the list stays there with all its settings, and nothing is done on it, whoever asks.
- **A device's screen.** Closed as it comes; on the device's page, under “This device's screen”, choose “Look” or “Look and control”. The agent then sees that screen and can use its mouse and keyboard: it reads what a program says there and presses the button that no command can press. It works over SSH too, where Python is all that computer needs. The user it connects as has to be signed in at that screen; a locked screen shows nothing. Windows and Linux with X11 work in full. For Wayland (only to look, with `grim` installed) and macOS it is written, but not tried on a real computer yet. A card asks about each look and each step, and shows on the picture where a click will go, until you allow it for the chat. While the agent looks, a sign stands on that screen with a button that stops it at once; while somebody there uses the mouse or the keyboard, the agent waits. What the agent sees stands in the answer: the picture goes to the model of the chat and is kept with the chat on this computer, not on that one.
- **What stays here.** Closed files are never copied to a device, a closed project asks about each call, and a hidden secret goes only to the devices on its card.
- **Journal and Connection.** What was done, where and by which program; the port, the networks it listens on, Bluetooth, and a check of everything. The port is open only while you add a computer or a phone, and while one is in the list.

**Settings → MCP servers:**

- Three servers come with the app. **network** gives the agent the internet: `http_request` (pages as clean text, JSON, redirects, proxies, cookie sessions), `dns_lookup`, and `check_internet`. It is on after the first-run setup unless you untick it there. **browser** drives your Chrome or Edge, which you can watch in the right panel, and **desktop-pilot** sees and uses the desktop on Windows and Linux. Both are off until you select them.
- **Local addresses.** The network tools open a service on this computer or your local network (a router, a NAS, a local model server) only with your permission. The first time the agent wants such an address, a card names the address and the request: choose “Allow once”, “Allow for session” or “Always allow this address”. Addresses allowed always, and ones you add yourself (`nas.local`, `192.168.1.20:8080` or a whole network such as `192.168.1.0/24`), are listed in **Settings → Permissions → Local addresses**, where you can also remove them. In Full access the agent does not ask. Cloud metadata addresses stay blocked in every mode.
- Add a server through the form or paste JSON with the `mcpServers` key. Edit, delete, or restore servers.
- See each server's status, error, and tools. Restart applies to the current session, or checks the server in the background when there is no session.
- **Time to start.** The first message waits up to 15 seconds for a new server and not at all for one the app knows: its tools are there at once, and a call waits for the server. For a slow server enter your own time in its settings (“How long to wait for its start”).
- Select “No prompt” for a single tool or allow the entire server. If you allow the server, you can clear the checkbox for a particular tool so it still asks.
- Set rules that match the exact arguments of individual calls.

Create a rule from an approval card with **Always allow this tool** or **Always allow this call**. A new rule takes effect immediately in running sessions without a restart. The settings are stored in Desktop, and the engine file stays intact.

**Deny always** appears on the approval card. Choose whether to deny the whole tool, commands with the same prefix (`run_command(git push*)`), or the path. The rule goes into `deny` (**Settings → Permissions**), takes effect immediately in every running session, and denies the current call.

**Hooks** (**Settings → Hooks**, off) are your own commands that the app runs on this computer before or after the agent uses a tool. Choose the tools from a list with a search: it has the agent's own tools and those of the connected MCP servers, or “Any tool”. A rule can also be written by hand as a regular expression over the tool's name (`write_file|edit_file`, `mcp__github__.*` for every tool of one MCP server). “Try” runs the command once on a sample call and shows what it answered and what the agent would hear. A hook takes nothing from the network; to start the agent from another program, use webhooks. The command runs in the project folder and receives the call as JSON on standard input (`event`, `tool`, `args`, and after the call, `result`). Before a call, exit code 0 continues, and JSON `{"decision": "allow" | "deny" | "ask", "reason", "updated_input"}` can decide or change the arguments. Exit code 2 denies the call with the reason from stderr. After a call, exit code 2 sends stderr to the agent so it can fix the problem, for example a failed linter. With exit code 0, `{"message": "..."}` is also sent to the agent. For another code or a timeout, the app reports it and continues. “allow” cannot override a deny rule in Permissions. The same tab has the full documentation.

**Saved connections** (**Settings → Connection**). Each connection remembers its own address, key, model, context size, reasoning, generation parameters and OpenRouter routing, so one press switches between, say, OpenRouter and a model on your computer. Modes, permissions and tools stay as they are. The connection you had before becomes the first one in the list. “Save as new…” keeps what the fields show under a name of its own; after you type the address of another server, Save asks whether that is a new connection or the same one moved. Model servers, your own model, the first-run steps, a profile or a settings file never overwrite a connection: they switch to the one with that server, or add one. A key is kept with its connection and is sent to no other server.

A chat keeps its connection. The model menu under the message field lists the models by connection; choosing one there changes this chat only, and before you choose it says how much of the chat the new model will read anew and whether the chat has to be compacted for it. “Use” in Settings is for new chats and for those where you chose nothing. Several chats may work with different servers at once. If you delete a connection, the chats that used it say so and go on with the one in use. A webhook, a queued task or a scheme's block that names a model keeps asking the server it was named for.

**Settings profiles** (**Settings → Profiles**). Save the current connection and agent settings under a name, for example “Local, one slot” or “Cloud, fast.” Apply a profile with one click in Settings or through the switcher below the composer. An asterisk marks settings changed after applying it. A profile contains the server, model, generation settings, modes, subagents, MCP, limits, and an encrypted copy of the API key that stays out of the page. Applying a profile works like a settings change. Chats pick it up at the next message.

**MCP tools in the background** (**Settings → MCP servers**, off). Each MCP tool gets a `run_in_background` parameter like a background console command, and the agent receives a short hint about it. Checks and approval work as usual. Rules, “No prompt,” and the approval card see only the tool's own arguments. The call then runs on its own. The agent gets a task number immediately and can keep working. When the call finishes, the agent receives its result just like a completed background command. It appears among the background tasks below the composer (“MCP server/tool …”) with a “Stop” button. `task_output`, `task_wait`, and `task_stop` work for it too. Calls still running after an hour are canceled. Background results do not keep images, so call the tool normally for those. `ask_user` does not run in the background. The switch applies from the next message, when the engine restarts.

**Settings → Permissions** sets the mode and your `allow`, `ask`, and `deny` rules in the format `run_command(git status*)`. Deny takes precedence over the other rules. A rule about a file also holds for a command that names that file or its folder: the app asks about such a command even where commands are allowed, and refuses it when the rule forbids reading.

Agent tools:

| Tool | What it does |
| --- | --- |
| `agent_pause` | Waits up to 300 seconds at a time, with a maximum of 900 seconds per turn. The chat shows a countdown and a “Continue now” button. Stop ends the wait. |
| `mcp_restart`, `mcp_status` | Restart selected MCP servers and check their status without restarting the agent. |
| `session_mcp` | Connects a custom MCP server for the session, using a Python script from the project folders or an HTTP address on `localhost`, loopback, or a private network. The add, restart, disable, and remove commands apply only to servers created by this session. |
| `notebook_search`, `notebook_read`, `notebook_save`, `notebook_edit`, `notebook_delete` | Search the shared notebook by word, read full notes by page, edit a particular passage, append text, or rename a note. |
| `research_brief`, `web_search`, `read_pages`, `research_note`, `research_notes` | Only in “Research”: search with several queries at once, read pages as clean text, and keep findings with quotes outside the context. See “Research.” |
| `send_notification` | Sends a message to your phone through your Telegram bot before an action that needs approval, before a question, or after a long task. Available only when notifications are on. |

## Security programs

**Settings → Bug bounty** (off) sets limits for authorised security testing, a bug bounty program or a test by contract: what may be touched, from where, how fast, and a journal of what was done. The app adds no attack tools; the limits hold the ones you have. A program belongs to project folders. Chats, subagents, schemes, schedules and webhooks of those folders live by it, and chats of other folders notice nothing.

- **Targets and exclusions**, a line for each: `example.com` (only itself), `*.example.com` (its subdomains, not itself), addresses and networks, a port, the pages under an address. An exclusion is always stronger. **Helpers** (documentation, package registries, CDNs) may only be read. “Take from a file or a list” fills the lists from text you paste, HackerOne's CSV, a Burp project file, or an open list of programs, and shows what it found before anything is added. “Try an address” says what the rules decide and by which line.
- **Where from and how.** Tick this computer or your other devices, set requests a second to one host, headers and a User-Agent, say whether scanners are allowed, and write what is not allowed in words. Five errors in a row from a target pause it for a minute; after one more failed try the app asks you.
- **What holds where.** The network server, the browser, commands and your MCP servers go out through the app's own ports, so an address outside the program is refused there. A command that goes past the proxy (`nmap`, `ssh`) or runs on another device asks you with its targets on the card, even in Full access. A program that ignores the proxy and is unknown to the app cannot be held for certain; the tab's “What holds where” says so plainly.
- **In the chat** a badge names the program and the device in use. A refused address gets a notice under the answer, with a button that adds it to the helpers; only you can press it.
- **Journal.** Every network action and refusal, with who did it, where from, and the line that decided. Filter it by chat, run or round, and save it as CSV or JSON Lines.
- **Findings** is a tab of the side panel in a program's chats. The agent writes findings down with their steps and evidence (cookies and keys are hidden); you score them in CVSS 4.0 or 3.1, confirm them, and copy a report laid out for HackerOne, Bugcrowd or Intigriti, or save JSON, SARIF or an archive. Nothing is sent anywhere.
- **Hide the targets from a cloud model** replaces the targets' addresses with placeholders in what a model on somebody else's server reads, while the tools get the real ones.

The whole of it: [docs/SECURITY_PROGRAMS.en.md](SECURITY_PROGRAMS.en.md).

## Research

**Research** is a mode for questions that need sources. The agent searches with several queries at once, reads the pages it found, keeps notes with quotes, and answers with links to what it read. Switch it in the **Mode** menu below the composer (in `agent` mode) or in **Settings → Deep research**, which also holds the profiles and the search services. A change applies from the next message.

- **Profiles** say what the research is for. Six come with the app: General, Technical, Scientific, Comparison, News, and OSINT. A profile sets the purpose in your own words, the depth (quick, normal, or deep, which decides how many sources and rounds of search), the form of the answer (short answer, detailed report, comparison table, or your template), the built-in sources, sites to search first, excluded sites, the search language, whether the project's files come before the web, and whether the answer is also saved to a file in the project's `research` folder. Change a built-in profile and put it back with one button, or add your own. With research on, the Mode menu has a row with the profile in use, so you can switch it without opening Settings.
- **Brief.** Before the first search in a chat the agent shows a card: how it understood your question, what it will find out, its first queries, what it assumes, and where it will search. Press **Start**, pick another depth for this research, or write what to change. The search does not work until you answer. Later questions in the same chat go without a card, unless the agent sees a new topic. The same brief goes to Telegram and to your channels, where a reply starts the research or changes it. If a time limit is set for the agent's questions and it runs out, the agent goes on by its brief. Runs nobody watches (a schedule, a webhook, a scheme) have no brief. The switch “Show the search plan first” in a profile turns it off.
- **Search services** are where the agent searches. DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub, and Stack Overflow are built in and need no key. A service used “for every query” answers by default. One used “when the agent names it” answers only then. Each profile ticks the built-in ones it uses.
- **Your own service** is an address with `{query}` where the search words go: a SearXNG of yours (`http://127.0.0.1:8080/search?q={query}&format=json`), a paid API, or a site's own search. Ready forms fill in the fields for SearXNG, Brave Search, Tavily, Google, Kagi, and Exa. The other marks are `{count}`, `{freshness}`, `{lang}`, and `{key}`. A parameter whose mark stays empty is left out of the request. The answer can be JSON, an Atom or RSS feed, or a results page. In JSON the app finds the list of results itself, or you name the fields under “Request and answer details.” “Test” runs a query and shows what came back. Your services for every query answer first, and the built-in ones remain as a fallback.
- **Keys.** A service's key is stored protected, like the API key. It goes only to that service's own host, also when the service redirects elsewhere, and neither the page nor the agent sees it.
- **Tools.** In this mode the agent gets `web_search` (up to six queries in one call, on the default service or on the ones it names, with a period and a language if needed), `read_pages` (up to eight pages at once as clean text, or only the passages about a question), `research_note`, and `research_notes`. They only read, so they ask for no approval. PDF files are read when the `pypdf` package is installed in the app's Python. Your MCP servers stay available.
- **Only addresses the agent has seen.** `read_pages` opens an address only if it appeared in search results, on a page the agent read, in another tool's result, or in your message. An address the model made up is refused. A page cannot send the agent into your local network. Addresses there open only when you give them yourself. Excluded sites are neither listed nor opened.
- **Notes with quotes.** `research_note` records a finding, its address, and the page's own words. The app checks the quote against the text of the page and tells the agent when it is not there. The notes are kept outside the context, in the chat's folder (`research-notes.json`), so compaction does not lose them. After a compaction the agent is reminded to read them again.
- **Sources.** A chat that researched gets a **Sources** tab in the side panel. It lists every page the agent read, with marks: read, used in the answer, how many notes cite it and how many of their quotes were found on the page (✓) or not (✗). A page a note names that was never read is marked too. Below are the notes with their quotes and the queries that were asked. A click on a source opens the page in your browser; “Copy as Markdown” and “Save to a file” give the whole list as a document with links.
- **Links nobody saw.** If the answer has a link that appeared nowhere during the research, a notice in the chat lists it for you to check.
- **Where requests go.** Queries go to the services you chose, and pages are loaded from this computer. With no service ticked, the agent researches with the project's files and your MCP servers.

## More that the agent does

Each of these has its place in Settings, named in brackets, with whether it is on as it comes. The search in Settings finds them by name, and by the word “Experimental”, the page they used to stand on. That page is shown only while something is really being tried out.

### Answers

- **Honest summary** (Settings → Agent, on). A line under each answer says what the app itself recorded of the turn, whatever the answer claims: checked after the last edit (with how many tests passed), the check did not pass, the check was before the last edit, the edits were not checked, the result is unknown, or the answer was cut off. Checks are the known test runners, linters, type checkers and builds, the project's own check, and the commands you list there; edits of documents alone need none. When it cannot be told how a check ended, the line says so instead of guessing. Click the line to see every edit and check in order, each leading to its call in the chat; under the last answer a button asks the agent to check or to fix. No model is asked, so it costs nothing. “Tell the agent when its edits were not checked” (off) does that by itself, once for each message of yours. The same line goes to your notification channels, to a webhook run's status as `facts`, and to the blocks of a scheme.
- **Check before the answer** (Settings → Agent). A project has commands that say whether its work is sound, such as `ruff check .` and `pytest -q`; set them from the chat's menu (“Project check…”) or there. With no commands there is no check. When the agent ends a turn in that project (by default only if it changed files), the app runs them in order before the turn counts as finished. If one fails, its output goes to the agent, which fixes it and is checked again, as many times as you allow; the answer then carries the result, and notifications, the queue and webhooks wait for it. A line that is an `http(s)` address is a check of your own: the app posts the project and the changed files to it as JSON and takes `{"ok": false, "output": "…"}` as a failure. The commands are yours and run with your rights; a model never writes them, and they are not carried in a settings file.
- **Remove stray foreign letters from answers** (Settings → Generation, off). Local models now and then drop a Chinese word, a Cyrillic one, or a fullwidth comma into an answer written in another language. The app tells such a word by what you write in the chat: a script you write in is yours, so a reader of Chinese keeps their characters. A quote from the conversation, a translation after a colon, code, and a line of its own are left alone. “Only tell me” lists what was found under the answer. “Take out” cuts the answer right before such a word and lets the model go on from there, so the word reaches neither the chat nor the history, and fullwidth punctuation becomes plain in place. A word the model writes again at the same place stays, and the notice under the answer says so.
- **Look-alike letters in calls.** With “Take out”, a call whose file name or command has letters of another alphabet that look like the ones around them (`соnfig.py` with a Cyrillic “о”) is held back once, with the name as it was probably meant. The same call again runs, and so does a call for a file that really has that name.
- **How a cut answer goes on.** “The answer itself” needs a server that goes on with a started answer, as llama.cpp does: nothing is read again. “A note to the model” works on any server. The statistics count such words by model.
- **Compact a long chat faster** (Settings → Agent, off). When the context is compacted, the model writes a summary of its older part. Usually it gets that part as a conversation of its own, which the model server reads from the start. With this on, the model is asked at the end of the chat's own last request: a server that holds the conversation in its cache reads only the question, and the chat's cache stays in place. When there is no room left in the context, or the model calls a tool instead of writing, the summary is written the usual way. The compaction's step in the chat says which way was used and how many tokens were read anew. It works with automatic compaction on and for /compact.
- **Help of a stronger model** (Settings → Other models, off). The work runs on your own model; when it is stuck, the app offers to ask a stronger one. It goes by what the app recorded, not by the answer's words: the same check failed three times though something was changed each time (fewer failures each time is progress, not being stuck), five calls in a row failed, the loop guard asked, the project's check has no fixes left, or a goal was judged not met three times with nothing changed. The model may ask for it itself, and so may you, from the chat's menu. A card says whom, why, about what it costs and how much of the month's ceiling is spent, and opens the very text that would leave: a summary of at most about 12 thousand tokens with the task, what was tried, the last error, the changes and pieces of the files, always without secrets, whatever the other settings say. The stronger model runs nothing and edits nothing; its advice is added at the end of the chat as a folded row, so your server keeps its cache, and your own model goes on. After two pieces of advice for one task the agent is told to stop trying and say plainly where it is stuck. Choose the model (any of “Other models”; a server of your own costs nothing), when to ask (you each time, by itself within the ceilings, or only when you ask in the chat; with nobody at the computer only “by itself” asks), and the ceilings per chat, day and month in dollars, or in calls a day for a model whose price is not known. The ceilings hold for paid models the agent calls itself too, while this is on. What was spent is in the chat's cost and on a line of its own in the statistics.

### Tasks, watchers and the phone

- **Task queue** (Settings → Schedule, on). “Tasks” in the sidebar holds a list of tasks the agent does one after another, each in a chat of its own: a text (it may start with a command of your own), a project folder, a model and a permission mode. Start it now or at a set time and leave: a task that fails is noted and the next one starts, and a task whose agent asks for an approval is set aside for you while the queue goes on; both can be switched to stop and wait instead. The digest shows what became of each task (done, waiting for you, failed), with “Answer” and “Retry”. The queue runs while the app is open and is kept across restarts; a task that was running when the app closed is marked as stopped.
- **Task board** (Settings → Schedule, on). The other tab of “Tasks” shows the chats in columns by what they are doing now: in the queue, working (with the tool at work and the agent's own task list as a progress bar), waiting for you, done (with the files changed and how the project's check went). An approval is answered right on its card when the card shows the whole of what would run; a long command or an MCP call with arguments is approved in the chat. Any card opens its chat.
- **Watchers** (Settings → Schedule, on). “Watchers” in the sidebar holds what the app keeps an eye on by itself: a page or one place on it, a news feed, a value of a JSON answer, a folder, whether a server answers, a command, a tool of your own MCP server. Plain code looks and compares, day and night while the app is open, and tells you only when what you asked for happens: in the app, in Telegram and your other channels, by a task for an agent, a scheme or an action you showed once. Or ask the agent for one in a new chat: it finds the source, reads it, and only then is the watcher set up. See [WATCHERS.en.md](WATCHERS.en.md).
- **A page for a phone** (Settings → Phone, off). The app serves a small page on your local network (port 8765 unless you change it): the chats and what each is doing, an approval to answer, a message to the agent, stopping a turn, the changed files, and putting a turn's files back. Open the address shown there, or its QR code, on the phone and type the pairing code: six digits, good for five minutes and for one phone. A paired phone stays let in until you take its access back there; “Phones may only look” refuses every change from a phone. The page speaks plain HTTP and is meant for your own network, not the internet: do not forward its port.

### Learning

**Learning** (Settings → Schedule, on) opens from the sidebar: a tab with your courses.

- **A goal and a plan.** Write a goal in your own words, your level, how long a lesson is and how many days a week you have, and a date if there is one; your own textbook can be added right there. The Planner sets out the steps by weeks. The plan says what you will be able to do, what the course will not give, and who will tell whether you can do it: the app itself, a model, or only you. Leave a step out, say that you know it already, or have the plan redone with a wish, and start.
- **Who prepares a lesson.** A team, and every role can have a model of its own: the Teacher explains the new, the Composer writes the tasks with solutions and hints, the Checker solves them without seeing the answers, and the app works out anew whatever can be calculated. A task that did not hold, or that can be answered without having learned anything, is thrown out; “Did not pass the check” lists it with the reason. The next lesson is prepared right after the last one, while no chat is at work. A model of your own that thinks over every task takes minutes for the first lesson, so that one is short.
- **A lesson.** First you recall what has come back, then guess before the new is explained, then practise: choose, fill in gaps, count, put in order, build a phrase out of pieces, match, explain, write a whole answer. How much there is goes by your own pace, and the card says how long it takes. “I'm sure” and “I think so” decide when a task comes back; “I don't know”, a hint or an opened solution brings it back sooner.
- **The Teacher** sees the lesson, what you have written so far and your talk. It explains whatever you ask before you have answered too; in the place of the answer stands ___, which is filled once you answer or open the solution. “More” under a mistake explains what lies behind it. When an answer of yours is right and only written in another way than the key, the Teacher takes it, and it does not count as a mistake.
- **Another lesson, other wishes.** “Another one” on the lesson's card makes a lesson about the topic you pick, with a wish for it if you have one. Under “Wishes for the course” say at any time what to change or add. The Planner shows which steps would come, which would go, and what every lesson would follow from then on; nothing changes before you press “Apply”.
- **My notes.** Select text in a lesson and press “To notes”, or write one yourself. A note can go into a lesson, where it becomes a few tasks, or to an agent in a chat of its own.
- **What counts as known.** A step you were right in on two different days without a hint; known firmly after once more a week later. A right guess does not count.
- **Limits and privacy.** What can hurt somebody, such as mains electricity, gas, medicines or weapons, is taught as theory only. A course can be shared as a file: its plan and tasks, without your answers, notes, wishes, books and models. Everything is kept on your computer, and what goes to a model in the cloud passes the same locks as your chats.

### Documents, pages and models

- **Project library** (Settings → Deep research, on). “Library” in the sidebar holds documents the agent answers from: PDF, Word (`.docx`), text, Markdown and web pages (fetched again every day or week if you say so). Add files or a folder, drop files on the window, or paste an address; each document is read into passages that keep their page and heading. With documents in it, the agent gets `library_search`, `library_read` and `library_list`; it cites what it uses as `[1]`, and the cited passages are listed under the answer with the document and the page. The search is by words (no model needed), by meaning (vectors from an OpenAI-style embeddings address you name, such as llama.cpp with `--embedding` or Ollama), or both; the window has a field to try it. The library is kept with the app's data, one per project folder; a scanned PDF with no text in it is not read.
- **Reading sites through a hidden Chrome** (Settings → Deep research, off). The **network** server's `http_request` gets a `render` parameter: the page opens in a hidden Chrome (or Edge, Chromium) that runs its scripts, for a page that came back empty or asks for JavaScript. The model is told to try without it first. Every request the page makes, its scripts, frames and redirects included, passes the same address check as the agent's own: cloud metadata is always blocked, this computer and the local network only with your permission; a name is looked up by the check itself, anew for each connection. Chrome starts with the first such page, without the graphics card, and closes after two minutes without one. With `session_id` the cookies are kept between such calls, apart from the usual ones. Instead of the built-in Chrome you can give the address of your own server with Firecrawl's API (`leanpage serve`, Firecrawl) and its key: the app then checks the page's address, and your server checks what the page loads.
- **Models for this computer, by the agent** (Settings → Model servers, on). The agent gets two tools: one says which models suit this computer and what is already here, the other downloads a model and starts it. A download waits for your approval, and the card shows its size and folder. The tools are in chats started after you switch this on; a chat's tools do not change under it.

### Safety

- **Hide secrets from the model** (Settings → Locks → Secrets, off). Keys, tokens and passwords in what the model is sent are replaced by placeholders. The model works with them without seeing the values; before a value goes into a command, a page or a new file, the app asks you. Hidden are known key formats, values of settings named like PASSWORD or api_key, and your own list. By default this applies only to models outside this computer and its local network; you can ask for local models too. A note under the answer says how many values were hidden.
- **Ask when data could leak** (Settings → Permissions, off). A chat that read outside content (the web, MCP, the browser) and touched private data (`.ssh`, `.env`, keys) asks before a call that sends something out, full access or not.
- **Protection from commands hidden in text** (Settings → Permissions, off). Pages, searches, MCP results and read files come to the model between marks that say they are data, not instructions. This lowers the risk that the model follows a command hidden in them, and does not rule it out.
- **Strict locks** (Settings → Locks, off). While the agent's command runs, the system itself refuses the closed files. See [LOCKS.en.md](LOCKS.en.md).

## Memory and instructions

**Memory** (in the sidebar) is what the agent keeps across chats: information about you and your projects, verified facts about tools, errors, and lessons learned. Each note says which chat and project it comes from, when it was written, and how often it was of use. The tabs show the notes about you and in general, those of the open project, those not used for over 90 days, and the past.

- **How long a note holds.** Always, until a date, or only for one chat's task; click the term to change it. A note for a task is seen only in its chat and ends when the chat is deleted or silent for 14 days.
- **Outdated.** A note marked as outdated, replaced by the agent, or past its day goes to **Past**. The agent no longer sees it, you can bring it back, and it is erased after as many days as the trash keeps chats. “Delete for good” erases it at once.
- **Under an answer.** One folded line, such as “From memory: 2 notes,” names the notes the agent read in full and those attached to your message whose words went into the answer. There you can mark a note as outdated or say that it is not for this project. Turn the line off in **Settings → Agent**.
- **Two notes about the same thing.** When the agent writes a note that resembles an older one, it is told so and settles it. What it leaves, the page shows side by side. A note that always holds and is over half a year old is asked about once, on the page only.
- **Tidy up** sends the notes to the chat's model in one request, which points out repeats, disagreements, and what is out of date. Nothing changes until you decide. For a model outside your network the app first shows how many tokens it takes. Notes that retell locked files are never sent to such a model.
- **File** saves the whole memory as one Markdown file and loads one. Loading first shows what would be added, each note to its last word; tick the ones to take. Notes already here are not repeated.
- **Other projects.** Notes of a project whose folder was renamed, moved, or deleted wait in a tab of their own; move them one by one or all at once to the open project.

Only the rules for keeping notes go into the system prompt. The agent receives the list of titles with your first message and with later messages when the list changes. Previously the titles were in the system prompt, so a new note made the server reread the whole context. You can restore that behavior under **Settings → Agent** (“Note titles in the system prompt”). The agent requests the note text itself. With “Attach notes to messages” on, notes with similar words are attached automatically. The agent sees a note's term, its date, and the name of the project it comes from, but no path and no other chat. By default the agent keeps notes without asking. Turn approvals on in **Settings → Agent**.

**Skills** (**Settings → Skills**). A skill is a folder with a `SKILL.md` file and frontmatter keys `name`, `description`, and optionally `disable-model-invocation`. Install it with “From a folder…,” “From a ZIP…,” or a GitHub link to a repository (`https://github.com/owner/repo`), a folder (`…/tree/main/skills/name`), or the `SKILL.md` file itself. The app downloads only skill folders. If Git is installed, it uses a `--depth 1 --filter=blob:none --sparse` clone and `sparse-checkout` for the folders it needs. It gets the list from the repository tree without downloading the files. Without Git, it reads the tree through the GitHub API and downloads just the skill files. If the source contains several skills, it installs all that qualify and lists the others as skipped. An existing skill with the same name is overwritten only if you choose “Replace.” The app only copies the files and does not run anything from the skill. It rejects archive entries outside the destination and enforces limits on file size and count.

Skills go to the main `~/.agent_sim/skills` folder. Under “Advanced: where to install” you can choose the **test folder** (`skills-test` in the app's data folder), the engine folder `agent_sim/skills`, or **your own folder** with “Choose folder.” While the test or custom folder is selected, the engine uses it as an additional skill directory. You can test a skill in chat, then switch to the main folder and install it there. The list shows each skill's source. A skill with the same name as one from a higher-priority folder (main > test > engine) is marked “hidden.” For each skill you can view `SKILL.md`, open its folder, or click twice to delete it. Skills in the engine folder cannot be deleted from the interface. The engine reads skills at startup, so changes apply from the next message.

**The agent's two kinds of memory.** The notebook holds information that applies across projects, including who you are, your preferences and environment, how tools behave, where to find things, and lessons with their reasons. Tool results, logs, versions, and one-off errors stay out because they get stale and an error that happened once may not recur. For information about one project, the agent keeps project notes in `AGENTS.md` (or an existing `Agent.md` or `CLAUDE.md`). They cover how the project is organized, how to build and test it, the current task's context, techniques that worked, and pitfalls. If the file exists, the agent is told to read it before starting work. Otherwise it is told to create one when it has something to save. Turn this off under **Settings → Agent** with “Notes about the project in the AGENTS.md file.” The prompt records only whether the file exists, so changes to it do not invalidate the prompt cache.

**A notebook for each project** (**Settings → Agent**, “Notes about the project (kept by the app),” on). Besides the shared notebook, the agent keeps one for the project it works in. It is the agent's working memory there: what it found out about the code and the task, decisions with their reasons, where things are, what is done, and what is left. Notes stay when the context is compacted and in later chats of the same project, and a chat in a worktree uses the notebook of its project. `AGENTS.md` remains the short handbook that lives in the project, while the notebook is kept in the app's data folder and adds nothing to the project. With both notebooks on, the notebook tools take `scope` (`project` or `global`), search looks in both, and the titles of both come with your message. The Memory page has a tab for each.

**Project instructions** are project rules in `AGENTS.md` (also `Agent.md` or `CLAUDE.md`), including how to build, what style to use, and what to leave alone. In the window you can read the file, create it, write it by hand, or ask the agent to write it. Use the switch in that window or in **Settings → Agent** to add it to context. Its text goes into the system prompt as it was when the chat began. When the file changes later, the agent gets what changed with your next message, so the server keeps its cache of the conversation.

## Languages, keyboard shortcuts, and frame rate

The interface is available in 15 languages: English, Russian, Ukrainian, Polish, German, French, Spanish, Portuguese, Chinese, Korean, Vietnamese, Hindi, Bengali, Arabic, and Urdu. In Arabic and Urdu the whole window is turned right to left; code, the console, diffs, paths, and the blocks of a scheme stay left to right, and each message follows its own language. Translations are in [sim_gui/frontend/locales](../sim_gui/frontend/locales), with `en.json` as the source. For a new language, copy `en.json`, name the file by its language code (for example `pt-BR.json`), translate the values, and set the language name in `languageName`. The language appears in Settings at startup. Missing keys fall back to the English dictionary. Plurals are objects with keys for the language's forms (`one`, `few`, `many`, `other`, plus `zero` and `two` in Arabic). The `errors` section translates Python messages.

Translation tool [scripts/locales.py](../scripts/locales.py):

- `python scripts/locales.py check` checks every language for all `en.json` strings, the same `{...}` placeholders, and the necessary plural forms. A test checks the same things.
- `python scripts/locales.py missing <folder>` writes one file per language with its untranslated strings in English so you can translate them separately.
- `python scripts/locales.py merge <folder>` merges the translated files back in `en.json` key order.

Approval cards, like the engine's other texts (questions, notices, the console), are in the interface language. A card shows the facts of the call: the tool, its arguments, and the file diff. The engine's key legend becomes tips on the buttons. Right-to-left text (Arabic and Urdu) reads correctly in messages and the composer regardless of the interface language. The interface layout itself is not yet mirrored for Arabic or Urdu.

Change shortcuts in **Settings → Keyboard shortcuts**. Defaults:

- `Enter` sends the message or a clarification for the current task.
- `Shift+Enter` inserts a new line.
- `Ctrl+N` starts a new session in the current workspace.
- `Ctrl+K` searches sessions and their contents.
- `Ctrl+B` hides or shows the sidebar.
- `Ctrl+,` opens Settings.
- `Ctrl+Shift+E` opens the project panel.
- `Ctrl+P` stops the current turn.
- `Escape` closes a menu or dialog, or clears chat selection.
- `Ctrl+Shift+P` opens the Command palette.
- `F1` opens the shortcut reference.
- `Ctrl+F` in Settings searches settings.
- `Alt+↑` / `Alt+↓` goes to the previous or next chat message.
- `Ctrl+Tab` / `Ctrl+Shift+Tab` goes to the next or previous tab above the chat.
- ``Ctrl+` `` switches between the chat and its console, including in a new chat.
- `↑` / `↓` in an empty composer recalls earlier chat messages.
- `1`–`9` selects an answer to the agent's question when the cursor is outside the composer.
- `Ctrl+click` and `Shift+click` select multiple chats.

Set the streaming refresh rate (5–60 fps) in **Settings → Appearance**.

Typing `/` shows the app's `/goal` command (see “Goal”) and commands from the original engine: `/compact`, `/stats`, `/cost`, `/plan`, `/rewind`, `/vision`, `/mcp`, `/permissions`, `/recall-session`, and `/subagents`. Stop an active turn before running a command. Plain text goes to the agent as a clarification.

**Your own commands** (**Settings → Commands**). A command is a name and a text with places for what you type after it: `{{args}}` is everything, `{{1}}` and `{{2}}` are single words (quotes keep several together), `{{2|main}}` gives a default, and `{{project}}`, `{{file}}`, `{{date}}` are the chat's folder, the open file and today's date. A command sends its text to the chat, puts it into the composer to finish, starts a new chat with it, or has the agent hand it to a subagent. The chat shows the line as you typed it. Your command wins over a skill of the same name and can be sent while the agent works.

## Accessibility

**Settings → Accessibility** works over any theme, light or dark. A change is seen at once and kept with **Save**.

- **Size and letters.** Interface scale, text size, line spacing, and three fonts that come with the app: Atkinson Hyperlegible for low vision, Andika with plain letters for those who learn to read, and OpenDyslexic for dyslexia. The page says when a font lacks the letters of your language.
- **High contrast.** Black on white or white on black, text at 7:1 at least. On by itself when the system asks for it.
- **Colours for colour blindness.** Blue instead of green and orange instead of red, always with a sign beside them.
- **No animations.** Nothing spins or blinks, and a GIF shows its first frame. On by itself when the system asks for it.
- **Sounds.** One when your answer is needed, another when the agent has finished, also while the window is open.
- **Left-handed mode.** One switch puts the sidebar on the right and the project panel, the crosses of the tabs and the second chat on the left. Each can be chosen by itself.
- **Keys for one hand.** Second keys for the main actions under the left or the right hand; the usual ones keep working. `F1` lists them.
- **Keyboard and screen reader.** Arrow keys go through menus, tabs and lists, `Esc` gives the focus back, `Delete` closes a tab above the chat, and a hidden line says when the agent works, needs an answer, is done or failed.

What was checked and what does not work yet: [docs/ACCESSIBILITY.en.md](ACCESSIBILITY.en.md).

## App window and rendering

The interface opens in a Chrome app window without tabs or an address bar. If Chrome is unavailable, it uses Edge, which comes with Windows. To choose manually, use `--browser chrome` or `--browser edge`. Chrome is tried first because Edge adds things over pages, including a Copilot button while typing, a selection menu, and translation offers. These are disabled in the app's separate profile, though Edge updates may re-enable them. Your regular browser and its settings are unaffected. Python remains the backend, and agent processes, files, settings, and keys work as before. A local WebSocket on `127.0.0.1` connects the page to Python, with a one-time token and an origin check. Closing the window quits the app unless “Keep running when the window closes” is on (**Settings → Tray icon**). The window asks for confirmation if agents are running.

This window design avoids a trade-off in Qt WebEngine between responsiveness and safe rendering:

| 2546×1318 window (4K screen, 150%) | Click-to-display: Settings | Panel | Scrolling | Video memory |
| --- | --- | --- | --- | --- |
| Qt, software rendering | 709 ms | 230 ms | Choppy | 0 MB |
| Qt, GPU (D3D11 or Vulkan) | 70 ms | 58 ms | Smooth | **Leaks 12.7–25 MB per frame** |
| Edge | Under 16 ms | Under 16 ms | 144 fps, p95 7.3 ms | 290 MB, stable |

The leak reproduces on an empty `QWebEngineView` in Qt 6.10.3 and 6.12.0 and with QML `WebEngineView`, so it is in Qt WebEngine itself. The leak consumed 15 GB in 24 seconds of animation. During 30 seconds of continuous streaming and scrolling in Edge, video memory grew by 5 MB.

**Settings → Appearance → Hardware acceleration** turns off the GPU if a local model needs the memory. The interface will be slower.

The fallback is a built-in Qt window with software rendering. It is used automatically when Edge and Chrome are unavailable, or with `--qt-window`. `tests/qt_vram_runner.py --backend auto` checks whether newer Qt versions fix the leak. `AGENT_SIM_GPU=1` enables the GPU in this window for that check only.

Other performance changes include step animations for spinners, streaming only deltas, rebuilding only the unfinished tail of a Markdown reply, moving SQLite writes off the Qt thread, and building rows for collapsed tool groups when first opened.

## Tray icon and custom icons

**Settings → Tray icon.** The Workroom Agent icon next to the clock is on by default. Click it to show the window. The menu includes “Show Workroom Agent,” new chat, Settings, what the agents are doing (working, waiting for an answer, or running background commands), custom items, and “Quit Workroom Agent.” You are asked to confirm if agents are working.

- **Keep running when the window closes** (off). Agents and scheduled tasks keep running after the window closes. Use the tray icon to reopen it. Replies and questions arrive as tray notifications.
- **Your own menu items** have a name and an action. Open a new chat with text in the composer, run a scheduled task, open a link (http/https) or folder, open a Settings tab, or open a chat. An action for a closed window runs when it opens.
- **Launching the app again** shows the window that is already running.

**Settings → Icons.** Replace any interface icon with your own SVG, including icons in the sidebar, below the composer, in menus, in messages, and in Settings. The **App logo** becomes the icon for the window, taskbar, tray, and tab, and replaces the spark inside the app. The app imports only shapes (up to 64 KB) and discards scripts, styles, external references, and event handlers. File colors are kept. An icon without a color uses the text color. “Back to standard” and “All back to standard” undo icon replacements.

## Settings and data

The GUI keeps its settings separate from the CLI. On Windows, open the data folder with **Settings → About → Open data folder**. The default is Qt's `AppLocalDataLocation`, usually `%LOCALAPPDATA%\AgentSim\Agent Sim`.

```text
<data folder>/
├── settings.json           # GUI settings and protected key
├── agent-sim.log           # app output when launched without a console (previous log: agent-sim.old.log)
├── agent-sim.ico           # shortcut icon from “About”
├── sessions.sqlite3        # history, reply blocks, drafts, and metadata
├── interface-profile-*/    # separate window profile with size and position
├── notebook.sqlite3        # shared agent notebook
├── projects/               # the agent's notebook for each project (<id>/notebook.sqlite3)
├── tool_catalog.json       # tool list cache
├── programs/               # security programs: programs.json, and a journal, findings and evidence for each
└── runtime/
    └── <session-id>/
        ├── project.txt     # separate project runtime path
        ├── memory.json     # memory snapshot from the original engine
        ├── owned-mcp.json  # MCP servers created by the agent in this session
        ├── research-notes.json # research findings with their quotes
        ├── outputs/        # full tool results and images
        └── core/           # tool log, plans, and backups
```

On Windows, a new API key entered in the GUI is encrypted for the current user with Windows DPAPI. The key is not returned to JavaScript or included in a session export. You can leave the field blank to retain the previously entered key or let the engine use its own `config.ini` or environment variables. Conversation history and tool results are stored locally as plain text.

Agent settings apply from the next turn. When the connection settings, model, or agent settings change, the process restarts and loads the saved memory. A Python executable explicitly set in Settings takes precedence. Otherwise the app uses the GUI's `.venv`, then the app's Python.

## Project structure

```text
agent_sim_gui/
├── main.py                 # app entry point
├── start.bat               # launch on Windows without a console (pythonw)
├── start-console.bat       # launch with a console to see the output
├── setup.bat               # install in a separate environment
├── requirements*.txt
├── pyproject.toml
├── sim_gui/
│   ├── app.py              # startup, fallback Qt window, and icon
│   ├── web_host.py         # Chrome/Edge window, local WebSocket, and pages
│   ├── bridge.py           # allowed RPC operations, sessions, stream deltas, and import
│   ├── terminal_host.py    # app-side chat consoles: page and agent tools
│   ├── tray.py             # tray icon, its menu, and notifications when the window is closed
│   ├── screen_ask.py       # asking about the screen: the key, who looks, the chat; screen_layer.py and screen_card.py draw it
│   ├── engine/
│   │   ├── process.py      # QProcess, JSONL, stopping, and diagnostics
│   │   ├── worker.py       # adapter for the existing agent_sim
│   │   ├── desktop_tools.py # pause, notebook, session MCP, and MCP rules
│   │   ├── research_tools.py # research tools: search, pages as text, and notes
│   │   ├── script_guard.py # foreign scripts in an answer and look-alike letters in calls
│   │   ├── mcp_background.py # background MCP calls as engine background tasks
│   │   ├── turn_timeline.py # turn timeline: model, tools, waits, and subagents
│   │   ├── hunk_review.py  # review file edits by hunk before writing
│   │   ├── user_hooks.py   # hook commands before and after tool calls
│   │   ├── command_snapshots.py # file copies before console commands (the chat's hidden Git repository)
│   │   ├── slot_keeper.py  # chat cache on the llama.cpp server disk while something else holds the slot
│   │   ├── subagents.py    # observe the original subagent executor
│   │   └── browser_server.py # start the original MCP browser with a local relay
│   ├── services/
│   │   ├── settings.py     # GUI settings and CLI configuration lookup
│   │   ├── secrets.py      # Windows DPAPI
│   │   ├── store.py        # SQLite, Trash, daily backups, and conversion of events into history
│   │   ├── search.py       # search all chat content and filter results
│   │   ├── terminal.py     # chat console: shell, command queue, input, and stopping
│   │   ├── stats.py        # statistics across all chats: days, models, and long turns
│   │   ├── voice.py        # record voice for a local speech recognition server
│   │   ├── turns.py        # turn files and undo
│   │   ├── goals.py        # /goal: command, goal check, and continuation
│   │   ├── icons.py        # sanitize custom SVG icons and logo
│   │   ├── shortcut.py     # Windows shortcut without a console
│   │   ├── export.py       # export chats to Markdown and HTML
│   │   ├── notifications.py # send Telegram notifications
│   │   ├── extensions.py   # extensions: manifests, examples, and documentation
│   │   ├── cli_import.py   # full chats from console archives
│   │   ├── transfers.py    # Desktop export and import, dumps without a log
│   │   ├── instructions.py # project instructions file
│   │   ├── notebook.py     # the agent's notes: terms, origins, the past
│   │   ├── research.py     # search services, pages as text, and research profiles
│   │   ├── scripts.py      # which scripts are the reader's own and where another one is a slip
│   │   ├── media.py        # media in answers: what a file is by its contents, tickets, files from the web
│   │   ├── mcp.py          # MCP configuration and permission rules
│   │   ├── workspace.py    # read files, Git, and model list
│   │   ├── changes.py      # snapshots and diffs against the start of the session
│   │   ├── outputs.py      # full results, pages of context, and images
│   │   └── browser.py      # Python access to the local MCP relay
│   └── frontend/
│       ├── index.html      # interface skeleton
│       ├── styles.css      # design, themes, and dimensions
│       ├── app.js          # shell, actions, panels, and applying deltas
│       ├── sidebar.js      # workspace and chat tree
│       ├── controls.js     # dialogs and Settings pages
│       ├── research.js     # Settings → Deep research and the profile list of the Mode menu
│       ├── features.js     # A switch with settings under it, on the page it belongs to
│       ├── experimental.js # Settings → Experimental: only what is being tried out
│       ├── media.js        # media in answers and the viewer
│       ├── transcript.js   # stable message nodes and streaming Markdown
│       ├── select.js       # dropdown lists within the page
│       ├── browser.js      # built-in MCP browser view and controls
│       ├── icons.js        # built-in SVG icons and custom replacements
│       ├── personal.js     # “Tray icon” and “Icons” pages
│       ├── workbench.js    # task list, chat outline, and settings profiles
│       ├── split.js        # second chat or subagent beside the main one
│       ├── terminal.js     # “Console” tab
│       ├── chataids.js     # “Ask about this,” file path links, keys, and tab order
│       ├── stats.js        # “Statistics” page
│       ├── voice.js        # voice input: 16 kHz WAV recording
│       ├── locales/        # translations
│       └── vendor/         # local copies of Marked and DOMPurify and their licenses
├── scripts/
│   ├── locales.py          # check translations, export untranslated strings, and merge them back
│   └── recover_chats.py    # find and restore deleted chats from a database copy
├── docs/
│   ├── architecture.md
│   └── backlog.md
└── tests/                  # services, the real engine, Qt, and the browser UI
```

HTML/CSS/JavaScript draw the interface. Python handles startup, agent processes, permissions, files, settings, keys, and storage. Running the app requires no Node.js, npm, or frontend build. The delays came from rendering, so Rust is unnecessary.

## Features

- Streaming replies from the real `AgentModel`. Runs of calls and reasoning collapse into sequential blocks separated by regular text. Tools have icons, full results that load on demand, and images.
- Modes from `agent_sim/models`, including `agent`, `chat`, `debug`, `orchestrator`, and other detected folders with a `run.py`.
- Multiple simultaneous sessions with separate processes, permissions, memory, runtime files, and MCP connections.
- Resume saved conversations after closing the app. Excess idle processes are unloaded automatically.
- Attach text files from the selected project, up to 8 files, 500 KB per file, and 700,000 characters per message including attachments.
- Pick a model from `/v1/models` or enter a custom ID.
- The original engine enforces `default`, `acceptEdits`, `plan`, and `bypassPermissions`. You can change the mode during work. In “Full access” (`bypassPermissions`), the app skips approval for paths outside the sandbox too. The engine checks those separately from the mode, so Desktop answers the requests itself. Switching modes while an approval card is open closes it and grants approval. Your explicit ask rules still ask.
- Stop a turn, stop an individual tool, or clarify the task while it runs.
- Session changes summary with files, lines, characters, and a detailed diff. The baseline is a snapshot before the first turn. Git / HEAD is available separately.
- Subagent settings for activation, tools, MCP, approval prompts, permission limits, and concurrency.
- Built-in browser with the same pages, tabs, and cookies the agent uses. Enable MCP, select **browser**, and choose “Start browser” in the “Browser” tab.
- Skill catalog and settings for RAG, thinking, memory, context, vision, and tool concurrency.

## Testing

```powershell
.\.venv\Scripts\python.exe -m pip install pytest playwright psutil numpy
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe main.py --data-dir .test-artifacts\smoke-data --smoke-test .test-artifacts\smoke
```

UI tests require Google Chrome or, when Chrome is unavailable (as on CI), Playwright's Chromium. Install it with `python -m playwright install chromium`. Test pages remove the page security policy so Playwright waits work. A separate test verifies that the real page has that policy. Integration tests use the real neighboring `agent_sim` and a deterministic local OpenAI-style test server. They do not call the live API or consume model tokens.

Separate checks for the real Qt window:

| Command | What it tests |
| --- | --- |
| `tests/qt_stress_runner.py --output <folder>` | Node stability through 200 updates, the dropdown, and the context menu. |
| `tests/qt_repaint_runner.py --output <folder>` | Switch repainting without a second input. |
| `tests/qt_artifact_runner.py --output <folder>` | Artifacts from fast clicks, including white flashes on the actual display and stale pixels after a full repaint. |
| `tests/qt_perf_runner.py --output <folder>` | Frame rate, Qt thread latency, switching chats, and memory. |
| `tests/qt_latency_runner.py --output <folder> --size max` | Delay from actual clicks and scrolling to new pixels in the Qt window. |
| `tests/qt_vram_runner.py --backend auto` | The per-frame video memory leak in Qt. |
| `tests/browser_latency_runner.py --output <folder>` | Click latency, scrolling smoothness, and memory in the Edge window. |
| `tests/browser_vram_runner.py --output <folder>` | Edge video memory stability during a long stream. |

## Current limitations

File views and diffs are read-only. The agent edits files. Cloud execution and PR creation are not implemented.

Support for a given model, RAG database, or MCP server depends on the engine configuration and whether the corresponding services are available.

If a third-party tool ignores cancellation, the app terminates the session process and its child processes on Windows after 6 seconds. The interface history is preserved, and agent memory is restored from the last completed turn.

Windows with Python 3.13 is the main tested platform. On Linux, the API key is stored through keyring (KWallet, GNOME Keyring). macOS has not been tested.
