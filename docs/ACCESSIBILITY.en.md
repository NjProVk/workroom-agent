# Accessibility

What Workroom Agent does for people who see less, tell fewer colours apart, read with difficulty, work from the
keyboard, with a screen reader or with one hand; how it is checked; and what does not work yet.

The aim is WCAG 2.2, level AA. This page is a description, not a certificate: nobody outside the project has audited it.

## Settings → Accessibility

Everything on the page lies over any theme, light or dark, one of your own too. A change is seen at once, **Save** keeps
it, and **Cancel** takes it back.

| Setting | What it does |
|---|---|
| Interface scale, 70–200% | Everything larger or smaller, as a browser's zoom does |
| Text size, 10–24 | Only the letters, wherever there are any |
| Line spacing, 80–200% | Messages, hints, code and the message box |
| Font | The theme's, Atkinson Hyperlegible Next, Andika or OpenDyslexic (see below) |
| High contrast | Black on white, or white on black in the dark look: text at 7:1 at least, every edge drawn. A theme of your own keeps only its fonts |
| Colours for colour blindness | Blue for added, done and chosen, orange for removed and failed |
| No animations | Nothing spins, blinks or slides; a GIF shows its first frame |
| A sound when an answer is needed or ready | Two short sounds, also while the window is open. Which of the two is chosen in **Notifications** |
| Left-handed mode | The sidebar on the right; the project panel, the crosses of the tabs and the second chat on the left; menus open to the left of the pointer. Each can be chosen by itself |
| Keys for one hand | Second keys for the main actions, under the left or the right hand (see below) |

Asked for by the system, high contrast and no animations are on without the switch. The contrast themes of Windows
(forced colours) are followed too: the system then paints the window itself.

### The three fonts

They come with the app under the SIL Open Font License and are read from the disk only once chosen. Atkinson Hyperlegible
Next, of the Braille Institute, keeps similar letters apart for people with low vision. Andika, of SIL, is drawn for people
who are learning to read. OpenDyslexic has letters with heavier bottoms, which some people with dyslexia find easier. None of
them writes every language, and the page says so beside the choice.

| | Atkinson Hyperlegible Next | Andika | OpenDyslexic |
|---|---|---|---|
| English, German, French, Spanish, Portuguese, Polish | yes | yes | yes |
| Vietnamese | some letters are missing | yes | yes |
| Russian, Ukrainian | no | yes | yes, but unevenly: some letters are thinner and smaller than others |
| Arabic, Bengali, Chinese, Hindi, Korean, Urdu | no | no | no |

Where a font has no letters of a language, its words are drawn in the usual font. Code always keeps its own.

## The keyboard

`Tab` goes through a window and never leaves it while it is open; the window gives the focus back to the button that opened
it. What has the focus has an outline.

| Where | Keys |
|---|---|
| A menu | `↑` `↓` `Home` `End`, or the first letters of an item; `Esc` closes it and gives the focus back; `Tab` leaves it. `Shift+F10` opens the menu of a chat, a tab, a file or a message |
| A row of tabs | One stop for `Tab`; `←` `→` `Home` `End` go along it; `Delete` closes the tab above the chat that has the focus |
| The pages of Settings | `↑` `↓`, and `Enter` opens the page |
| The chats of the sidebar, what a search has found | `↑` `↓` `Home` `End`, `Enter` opens |
| The tools of a hook or of a rule | `↓` from the search, `↑` `↓` `Home` `End`; `Esc` puts the list away |
| A form in Settings | `Esc` closes it and goes back to the button that opened it |
| The turn timeline, simple | `↑` `↓` go along the steps, `Enter` opens one, `Esc` goes back to it, `+` `-` nearer and further |
| The turn timeline, detailed | `←` `→` the steps, `↑` `↓` another agent, `+` `-` `0` nearer, further and the whole turn |
| The command palette, the commands of the message box | `↑` `↓` while you type, `Enter` runs |
| The edges of the panels | `←` `→`, and `Home` `End` for the project panel; `↑` `↓` for the shade under the chats |

`F1` lists the keys of the app; **Settings → Keyboard shortcuts** changes them and gives keys of your own to any command,
setting, chat or text.

**Keys for one hand** are added to these, and what you set yourself always comes first:

| Action | Left hand | Right hand |
|---|---|---|
| New chat, search, command palette, settings | `Alt+1`, `Alt+2`, `Alt+3`, `Alt+4` | the usual keys |
| Send, stop | `Alt+S`, `Alt+X` | the usual keys |
| Previous and next message | `Alt+T`, `Alt+G` | `Ctrl+↑`, `Ctrl+↓` |
| Previous and next tab | the usual keys | `Ctrl+PageUp`, `Ctrl+PageDown` |
| Sidebar, project panel, console, list of keys | the usual keys | `Ctrl+I`, `Ctrl+O`, `Ctrl+J`, `Ctrl+L` |

## What a screen reader is told

- Windows, menus, rows of tabs, lists, switches and sliders have the roles and states of the WAI-ARIA patterns, and names in
  the language of the interface.
