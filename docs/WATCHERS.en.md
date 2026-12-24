# Workroom Agent: watchers

A watcher looks at one thing again and again and speaks only when what you asked for happens: a price
falls below a border, a feed has a new entry, a file comes into a folder, a server stops answering.
Plain code does the looking and the comparing, around the clock and for free while the app is open. A
model is asked only where you want one: "does this matter to me?", or a task for an agent.

The page opens from the sidebar. **Settings → Schedule** has a switch for them, on as it comes.

## Setting one up

**On the page**: *New*, then three steps.

1. **Watch.** What to look at. *Check* shows what the watcher sees this very moment, before anything
   is saved. An address of your own network works once you type it here yourself. That holds for what stands
   there now: a public name that is pointed into your network later is refused, and the journal says so.
2. **Tell me when.** One condition or several, any of them or all at once.
3. **Then do.** Steps, one after another; their order can be changed.

**In your own words**, at the top of the same window: "Tell me when tickets to Lisbon cost less than €120".
*Give it to the agent* begins a chat with it, and the rest goes as below.

**In a chat** (one begun after the switch was turned on): "Watch the AI news and write to me about new
models". The agent looks for the source and reads it first. When nothing comes, the app sets nothing up
and the agent tells you why; the app holds to that, not the model. In "Ask" a card shows what it will
watch, what is there now, when it tells and what it does, with the whole of a task. A change shows what was
and what will be. A command, or a tool of an MCP server, is asked about in full access too, since it goes on
after that access is over, and before each run it is held to your rules and locks as they are that day. The
watcher then stands as a card under the answer.

| Source | What it gives |
|---|---|
| Page | The words of a page, or of one place on it: by the words beside it ("Price") or by a CSS path. A page that scripts draw needs *Reading sites through a hidden Chrome* (Settings → Deep research). |
| News feed | New entries of RSS or Atom. The site's own address will do: its feed is found. |
| Value from JSON | One value by its path, `data.rows[0].price`. Without a path *Check* lists what there is. |
| Folder | New and changed files, by a mask (`*.pdf; *.docx`). A file is news once it is whole. |
| Whether it answers | A site, or a name with a port (`server:22`). |
| Command | What a shell line prints, in up to a minute (PowerShell on Windows, bash elsewhere, as the agent's own commands). An exit code other than zero is a failure. |
| MCP tool | What a tool of your own MCP server says. Choose one that only reads. |
| Your own | A Python file, see below. |

## What counts as an event

The first look is where a watcher starts from, never news. Then:

- a condition is told **once**, and again only after it has stopped holding. A number has to go back
  past its border by half a percent, so a price shivering around it is one message;
- "falls by 5%" counts from the highest value since the last message, "rises" from the lowest, "changes"
  from the last message;
- "does not answer 3 times in a row" is told at the third silence, "answers again" after such a silence;
- "let a model decide" sends the model only what changed and your words. When it gives no answer, you
  are told anyway.

## How it behaves

- Two looks at a time at the most, on background threads. A page, a feed or JSON is read every 5 minutes
  at the most often, "whether it answers" and a command every minute. A folder is looked at
  every minute, together with the folders inside every 5 minutes.
- A site that asks to come less often (429, `Retry-After`) is listened to: the pause doubles each time.
- Three failures in a row put the mark *needs a look* on it, with one message, not a stream of them.
- While the computer sleeps or the app is closed nobody looks. The journal says from when to when, each
  watcher then looks once, and what was missed is not made up.
- In quiet hours messages wait and come as one afterwards. The agent's work does not wait.
- A day has limits: 10 messages, and 3 starts of a model's work (tasks, schemes, actions and the question
  whether it matters, together), unless you choose others. The journal and one message say when it is reached.
- Everything goes out by the proxy you chose: pages, ports, posts and MCP servers by the one for HTTP tools,
  commands by the one for commands.
- A model named in a watcher goes with the connection it was chosen with, whichever you use meanwhile. When that
  connection is deleted, the model is not started, nothing goes to another one, and you are told once.
- Closing the app does not wait for a slow site. When `watchers.json` is damaged, the copy beside it is used, the
  damaged file is kept under another name, and the page says so.
- Under a message in Telegram or in another channel that can answer there are two buttons, *Check now* and
  *Pause*. They work for twelve hours, under the newest message of each watcher.

## What it may and may not do

What comes from a source is somebody else's text. An agent gets it between marks that say so, and it
never chooses a step: a watcher does what you wrote, by itself it only tells. The agent works in a chat
of its own with no more rights than the app's permission mode gives any chat, and asks unless you chose
otherwise. A folder closed in **Settings → Locks** is not looked into, and from a closed project nothing
goes out. A key in an address is kept as other keys are and shown as `***`. A settings file carries
watchers without their keys; they arrive paused, and those with a command or an MCP tool stay behind.

## A source of your own

Put a `.py` file into the `watch_sources` folder in the app's data folder and open the form again: the
source stands beside the others, with a form drawn from its `fields` (the same as those of a
[notification channel](CHANNELS.en.md)).

```python
from sim_gui.services.watch_sources import Field, Reading, Source, Trouble


class Tank(Source):
    kind = "tank"                      # unique: lowercase letters, digits, - and _
    title = "Water tank"
    description = "How much is left in the tank."
    fields = [Field("port", "Serial port", required=True, placeholder="COM3")]

    def read(self) -> Reading:
        litres = ask_the_sensor(self.value("port"))
        if litres is None:
            raise Trouble("ownFailed", "the sensor is silent")
        return Reading(text=f"{litres} l", number=litres)
```

`read()` runs on a background thread and looks once. It returns a `Reading`:

| | |
|---|---|
| `text` | The words to compare, for "anything changes" and for words that appear or go. |
| `number` | The number, for borders and percents. |
| `items` | Instead of a value: entries that come one by one, newest first, each `{"id", "title", "link", "text"}`. An `id` not seen before is a new entry. |
| `up` | Whether something answered, for "stops answering" and "answers again". |
| `title` | A name for the form. |

It raises `Trouble(code, detail)` when it cannot look; any other error is told as the source's own. On
`self`: `value(name)`, `context.data` (the data folder), `context.proxy` (the proxy chosen for HTTP
tools, or `""`). The file is your code and runs with your rights, like a channel of your own.

## Where it is kept

`watchers.json` in the data folder holds the watchers; `watchers/<id>.json` what each has seen, with its
journal of up to 300 lines.
