# Workroom Agent: interface theme format (agent-sim-theme, version 1)

A theme is JSON that changes the colours and fonts of the Workroom Agent interface. It is laid over the built-in light or dark theme: anything the file leaves out stays as in that base theme (except a few colours the app works out itself, see "How left-out colours are worked out").

## What to return
Only the theme JSON, with nothing around it. Example:

```json
{
  "format": "agent-sim-theme",
  "version": 1,
  "name": "Night blue",
  "base": "dark",
  "colors": {
    "bg": "#0f1722",
    "sidebar": "#0b111a",
    "panel": "#121b27",
    "card": "#162231",
    "ink": "#e3ebf5",
    "muted": "#93a4b8",
    "subtle": "#5f7085",
    "line": "#24344a",
    "hover": "#1b2a3c",
    "accent": "#5aa9ff",
    "accent-hover": "#7cbcff",
    "accent-soft": "#16324f",
    "on-accent": "#06121f",
    "green": "#7fc8a0",
    "code": "#0b131d"
  },
  "fonts": {
    "ui": "\"Segoe UI\", system-ui, sans-serif",
    "code": "\"JetBrains Mono\", \"Cascadia Code\", Consolas, monospace"
  },
  "composer": {
    "border-focus": "#5aa9ff"
  },
  "tool-call": {
    "error": "#ff6b6b"
  },
  "sidebar": {
    "item-active-bg": "#16324f"
  }
}
```

## Fields
- `format`: always `"agent-sim-theme"`.
- `version`: `1`.
- `name`: the theme's name, up to 60 characters. `description` is optional.
- `base`: `"light"` or `"dark"`, the built-in theme underneath. System parts (scrollbars, form fields) follow it too, so use `"dark"` for dark colours and `"light"` for light ones.
- `colors`: the general colours (table below). Values are CSS colours: `#rgb`, `#rrggbb`, `#rrggbbaa`, `rgb()`, `rgba()`, `hsl()`, `hsla()` or a colour name. Any key may be left out.
- `fonts`: an object with the keys `ui`, `serif`, `code`: comma-separated font families as in CSS `font-family`. Only fonts installed on the computer; end with a generic family (`sans-serif`, `serif`, `monospace`).
- `font_size`: optional, the text size the theme suggests, from 10 to 24 (normally 15): choosing the theme puts it in Settings → Accessibility → Text size, where the user can change it.
- `chat`, `composer`, `tool-call`, `sidebar`, `code-block`, `diff`, `panel`: optional blocks for single parts of the screen. A key left out takes the colour under "when left out".

## Screen map
Where each key is on the screen (the chat list on the left, the conversation in the middle, the panel on the right):

```text
┌ sidebar ──────────────┬ bg / chat.bg ────────────────────────────────┬ panel ─────────────────────┐
│ group-label           │              ┌ chat.user-message-bg ───────┐ │ header-bg  [tab-active-text]│
│ ▌item-active-bg/-text │              └ user-message-text / -border ┘ │            ▔▔ tab-indicator │
│  item-hover-bg        │ the agent's answer: assistant-message-*      │ diff.added-bg / -marker     │
│                       │   `code-block.inline-*`   chat.link          │ diff.removed-bg / -marker   │
│                       │   ▌chat.quote-border                          │ card (cards, menus)         │
│                       │   ┌ code-block.bg / text / border ┐           │                             │
│                       │   ┌ tool-call.bg │ name │ … running/done/error┐                            │
│                       │ ┌ composer.bg ── border / border-focus ──────┐│                             │
│                       │ │ placeholder                  [accent ↑]    ││  ↑ = on-accent on accent    │
└───────────────────────┴───────────────────────────────────────────────┴─────────────────────────────┘
```

The app shows the same live: Settings → Appearance → "Your themes" → the preview with key labels.

## What sits on what
The background → text pairs show which colours must stay readable on each other. An arrow → means "when left out, taken from".

