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

### Loops

A link back to a block that already worked makes a loop: coder → reviewer → coder. Click its line to say when
the loop stops:

- **at most this many rounds** (empty: as many as the steps allow);
- after some **minutes of work** (the time it waits for you does not count);
- after some **money spent**;
- in a folder with a [security program](SECURITY_PROGRAMS.en.md): when **every finding was reproduced**, or
  after a number of **rounds in a row with nothing new**.

Whichever comes first ends the loop. The work then goes to the next block with what there is, and the run
keeps the reason. The steps of all rounds count towards the scheme's step limit too.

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

Every run that goes on has a strip of its own below the canvas, with the round it is at and its own
**Stop**. When a run waits for you, the strip says what for and opens the card.

## Security programs

A scheme whose folder has a [security program](SECURITY_PROGRAMS.en.md) works under it. The strip above
the canvas names the program.

- **One rate for all.** The blocks, their subagents and every round share the program's rate, so a scheme
  never asks a target faster than one chat would.
- **A part for a block.** Under **Part of the program** a block gets only some of the targets, a narrower
  address inside one of them, or only some of the devices. It never reaches beyond its part, and neither
  do its helpers. A part the program no longer has is marked, and the run does not start with it.
- **One answer for the run.** A card about a command that goes past the proxy offers **Until the scheme
  ends**: the same command with the same targets from the same device does not ask again in this run. A new
  target asks.
- **A target in trouble pauses everything.** When a target answers with errors, the whole scheme waits,
  the strip counts the seconds, then one try goes out. If that fails too, the app asks you. With nobody
  there the scheme waits and your notification channels are told.
- **One finding once.** What two blocks or two rounds find is one finding, with its history by rounds.
- **The journal** can be read by run and by round.

The program's page has three ready schemes to start from: **Chain** (recon, check, report), **Loop** (check
and reproduce until every finding is reproduced), and **WSTG checklist** (the OWASP guide, a section a round).

## The team mode (Settings → Experimental)

A scheme has a second mode for work that a chain does not fit: a **team**. Turn on **Schemes: the team
mode** in Settings → Experimental, then choose **Mode → Advanced: a team** in the scheme's panel.
Simple schemes stay as they are.

### Roles

- The **start block is the leader**. It gets the task, shares the work out, and is the only one that
  can end the run, with its tool `finish_scheme(answer)`. A team has no main block.
- Every other block is a **member**. Its chat is made with the first message to it and lasts the whole
  run: each new message continues the same conversation. A member knows the team's task, and its part
  is what it is asked.

### Links

In a team a link means "these two may write to each other", both ways, with no condition. Its only
setting is **what they talk about** ("checking the site"), which both blocks read. A block writes only
to the blocks it is linked to.

### Messages

A block writes with `ask_block(block, message)` and waits for the answer; while it waits its model is
not called. The block written to gets the message as a turn of its own, and its last message of that
turn comes back as the answer. A block works on one message at a time: a message to a busy block waits
in its queue, behind whatever turn it is in (one the user started in its chat included). To ask several
blocks at once, a block calls `ask_block` for each in the same step: they work at the same time.

A block cannot write to one that is waiting for its own answer (that would be a circle): it is told so
at once, and puts its question at the end of its turn instead; the other answers by writing again.

### Helpers

Under each block are its helpers, which it starts itself with `run_helper(helper, task)`:

| kind | where it lives | the block | model and access |
|---|---|---|---|
| subagent | in the block's own engine | waits for its result | at most what its block has (tools, MCP, permissions) |
| subsession | a chat and an engine of its own, under the block | waits for its answer; `instance` continues the same one | any: its own server from Settings → Other models, tools, MCP, permissions |
| session | a chat of its own in the list | goes on at once; `helper_result` reads it (`wait` waits for it), `stop_helper` stops it | any |

Each helper says **when to call it** (the block reads it), and **how many at once** it may run.

### The end of a run

`finish_scheme` is accepted once nobody else in the team works: no block busy, no message waiting for
an answer, no subsession or session of the run at work (it says who, when it refuses). When
the leader's turn ends, the Finish card's checks run: all pass, and the run is done with the leader's
answer (then the Finish card's steps); one fails, and its output comes to the leader as a new message.

When the whole team is quiet (no chat working, no message waiting) and the leader has not finished, the
leader is reminded once; quiet again, the run **waits for you**, with a notification. Write in any chat
of the team (to the leader, say "finish with what you have") and the run goes on, or press **Stop**. A
Stop you press in the leader's own chat puts the run straight to waiting. With **Run without me**, the
run ends instead of waiting.

### Limits

- **Turn limit** (60 by default): messages to blocks and helper tasks in one run. At the limit, new
  ones are refused and the leader is told to finish with what there is.
- **Cost limit, $** (empty: none): the run stops once its chats cost more, by the prices OpenRouter
  gives; local models cost nothing here.
- A team's chats have no turn limit of their own (Settings → Agent): waiting for another block is no
  work. Their engines stay while the run goes on, with their browsers.

### What a run shows

Each block says whether it works, waits for whom, or has messages queued; a link lights up, with an
arrow, while a message along it is answered. Under each helper are its instances (working, done,
failed, stopped), each opening its chat, and its browser when it opened one. **Stop** and **Stop
thinking** show only on what works now, and stop only that turn and the work started for it. The strip
of runs shows the turns used and what the run cost.

### The model's cache

Each chat of a team keeps the same system prompt and the same tools for the whole run, and every chat,
and every subagent conversation, has an OpenRouter conversation id of its own. Who is busy and who
waits is said only in messages and tool results, so a model server keeps each chat in its cache.
