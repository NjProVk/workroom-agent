# Workroom Agent extensions: your own blocks in the interface

This document can be handed to another AI as it is: with it, that AI can write a block that fits into the app without changing its code.

## What an extension is

A folder with a few files. The app shows it as a block: in the **Statistics** panel, in a tab of the side panel, in its own tab beside **Code**, or as a line under the composer (see "Places"). The block gets data about the current session and draws whatever it likes: charts, tables, counters.

```
<data folder>/extensions/<id>/
├── extension.json   what it is: name, where it shows, which data it needs
├── block.js         the block itself (plain JavaScript, no build step, no imports)
├── block.css        styles (optional)
├── <view>.js, .css  one more pair for each view, when the block has several (optional, see `views`)
└── locales/         the block's words, one file per language (optional): en.json, de.json…
```

- `<id>` is the folder name: 2–60 characters, lowercase latin letters, digits and dashes, such as `my-context-chart`.
- **Settings → Extensions → Open the folder** opens the data folder. On Windows it is usually `%LOCALAPPDATA%\AgentSim\Agent Sim\extensions`.
- A new extension is off. Switch it on with its checkbox in **Settings → Extensions** and press Save. After editing its files press Reload the list: the block starts anew with the new code.

## extension.json

```json
{
  "name": "Context bars",
  "version": "1.0",
  "description": "How much each part of the context takes.",
  "place": "activity",
  "data": ["context"],
  "height": 220
}
```

| Field | Required | Meaning |
| --- | --- | --- |
| `name` | yes | The name in the block's header and in Settings, up to 80 characters. |
| `version` | no | Any string up to 20 characters. |
| `description` | no | Shown in Settings, up to 300 characters. |
| `place` | no | Where to show it: one place as a string (`"activity"`) or several as a list (`["composer", "tab"]`). The places are below. Default `"activity"`. |
| `data` | no | Which data the block needs, from the table below. The block gets **only** what is listed. Without the field it gets no data. |
| `height` | no | Starting height in pixels (40–1200, default 160) in the `activity` and `panel` places. After that the height follows the content. |
| `actions` | no | What the block may ask the app to do for the open chat — a list from the "Actions" table below. Without it, nothing. |
| `views` | no | Names of several views of the same thing, for the user to pick one on the extension's card in Settings: `["list", "map"]`, two to eight names in lowercase latin letters, digits and dashes. Each view has a script `<view>.js` and, if it needs them, styles `<view>.css`. They run after `block.js` and `block.css`, which hold what the views share. Only the picked view is loaded, the first one until the user picks. Its name and a line about it are texts of the block: `"view_list"` and `"view_list_note"` in `locales/<language>.json`. |
| `names`, `descriptions` | no | The name and description per interface language: `{"de": "…", "en": "…"}`. A language not listed gets `name` and `description`. `"name"` and `"description"` in `locales/<language>.json` do the same. |

Unknown `place`, `data` or `actions` values are an error: Settings shows it for that extension, and the block is not loaded.

## Places (`place`)

| Place | Where | Size |
| --- | --- | --- |
| `activity` | A block in the Statistics panel: built-in ones under the figures, your own at the end of the panel. | The panel's width; height follows the content (up to 1200 px). |
| `panel` | The side panel's Extensions tab. It appears once at least one such block exists, and can be pinned beside the chat like the other tabs. | The panel's width; height follows the content (up to 1600 px). |
| `tab` | Its own tab beside **Code** (where the subagent and browser tabs are), named after the extension. Room for dashboards and charts. | The whole tab; the content scrolls. |
| `composer` | A slim line under the composer, beside the context ring. For a number or two. | One line: 11px text, up to 44 px high, the width that is left. |

Each place has its own frame, and the block's code runs in each separately. `Workroom.place` says where it is, and the block decides by it what to draw: one line in `composer`, the details in `tab`.