| element | background | text and icons | border |
|---|---|---|---|
| window, chat feed | `chat.bg` → `bg` | `ink` | — |
| chat list | `sidebar`; current `sidebar.item-active-bg` → `hover` | `ink`; current `sidebar.item-active-text`; group headings `sidebar.group-label` → `muted` | — |
| the user's message | `chat.user-message-bg` → `sidebar` | `chat.user-message-text` → `ink` | `chat.user-message-border` → `line` |
| the agent's answer | `chat.assistant-message-bg` → none | `chat.assistant-message-text` → `ink`; links `chat.link` → `accent` | quote: `chat.quote-border` → `line` |
| code inside a sentence | `code-block.inline-bg` → `code` | `code-block.inline-text` → `ink` | — |
| code block | `code-block.bg` → `code` | `code-block.text` → `ink` | `code-block.border` → `line` |
| primary button, send button | `accent` (under the pointer `accent-hover`) | `on-accent` | `accent` |
| the active tab, a switch that is on | — | `accent` | — |
| a selected item, a badge | `accent-soft` | `ink` or `accent` | — |
| prompt box | `composer.bg` → `card` | `composer.text` → `ink`; placeholder `composer.placeholder` → `subtle` | `composer.border` → `line`; while typing `composer.border-focus` |
| cards, menus, dialogs | `card` | `ink`, secondary `muted` | `line` |
| right panel | `panel`; tabs `panel.header-bg` → `panel` | `ink`, `muted`; the active tab `panel.tab-active-text` → `ink` | `panel.divider` → `line`; under the active tab `panel.tab-indicator` → `accent` |
| tool call | `tool-call.bg` → `panel` | name `tool-call.name` → `ink`; output `tool-call.output` → `ink` | `tool-call.border` → `line` |
| state of a call | — | `tool-call.running` → `accent`, `tool-call.done` → `green`, `tool-call.error` | — |
| changes in files | `diff.added-bg`, `diff.removed-bg` | `diff.added-marker` → `green`, `diff.removed-marker` | — |
| selected text | `selection-bg` → system | `selection-text` → system | — |
| keyboard focus | — | — | outline `focus-ring` → `accent` |

## How left-out colours are worked out
- Normally a key left out takes the base theme's value, or the colour its arrow points to.
- With `colors.accent` set but `accent-hover`, `accent-soft` or `on-accent` left out, the app works them out from `accent`: `accent-hover` is `accent` with 18% white (base `dark`) or black (base `light`); `accent-soft` is 20% `accent` over `bg`; `on-accent` stays the light `#ffffff` while it contrasts with `accent` at 3:1 or more, and turns the dark `#16130f` otherwise.
- With `field-line` left out, the edge of the input fields and of the prompt box is `line` taken toward `ink` until it is seen on `card` and `bg` (3:1).
- `tool-call.error` in the built-in themes is its own `#a74f3e` (dark: `#c87b6c`), not linked to `danger`. In a theme of your own with `colors.danger` (and no `tool-call.error`), a failed call takes `danger`.

Example: only `accent`, on a dark base

```json
{
  "format": "agent-sim-theme",
  "version": 1,
  "name": "Cyan",
  "base": "dark",
  "colors": {
    "accent": "#00b8d9"
  }
}
```

Result: `accent-hover` = `#2ec5e0`, `accent-soft` = `#0c3646`, `on-accent` = `#16130f` (a light label would not read on bright cyan, so the send arrow and the button label turn dark).

Example: your own `danger`

```json
{
  "format": "agent-sim-theme",
  "version": 1,
  "name": "Red alert",
  "base": "light",
  "colors": {
    "danger": "#d21f3c"
  }
}
```

A failed tool call turns `#d21f3c`, like the other errors. To keep it another colour, set `tool-call.error`.

