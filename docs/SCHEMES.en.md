# Workroom Agent: schemes

A scheme works a task through a chain of agent blocks, like a team: a planner, a coder, a reviewer…
Open **Schemes** in the sidebar.

## Blocks

Each block is an agent of its own, in a chat of its own (a child of the run's chat, which keeps the
log). A block has:

- a **system prompt**: who it is and what it does (it is also told how to hand its work on);
- **tools**: all, read-only, the ones you tick, or none;
- **MCP servers** on or off, and whether it may start **subagents**;
- its own **permission mode**, or the scheme's;
- **advanced settings**, folded until you open them (below).

### Advanced settings

Everything a block can have of its own. An empty field, or **Inherit**, keeps the app's setting,
which the field shows in grey; a block with settings of its own shows a chip on the canvas.

| group | what |
|---|---|
| model and provider | the main model, or one of **Settings → Other models** (its server, provider and key: the key stays in the app and never reaches the page); the model's name; reasoning effort (off, low, medium, high); the context window; how long to wait for a silent model |
| generation | temperature, top-p, top-k, min-p, the repetition, presence and frequency penalties, the answer's length, the seed — each over the app's own, one by one |
| tools and abilities | how many tools run at once; skills, persistent memory and image viewing on or off |
| MCP | the servers this block may use (none ticked: those on in Settings), and each server's tools: untick one to keep it from the block |
| subagents | how many run at once, model calls and time per task, and whether they get the built-in tools and MCP |

A model taken out of Settings → Other models since stops the next run before it starts, naming the
block that needs another.

### A block's questions

When something in the work handed to a block is unclear — the coder does not understand a step of
the plan — its agent asks with `ask_previous_block`. **Its questions go to** decides who answers:

- **the block that handed it the work, then you** (the default): the planner answers in its own chat,
  with everything it knows of the task, and the coder goes on; when the planner does not know, or
  only you can decide, the question comes to you — in the app and through your notification
  channels;
- **you, straight away**.

The exchange stays in the planner's chat, to read later. Approvals of commands and edits always come
to you.

**Run without me** (in the scheme's settings) is for runs with nobody at the computer — at night,
from a [webhook](WEBHOOKS.en.md#a-scheme-instead-of-the-agent): no question waits for you. What the block before cannot answer, the asking block
decides itself, taking the safer choice, and says in its handoff what it assumed. Approvals still
follow the permission mode, so choose one that lets the run go on.

One block is the **start**. One may be the **main** block: it checks the result against what the
scheme **counts as done**, and either finishes the scheme or sends the work back to an earlier block
with its feedback — that block continues its own conversation, or starts over (the main block
chooses).

With a main block, **only its "done" finishes the scheme**. When it says "not done" without naming a
block, the work goes back to the block that handed it over; when there is none (the main block is
where the scheme starts), the run stops. Without a main block, the scheme finishes when its chain
ends with a block that is sure of its result.

## Editing the canvas

- **Right-click** the empty canvas to add a block where you clicked; right-click a block to edit it,
  make it the start or the main block, duplicate or delete it; right-click a link to edit or delete it.
- Deleting asks first (from the menu, the button on the right, or Delete on the keyboard); a block
  goes with its links.
- Drag a block by its head, drag from its right-hand dot to another block to link them, drag the
  empty canvas to move around.
- **Zoom** with Ctrl + wheel (a touchpad pinch too) around the pointer, Ctrl + `+` / `−` / `0`, or
  the buttons in the canvas's corner, where one fits the whole scheme in view. While the schemes
  window is open these zoom the scheme, not the page. The wheel alone moves the scheme, Shift +
  wheel sideways.
- The window resizes by its corner and maximizes with its button or a double-click on its head; the
  divider before the block panel sets the panel's width (arrow keys on it too, a double-click
  resets it). Both are kept for the next time.

## Links

Drag from a block's right-hand dot to another block. Every link says, in words, when the work goes
along it. Pick a template, and its words fill in; change them, or write your own, and the condition
is yours: the block reads it and picks this line itself.

| template | when | who checks it |
|---|---|---|
| always | every time the block finishes its part | the app |
| when sure | the block has done its part and is sure of the result | the app, by the block's `confident` |
| when not sure | something is missing, broken or unclear: another round | the app, by the block's `confident` |
| when the result mentions | its result contains the words you give | the app |
| own condition | whatever you wrote: "the tests fail", "the page layout changed" | the block, by naming the line's block in `route` |

Editing a template's words turns it into an own condition (the editor shows that at once). Every
block is told all its lines, in order, with their conditions, so it knows where its work can go
and why.

A block's links are tried in the order they were drawn; the first whose condition holds is taken.
A link into a block that already worked can let it **continue** its conversation or **start over**.
Without a matching link the result goes to the main block; without a main block the scheme ends.

## The handoff

Every block ends its answer with a handoff the scheme reads:

```
<handoff>
{"confident": true, "route": "Reviewer", "output": "what the next block needs"}
</handoff>
```

and the main block with `{"done": true, "output": "the final result"}` or `{"done": false,
"back_to": "Coder", "context": "keep" | "fresh", "feedback": "what to fix"}`. An answer without a
readable handoff counts as not sure, with the whole answer as its output.

## The Finish card

The green dashed card on the canvas, joined to the main block, holds the end of the scheme:

- **Counts as done when** — the condition the main block checks the result against.
- **Checks before it counts as done** (optional, folded until you add one) — commands, one per
  line, run in the folder once the scheme calls the task done: `pytest -q`, a build, a linter. All
  must succeed. If one fails, the work goes back to the block you choose, with the command's output
  as its feedback (or the run stops).
- **Then** — tell the notification channels, commit or push with Git, run commands (deploy, start
  the scraper), stop the blocks' engines.

## A run

Describe the task above the canvas and press **Run**. The block at work pulses; the ones that were
sure turn green, the unsure ones amber; the strip below lists the runs, and each block opens its
chat. A **step limit** (20 by default, rounds back included) stops a scheme that would go round for
ever. The Finish card turns green when the run is done, and its checks and commands run as set there.