A block draws only inside its frame, and every block shows its extension's name. It cannot leave the frame, get into chat messages, onto approval buttons or over the composer. It can ask the app for two things: to open its own tab, `Workroom.openTab()`, when its manifest has `"tab"` (that is how a line under the composer opens a detailed tab with a click), and to do one of the actions named in `actions`.

## Actions (`actions`)

A block's buttons sometimes need the app to do something. The block names those actions in its manifest, the user sees them in Settings ("Can: …"), and only those can it call with `Workroom.action(name)`. Each acts on the open chat.

| Name | What it does |
| --- | --- |
| `context_refresh` | Count again what the context is made of (the engine's estimate). The new data arrives in `context`. |
| `context_exact` | Count the context exactly, with the model server's tokenizer. |
| `compact` | Compact the context now (as `/compact`). Refused while a turn runs. |

```js
button.addEventListener("click", () => {
  Workroom.action("context_refresh").catch((error) => (note.textContent = error.message));
});
```

`Workroom.action` returns a promise: it resolves once the app has done it and rejects with the reason when the manifest does not name the action, no chat is open, or compaction is not possible now.

## Data (`data`)

Settings shows the user which data a block asks for; `messages` is marked, as it is the conversation.

| Name | What comes |
| --- | --- |
| `session` | `{id, title, status, created, updated, project}`. `status`: `idle`, `starting`, `running`, `waiting`. `project` is the folder name only. |
| `stats` | The session's statistics: `model`, `in_tok`, `out_tok`, `total_tok`, `tps` (tokens/s), `elapsed` (seconds of the turn), `total_elapsed`, `ctx_limit`, `context_used`, `context_exact` (true: counted by the model server), `provider`, `reasoning`. Fields the server did not give may be missing. |
| `context` | The context breakdown, see below. `null` until the session's engine has run. |
| `tools` | The chat's tool calls in order: `[{name, state}]`, `state`: `done`, `error`, `running`, `interrupted`. No arguments or results. |
| `changes` | File changes of the session: `{count, added, removed, files: [{path, status, added, removed}]}` or `null`. |
| `messages` | The conversation: the last 200 messages `[{role, text}]`, `role`: `user`, `steering` (written while the agent worked), `automatic`, `assistant`. Text up to 20,000 characters. Tool calls are in `tools`. |
| `server` | Metrics of a Strata model server (`/metrics`): what the model is doing, speeds, load. `null` for other servers. |
| `timeline` | The last 20 turns' timelines: `[{id, started, ended, title, spans: [{lane, kind, start, end, label, …}]}]`. Times are Unix seconds; `ended` and `end` are empty while it runs. `lane`: `model`, `tools`, `you`, `agent:<id>`; `kind`: `queue` (waiting for the model), `slot` (the chat's cache saved to the server's disk or loaded back), `prompt` (reading the prompt, with `cached`, `fresh`, `cause`), `think`, `write`, `retry` (the server refused, its code in `label`, or the pause before asking again), `tool` (`failed`), `approval`, `question`, `run` (a subagent's whole run, its name in `label`), `steps` (in a turn of more than 600 spans the short ones of its beginning are folded: `sums` are the seconds of each kind, `steps` and `calls` how many there were, with `cached`, `fresh`, `failed`). |

### The `context` format

```json
{
  "parts": [
    {"key": "messages", "tokens": 511300},
    {"key": "system_tools", "tokens": 20900},
    {"key": "mcp_tools", "tokens": 14200},
    {"key": "system_prompt", "tokens": 10000},
    {"key": "skills", "tokens": 10000},
    {"key": "memory_files", "tokens": 239}
  ],
  "used": 566639,
  "limit": 1000000,
  "buffer": 200000,
  "free": 233361,
  "until_compact": 233361,
  "deferred": {"mcp_tools": 49400, "system_tools": 26000},
  "deferred_count": {"mcp_tools": 131, "system_tools": 12},
  "tool_results": 300000,
  "message_count": 84,
  "tools": {"system_tools": [{"name": "run_command", "tokens": 1500}], "mcp_tools": []},
  "memory": [{"key": "notebook", "tokens": 239}],
  "server_used": 640000,
  "method": "estimate",
  "time": 1795000000.5
}
```