## General colours (`colors`)
| key | what it paints | light | dark |
|---|---|---|---|
| `bg` | window and chat background | `#f7f9fb` | `#0f1521` |
| `sidebar` | left sidebar with the chat list | `#eef2f6` | `#0b1019` |
| `panel` | right panel (changes, files, browser) | `#fbfcfd` | `#131b29` |
| `card` | cards, the prompt box, menus and dialogs | `#ffffff` | `#172131` |
| `ink` | main text | `#1e293b` | `#e2e8f0` |
| `muted` | secondary text and captions | `#536174` | `#94a3b8` |
| `subtle` | faintest captions, field placeholders | `#596b86` | `#8391a6` |
| `line` | borders and dividers | `#e2e8f0` | `#263247` |
| `field-line` | the edge of an input field, seen at 3:1 | `#7a8ca5` | `#64748b` |
| `hover` | background under the pointer | `#e7ecf2` | `#1d2838` |
| `accent` | main colour: fill of primary buttons, links, the active tab, switches | `#0a776c` | `#34d399` |
| `accent-hover` | accent under the pointer | `#096a61` | `#6ee7b7` |
| `accent-soft` | pale background of marked items (selection, badges) | `#dcf3ee` | `#133b35` |
| `on-accent` | text and icons on an accent fill (primary button label, the send arrow) | `#ffffff` | `#052e25` |
| `green` | success, done, added lines | `#33764d` | `#7cc99a` |
| `code` | background of code | `#f1f5f9` | `#0b1019` |
| `danger` | errors, removed files, dangerous buttons | `#af4942` | `#cb7a74` |
| `warn` | warnings, a nearly full context | `#b24832` | `#d37663` |
| `focus-ring` | outline of buttons and links when using the keyboard (default = accent) | `#0a776c` | `#34d399` |
| `selection-bg` | background of text selected with the mouse | system | system |
| `selection-text` | selected text | system | system |

`selection-bg` and `selection-text` are the system's by default: selection looks as in other programs. Set both so selected text reads on the chat background and inside code blocks.

## Blocks
### `chat`
| key | what it paints | when left out | light | dark |
|---|---|---|---|---|
| `chat.bg` | chat feed background | `bg` | `#f7f9fb` | `#0f1521` |
| `chat.user-message-bg` | background of the user's message | `sidebar` | `#eef2f6` | `#0b1019` |
| `chat.user-message-text` | text of the user's message | `ink` | `#1e293b` | `#e2e8f0` |
| `chat.user-message-border` | border of the user's message | `line` | `#e2e8f0` | `#263247` |
| `chat.assistant-message-bg` | background of the agent's answer | `transparent` | `transparent` | `transparent` |
| `chat.assistant-message-text` | text of the agent's answer | `ink` | `#1e293b` | `#e2e8f0` |
| `chat.link` | links in answers | `accent` | `#0a776c` | `#34d399` |
| `chat.quote-border` | the bar left of a quote | `line` | `#e2e8f0` | `#263247` |

### `composer`
| key | what it paints | when left out | light | dark |
|---|---|---|---|---|
| `composer.bg` | prompt box background | `card` | `#ffffff` | `#172131` |
| `composer.text` | text and caret in the prompt box | `ink` | `#1e293b` | `#e2e8f0` |
| `composer.border` | prompt box border | `field-line` | `#7a8ca5` | `#64748b` |
| `composer.border-focus` | prompt box border while typing | `border` | `#536174` | `#94a3b8` |
| `composer.placeholder` | placeholder in the empty box | `subtle` | `#596b86` | `#8391a6` |

### `tool-call`
| key | what it paints | when left out | light | dark |
|---|---|---|---|---|
| `tool-call.bg` | background of a tool call and of a group of calls | `panel` | `#fbfcfd` | `#131b29` |
| `tool-call.border` | card border and the line above the output | `line` | `#e2e8f0` | `#263247` |
| `tool-call.name` | tool name | `ink` | `#1e293b` | `#e2e8f0` |
| `tool-call.output` | text of the tool's output | `ink` | `#1e293b` | `#e2e8f0` |
| `tool-call.running` | the running state | `accent` | `#0a776c` | `#34d399` |
| `tool-call.done` | the done state | `green` | `#33764d` | `#7cc99a` |
| `tool-call.error` | the error state | its own colour | `#a74f3e` | `#c87b6c` |

### `sidebar`
| key | what it paints | when left out | light | dark |
|---|---|---|---|---|
| `sidebar.item-hover-bg` | a chat under the pointer | `hover` | `#e7ecf2` | `#1d2838` |
| `sidebar.item-active-bg` | the current chat | `hover` | `#e7ecf2` | `#1d2838` |
| `sidebar.item-active-text` | the current chat's title | `ink` | `#1e293b` | `#e2e8f0` |
| `sidebar.group-label` | group headings (“Recent sessions”) | `muted` | `#536174` | `#94a3b8` |