- A hidden line says when the agent works, needs an answer, is done, was stopped or failed. Each once, never word by word.
- What a check came to (a server, a proxy, a hook, a search for secrets) is said once, when it is there.
- The turn timeline says each step in words: what it was, how long and when. A turn that runs does not count its seconds aloud.
- Buttons that are called the same (“Remove”, “Edit”) also say what they belong to: the file, the server, the secret.
- A state is never told by colour alone: there is a sign, a shape or a word beside it.

## Right to left

In Arabic and Urdu the whole window is turned round: the sidebar stands on the right, the project panel on the left, arrows and
sliders go the other way, time runs from right to left on a chart, and `←` `→` move along a row of tabs as it is seen. Dialogs,
the first-run setup, extension blocks, an exported chat, the page for the phone and the tray's menu follow. The left-handed mode
works in it too, and puts the sidebar on the left.

- **Not turned:** code, the console, diffs, paths, addresses, commands, keys, numbers with a sign, clocks and ticks, and the
  canvas of a scheme, where the blocks lie as you put them.
- **A message goes by its own letters** in any language of the interface: each paragraph, list, table and quote of it. A line is
  read from right to left when a third of its letters outside code are Arabic, Urdu, Hebrew or alike, so one that begins with
  “GitHub” is still an Arabic line.
- A long name (a chat, a file, a model) is cut at its end, whichever way it is written.

**Not checked by a reader of either language.** It was measured box by box against the same page read from left to right, and
looked at on pictures. If you read Arabic or Urdu, an issue about anything that looks odd to you is most welcome.

## How it is checked

By the tests of the repository, on every change:

- [axe-core](https://github.com/dequelabs/axe-core) over the main screens, in the light and the dark look, with the rules of
  WCAG 2.2 A and AA. What is known and left stands in `tests/axe_known.json` with its reason; anything new fails.
- The same screens for what axe does not look at: the edges of fields (3:1), what an empty field asks for (4.5:1), choices
  told by their look alone, tabs without a panel, buttons that sound the same.
- The colours of every theme that comes with the app, worked out from their values: text at 4.5:1. High contrast at 7:1, by
  the values and by axe's stricter rule on the screens.
- The colours for colour blindness, simulated for eyes without red, green or blue cones (Machado and others, 2009). For an
  eye without green cones the usual green and red are 13–16 apart (CIE76, where 25 is clearly another colour); the blue and
  orange are 100 or more, and in high contrast 68 or more.
- The letters of the three fonts, read from the font files against the words of all 15 languages.
- That no style names the left or the right side where it means the start or the end of a line (`tests/test_mirror.py`; each
  exception stands there with its reason), and that the page read from right to left keeps code, paths and numbers in order.
- The main things done from the keyboard alone: a new chat, a message, a card, a tab, Settings.

By eye, on pictures of the screens: both looks, a wide and a small window, letters up to 24, line spacing up to 150%, no
colour at all.

**Not checked:** a real screen reader. Everything above was looked at in the browser's accessibility tree; nobody has listened
to it in Narrator, NVDA, JAWS, VoiceOver or Orca yet. If you use one, an issue with what you heard is worth more than any test.

## What does not work yet

- The canvas of a scheme (moving blocks, drawing links) and the order of the task queue and of the tabs need a mouse. What a
  block does is set in the form beside the canvas, which works from the keyboard.
- The three fonts do not reach extension blocks and the agent's drawings: they live in frames of their own, which load nothing.
  Colours, text size and stillness do.
- Every chat in the sidebar is a stop for `Tab`. With many of them `Ctrl+K` is the shorter way.
- The page for the phone follows the phone's own light or dark look, not these settings.

## For whoever adds a screen

- Take the colours from the variables (`--ink`, `--muted`, `--field-line`, `--green`, `--danger`…) and high contrast and the
  colours for colour blindness come by themselves. Give letters `calc(Npx * var(--text-scale, 1))` and lines
  `calc(N * var(--line-scale, 1))`.
- Say what a part is by its role: `role="tablist"` with `role="tab"`, `role="radiogroup"` with `role="radio"`, a popover made of
  `.menu-item`. The keys come from `sim_gui/frontend/roles.js`. `data-keys="manual"` keeps the arrows from pressing what they
  reach.
- A page that draws itself anew keeps the focus on the same button. Where that button goes away, say where to: `data-then` on a
  form (what opened it), `data-last` on a list (what adds to it). What happens by itself is said by `Access.say(…)`.
- What is chosen needs `aria-pressed`, `aria-selected` or `aria-current`, not only a class.
- Left and right are `start` and `end` in the styles (`margin-inline-start`, `inset-inline-end`), so the left-handed mode and
  Arabic work; a test refuses the others. A shift, a shadow or a gradient has no such words: multiply it by `var(--way)`.
- A name, or words that are not the interface's own, goes into the list of names in `styles.css` (look for `plaintext`). A
  `dir` on the element itself would move its margins to the other side.
- A script that writes a line of text uses `Way` (`sim_gui/frontend/way.js`): `Way.along(a, b)` for “a → b”, `Way.ltr("+42")`
  for numbers with a sign or a slash, `Way.apart(name)` for a name inside a line. What `t()` fills in is set apart by itself.
- Add the screen to `tests/test_axe.py`.