- `parts` always come in this order with these keys: messages, built-in tool schemas, MCP tool schemas, system prompt, skills catalog, memory files (the project's instructions and notes, the notebook).
- `used` is the sum of `parts`; `limit` is the model's context size.
- `buffer` is what autocompaction keeps free (0 when it is off); `until_compact` is how much is left until it compacts (`null` when off); `free = limit − used − buffer`.
- `deferred`: schemas of tools that wait for `tool_search` and are not in the context; `deferred_count`: how many.
- `tool_results`: how much of `messages` is tool results.
- `tools`: each tool with its schema size, the largest first; `memory`: the memory files one by one (`instructions`, `notes`, `notebook`).
- `method`: `"estimate"` is the engine's estimate corrected by what the server reported; `"exact"` was counted by the model server's tokenizer ("Count exactly" in Statistics).
- `server_used`: what the server counted at the last model call (may be `null`).
- The breakdown is renewed after every turn and with "Count again".

## block.js

The code runs once when the block loads. Then the block gets its data through `Workroom.onData`: at once when there is some, and whenever it changes.

```js
const box = document.createElement("div");
document.body.append(box);

Workroom.onData((data, update) => {
  // data holds only the fields asked for in extension.json; update.language is the interface's, such as "en"
  const context = data.context;
  box.textContent = context
    ? `${Workroom.shortNumber(context.used)} / ${Workroom.shortNumber(context.limit)}`
    : Workroom.t("noData"); // "No data" in locales/en.json, "Keine Daten" in locales/de.json…
});
```

### The block's languages

Put the block's words in `locales/<language>.json`, one flat object of strings per language, with the same keys in each:

```json
{ "name": "Context size", "description": "How full the context is.", "noData": "No data", "used": "{percent} used" }
```

`Workroom.t("used", { percent: "42%" })` gives the reader's language, or English when that file lacks the key. `"name"` and `"description"` are the block's name and description in Settings. Each file is at most 64 KB.

### What `Workroom` offers

| What | For |
| --- | --- |
| `Workroom.onData(callback)` | `callback(data, update)` is called with the data and whenever it changes. `update` = `{data, language, direction, texts, theme}`. Several callbacks may subscribe. |
| `Workroom.language` | The interface language, such as `"en"`, `"de"` or `"zh"`. |
| `Workroom.direction` | `"rtl"` when the page is read from right to left (Arabic, Urdu), else `"ltr"`. For what a script places by itself. |
| `Workroom.ltr(text)` | Keeps `"6K / 131K"`, `"+42"` or a path in order among Arabic words. The same text in other languages. |
| `Workroom.place` | Where this block is: `"activity"`, `"panel"`, `"tab"` or `"composer"`. |
| `Workroom.openTab()` | Opens this extension's tab beside Code (only when its `place` has `"tab"`). |
| `Workroom.action(name)` | Asks the app for an action listed in the manifest's `actions`. Returns a promise. |
| `Workroom.t(key, values)` | The block's own text from `locales/<language>.json` (from `en.json` when the language lacks it; the key itself when neither has it), with `{name}` placeholders filled from `values`. |
| `Workroom.text({de, en})` | The string in the interface language from an inline object (`en` when that one is missing). For a word or two; `Workroom.t` keeps the texts out of the code. |
| `Workroom.shortNumber(n)` | `1530` → `"1.5K"`, `2400000` → `"2.4M"`. |

### Looks

The block draws on the panel's transparent background. The current theme's colours arrive as CSS variables on `:root` and change with the theme:

`--bg`, `--panel`, `--card`, `--ink` (text), `--muted`, `--subtle`, `--line` (borders), `--field-line` (the edge of an input field, seen at 3:1), `--accent`, `--green`, `--warn`, `--danger`, `--hover`, `--font-ui` (the interface font), `--font-code` (monospace), and the colours of the context parts: `--ctx-messages`, `--ctx-system-tools`, `--ctx-mcp-tools`, `--ctx-system-prompt`, `--ctx-skills`, `--ctx-memory-files`, `--ctx-buffer`.

```css
.row { color: var(--ink); border-bottom: 1px solid var(--line); }
.bar { background: var(--accent); }
```

The default text size is 12px. The height follows the content of `body`: do not give `body` a fixed height or `overflow: auto`.

## Limits (the sandbox)

The block runs in an isolated frame with no access to the app. This is on purpose: the block sees the session's data, and that data must not go anywhere.

- **No network.** Requests (`fetch`, `XMLHttpRequest`, `WebSocket`), and pictures, fonts or scripts from URLs are blocked, to the internet and to `localhost` alike. Only `data:` and `blob:` pictures and fonts work.
- **No access** to the app's window, its DOM, files, settings or tokens. `parent` is only for the sandbox's own messages.
- `localStorage`, `sessionStorage` and cookies are unavailable (they throw). Keep state between updates in variables: the block lives while it is shown.
- No windows, forms or navigation.
- Each script up to 512 KB, each file of styles up to 256 KB, `extension.json` up to 32 KB.
- An error in the code is shown in red under the block: "Extension error: …".

## Tips

- Put data in with `textContent` or `createElement`, not `innerHTML`: tool names and messages may hold anything.
- Redraw the whole block in `onData`: the data is small.
- A block that needs a history of values (a speed chart, say) keeps it itself in `onData`: each call brings the current state.
- Check that a field is there: `data.context` may be `null`, and `stats` may lack fields.

## Built-in extensions

Parts of the interface are extensions in this same format, so they can be read as samples. They live in the app's `sim_gui/builtin_extensions` folder, are on from the start, are switched off with their tick in **Settings → Extensions** ("Built-in") and cannot be removed. A folder of your own with the same name is an error.

- `context-breakdown`: "Context breakdown" in Statistics: a bar and a row per part, folding lists of tools and memory files, the llama.cpp slot; "Count again", "Count exactly" and "Compact now" buttons (data `context`, `session`, `stats`; actions `context_refresh`, `context_exact`, `compact`).
- `turn-timeline`: "Turn timeline", a tab of its own with two views: `block.js` holds what they share, `steps.js` is the simple one, `lanes.js` the detailed one (data `timeline`, `session`).

## Ready examples

**Settings → Extensions** has "Add example" buttons:

- `context-bars`: the context breakdown as bars in Statistics (data `context`);
- `tool-usage`: how many times each tool was called and how many calls failed (data `tools`);
- `context-line`: two places at once: a line under the composer ("66% · 659K / 1M · 45 t/s") that opens its own tab with the whole breakdown when clicked (data `context`, `stats`; shows `Workroom.place` and `Workroom.openTab()`).

An example is copied into the extensions folder and switched on: open it and change it.

In Arabic and Urdu the page is read from right to left, and the frame has `dir="rtl"`. Name the start and the end of a line in the styles (`margin-inline-start`, `inset-inline-end`, `text-align: end`), not the left and the right, and the block turns by itself. For a shift or a gradient there is `var(--way)`: 1, or -1 from right to left.

## Checklist before handing it over

1. The folder name is lowercase latin letters, digits and dashes.
2. `extension.json` has `name`; `place` holds only `activity`, `panel`, `tab`, `composer`; `data` and `actions` have only names from their tables.
3. There is a `block.js`; it has no `fetch`, no external `<script src>`, no `localStorage`, no `innerHTML` with data.
4. The block shows a clear "no data" when the field it needs is `null`.
5. Colours come from the theme variables, so the block looks right in both the light and the dark theme.
6. With several places, the block looks at `Workroom.place`: in `composer` one short line, no headings.
7. The styles name the start and the end of a line, not the left and the right, so the block reads well in Arabic too.