### `code-block`
| key | what it paints | when left out | light | dark |
|---|---|---|---|---|
| `code-block.bg` | code block background | `code` | `#f1f5f9` | `#0b1019` |
| `code-block.text` | text in a code block | `ink` | `#1e293b` | `#e2e8f0` |
| `code-block.border` | code block border | `line` | `#e2e8f0` | `#263247` |
| `code-block.inline-bg` | background of code inside a sentence | `code` | `#f1f5f9` | `#0b1019` |
| `code-block.inline-text` | text of code inside a sentence | `ink` | `#1e293b` | `#e2e8f0` |

### `diff`
| key | what it paints | when left out | light | dark |
|---|---|---|---|---|
| `diff.added-bg` | background of an added line | its own colour | `#55875516` | `#55875516` |
| `diff.removed-bg` | background of a removed line | its own colour | `#bd625b13` | `#bd625b13` |
| `diff.added-marker` | text of an added line and the + counts | `green` | `#33764d` | `#7cc99a` |
| `diff.removed-marker` | text of a removed line and the − counts | its own colour | `#a45143` | `#c57d71` |

### `panel`
| key | what it paints | when left out | light | dark |
|---|---|---|---|---|
| `panel.header-bg` | background of the right panel's tab bar | `panel` | `#fbfcfd` | `#131b29` |
| `panel.tab-active-text` | the active tab's label | `ink` | `#1e293b` | `#e2e8f0` |
| `panel.tab-indicator` | the line under the active tab | `accent` | `#0a776c` | `#34d399` |
| `panel.divider` | the panel's edge and the line under its tabs | `line` | `#e2e8f0` | `#263247` |

### The agent's answer: left out or `transparent`
For `chat.assistant-message-bg` leaving it out and writing `"transparent"` do the same: an answer without a background or padding. Any other colour (even almost clear, such as `rgba(0,0,0,0.01)`) turns the backing on: 14×18 px padding and a 14 px radius, so the conversation grows a little taller.

### Inheritance: changing one detail
To light up only the prompt box's border while typing, one key is enough. Everything else, the box's normal border included, stays as in the base theme:

```json
{
  "format": "agent-sim-theme",
  "version": 1,
  "name": "Focus",
  "base": "dark",
  "composer": {
    "border-focus": "#00e5ff"
  }
}
```

## Fonts (`fonts`)
| key | where | default |
|---|---|---|
| `ui` | the whole interface | `SimUI, "Segoe UI", sans-serif` |
| `serif` | large headings | `SimSerif, Georgia, serif` |
| `code` | code and tool names | `"Cascadia Code", Consolas, monospace` |

## Doing it well
- With high contrast on (Settings → Accessibility, or asked for by the system) a theme gives only its fonts; the colours are the app's own, black on white or white on black.
- Text must stay readable: `ink` on `bg`, `card`, `panel`, `sidebar` and `code` at a contrast of at least 4.5:1, and so `muted`, `subtle`, `accent`, `green`, `danger` and `warn`; `on-accent` on `accent` at least 4.5:1; `field-line` on `card` and `bg` at least 3:1.
- `bg`, `sidebar`, `panel` and `card` are close shades of one tone; `line` and `hover` differ a little from the background.
- Spend bright colours on small details (the focused border, the state of a call, the active tab's line) and keep large surfaces calm.
- Keep `green`, `danger`, `warn`, `tool-call.error` and `diff` recognisable: green for added and done, red for removed and errors.

## Versions and unknown keys
| part of the format | since Workroom Agent |
|---|---|
| `colors` | 0.3.0 |
| `fonts` | 0.3.0 |
| `font_size` | 0.3.0 |
| `chat` | 0.3.0 |
| `composer` | 0.3.0 |
| `tool-call` | 0.3.0 |
| `sidebar` | 0.3.0 |
| `code-block` | 0.3.0 |
| `diff` | 0.3.0 |
| `panel` | 0.3.0 |

A key this version of the app does not know (a newer one, or a typo) does not break the theme: it is left out, and the app names its full path and the closest known key, for example "composer.focus-border: unknown key, left out (did you mean composer.border-focus?)". A bad value for a known key (not a colour, a font from a URL) is an error: the app refuses that theme and names the key.

## Not allowed
CSS code, `url()` and fonts from the internet.
