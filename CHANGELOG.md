# Changelog

All notable changes to Workroom Agent are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- **An edit could take a piece of the file with it.** A model often quotes the text to replace with a line break too many, small models
  most of all. The edit was made, the letters that stood after it in the file went too, and the agent was told that all is well. An edit
  changes what it names and nothing else now. Where the place is not certain it is refused, and the agent is told why.
- **A patch wrote back the lines it only quotes.** A neighbouring line that the model remembered wrong took the place of the real one, an
  empty line at the end of the patch wiped out the next line of the file, and a patch with another indentation left the file with that one.
  Only the lines marked + and - change the file now, indented as the file is. A patch with no neighbouring lines lands after the line it
  names, not before it, a new file gets no empty line at its end, and a file named twice in one patch gets both changes.
- The dot beside “The model does not answer” on the start page was green, as if it did. It is grey now, like the one in the corner, which
  keeps its shape and stands at the first line where the words take two.
- `workroom-agent --version` and `workroom-app --version` tell the version. On Windows they said nothing, elsewhere that they do not know
  the word.
- When a tool returned a picture (a screenshot of the desktop, an image the agent looked at, an MCP server of your own), the context
  counter jumped to hundreds of thousands of tokens: the bytes of the picture were counted as letters until the model's server sent its
  own number, and after Stop the false one stayed. A picture counts as a picture now, in the chat and in the tab of a subagent.
- In the Orchestrator mode such a picture came into the chat as its bytes, hundreds of thousands of letters among the thoughts, and
  whatever else the tools returned stood there a second time. The picture is shown in its step now, and the thoughts are the model's own.
- The agent is told of what its tools returned before (“Journal of past turns”, “Pass on previous tool results”, “Look up past
  results”), and with the words of a result it was given the bytes of its picture: up to 40,000 letters that say nothing. The picture
  is only named there now. “Left the context after the last turn” counted the same letters, 278K tokens for a picture of 300 KB.
- The plain console (`--cli`) names a picture from a tool instead of printing its letters.
- An MCP server of your own that answered with a file (a PDF, a table, an archive), a sound, an SVG drawing or a link to a file broke the
  answer: the model's server refused the request, or was sent the bytes as tens of thousands of letters. After Stop at that moment every
  later message of the chat failed. The file is kept with the chat now, and the agent is told its name and place; a link is told in
  words. A chat that stopped working because of it goes on.

## [0.14.1] - 2026-12-31

A release of fixes: the model's server finds again what it has read already, so an answer comes sooner and costs less.

### Fixed

- **With Devices switched on, a chat was read anew from its beginning**, and once more a step later, when its engine started again (the
  app was reopened, a setting changed) after a chat in another folder. Until the devices' server was up, the list of tools named the
  folder of that other chat. It names the right one from the first request.
- **A second question from the screen into the same chat** cost as much as the whole chat, once it had been opened in the window. It goes
  on with the same few tools now, and answers sooner; writing in the chat itself gives it all the others.
- “cache 0 · anew 30K” beside an answer: the first number was of its first request alone, the second of all of them. Both are of the
  whole answer now, and the first request stands in the tooltip.
- An MCP server of your own that tells the model the folder of the project was taken for one whose tools had been swapped, in every
  other project: its description was held back, with a warning.
- `uvx workroom-cli` and `uvx workroom-app` said that there is no such command. They open the chats in the terminal and the window.

## [0.14.0] - 2026-12-31

One line installs the app on any system, and on a Mac it runs as it should. The main things:

- **Installed with one line** in a terminal on Windows, macOS or Linux; also from PyPI, as a `.deb`, or in a container.
- **On a Mac** voice input gets its microphone, and with Apple silicon the app runs natively: every version before went through
  Rosetta.
- **The files of a project** have a tab of their own above the chat.
- **Pictures, sounds, clips, tables and NumPy arrays** are shown for what they are, in the changes and in the files.
- **“Answer again” asks first**, so that a chance press sends nothing.
- **The console of a new chat** answers before the first message.

### Added

#### Installing

- **New ways to install, each of them one line in a terminal:**
  - on Windows, macOS and Linux a script takes the newest file for your system, checks it against the sums of the release and
    installs it for your user. The same line brings a newer version later, and waits until an open app is closed;
  - with Python 3.11 or newer, `uv tool install workroom` (or pipx, or pip). It gives two commands: `workroom` for the terminal
    and `workroom-agent` for the window. What the app's own servers run on is downloaded at the first start, with its progress
    and any trouble shown in Settings → MCP;
  - a `.deb` for Debian 12, Ubuntu 22.04 and later, with its place in the menu and the libraries it needs;
  - a container, where the agent has the folder you give it and nothing else of your computer. The chats open in the terminal,
    or with `serve` the whole window in your browser, for Intel and ARM.
- A copy that was installed by a command is told of a newer version with that very command, ready to copy.
- On Linux too Settings → About puts the app into the applications menu.

#### Files

- **The files of a project in a tab above the chat**: its folders on the left, the open file beside them at full width. A file
  is found by a part of its name, the arrow keys walk the folders, and what the chat has made or changed is marked. The frame
  button in the “Files” panel opens it; with “Open files in a tab” in Settings → Appearance a file named in an answer opens
  there too. The files are there before the first message as well.
- **A file is shown for what it is**, in the changes of a chat, of Git and of a turn and in the files of the project: a picture, a
  GIF, a sound or a clip is there itself, and a changed one stands beside what it was. A `.csv` or `.tsv` is a table, its changed
  cells marked, with its text one press away; an `.svg` too has both. Of a NumPy array the shape and type are told, and one that
  is a picture is drawn. They used to be “Binary or oversized file, +0 lines”.

#### In the chat

- “Answer again” asks first, so that a chance press sends no request. The window says which model will answer and whether the
  answer there is stays; “Don't ask again” in it, or Settings → Appearance, switches the question off.

### Changed

- Less to download for a Mac, whose build has only what its own processor runs, and as the Linux archive, now a `.tar.xz`: each is
  a quarter smaller.
- **The first start after installing or updating a ready build is several times quicker.** On Windows Python compiled all the
  packages anew after each of them, and in the AppImage its own library at every start. All of it comes compiled now, which makes
  these two some 30 MB larger.

### Fixed

#### On a Mac

- **With Apple silicon the app ran through Rosetta, as one made for Intel**, and so did its browser and whatever the agent started.
  A Mac without Rosetta may have asked to install it first, and on macOS 26 the window did not come up at all when we tried it.
  All of it now runs natively.
- **Voice input got no microphone** when the app was opened from Launchpad, Finder or the Dock: macOS was not told why the app needs
  it, and refused without a word. It asks you now, in your language. For the same reason a program of the agent's that asked for
  the microphone, the camera or Bluetooth was ended there.
- An app that stands in the `Applications` folder of one user spoiled itself when it was asked for a shortcut. The installed app
  is found by Launchpad as it is, and does not offer one any more.
- The README said macOS 11, and the app needs 13: a Mac that is older says so itself now. On 13 the document base works too.

#### On Linux

- Without the fonts for them (WSL, a server, a minimal installation) Hindi, Bengali, Korean and Chinese were empty boxes, in the
  list of languages on the first screen and everywhere once chosen; so were some letters of Urdu, the emoji of an answer and signs
  such as ✓ and ⚠. The app now has these letters with it and uses them only where the system has none.
- A missing library is named with the command for that very system: Fedora, Arch and openSUSE as well as Debian and Ubuntu. So is a
  font: a bare Arch or openSUSE has none, and the app's own window opened there without a single letter.
- `workroom-agent --quit` ends an app that a terminal has started also where no window can open.

#### Files and changes

- A press on a picture in the list of files answered in red and in English: “Binary file: open it in its associated application”.
  A text larger than 500 KB shows its beginning now, and a log in UTF-16, as PowerShell writes them, is text.
- A file of the project that is no text can be attached: a picture goes as one, any other by its path for the agent to open. The
  whole message used to be refused.
- The changes in Git of a project that is a folder of a repository: the files were listed, and each one opened empty. New files
  tell how many lines they have, and files with letters other than Latin in their names are counted too.
- A change of tens of thousands of lines opens at once: it is drawn piece by piece. A very long one in Git ended in the middle of
  a line without a word; it goes much further now, and says how much of it is shown.
- A folder with more than 500 files says how many more there are, and `10.jpg` comes after `2.jpg`.
- In Arabic the size of a file had its unit before the number, as if one read “MB 1.5”.

#### The console, voice and schemes

- **The console of a new chat answers before the first message.** Only the first new chat's did: in every next one the
  commands ran and nothing was seen of them, for what they said went to the console of the chat before. A chat without a project
  has its console in the temporary folder it will work in, not in your home folder, so the agent finds what your commands
  have made; and a first message taken back leaves the console as it was, to go with the corrected one.
- Voice input works in the app's own window too, which opens where there is neither Chrome nor Edge.
- With one of the fonts for easier reading the words on the lines of a scheme could lie over its blocks.
- The first screen in a terminal began with “Nothing found. Try another word” for the moment until the servers were known.
- On macOS and Linux, taking the command `workroom` away from one copy of the app took it from another copy as well.

## [0.13.0] - 2026-12-30

Fewer questions, less waiting, and a say in who reads your requests. The main things:

- **Fewer questions**: allow a kind of command until the end of the chat, or for good in this project, right on the card.
- **Code in a message** stands in a block of its own with numbered lines, and a list goes on by itself.
- **OpenRouter**: a shield says what each company does with your requests, and you can have only those asked that keep nothing.
- **A message waits for your model server**, which you can start from the chat.
- **The chats that wait for you** stand above the list, and `F8` goes to the next one.
- **The computer** stays awake while an agent works, and can go to sleep or turn off when everything is done.

### Added

#### Questions and permissions

- **Fewer questions, by your word.** The card of a command has a button of its own for this kind of command until the end of
  the chat (`npm run build *`), and “Always…” allows it for good: in this project, in any project, or every command that only
  looks (`git diff`, `ls`, `cat`), inside the project. For an edit it allows this file or its folder. What takes away, sends out
  or runs whatever it is given is never offered there. What a chat runs without asking stands in the menu of permissions, and
  what was allowed for good in Settings → Permissions; a press takes it back.
- `Ctrl+Enter` allows on a card and `Ctrl+Backspace` denies, while nothing is written in the message. Telegram and the other
  messengers have the third answer, “Always in this project”, and the console has all of it by digits.
- **The chats that wait for you** stand above the list of chats, the longest waiting first, with what each of them wants. `F8`
  goes to the next one, and their number is in the title of the window.

#### Writing a message

- **Code in a message stands in a block of its own.** ` ``` ` at the start of a line and a space, or a new line, opens it: its
  language, numbered lines, ten of them until you open it wide, `Tab` to move code in and out. `Esc`, closing ` ``` ` or
  `Backspace` twice on the empty last line leads back to the words, and the undo goes through all of it. The model gets ordinary
  Markdown, a sent message shows the same blocks with a button to copy, and pasted code is offered one. Whoever wants ` ``` ` as
  words has them back with one `Backspace`, or switches the blocks off (Settings → Appearance).
- **A list goes on by itself.** `Shift+Enter` after “1. milk” begins the next line with “2. ”, after “- milk” with “- ”; in the
  middle of a list the numbers below move on. A new line in an empty item ends the list, one Backspace takes the number away.
  In the window and in the console, in the digits of your language.

#### Models and servers

- **What a company on OpenRouter does with your requests.** A shield beside each name in the table (Settings → Connection): it
  keeps nothing, keeps requests only against abuse, keeps them, keeps them and learns from them, or nobody confirms that it keeps
  nothing. Point at it to see how long, whether the company checks the content, and its own rules. “Only those who keep nothing”
  goes with every request of the connection (`zdr`), whichever part of the app asks: OpenRouter then sends it to nobody else, and
  a refusal says when no company is left.
  Your other models have this choice of their own, and are named here while they still ask any company. Discounts of the moment
  stand in the table too.
- **A message waits for its model server.** When nobody answers at the address of your own server, the message is kept and leaves
  as soon as the model is there. A server from Settings → Model servers starts from the card in the chat, or by itself from then
  on, which is switched off where the server is. An answer the server fell away from goes on. A key that is not accepted and a
  model that is not there are said at once, without retries. The dot under the chats says when the model does not answer.
  The card over the screen, where you ask about a selected piece, says it too and starts the server.

#### The computer and the files

- **The computer does not fall asleep while an agent works** (Settings → General), and it can go to sleep or turn off when
  everything is done: once, from the queue or the tray, with a minute to cancel it.
- **Whose the changes are.** “Files changed” counts what this chat has changed. What another chat, you or another program changed
  in the same folder stands apart in the list, with the name of the chat.

### Changed

- A saved chat names the project's folder and not the whole path to it.
- “Copy” on the card with the answer about a piece of the screen says that it has copied, and “Stop the tool” and the like
  show at once that they were pressed.
- A chat on a branch of its own begins about four times sooner in a large Git project (6 s instead of 22 s with 5000 files), and
  changes are counted in all files of a repository, not only in the first 6000.

### Fixed

- In a window `Tab` comes to a list, a heading or a part that scrolls when it is the last there; it turned back to the first
  button before. It no longer leaves the palette of commands for the page behind it, and the sheet of keys (`F1`) can be
  scrolled from the keyboard.
- The plain console (`--cli`) keeps the beginning of an answer also when the terminal is closed at the very moment the answer
  is being drawn (Linux and macOS).
- Watchers, shown actions, lessons and the memory ask OpenRouter's companies as chosen in Settings; they asked any of them before.
- A `provider` object among your own request parameters goes over the choice of companies word by word, not over all of it.
- A button in a card of an error or a notice (“Open the connection”, “Set up”) stands apart from the words, under a long text too.

## [0.12.0] - 2026-12-29

The app comes to your terminal: `workroom` opens the chats of the window in any folder, over SSH too. And one request can
be switched off, or said anew, without losing what came after it. The main things:

- **In your terminal**: the same chats, models, rules and locks as in the window, one task for a script, and the window
  itself in your browser from a server.
- **An eye on every request**: close it, and only the lines of that request leave your files.
- **Keys of your own** for anything the app does.
- **Your files**: what a command of the agent destroys can be brought back, `.env` too, and the agent no longer writes
  over what you changed meanwhile.
- **A press does what you meant**: buttons do not move under the pointer, and nothing is allowed that could not be read
  first.
- **Webhooks, schemes and teams** never commit or push your own work, stop where they should, and wait for their
  subagents.
- **Speed**: with locks on, the agent's browser opens a page as fast as the site does, and the first command in a large
  project starts four times sooner.

### Added

#### In a terminal

- `workroom` opens the app in the terminal you are in, in the folder you are in. The chats, models, rules, locks and MCP
  servers are those of the window, which can stay open beside it: what is written in one is there in the other. Nothing is
  set up a second time, and no window opens.
- With nothing set up yet it asks one thing, which model to work with. Servers on this computer are found by themselves, a
  provider in the cloud takes a key, and the model answers one short question before anything begins.
- It works over SSH as it does at home. When the line breaks in the middle of a task, the agent goes on, and `workroom
  continue` takes the chat up where it is now.
- Only a digit answers the agent's question there. The card shows the whole change or the whole command, Enter allows
  nothing, and what you were typing when the question came stays in the message.
- `workroom chats` lists all chats with what goes on in each. One that waits for you is answered right in the list, and a word
  is looked for in the names and in what was said.
- `/` opens the commands there, in your language and in English: the model, the permissions, the changes and how to take them
  back, the memory, the locks, the queue and the rest. A few words find a command by what it does, or any setting of the app.
- `workroom run "..."` does one task for a script: the answer goes to stdout and the work to stderr, `--allow` names what
  it may do without asking, `--timeout` and `--json` do what they say, and the exit code tells how it ended.
- `workroom serve` keeps the app running on a server without a screen, its webhooks and schedule too, and shows the whole
  window in your own browser: over your SSH alone, by a code that works once.
- `workroom check` goes through the app, the model, the key, the folder, the network and the command itself, and says in
  words what is wrong and what to do.
- `workroom --plain` writes line by line and draws nothing over: for a screen reader, or a terminal that can do no more.
- The console speaks the app's language, all fifteen of them. Arabic and Urdu are told in English where the terminal cannot
  write from right to left, and `WORKROOM_LANGUAGE` gives one terminal a language of its own.
- The command `workroom` comes with every copy of the app. The Windows installer puts it on your PATH (a tick on its
  page), `setup.bat`, `./setup.sh` and `./install-desktop-entry.sh` add it to your terminals too, and Settings → About
  adds it to any other copy and takes it away again.
- The app in the terminal alone, for a server or a small machine: `./setup.sh --console` (`setup.bat --console`) takes
  about 750 MB instead of 1.6 GB, without the window and without the libraries of a desktop. Where Qt has no packages, on
  an older Linux or on ARM, `./setup.sh` installs the plain console, which does without it.

#### One request at a time

- A request can be switched off by itself. Under an answer that changed files stands a card with an eye: it takes the
  lines of that request out of your files and brings them back, while everything you asked for since stays. No model and
  no Git are needed, Ctrl+Z takes the press back, and what you changed yourself in an editor stays.
- When later requests are built on it, the app says which and why, and you choose: the agent takes out only this one in
  one turn, all of them are switched off together, or everything stays. The answer can be kept for good.
- An old request can be reworded: the agent changes only what that request made, and nothing after it is lost. The message
  goes to the end of the chat, so the cache of the model server stays. Arrows on the card lead between the earlier words
  and the new.
- If the agent touches lines of other requests on the way, the card shows them, and you can give them back without a
  model.

#### Chats and keys

- Keyboard shortcuts of your own, at the top of Settings → Keyboard shortcuts. A key does what any line of the command
  palette does, opens a setting or turns it on and off, opens a chat, a folder, a link, a scheme or an action, runs a
  scheduled task, or puts a text of yours into the message box. A key that is taken says by what and offers free ones
  nearby. The command palette gives a key to the line you are on, and F1 lists yours first.
- Two new commands for them: "Previous chat" goes there and back between two chats, and "The chat that waits for you" goes
  first to one that asks for your permission, then to one with a new answer.
- The list of chats says how many subagents of each chat are working now, in words under its title ("shop · 3 subagents"),
  and the chat's circle turns until the last one is done. A chat whose main agent had answered while its subagents went on
  looked asleep. A collapsed workspace says what goes on in it: an agent works, a chat waits for an answer, a new answer
  has come.
- A change of a file is easier to read. Where a part of it stands is said in words, "Lines 3–9" or "New file", in a band
  apart from the code, and not as `@@ -3,6 +3,7 @@`: in the card that asks, the changes of a chat, the files of a turn,
  the review by parts and on the phone. `=>` and `!=` are no longer drawn there as one sign.

#### The plain console

- The engine's own console in a script: `--single "message"` ends by itself, and its exit code says whether the message
  was answered. `--model NAME` picks the model of one run.

### Changed

#### The window

- A press lands on what you aimed at, or on nothing. When another button comes under a pointer that rests (a row is gone,
  a page has changed), it takes no press for its first second, and a question in a chat or on the phone takes no answer
  before it can be read. "Next" ten times in a row and a switch pressed twice work as before. A double click could allow a
  command of another chat that nobody had read, delete a second row, switch another device off, or let webhooks in.
- Ctrl+Enter sends a message too, whichever key you chose for sending, and so does the Enter of the number keys: in the
  message box, to a subagent and in the chat beside. In a form or a small window with a text of several lines it presses
  the main button.
- While the agent works, the button that stops it is always there, beside the one that sends, and says what it does and by
  which key: "Stop · Ctrl+P". With a word in the message box there was nothing to stop the agent with. Enter in an empty
  box no longer stops it.
- Nothing runs away from the pointer. What you open in a chat grows down from the line you pressed; the list of chats
  keeps its order while the mouse moves over it; choosing chats, a switch in Settings, "+" and "−" of the interface's
  scale, a device, a proxy, and the words you take in a lesson leave everything else where it was.
- What is typed in a window is thrown away only at your word, whether you press Esc, the cross or beside it: a chat's name
  and description, a new workspace, a task of the queue, a project's check, the task of a scheme's run, a page for the
  library, a key in the first setup, a pasted theme.
- Enter in a one-line field saves in a small window and finishes a form of Settings. The keyboard keeps its place when a
  list or a card is drawn anew: Enter on the eye under an answer works every time, and after an answered question you type
  into the message box.
- A question asked by a second press (undo a turn, remove a skill, close the agent's browser) stands on the button in
  words. Deleting or overwriting a settings profile, and taking off a lock, ask in a window.
- Messages of the app cover no buttons: in a window that fills the screen they stand in the free middle of its head. What
  is wrong with a theme, a lock, a secret or a device's label is said under the field.
- The palette, the search of Settings and the list for a key of your own find things by what people call them, in all 15
  languages: "dark" finds the theme, "updates" the About page, "hotkeys" the shortcuts, "API key" the connection.
- Fields for a time, a date and a number are written the way of the app's language (23:05 and 27.12.2026 in a Ukrainian
  window), not the browser's.
- On the phone "Changes" and "Stop" keep their places, and the page of changes shows the files of the last turn first:
  those that "Revert this turn" puts back.

#### Chats, projects and models

- The folder button of an open chat says "New chat in another folder", and what stands in the message box goes along into
  the new chat. The chat and the text used to be gone.
- When a project's folder was renamed or moved, its chats say so at the top, with a button to show where it is now. They
  go on there together with the project's locks, memory, library, queue, schedules, webhooks, schemes, checks and
  programs, and the agent hears of the new place. Such chats could only be read. The app recognizes a renamed folder by
  itself: the button names the new place, and a chat started there brings the project along, so what a lock closed stays
  closed under the new name.
- A chat on a branch of its own that is deleted for good takes its working copy of the project along, and the branch too
  unless some of its work is nowhere else. Work that was never merged is named first, and you choose whether it stays in
  Git; so are files that Git does not see. Every such chat left its copy on the disk for ever.
- A damaged database of chats no longer keeps the app from opening: what can be read of it goes on, the rest comes from
  the last daily copy, the damaged file is put aside, and the app says how much was saved. The agent's memory and your
  studies have daily copies now too.
- The project library follows its files: one that changed is read again before the agent searches in it. The agent went on
  answering from the old text. A document whose file a lock has closed since is given to no model the lock keeps out, a
  fallback model or a subagent on another server among them, and its words go to no such server for the search by meaning.
- When the model's server refuses (a wrong key, no money left, an unknown model, a wrong address, a web page instead of a
  model), the chat says which in your language, with a button to the connection, after one request instead of nine.
- When the app behind the window is gone, a bar over the window says so and what to do, and a message sent then comes back
  into its box at once. If only the connection was cut, the window finds the app again by itself.
- "Use for chats" of a model server that does not run asks whether to start it, and says when the chats work with it. A
  server left to work when the app closes is known at the next start, with its "Stop".
- A chat put in the archive says so, with "Bring back" beside it, and an archived chat that is open says it at the top.

#### The plain console

- The plain console (`--cli`) says at the start which folder it works in, and when nothing is set up yet or the model's
  server does not answer, what to write and in which file. `/set-project` moves the console it is typed in and no other.
- Ctrl+C there stops the answer and no longer closes the program; in the message line it clears what is typed, and a
  second one leaves. What you wrote while the agent worked stays in the message line, and an answer cut off by the end of
  the program stays in the saved conversation. On leaving, it asks about a command the agent left running in the
  background, which used to go on unseen.
- It and its `--help` speak the 15 languages of the app throughout.
- The MCP servers that come with the app connect to it by their name alone: `{"network": {}}`.

### Fixed

#### Your files and Git

- "Delete its branch" in a chat's menu no longer empties a folder of your project. When `node_modules` or another folder
  had been linked into the chat's working copy (a junction on Windows), Git went through the link and deleted the files
  behind it.
- A file in another encoding (cp1251, cp866, cp1252 and others) keeps it, and its line ends, when the agent edits it. The
  agent's words became question marks there, and it said that all was done.
- The agent no longer writes a whole file over what you, another chat, or a subagent changed in it since it was read. It
  is shown the change first, and writes again with it in mind.
- `.env` and other small files that Git ignores are copied before a console command too. A `git clean -fdx` by the agent,
  or the example copied over `.env`, took the only copy of your keys, and "Revert this turn" said that nothing had
  changed.
- A file that another chat or a subagent wrote while a console command ran is no longer put down to the command: reverting
  that turn took the other's work out of the folder.
- After a command that changes `.gitignore`, such as `git checkout` of another branch, "Revert this turn" leaves the logs
  and data that lay in the folder all along.
- "Revert this turn" brings back the files the agent deleted with its own tool, and works for a turn in which the agent
  made a file for a check and put it away. Such a file is no longer counted among the turn's changes either.
- "Revert this turn" covers repositories inside the project and the workspace's other folders, and says before you press
  what it cannot bring back.
- What the agent deletes no longer stays inside the project, where Git could take a deleted key. Reverting the turn brings
  it back, very large folders too.
- One file that another program holds, or that belongs to somebody else, no longer leaves the whole project without copies
  before console commands.
- In a large project the first console command of a chat no longer waits long for the copies: 24 seconds became 6 in a
  project of ten thousand files.
- "Merge its branch into the project" no longer throws away a merge, a rebase or a cherry-pick of your own that is not
  finished.
- The window with a project's instructions opens a long file whole, saves it whole and in its own encoding, and does not
  write over what the agent added meanwhile. It cut the file at its limit and saved the rest away.
- "Delete forever" deletes: the copies of the project's files a chat kept for reverting, with the keys in `.env`, stayed
  on the disk.
- When a request could not be switched off and a file could not be put back either, the app names the file and puts it
  back once it is free. It said that nothing had changed.
- A chat deleted while one of its files was open comes back from the trash whole. It came back without half of its folder.
- The queue, the watchers, the actions, the courses and what chats agreed on survive a file that another program holds
  while the app starts. They came up empty, and the next change wrote that over them.

#### Locks and approvals

- Deleting a folder is no longer a way around a lock on a file in it.
- The card that asks about a change of a file shows all of it, in one scroll. It showed the first 320 characters, cut
  inside a line, and you approved the rest unseen. A main agent that answers for its subagents judged by the same 320
  characters.
- A subagent that asks for your permission after the main agent has answered marks its chat in the list as waiting for
  you. The chat looked free there.

#### Webhooks, schemes, the queue and the schedule

- After a run of a webhook or a scheme, the commit never takes your own work for the run's. When Git had not answered as
  the run began, everything you had changed went into the commit.
- With nothing new from the run nothing is pushed: your own commits, which you had not pushed yet, went out with it. When
  they do go along with the run's commit, the report says how many.
- A command after the run (a deploy) is not run when the commit, the push or the command before it failed.
- The commit and the push after a run stop at what looks like a key, as the agent's own do. Nobody was asked there.
- A team of agents keeps to its limits: past the cost the leader got one more turn when a check failed, and a message that
  waited was begun; work sent back by a check counts as a turn now, so a check that never passes ends the run.
- A team whose leader cannot be written to (its connection is gone, its folder was removed) ends and says why. It was
  "running" for ever.
- Webhooks, schemes and the queue wait for the subagents of the chat they started. A webhook closed the engine under them,
  and the next block of a scheme began without what they had found.
- Stopping a scheme while a block is starting no longer leaves its chat "starting" for ever, and deleting a scheme stops
  its run, which went on unseen.
- A scheduled task that you switch on, or give another time, starts at its next hour and not at once for the one that has
  passed. One that waits for a busy chat does not start if it was switched off meanwhile.

#### The agent, its browser and subagents

- With locks on, the agent's browser opens a page as fast as the site does. On Windows the lock read a page's address,
  `https://site/page`, as a folder another computer shares (`//site/page`) and asked Windows about it before every page
  and every command with an address in it. That took 20 to 45 seconds, and offered that computer your Windows sign-in. Now
  nothing on another computer is looked at: a closed name counts there by its name alone. A network disk with your project
  or with a file you closed is looked at as before, and a command with a pattern (`Z:\docs\*`) is stopped there too.
- A console command that changes nothing no longer waits for Git: 0.04 instead of 0.3 seconds in a project of five
  thousand files.
- Closing the app while only subagents work asks first, as it does for a working chat. It closed at once, and their work
  was lost.
- When the app goes away in the middle, subagents left at work by a main agent that had answered are marked as
  interrupted. They counted as working for ever, and such a chat could not be deleted.
- When the model's server refuses while the agent plans, the turn ends with the reason. The server's error could become
  the plan.
- A plan made before the work is no longer counted as a tool call.

#### The window and the phone

- A chat no longer goes back to its middle when you scroll down. After a call with a long answer had been opened and
  folded, the list went no further than the height it had then, on screens at 150% and above most often.
- What a search in Settings, in the list of chats or of models has just brought under the pointer can be pressed at once.
  The press was taken for one that missed.
- A shortcut held down does its work once, and the browser under the app gets nothing of it. Ctrl+P held a little longer
  opened the print window over the app, and a held Enter left empty lines in the message box.
- The command palette marks one line, the one Enter runs. The line under the mouse looked chosen as well.
- A double click on "Send" sends the message once. It took it back at once.
- Words typed right after another folder was chosen are kept.
- Esc right after a settings profile was saved no longer asks whether to throw its name away.
- The window no longer stands still while a copy of a large project is made for a chat's own branch, or while a deleted
  model server is being stopped.
- The phone page and the webhooks take their port alone. When another program answers there, Settings say that the port is
  taken; they said that all worked.
- A chat without a project is called "Temporary folder" everywhere, and a new chat beside it gets a folder of its own. The
  app kept the folder of the first one as the project of all later chats; those are put right at the next start.
- A new chat's browser opens in a temporary folder too.
- In the list of tasks the ring turns only while the agent works.
- First setup: what the server answered to "Check the connection" stands under the button and is brought into view.
- A chat that has just begun on a branch of its own has "Merge its branch" in the list's menu at once, not only after a
  restart.
- The bar of chosen chats and the answers the agent offers no longer come back empty.
- Two requests to a new library at once no longer end in “database is locked”.
- A price that a watcher follows is read the right way round in Arabic and Urdu.

#### Installation and start

- A ready build works with its own packages alone. A Python 3.12 of your own with other versions of the same packages
  (`pip install --user`), or a folder in `PYTHONPATH`, came first, and the app could fail to start or work with somebody
  else's library. Your commands, hooks and MCP servers have the variable as before.
- The AppImage no longer hands its own name on to what zsh starts from it.
- Uninstalling on Windows ends an app that is still in the tray. Its files used to stay behind.
- An update whose installer does not start says so, and the app stays open. It used to close with nothing installed.
- When the computer is switched off or you log out on Linux and macOS, the app saves what the agents have just written before
  it goes. The last second of an answer was lost.
- `--server` runs without the libraries of a desktop, and a start where there is no screen, or one that does not answer,
  names the terminal and `--server` instead of ending in an error. A library the window lacks is named with the packages
  that bring it.

#### The plain console

- An Enter pressed before a question came up allowed the command or the write it asked about. What is typed before a
  question can be read no longer answers it.
- On Linux and macOS it reads the keys it names while the agent works: Ctrl+K, Ctrl+P, Esc, and text with Enter. In the
  `chat` and `debug` modes nothing stopped an answer on any system.
- It says why there is no answer: the chat is longer than the model's context, the answer is empty, the server is busy and
  is being waited for, the key was not accepted.
- It asks for the plan with the same beginning as for the work, so a server with a cache reads the chat once for a
  message, not twice.
- `temperature`, `top_p`, `max_tokens`, `seed` and `model_silence_timeout` of its `config.ini` hold in the `agent` and
  `orchestrator` modes too. A model that read a long chat for more than two minutes was cut off again and again.
- A mistake in `config.ini` is named with its line and with what may stand there. It was a long Python error. Files saved
  by Notepad or PowerShell, addresses without `http://` and lists with commas are read. Such a file no longer keeps the
  window from opening, and a mistake in it stops no chat there.

## [0.11.1] - 2026-12-26

A release of fixes: what you type stays as you typed it, whatever the app has to say at that moment, and the wheel no longer
changes a number you have just written.

### Fixed

- What you type in Settings and in the app's windows stays as you typed it when something new comes in at that moment: a
  server starts, a scheduled task ends, a check answers. The cursor used to jump to the start or out of the field, and a
  number marked to be written over came out as two numbers in one. In the forms of proxies and channels, in the prices of the
  cost calculator and in the library's address, words were lost.
- First start: the end of an address typed while the app was still looking for servers landed in the field of the key.
- The wheel over a number you had just typed changed the number and left the page where it was. It scrolls the page now.
- Learning: when the teacher or the check of an answer takes a while and you write elsewhere by then, the cursor stays there.

## [0.11.0] - 2026-12-26

The agent of one chat can write to that of another: ask it to wait, ask it a question, pass on what it found. And a message
you send while the agent works no longer costs it the results of what it was doing.

### Added

- **Chats that write to each other.** The agent of one chat can ask that of another to wait with something, ask it a question
  or pass on what it found, and the answer comes back to it. A request to wait stands above the message box of both chats
  until you press “All done” or “Do not wait”; it is still there after a restart of the computer, and the agent reminds you of
  it when you ask for that very thing. An idle chat begins a turn with the message (a mere request to wait does not wake its
  model), one at work reads it at the end of its step while a long command goes on in the background. To the other chat it is
  an agent's request and never your permission. You are asked before the first message and may allow two chats for good;
  Settings → Agent switches it off and limits how much they write without you. Closed projects take no part.
- A chat of an earlier version can be given the newer tools, from its menu or when you ask it for what it cannot do yet: its
  model then reads the chat once more, which is why that is never done by itself.

### Changed

- A message you write while the agent only waits, for a command it runs in the background or in a pause, is read at once: the
  wait ends, and the command goes on.
- The moving logo is smoother: its lights fade in and out instead of jumping, and on the first screen it comes to rest gently.

### Fixed

- A message you write while the agent works came in after the first of several calls it had made at once and cut the others
  off: what they returned was lost, and the agent made them again. It now comes in after the last one.
- Enter pressed while the message before is still on its way did nothing. The next message now goes right after it.
- Settings → Devices → Connection: the port or the computer's name that was being typed was lost, or kept half written, when a
  device came or went just then. It stays, and is kept once you leave the field.

## [0.10.1] - 2026-12-26

Learning can find out first what you know already and leave it out of the plan, and it goes into each topic as briefly or
as thoroughly as you like. “Connection settings” there opens the right page again.

### Added

- **Learning: a check of what you know already.** Choose “Check what I know” as your level, or press it under a plan: up
  to 10 short tasks find out where you stand, from the middle of the plan on. What you know leaves the plan, what is shaky
  is gone through faster, and you agree to it first. A right answer that common sense could have found counts for little.
  What was not asked is called probably known, and the first lessons ask about it once. Things done by hand are asked in
  words. In a course under way the same check after a break brings back what was forgotten.
- **Learning: as briefly or as thoroughly as you like.** “Depth” is chosen with the goal and can be changed in a course under
  way. Brief gives the gist, one example and up to 4 tasks on a topic; thorough says why it is so, sets a second case beside
  the example and gives up to 12 tasks, two of them in your own words. The weeks of the plan follow. In a lesson the same
  switch changes one topic alone, and an explanation that was written already is there again at once. How tasks are checked
  and what counts as known stays the same.

### Changed

- A step of a course that you mark as known yourself is asked about once in the next lessons. If that does not work out,
  it is taught.

### Fixed

- “Connection settings” beside a trouble in Learning opened an empty page of Settings instead of Connection.
- A plan of a course drawn anew took “I know this already” over from the old one, for other steps.
- “Prepare the lesson” right after “Cancel” prepared nothing.
- In courses on programming a good task was thrown out when its answer could be written with a space more or other quotes.
- In courses on programming, tasks that count with whole division and its remainder were thrown out unread.
- In courses on programming 3 counted as right where the program prints 3.0. The answer is looked at once more now, and
  the lesson says what the difference is.

## [0.10.0] - 2026-12-25

The app reaches beyond one computer and one model: it works on your other devices, keeps watch by itself, teaches, and
keeps closed files and secrets away from models. The main things:

- **Your other computers, servers and phones**: the agent runs commands there, moves files and, if you allow it, uses the
  screen.
- **Learning**: courses for any goal; every task is solved and checked before you get it.
- **Watchers**, actions shown once and done again without a model, marks on a page, and a question about anything on
  the screen.
- **Locks**: files, whole projects and secrets by name that are closed to models.
- **Your own model in one press**, saved connections, and the help of a stronger model when the chat's own is stuck.
- **An honest summary** under each answer: what was checked, what failed, what was not done.
- **Security programs**: limits, a journal and findings for authorised security testing.
- **Accessibility**: a page of its own, the left hand, the keyboard and screen readers, Arabic and Urdu from right to left.
- **Speed**: an engine starts about four times faster, and a chat of a thousand messages opens about ten times faster.

### Added

#### Your other computers

- Devices (Settings → Devices, off as they come): the agent works on the user's other computers, servers and
  phones. It runs a command on one of them or on a whole label, follows long ones, reads, writes and copies
  files. A server is reached over SSH with the user's own keys, and nothing is installed on it; a computer or
  a phone runs one small program and is added by six digits, a command or a QR code. Each call asks on a card
  with the exact devices, full access or not, unless the user trusts a device with full access; a new device
  needs their yes too, and neither the phone page nor a channel can give it. Closed files never go to a
  device, a closed project asks about each call, a hidden secret goes only to the devices on its card, and Stop
  ends the command there as well. A journal keeps what was done, where and by which program. The list is
  shared with other MCP clients through machine-pilot-mcp, which comes with the app.
- The screen of another device (Settings → Devices, closed for each one until you open it): the agent looks at it and,
  if you allow that too, uses its mouse and keyboard, over SSH as well as through the program there. A card asks about
  each look and each step, and shows on the picture where a click will go, until you allow it for the chat. Meanwhile a
  sign with a stop button stands on that screen, and while somebody there uses the mouse or the keyboard the agent waits.
  What it sees stands in the answer; the picture is kept with the chat on this computer, not on the device.
- A device can be switched off and stays in the list with all its settings: nothing is done on it, whoever asks, until you
  switch it on.
- A command on another of your devices comes with a few words on what it is for, as one on this computer does.

#### Learning

- Learning (in the sidebar; Settings → Schedule, on): courses for any goal in a tab of their own. The Planner sets out the
  steps by weeks, the Teacher explains, the Composer writes the tasks, the Checker solves them without seeing the
  answers, each on a model of your choice; the app works out anew whatever can be calculated, and what did not hold is
  thrown out with the reason. The app itself runs the course: what comes back and when, what counts as known, what was
  mixed up. Tasks of eleven kinds: choose one or several, fill in one gap or many, count, put in order, build a phrase
  out of pieces, match, explain, write a whole answer or a program, do. A task that can be answered without having
  learned anything is thrown out. “I don't know” is an answer too, what was hit by a guess is not counted as learned, and
  an answer that is right in other words is no mistake: the Teacher looks at it before it is called one.
  The Teacher sees the lesson, what you have written so far and the talk before; a gap stands in the place of an answer
  you have not found yet, and is filled once you have. A mistake can be explained further. A lesson is as long as it
  says, by your own pace; another one is made about a topic you pick, with a wish for it. In a course under way you say
  what should be different: the Planner shows what would change, and changes it at your word. Notes: select text in a
  lesson or write one yourself, take it into a lesson or talk it over with an agent. Your own textbook with the page
  named, a date to be ready by, a course as a file for somebody else.

#### Watching, asking and showing

- Watchers (“Watchers” in the sidebar, on): the app keeps an eye on a page or one place on it, a news feed, a value
  of a JSON answer, a folder, whether a server answers, a command, a tool of the user's own MCP server or a source
  of their own in one Python file, and tells when what they asked for happens: in the app, in Telegram and the
  other channels (at once, or only when it was not seen), by a task for the agent, a scheme, an action shown once or a request to their
  own address. Plain code looks and compares; a model is asked only where the user wants one. Each keeps a journal
  that also says when nobody looked. The agent sets one up from a chat, and only on data it has really read.
  Beside the form stands the watcher as it will be, with what it sees at this moment.
  ([docs/WATCHERS.en.md](docs/WATCHERS.en.md))
- A watcher can be asked for in your own words, at the top of its window: the agent finds where to look, checks it and
  sets the watcher up in a chat of its own.
- Ask about anything on the screen: `Ctrl+Alt+S` in any program darkens the screen a little, a click takes the window
  under the pointer, a drag a piece, `Enter` the whole screen. A small card beside it takes the question (or one of
  four ready ones) and writes the answer; “Continue in the chat” opens it as a usual chat. The same from the tray's
  menu. The screen is looked at only then, the picture is kept in the chat's folder alone, and before it goes to a
  server for the first time the card asks. The key, and the model that looks when the chat's own cannot see, are in
  Settings → Keyboard shortcuts. On Wayland and macOS the system asks what to take, and gives the key itself, for
  the command `main.py --screen`.
  The answer may look something up on the internet with the servers you have on for that, and the card says what is
  being done: which site is read, what is searched for. A question can go to the chat that is open instead of a new one:
  the card shows both, and which is the usual one is set in the same place.
- Show it once (“Record” in the browser panel, “Actions” in the sidebar): what you do on a site is written down
  as steps and done again by the app without a model: by a button, a schedule, a watcher or a command. It checks each
  step, asks when the site has changed (in the app, Telegram or a channel) and remembers the answer. Passwords are
  not recorded; before it pays, sends or deletes, or on a site it does not know, it asks.
- Point and fix (“Point” in the browser panel): mark places of a page in the browser panel, on
  one page or several, say what to change at each, and send them all as one message. After the turn the
  answer shows each place before and after.
- Lists of a page can be opened and chosen from in the browser panel.

#### Models

- Your own model in one press (the first-run setup, Settings → Model servers): the app picks an engine and a model
  for this computer, tries the engine before the download, goes on with a download after a break, checks every
  file by its SHA-256, asks the model for an answer and a tool call, and chooses it for new chats. What was brought
  can be updated, taken back to the version before, moved or deleted there.
- Saved connections (Settings → Connection): each remembers its address, key, model, context size, reasoning
  and generation parameters, and one press switches between them. Every chat keeps its own: the model menu
  lists the models by connection and changes the open chat only, after saying how much of it the new model
  reads anew. What you had set up becomes the first connection; nothing overwrites one without asking, and
  a key goes to its own server only.
- The model is chosen from the server's own list, with a search, wherever a model is asked for: Connection,
  Other models, webhooks. “Test connection” tries what is typed, saves nothing, and says next to the button
  what is wrong.
- “Help of a stronger model” (Settings → Other models, off). When the app's own record says that the
  chat's model is stuck (a check that failed three times with changes in between, five failed calls in
  a row, the loop guard, a project check with no fixes left, a goal that stands still), a card offers to
  ask another model: whom, why, about what it costs, and the exact text that would leave, a short
  summary without secrets. The advice is added at the end of the chat, so the server keeps its cache.
  It may be asked by itself within ceilings per chat, day and month; they hold for the paid models the
  agent calls (`call_model`) too. The agent can ask with `ask_stronger_model`, the user from the chat's
  menu; what other models cost is in the chat's cost and in the statistics.
- The first screen, the tab above the chat and the corner of the sidebar say whether the model works on the
  user's own computer or in a cloud.

#### Answers, notes and memory

- “Honest summary” (Settings → Agent, on). A line under each answer with what the app itself
  recorded of the turn: checked after the last edit and how many tests passed, a check that failed,
  edits made after the last check or never checked, a result that cannot be told, actions not done, an
  answer cut off. Opened, it lists every edit and check with the way to its call; a button asks the
  agent to check or to fix, and a switch of its own tells the agent by itself, once for a message.
  Your own check commands can be named, for one project too. Channels, webhook answers (`facts`) and
  a scheme's blocks show the same line. No model is asked.
- “To the background” beside “Stop current tool”: a console command the turn stands still for goes on as it is, the same
  process with its whole output, and the agent goes on with its work. It has the command's number, waits for it when it
  needs the result, and hears of its end.
- The model names a new chat: a short title written at the start of its first answer and taken out of it
  before it is shown. No request is spent on it and the server's cache holds. A title of your own is never
  touched (Settings → Agent, on). Ask the agent for another name
  at any time, and it renames the chat itself.
- “+” beside the message field has a menu: a file, as before, or a screenshot for the message.
- Notes of your own, in one window with the bookmarks (“Bookmarks and notes” in the sidebar): select a piece of a chat and
  press “To notes” beside it or in its menu, or write your own in the window. A note stays in its project until you show it
  in all of them, leads back to the message it came from and outlives the chat. No model sees your notes: one goes to it
  only when you put it into a message.
- Memory in the sidebar, in place of the notebook's window; the notes kept so far open as they are. Each
  note says where it comes from, how long it holds (always, until a date, for one chat's task) and how
  often it was of use. What is outdated goes to Past, is no longer given to the agent and is erased with
  the trash. Under an answer, one folded line names the notes it really drew on (Settings → Agent hides
  it), and each can be read right there. Two notes that disagree are shown side by side for you to choose. The chat's model can look for
  repeats and disagreements when asked; the whole memory goes to a Markdown file and back.

#### Closed files, secrets and permissions

- Locks (Settings → Locks, off as they come): files, folders and patterns closed to AI models. Every request
  is compared with them right before it leaves, and their content is cut out, however it got into the chat;
  tools and commands that name such a file are refused, and a second try asks the user. A model of the user's
  own may read what they allow. `.aiignore` and the ignore files of other tools are read too, and only ever
  add to the list. The same page has a strict mode, in which the system itself refuses the files to
  every program while a command runs. ([docs/LOCKS.en.md](docs/LOCKS.en.md))
- A whole project can be closed: only models of the user's own work there, its network is shut but for the
  addresses they list, a command that needs it asks each time, and a journal shows what was sent and refused.
- Secrets by name (Settings → Locks → Secrets): a login, a password or a token is written down once, and a model
  sees `[[SECRET:name]]` in its place, in files, output, pages and databases alike. The value goes back only when
  a tool runs: silently into a file that already holds it, anywhere else after a question that names the secret
  and where it goes, full access or not. A page shows how a file looks to the model, and corrects it. In a tool's
  answer on your own screen the name stands there too, and a click shows the value.
- An agent can add lines to a closed `.env` without seeing it, for instance a key it takes out of the code. A card
  shows each line, with secrets by name, and says to you alone when a name is there already. The rest of the
  file is shown to no model and stays byte for byte (docs/LOCKS.en.md).
- An MCP tool its server changed since it was first seen (a new description or new parameters) is
  held back: the model gets it without the new text, and its first call shows what changed as a diff,
  to accept (for the tool or for every change of that server) or refuse; a background agent cannot
  accept it. A tool seen for the first time is kept without a question, and the servers that come
  with the app change with it. A switch in Settings → Permissions, on as it comes.
- Keys on their way into git (Settings → Permissions, on as it comes): what looks like a key written
  into a file git could commit gets a notice in the chat (an ignored file such as .env says nothing),
  and a commit or a push of the agent's that would carry one asks first, full access or not, with the
  files and lines on its card. `git add` before the commit is read too.
- Settings → Permissions, both off as they come: the rule of two (a chat that read outside content
  and touched private data asks before a call that sends something out, full access or not, with the
  chain on its card), and outside content in a frame (what a page, a search, an MCP server or a read
  file gives the model comes between marks that say it is data, not instructions; only new results
  change, so the server's cache holds).
- A rule about files holds for more: deleting a folder with a closed file in it, a path written in any of the ways
  Windows takes, calls of MCP servers and of the browser that name the file, files sent over SSH or copied to another
  machine. It asks in full access too, and where a folder is too large to look through. “private”, “private/” and
  “../other/*” work as they read, and the name of an npm or make task is no longer taken for a folder.
- Permission rules are put together from fields too: what to do, which tool, which commands or files. A rule
  can be changed, not only removed, and written as text as before. The rules of MCP servers show every rule
  there is, those of servers long gone too.
- An MCP server given another name keeps its rules, approvals and hooks, and its place in schemes and profiles. A rule
  that cannot be told for certain stays as it is and is shown on the page, to be looked at.

#### Security programs

- Security programs (Settings → Bug bounty, off as it comes): limits for authorised security testing,
  a bug bounty program or a test by contract. A program belongs to project folders and says what may be
  tested (targets, exclusions, helper addresses that may only be read), from which devices, how fast,
  with which headers, and whether scanners are allowed. Every way out of its chats is held to that: the
  app's network server, the browser, commands and the user's own MCP servers through the app's ports; a
  command that goes past them, or runs on another device, asks with its targets on the card. The tab says
  plainly what holds where. Other chats notice nothing. ([docs/SECURITY_PROGRAMS.en.md](docs/SECURITY_PROGRAMS.en.md))
- Targets for a program come from pasted text, HackerOne's CSV, a Burp project file or an open list of
  programs; what was found is shown first, and nothing is made wider than it was written.
- A journal of every network action and refusal in a program's chats, chained by hashes, with filters,
  saved as CSV or JSON Lines.
- Findings: a tab of the side panel where the agent writes down what it found, with steps and evidence
  (keys, tokens, passwords and cookies taken out); the user scores it in CVSS 4.0 or 3.1, confirms it,
  and takes it out as a report for HackerOne, Bugcrowd or Intigriti, JSON, SARIF 2.1.0 or an archive.
  Nothing is sent anywhere.
- Schemes in a program's folder share one rate and one permission; a block may have only a part of the
  program; a target that answers with errors pauses the whole scheme. Three ready schemes to start from.
- A program may keep its targets from a cloud model: it sees placeholders, the tools the real addresses.

#### Schemes and schedule

- A loop of a scheme says when it stops: after so many rounds, minutes of work or dollars, and under a
  program when every finding was reproduced or some rounds brought nothing new. The run keeps the reason.
- Each scheme run that goes on has a strip and a Stop of its own.
- A schedule can repeat every month.

#### Accessibility and languages

- Settings → Accessibility holds everything about how the window reads, looks and sounds, over any theme:
  the interface scale and the text size (they were in Appearance, which now leads here), line spacing, three
  fonts that come with the app (Atkinson Hyperlegible Next, Andika and OpenDyslexic, with a plain word about
  the languages they cannot write), high contrast with text at 7:1, colours for colour blindness (blue and orange
  instead of green and red), and no animations, by its own switch or when the system asks.
- Left-handed mode (Settings → Accessibility): one switch puts the sidebar on the right, the project panel,
  the crosses of the tabs and the second chat on the left, and opens the menus to the left of the pointer.
  Each of these can also be chosen by itself. The mouse buttons stay as the system has them.
- For the keyboard and a screen reader: a window gives the focus back to the button that opened it, the page
  behind it is out of reach while it is open, the edge of the project panel moves with the arrow keys, the
  focus stays on a button that is drawn anew and is seen on whatever has it, and a hidden line says when the
  agent works, waits for an answer, is done or failed (each once, never word by word).
- Menus, rows of tabs and lists work by the arrow keys, `Home`, `End` and `Esc`, as the ARIA patterns have
  them: a menu can be opened, gone through and left from the keyboard, a row of tabs is one stop for `Tab`,
  and `Delete` closes a tab above the chat. ([docs/ACCESSIBILITY.en.md](docs/ACCESSIBILITY.en.md))
- Keys for one hand: second keys for the main actions under the left or the right hand; the usual ones keep
  working, and a key of your own comes first.
- The system's own contrast settings are followed: “more contrast” and the contrast themes of Windows.
- Two short sounds, one when an answer is needed and one when the agent has finished, also with the window
  open. They belong to the notifications: the same switches say what they are for.
- Arabic and Urdu are read from right to left: the whole window turns round, with its dialogs, the first-run setup,
  extension blocks, an exported chat and the tray's menu. Choosing the language is enough, and the left-handed mode
  works with it. Code, the console, diffs, paths, commands, keys and the canvas of a scheme stay as they are.
- A message goes by its own letters in any language of the interface: its paragraphs, lists, tables and quotes. An
  Arabic line that begins with a product's name is still an Arabic line, and a long name is cut at its end.
- Extension blocks are told the direction (`Workroom.direction`, `dir` on the frame) and can keep figures in order
  with `Workroom.ltr()`. ([docs/EXTENSIONS.en.md](docs/EXTENSIONS.en.md))

#### Settings and the rest

- Hooks are put together from lists: when, for which tools (the agent's own and those of the connected MCP
  servers, with a search, or any tool) and what to run, with examples to start from. “Try” runs the command
  once on a sample call and shows its answer and what the agent would hear.
- Settings → Voice: the usual address of a program fills itself in, the language is chosen from a list, and
  “Try the microphone” and “Listen to the voice” check everything before it is saved.
- One switch gives the agent a browser (Settings → Browser). “Find my ID” finds the Telegram chat a message
  was sent from. “Copy details for a bug report” is on the About page.
- How long to wait for an MCP server to start, in the settings of each (Settings → MCP servers). Left empty, the
  first message waits up to 15 seconds for a new server and not at all for a known one. A server that needs longer
  than a minute gets as long as you say; it used to be given up after a minute whatever it was doing.
- The links under the chats fold like a shade: dragged down by the bar on the line above them, they
  go one by one from the top into one “Menu” button that lists them (Settings goes last). A double
  click on the bar folds or unfolds them all, the arrow keys move it a row, and where it was left is
  kept. A window too short for them all folds what it cannot show the same way, instead of turning
  them into a row of unnamed icons.
- The README says how to check a release file's build provenance (`gh attestation verify`).

### Changed

#### Speed

- An engine starts four times faster: 1.7 seconds from its start to the first request instead of 7 on the computer
  it was measured on, and about 8 instead of 25 on one four times slower. The code of its libraries comes from one
  file, which the engines write themselves into the app's data folder and which is closed to agents; what a chat
  does not use is not loaded, and certificates are read with the first connection. What is sent to the model is the
  same to the letter. After an update of the app the code of the libraries that stayed the same is still taken from it.
- The first message no longer waits for the MCP servers the app knows: their tools go to the model as they were, the servers
  start beside, and a call waits for its own. With five servers on one processor core it leaves after 2.5 seconds instead
  of 6.9. While a new server is waited for, the line above the message box names it.
- A message leaves at once instead of waiting a second. For as long as Settings → General → “Time to
  cancel a message” says (a second as it comes) × or Esc takes it back: its request is cut off, the
  chat, its goal and the engine are as they were, and the text, pictures and files are in the field
  again. The agent runs no tool until that time is over. A cloud service may have begun to count the
  tokens of a cancelled message. A message for an agent at work still waits here before it goes.
- Long chats are drawn from their end, and what is out of sight is neither laid out nor painted; a
  piece of an answer changes its own message and nothing else. A chat of a thousand messages opens
  about ten times faster, and an answer streams in it as in a new one. The same for a subagent's tab
  and a chat beside. Find in page, copying the whole chat, bookmarks and the marks beside the
  scrollbar work as before.
- A chat of thousands of steps opens with what can be seen of it: what a step was given and brought
  back, the thoughts and the subagents' transcripts come when they are opened. An emoji in a chat no
  longer makes the whole of it slow to hand to the window.
- The window opens while the app is still loading, with its logo and a word in the user's language until the
  page is there, which starts with its own language and English instead of all fifteen. After a restart of
  the computer the chats are read from the disk in half the time.
- An engine starts without the console's and SSH libraries, which are loaded when they are used. A
  long conversation no longer slows down every step of the agent before its request, and a long file
  the agent writes is not sent to the window again with every piece of it.
- At rest the window draws nothing: the logo on the first screen stops after a few rounds. Changes in
  a long list of chats draw one row, a large chat is written to the disk less often while it is
  answered, and the model server's figures are asked without reading the certificates every time.

#### Chats and models

- The line above the message box says where a message is until the model's first word: the engine is starting and nothing has
  been sent yet, the request is being prepared, it is on its way, it is sent, or the server has it, with the seconds that
  count. The moments are real ones: when the last byte left, when the server answered, when the first word came.
- Asked for something the app has and you keep switched off (HTTP requests, a browser, control of programs), the agent
  says so and where to switch it on, instead of that there is no such tool.
- A chat begun with the version before keeps the agent's tools of then, word for word: its next request begins with the
  last one, and the model server reads nothing again. What came since is for new chats: the agent's watchers, the terms
  of its notes, your shown actions, and its asking you to point at a place on a page or on the screen.
- “Hide secrets from the model” (Settings → Locks → Secrets) no longer writes the real value into the answer: the chat
  keeps the placeholder, and the value goes in when a tool runs, by the same rules as a secret by name.
- The turn timeline is new, in two views picked in Settings → Extensions. Both say in words what the turn waited
  for the longest, count every second once, so that the shares make 100%, name the pause after a server's refusal,
  tell when the server lost its cache and why, and list the turns of the chat by their question. The simple view
  is a list of the turn's steps, each with its length and its place in time; short steps and subagents open with
  a click. The detailed view draws the agent and each subagent on a strip of its own, short steps together as
  waves instead of a bar code, and a click zooms in until each has its name.

#### Settings and looks

- Settings → Experimental is empty and out of sight: what stood there has its place now and is on where that is safe
  and costs nothing. On: the task queue, the task board and watchers (Schedule), the project library (Deep research),
  the honest summary (Agent), models for this computer by the agent (Model servers); the team mode is chosen in the
  scheme itself, and a project with check commands has them run without a switch besides. Off, in their places: hiding
  secrets and the strict locks (Locks), the rule of two and outside text in a frame (Permissions), stray foreign letters
  (Generation), the next message and choices, faster compaction (Agent), the hidden Chrome (Deep research), the help
  of a stronger model (Other models), and the page for a phone, which has a tab of its own. What you had switched on
  stays on; what you had used and switched off stays off. The search in Settings finds them by the old name too.
- Settings are easier to read: every tab keeps to one column and one size of fields, long tabs are in groups,
  what is rarely changed is folded, help is in plain words, and an empty list says what it is for and offers
  an example. The line at the bottom says when a change of this tab takes effect.
- Settings that cannot be saved open the tab with the mistake, mark the field and say in the reader's language
  what to do. It used to be one line in English at the top.
- The variables and headers of an MCP server are lines of a name and a value, the values hidden. A line
  `NAME=value`, several of them or JSON can be pasted, and a saved value never comes to the page. A server that
  did not start says what to check, and one that cannot be brought back is removed only after a question.
- The permission mode “Plan” is called “View only” and the switch in the Mode menu “Plan first”, so they are not
  taken for one another. The subagents' panel has the same name everywhere.
- New skills go to the main folder. Where to install is under “Advanced”, and a choice made before stays.
- An extension may offer several views (`views` in its manifest), and the user picks one on its card. “Reload the
  list” starts a block anew with its edited code; it used to go on with the old one.
- Text in every built-in theme stands out from its ground at 4.5:1 or more, the edge of an input field at 3:1
  (a theme may name it: `field-line`), on the phone page and in a chat saved as a web page too. The hues
  are kept, some of them a little darker or lighter. The smallest buttons have at least 24 by 24 pixels to hit.
- Links in an answer are underlined, softly: their colour alone was too close to the words around them.
- The text size reaches the letters it used to leave out: the card of the changed files, the panels of the
  changes, the subagents and the browser, the parts of the context and the timeline.
- How a scheme's block or helper fared is told by a sign, not only by the colour of its edge or dot.
- Going back to the version before is safe: a task of every month does not stop it from saving settings, and what you
  chose here (connections, watchers, the new switches) is as it was when you come again.

### Fixed

#### Agent, tools and subagents

- A subagent the agent gave a role to (general-purpose, verification) could not write a file or run a command in a chat
  that accepts edits or has full access: it was put back to asking, and in the background nobody is there to ask. Now it
  may do what the chat may, unless you set less in Settings.
- With automatic compaction on, a talk near a small context (28 or 32 thousand tokens) was compacted too early, by code
  instead of by the model, and then once more at once: one place weighed the messages without the system prompt and the
  tools and spoilt the count for all the others. In plain chats the model writes the summary now as well.
- When the agent read several files at once while it planned, their contents could stand on each other's cards.
- A tool's call with an argument under nearly its name (`cmd` for `cmd_command`, `filePath` for `path`), or with all of
  them one object deeper, was refused and made again a step later. Now it is made at once.
- One of the Other models that may read or change files works again when the agent calls it; since 0.9.1 the call
  ended with “'int' object is not callable”. Those without access to files were not affected.
- A tool call with a mistake in its JSON (a Windows path with single backslashes, a comma too many) is
  answered with what is wrong, and the model makes it again; nothing of it is glued to later answers.
  Calls without an id, with the name in every piece or with their arguments as an object work too.
- A refusal that a repeat cannot cure (a wrong key, an unknown model, an empty balance) is one request
  and one message, not nine. Trouble the server tells of in the middle of a stream, or after “Stop
  thinking”, is waited out like any other.
- A chat longer than the server really holds: the limit is taken from its refusal and the chat is
  compacted once; with automatic compaction off, the answer says so and has a button to compact.
- After a compaction, a model that takes a system message only at the beginning (Qwen3.5) goes on.
- A parameter from Settings the model refuses (such as temperature) is left out, and the chat says so
  once.
- An answer that is empty, withheld by a content filter or cut off at the output limit says so instead
  of “Task completed.”; one that was cut off can be continued.
- Another model or setting, “Answer again”, an edit or a revert no longer stops the agent's background
  commands and subagents without a word: the chat asks whether to stop them or stay as it is, marks
  what was stopped, and the agent is told.
- When the engine dies in the middle of a turn, the next answer knows of that turn: the request, the
  calls with their results and the answer so far.
- A goal is checked while a command runs in the background (a development server never ends); only
  subagents are waited for. A verdict whose reason holds braces is read right.
- A connection lost in the middle of an answer is waited out before the agent goes on, a task that was
  asking when the app closed is marked stopped, and times on the Webhooks page follow the app's language.
- An MCP call that failed is marked as failed, and a result that only begins with “Error” (“Errors: 0”)
  is not; what a tool returned while planning is no longer part of the plan.
- A warning about a repeated call no longer turns a tool's picture into text.

#### Models, cache and costs

- A model on your own server no longer reads the last turn anew with every message. Its reasoning was left out of the
  history when a turn ended, though the templates of newer models (Qwen 3.8, Qwen 4, DeepSeek V4, GLM 4.7) go on showing
  it: the prompt changed in the middle, and the server's cache was lost from there on. With llama.cpp such a template
  also got the reasoning twice, once empty.
- A lost cache is explained as it was: refused requests and a cloud that keeps no cache are named, instead of
  another chat, a subagent or a restart.
- The table the engine counts tokens by comes with the app. It was fetched from OpenAI's file storage at the first start of
  an engine, and again whenever the temporary folder had been cleaned; nothing of yours was in that request.
- A chat's cost and the statistics count every answer that was paid for: the earlier variants of an
  answer and those cut off by an edit. A chat that ran on your own computer shows no price when
  OpenRouter is in Settings now.
- The turn's timeline showed the reading of the prompt too short with OpenRouter: the server's signs of life were taken for
  the beginning of the answer.
- The turn's timeline wrote down each request to the model twice, the second time as if reading the prompt had
  taken all of it, so “Reading the prompt” and the number of requests were far too high. The tab reads turns
  recorded so far without the doubles.
- A turn of more than 600 steps lost its beginning on the timeline, and that time was called “other”. Now the
  short steps of the beginning are kept together; for older turns the tab says what was not recorded.
- With "Hide secrets from the model" on, a very long run of letters and digits (a dump in hex, say)
  held each request up for a minute or more; it is read at once now.

#### Safety

- Opening a chat could run files of its folder. A project's file named like one of Python's modules (`bisect.py`) was run
  by every MCP server written in Python at each start, and on Windows a `git.exe` or an `npx.cmd` lying in the
  project in place of the real one. The servers then failed, and the first message waited for them, up to a minute.
- Saving settings, whatever was changed in them, no longer replaces the open chat's permission mode and
  model with the app-wide ones: a chat with full access went back to asking, and a chat that asks could
  get full access without a word. A profile, an import and a new chat not begun yet follow the same
  rule; a chat moved to another server no longer keeps the old server's model.
- Importing a settings file asks before it changes a protection, where data goes, what the agent reads as
  instructions or what it may do: each such thing is listed and taken only when ticked. Folders on other
  computers are never taken, and a scheme from a file comes without full access.
- Drawings in answers and extension blocks can no longer reach the network by any way the browser has (another
  page, a call, a link's early connection), and the page's own server never turns a request into a path on the disk.
- A chat saved to a file (Markdown, HTML, JSON) carries no secrets: names stand in place of those you keep in Settings,
  and marks in place of whatever looks like a key.
- A hook whose rule cannot be read says so, and a hook's command no longer gets the app's own keys in its environment.
- A hook past its time is stopped together with what it started; the program went on and held the agent's turn. A
  script chosen for a hook is written with its whole path, so another project's file of that name is never run.
- Rules and hooks for a tool of an MCP server name it by the server (`mcp__server__tool`) and hold whatever other
  servers call theirs.
- With a proxy chosen for HTTP tools, the app's network server sent requests to this computer through
  it too: a server of the user's own could not be reached, and the proxy saw its address. This
  computer and the local addresses the user allowed are asked without the proxy now, the rest
  through it, on each step of a redirect anew. A proxy named in a call is used as named.
- A client that is still sending when the app's relay refuses it (a proxy switched off, for one)
  reads the reason instead of "connection reset".

#### MCP servers

- An MCP server that does not start says why in its own words, in the answer and in Settings, where it was “unhandled
  errors in a TaskGroup”. A broken one no longer holds up every chat.
- Two chats starting at the same moment could leave a new MCP server unusable in one of them.
- `setup.bat` and `setup.sh` no longer show pip's “ERROR” about the bundled servers' packages, which were installed right.
- A picture that a tool of an MCP server returned, such as a screenshot or a chart, was not shown in the chat, and some
  model servers refused the request that held it. Now it is shown under its call, and the model gets it after the
  results of the step.

#### Messages and chats

- A message sent to a chat whose idle engine is just being closed is no longer lost.
- The message box is emptied at Enter, so what is typed right after stays; a message that could not
  be sent comes back in front of it.
- An unsent message stays with its own chat: when two chats are clicked quickly, in the chat beside
  the main one (it shows the same draft, and asks for the model that chat really goes on with), and on
  the phone page, which empties its field only when the computer has the message.
- “Answer again”, “Edit and send again” and “Continue” stopped before the model was asked, or failing
  there (the engine did not start, an attached file is gone), leave the chat exactly as it was: the
  earlier answer with its variants and marks. An edited message's new text goes to the message box,
  and a missing file is named.
- “Answer again” and “Edit and send again” send the message's pictures and files too.
- A planned retry goes on only with the answer that failed: a new message or Stop calls it off, and
  its notice has a button to cancel it.
- A queue's task or a webhook's run stopped while its engine starts no longer holds up what follows.
- A chat opened beside the main one no longer stops the main one's live answer, and gets no “unread”
  dot for an answer written on the screen.
- The chat could stand still in its middle under a turning wheel, as if it ended there: the browser gives a whole turn
  to the block it began over, and an opened tool result or thought kept it at its very end. Now the chat goes on.
- While an answer is written, every way up stays where it led: a found word, the app's own Alt+Up,
  Shift+Space, text selected past the edge, the scrollbar at any interface scale. In the middle of a
  long chat the place read stays when the side panel opens or the window changes its width.
- Text selected in an answer while it is written no longer leaves the answer cut off.
- In a narrow window the buttons of your own message are under it, all in view.
- A long chat takes less of the window's time while an answer is written: its outline is drawn only when
  it changes.
- The row of a list of tool calls that stays on top has its outline in a subagent's tab and in the
  chat beside the main one too, and stops as close under their edge as in the chat.
- The numbers of a researched answer ([1], [2, 3]) are links to the pages of its Sources list: the
  page's title and site show on the mark, and a click opens it in the browser.
- A bookmark is listed in plain words, without the marks of Markdown. A low window keeps several chats in sight.
- A date of another year says its year, a limit that ends tomorrow names the day, and the turn
  timeline no longer shows “1 min 60 s”.

#### Window, panels and settings

- On a loaded computer the window no longer opens without icons and chats: its files wait their turn
  instead of being refused, and a page that lost one loads itself once more.
- A folder, a file or a link opened from the app comes in front of its window on Windows. It used to open behind,
  and the window had to be moved away.
- A window for choosing a file may stay open as long as it takes, and long work (skills from GitHub, trying a hook) is
  waited for. What was chosen after half a minute used to be thrown away.
- A site opened in the browser panel before the chat's first message stays open when that message is sent; the
  message started another engine, and the browser went with the old one.
- A file or a difference open in the side panel is read again when the agent changes it, and stays at the same
  place; the old text stood there until it was opened anew. The changes in a tab of their own also notice an edit
  that leaves the counts as they were.
- The tabs of the browser, the changes and the console above the chat stay until they are closed: in every chat and
  after the app is started again. The browser's tab used to be gone after another chat was looked at.
- The card that asks before a file is changed shows the change as one: line by line, with its indents, what is added
  and taken away in their colours. A line of code with a colon in it stood among the facts, and of two like lines one was
  missing. The same change now comes with the question to the phone's page, Telegram and the channels.
- The card of the changed files kept its words in a narrow column, with the button over them, beside a second
  chat or with large letters: with little room the button now takes a line of its own.
- The window that takes a turn back says that the files console commands changed go back too, as they do.
- The line above the message box names a tool only while it runs, not one of the turn before.
- A notice of several lines keeps them.
- A long condition on a line of a scheme goes on two or three lines between the blocks; it lay over their text.
- Buttons side by side stood too close in two dozen places, some only 3 or 4 pixels apart. A drop-down list is as wide as
  its longest line, not only as the field it opens from.
- The first-run setup and other windows that draw a part of themselves anew keep the keyboard where it was; the
  steps of the setup, the chosen language, look and server are told to a screen reader too.
- The button that tests the connection answers again; it did nothing.
- A prompt or a command begun and not finished is no longer dropped without a word when the settings are saved,
  a changed shortcut counts as an unsaved change, and what is typed into an MCP server's form stays when the page
  is drawn anew. A new MCP server with a name already taken no longer replaces the old one.
- Settings opened from elsewhere at a page low in the list (Proxies, for one) show that page in the
  list too, not only its content.

## [0.9.1] - 2026-12-19

### Added

- “Compact subagents' context” in Settings → Subagents (on as it comes): a subagent's conversation is
  compacted as it nears its own model's context, as the main agent's is and at the same threshold,
  whatever the main agent's own switch says.
- A right click on a file an answer names opens its own menu: open the file, show it in the system's
  file manager (Explorer, Finder) with the file selected, or copy its path.

### Fixed

- A subagent whose request no longer fits its model's context hands back what it did instead of an
  error, and another model working as a subagent is kept within its own context, not the chat's.
- The tab strip's sideways scrollbar has a band wide enough to take hold of; it stays a thin line
  until the pointer is on it, and then grows. The mouse wheel over the tabs scrolls them sideways.
- The row of a list of tool calls that stays on top while the list scrolls has an outline and a
  shadow of its own, so it no longer runs together with the rows under it.

## [0.9.0] - 2026-12-18

### Added

- Requests to OpenRouter name the app, so OpenRouter counts them as Workroom Agent's on its apps page
  and in its rankings instead of “Unknown”; only the name and the project's link go, nothing about the
  chat. A switch in Settings → Connection turns it off.
- A subagent's row says what OpenRouter charged for its requests, its own sum beside its tokens.
- Claude through its own API (api.anthropic.com): a preset of the first-run setup, a provider in Settings →
  Connection and among the other models. The app talks to its Messages API: the prompt cache (with a
  switch, on as it comes), thinking shown as a summary and as deep as chosen in Settings for each
  model in the way that model takes, answers long enough for a large file, and what Claude said when
  it declined a request. Thoughts that no longer fit an edited or compacted chat are dropped instead
  of failing the request.
- The engine at the ready (Settings → Agent, on as it comes): a chat's engine starts while its message
  is typed, and one process waits with its libraries loaded. The first answer of a chat no longer
  waits for the start, which took from five to ten seconds.
- When each tool call was made, when it ended and how long it took, at its row and at the row of a
  group; when an answer was begun and finished, at its top and at its end (Settings → Appearance,
  “Message times”).
- “Refresh models” in Settings → Connection lists the models of the server typed there, whichever it
  is, to pick from. “OpenAI-compatible” is a provider there too.
- The same table for each of the other models on OpenRouter.
- “Don't know what it will cost?” under that table, and for every other provider (Settings → Connection,
  and each of the other models): pick a chat, a project or all of them, and see what it would have cost
  there. On OpenRouter each company gets its own sum in the table; elsewhere the model's public prices are
  used, or ones typed by hand; other models can be put beside it. Its requests are counted one by one: the
  subagents, what came from the cache, the compactions a smaller context would force, and the higher
  price of a long request. Every answer keeps these figures in full from now on.
- Subagents browse side by side: in the chat's one browser each has a tab of its own, and the page no
  longer goes from under one agent when another opens the next. Sign-ins are common. A subagent sees
  only its own tabs, and cannot close or restart the browser of the others; its tab closes when it has
  ended, and opens at the same address if it is continued. The Browser panel shows the main agent's tab
  and names the subagents' ones, to pick and look into.
- When OpenRouter gives a chat to another company in the middle of it, the chat says so: from whom to
  whom, why (the first one answered 429, or with another error) and how much was read anew, because the
  cache stayed with the first one. The answer's mark names both companies, and the lost cache is no
  longer put down to “another chat, a subagent or a restart”.
- Schemes, the team mode (Settings → Experimental): the start block leads a team. Linked blocks write
  to each other with `ask_block` and wait for the answer (a busy block takes messages in turn; a wait
  that would close a circle is refused with the reason); each block can have helpers of its own —
  subagents in its engine, subsessions with a chat and a model of their own, and sessions that work
  while the block goes on. Only the leader's `finish_scheme` ends a run, after which the Finish card's
  checks run (a failed one goes back to the leader). A quiet team reminds the leader once, then the
  run waits for the user; a turn limit and an optional cost limit hold it. On the canvas: each block's
  state, who waits for whom, every helper's instances with their chats and browsers, and Stop and Stop
  thinking only on what works. Simple schemes are unchanged.
- Each subagent conversation has an OpenRouter id of its own (session_id, prompt_cache_key and
  X-Session-Id), made at random and kept when it is continued, instead of its parent chat's.
- Settings → Connection, with OpenRouter (chosen as the provider, or recognised by its address): which
  of the companies that serve the model get the request. They stand in a table by themselves: the
  price of input, of what is read from the cache and of output, speed, the first token, context and
  uptime, each column sorted by a press, with its best value marked; a search, a filter by precision.
  The chosen ones are asked in their order, changed by dragging or with the arrow keys, and a tag the
  list does not have can be typed in. How OpenRouter picks among the rest: its own balance, fastest,
  cheapest or the quickest first token; and whether others may serve when the chosen ones cannot. The
  engine sends it as the request's `provider` object, and
  a profile keeps it.
- A subagent's header shows its speed (its last model call, in tokens a second) and what its model
  is doing now: waiting for its first token, writing (about how many tokens so far, how fast), or no
  new token for a while, with the seconds counting. A long answer is told from one that hangs.
- Cache marks for Claude and Qwen through OpenRouter, the models that keep a
  conversation's start in their cache only when the request asks (without them every request was
  read, and paid for, in full). Told apart by the model's ID: `anthropic/…` gets one
  `cache_control` at the top of the request, which its provider moves on with the conversation;
  `qwen/…` (Alibaba) gets a mark at the end of the system prompt and of the newest message. Other
  models, which cache by themselves, get nothing. On as they come; the switch is in Settings →
  Connection, with OpenRouter's other settings.
- With OpenRouter, each answer says what it cost (OpenRouter's own figure, with the cache and the
  provider's price counted, and the calls of subagents at work for it) and which company served
  it, at what precision it runs the model (FP8, FP4…). An answer from before costs were kept is
  worked out from its tokens and the model's prices, marked ≈. The side panel shows the chat's cost
  (a running turn's as it grows) and what the next request will cost with the provider's cache
  still warm and read anew. Settings → Statistics counts the cost by day, model and chat, from the
  answers OpenRouter priced.
- Settings → Proxies (under Tools): the user's proxies (HTTP, HTTPS or SOCKS5), each with its login
  kept like the API key and an address on this computer (127.0.0.1) that the agent, the browser and
  commands use with no password; the app's relay logs in to the real proxy. The agent learns of
  them from a tool, proxy_list, which asks the app for each proxy's name, note, local address and
  whether it is on: nothing about them is in the system prompt, so adding, editing or switching a
  proxy never makes the model read the chat anew. A proxy can be the default for the agent's HTTP
  tools, for the browser, and for commands and the Console tab (HTTP_PROXY and HTTPS_PROXY for
  commands only, never for the app's own requests to its model). A proxy line pasted whole fills
  the form, and Check shows the address sites see. The browser gets the relay as a plain HTTP proxy
  with no login, so its own relay is not started, and a relay never leads back to one of the app's
  own: no circle of connections. A switch on each proxy's row turns it off for a while: nothing
  uses it by default, and its port stays, answering every client that the user switched it off
  (an agent with its address hears why), so switched on it comes back at the same address.
- Settings → Appearance: “Follow the system” with a theme for each of the system's looks, the light
  and the dark, either built-in or one of the user's own. The window starts in the right one, and
  a change of the system's look while Settings is open shows the theme being chosen there.
- Settings → Experimental: at an answer's end the agent may suggest the message you will probably
  send next, shown greyed out in the empty message box, where Tab puts it in to send or change; and
  it may offer a choice (a short question with two to four answers) as a card of buttons over the
  message box, where a click sends the answer as your message and any message you send takes the
  card away. Both come in the same answer, with no extra request; the marks never show in the
  answer, nor while it is written. Off as they come.

### Fixed

- OpenAI, DeepSeek, Groq, Mistral, xAI, Together AI and Fireworks as the chat's own server: their key
  was checked by the setup and then never sent with a message, and the requests had llama.cpp's
  fields, which such servers refuse. An address with a version of its own (`/v1beta/openai`,
  `/api/paas/v4`) is taken as it is. A field a model refuses (`temperature` of a reasoning model) is
  left out, and the request goes again without it.
- The stored API key goes only to the server it was entered for: after a change of address it used to
  go to the new one. Going back to the old address finds its key again. A llama.cpp started with
  `--api-key` gets the key entered for it.
- A chat no longer takes its model to another server (an OpenRouter model's name sent to Claude's API), and
  the companies chosen on OpenRouter for one model are not asked to serve another: not after a change
  of model in the chat, and not in a scheme's block or with the fallback model, which have their own.
- Chats and subagents on a cloud server no longer wait for each other: “One model request at a time” is
  for a server on your own computer.
- Stop ends the turn at once while the model is silent (it took a second and a half, and then as long
  as it takes to read the whole project for the list of changes, which now comes after).
- The window no longer stands still while an engine closes (after a change of settings, an edited
  message, an answer written again, the end of a scheme): for up to two and a half seconds.
- The chat stays where the reader scrolled to: with the middle button, with a finger, and with the
  smallest turn of the wheel, which the next words used to undo. The wheel over a list inside the chat
  does not stop the chat from following its end.
- A proxy chosen in Settings → Proxies covers what it says. For HTTP tools it was given only to the app's
  own network server: the user's own MCP servers, deep research and the pictures in answers went around
  it. For the browser it was missing while the app's Browser panel was switched off, and for pages read
  without a tab before the browser was open or after it was closed. For commands, Windows PowerShell's
  own requests (`Invoke-WebRequest`, .NET) and Node's `fetch` went around it, and a console already open
  did not notice a proxy switched on. The local network is reached without the proxy.
- The model menu stays inside the window: a long list (OpenRouter's, which comes in after the menu has
  opened) pushed its lower part, with “Refresh models” and the provider's settings, past the window's
  edge. A menu now keeps to its button, and a list in it gives way where the window is low.
- A subagent the agent left in the background tells it when it ends, as a background command does: the
  agent goes on by itself with the report (Settings → Agent), where it used to wait for the user.
- The row of a long list of tool calls that stays in sight while the list scrolls stops a little below
  the chat's top edge instead of touching it.
- The plan, deep research (with its profile) and the system prompt chosen in the Mode menu belong to
  the open chat; they used to change for every chat. A new chat starts as Settings say, which now have
  “Plan before acting” (Agent) and the system prompt of new chats (Prompts).
- What OpenRouter does when none of the chosen companies can answer (`allow_fallbacks`) is a choice of
  two right under them; it was a switch that looked like a part of the table below.
- OpenRouter's “First token” column showed milliseconds as seconds (“667 s”); it reads “0.67 s” now.
- A console already open no longer loses the proxy switched on meanwhile when the next command does not
  parse: PowerShell ran nothing of it, the proxy included.
- The browser of a chat closes with it whoever used it last; when a subagent had, only its tabs closed,
  and a browser closed before made the browser's server fail as it ended.
- The first letters typed right after “New session” are in the new chat's message; they used to be lost
  while it opened. A chat opened right after the app started goes on following its end.
- A single “~” in an answer (“~5 min … ~10 min”) no longer strikes through what stands between two of
  them; `~~words~~` still does.
- A long list of tool calls folds from anywhere in it: its row stays at the top of the view.
- Settings → Connection: the field clicked, or reached with Tab, after the address was edited has the
  focus; the page used to be drawn anew under the click.
- A subagent's task stays where it was scrolled to while its figures change, and its buttons are no
  longer replaced under the pointer.
- The words on a scheme's lines are in the colour of text, a size larger, and grow with the text size
  of Settings → Appearance: grey words on a grey line were hard to read.
- A file name in an answer is a link only when the project has that file (or the chat changed it):
  names an answer only mentions, such as files on another server, are plain code, not links that
  led nowhere.
- The chat's outline draws only its marks beside the chat's scrollbar: its own band of the view
  beside the scrollbar looked like a second one. The context breakdown block keeps its figures when
  a count fails or is not there yet (the failure is said under them) and is drawn anew only when its
  own figures change: it folded to one line and opened again while the agent worked.
- A model server's refusal is waited out instead of argued with. A request refused for too many
  requests (429), for a busy or failing server (5xx) or for no connection is asked again as it was,
  after 5, 10, 20 and 30 seconds, or as long as the server asks for. The answer shows one line,
  rewritten at each try, with the wait and the attempt; a provider that asks to wait longer than two
  minutes (a limit for the hour or the day) is not asked again, and the line says until when.
  Before, each refusal was told to the model as a broken step (“no tool ran”), written into the
  conversation and repeated at once up to eight times, after the client's own two quick retries:
  a free model's limit was spent in seconds. Subagents and context compaction wait the same way.
- `mcp_restart` finds a server named with dashes for underscores or the other way round
  (“system-master-server” for system_master_server).
- A call to a tool that does not exist names the tool meant when one is close: the same name
  without or with a prefix (“browser_get_page_screenshot” for get_page_screenshot), in another case
  or a close spelling.
- A screenshot a tool returned no longer breaks the calls made with it once the chat goes on: the
  picture was put right after its own result when the history was read again, so the results after
  it answered no call. It is laid out after all the results of its step, and only for a model that
  takes images.
- A picture the agent shows from a path with a space in it (`![shot](C:\…\Agent Sim\…\shot.png)`,
  as the browser's screenshots in the app's data folder) is drawn, not left as the line it was
  written in; so is a link to such a file. Code shows such a line as written.
- With OpenRouter, a chat keeps one session id across engine starts (kept in its engine folder,
  random, nothing of the chat in it), so its requests stay with the provider that holds the chat in
  its cache; each engine start used to begin a new session.
- The browser tells the agent why `headless` is always true in the app (its pages are shown in the
  Browser panel), instead of seeming to ignore `headless=false`.
- Settings → MCP servers: the fields of the server and rule forms have their labels above them, in
  the size of every other settings page, instead of the page's larger text pressed onto the input;
  Save and Cancel stand in a row apart from the frame's edge. Editing a server says which one, and
  Cancel (or its pencil again) closes the form, which then adds a server again; there was no way to
  close it but its “Add server” heading. Hidden servers are listed by name, each with its own
  Restore, instead of identical “Restore CLI configuration” buttons side by side; a server only
  Settings added goes for good when removed, rather than leaving a Restore that did nothing.
- Extension blocks, the context breakdown among them, have the app's slim scrollbars: a block's
  frame got the browser's wide light one, drawn over the numbers of a long list.
- With OpenRouter, the reasoning depth chosen in Settings → Model is sent; it was always “high”.
- In a short window a card over the message box (an approval, a question, a plan, a hunk review)
  shows what it is about: its buttons stand in one row that scrolls sideways, its frame is
  slimmer, and the message box keeps to a line or two while the card waits. At 1000×620 the
  command being approved lay under the buttons.
- A hunk review's long line can be scrolled to (its end was cut off by the frame); the background
  commands window cuts a long command with an ellipsis instead of pushing its buttons out of the
  window; the Changes tab shows each file's name whole with its folder under it, cut at its start,
  so files deep in one folder are told apart; prompt cards fit a small Settings window.
- A tool group (and a finished answer's folded work log) says how its calls went: a check when all
  went through; when some failed or were stopped, how many went through and how many did not, side
  by side (“✓ 28 ⚠ 1”); the warning alone only when no call went through. “Stopped” is no longer
  green. A subagent's tab over the chat shows when it
  failed, ran out of time or was stopped, and turns amber when no token came for a while; two
  subagents of one name have a tab each (pinning one pinned both).
- A long address or path breaks inside an error box instead of running out of it and widening the
  chat. The tab strip over the chat, the list of Settings pages and the console have the app's
  slim scrollbars (a wide grey one with arrows covered the active tab's line and broke a page's
  name in two). The chat's outline no longer lies on its scrollbar.
- A chat beside the open one says when it waits for an answer, with a button to answer it; a
  subagent beside the chat shows its figures, what its model does now and its buttons, as in its
  tab; the pane takes at most about a third of a narrow window.
- A new interface language redraws an open question, the side panel and the chat beside, not only
  the fixed labels. “Stop tool” shows only while a tool works. An answer cut off by the engine
  going away says “Cut off”. The main chat's status line says when no new token came for a while.
- Settings: Esc closes an open form (a server, a prompt, a webhook…) before the window, and an
  empty form opened and closed is not counted as a change. The webhook and channel forms say
  whether they add or edit, use the app's own lists and switches, and a form left open is gone
  after “Close without saving”. The modes on the Permissions page choose the default mode. The
  agent modes, “Auto” and the reasoning depths are shown in the interface's language, and the
  German, Ukrainian and French texts address the reader formally throughout. The list of pages is
  one Tab stop with the arrow keys inside; Enter in the search opens the first setting found and
  Enter in a new profile's name saves it.
- Smaller fixes on screen: labels and switches in the size of the rest of Settings (Permissions,
  webhooks, channels, Statistics, Appearance, Icons, Tray, About), select menus in the size of their
  fields, a chevron on every disclosure, the Agent page's last switches under a heading of their
  own, empty lists in one look, the setup's summary read whole, the Schemes template with room for
  its lines' words and opened readable in a narrow window (from its start; Fit still shows it
  whole), the narrow sidebar's name, icons and chosen-chats bar in one row, a workspace name using
  its whole row, the composer's permission name not cut, no empty band between the last message and
  the changed-files card, and a key asked for when another model is on the internet.

## [0.8.0] - 2026-12-11

### Added

- Settings → Experimental, “Reading sites through a hidden Chrome” (off): the network server's
  `http_request` gets `render`, which opens a page in a hidden Chrome that runs its scripts
  (leanpage). Every connection the page makes goes through a relay on this computer that checks
  it as the agent's own requests are checked and connects to the addresses it checked: scripts,
  frames and redirects reach neither cloud metadata nor this computer and the local network
  without the user's permission, and a name cannot answer differently to the browser. Chrome
  starts with the first such page, without the GPU, and closes after two minutes idle; while the
  setting is off the tool's description is the same as before. Nothing to set up: leanpage comes
  with the app. Under “Advanced”, instead of that Chrome, the user's own server with Firecrawl's
  API (`leanpage serve` on another machine, Firecrawl) and its key.
- Writing to a subagent while it works: a field under a subagent's transcript, in its tab, in the
  Subagents panel and beside the chat. The message waits for the subagent's current step to end (its
  tool call finishes, or the model stops writing) and joins the subagent's own conversation there as
  the main chat's messages do: at the end, with nothing before it rewritten, so a model server's
  cache of the earlier request holds. Reasoning is not cut off; a subagent already writing its
  report gets the message with that draft and goes on. Until the subagent has it, the message can be
  taken back; one the subagent never read (it finished, was cancelled or ran out of time or of model
  calls) stays in its transcript marked as not delivered. A message uses none of the subagent's
  model calls, and the limit still ends the run. The main agent reads in the subagent's result that
  the user wrote to it. It works for a subagent the main agent waits for, one in the background, and
  another model called as a subagent (one without tools gets the message after its answer, in the
  same conversation). It is on as it comes; Settings → Subagents, “Write to a subagent while it
  works”, switches the field off, for a model that takes a message in the middle of its report
  badly.

### Changed

- A finished agent turn stays in the history whole by default (Settings → Agent, “Do not shrink the
  context between messages”): its tool calls, their results and the answer. With only answers in
  the history, a model began to report work it never did after a few turns. Settings saved
  earlier take the new default once; switched off after that, it stays off.
- A `deny` or `ask` rule about a file also holds for a command that names the file or its folder
  (`run_command`, the chat's console): the command is asked about even where commands are
  allowed, and refused when the rule forbids reading. “Never write private/*” used to stop
  `write_file` and let a shell command write the same file.
- The browser server that comes with the app is browser-mcp 0.3.1, on leanpage 0.10. It has 37
  tools instead of 41: tools that did parts of one thing are one tool with an `action`
  (`browser_tabs`, `browser_frames`, `browser_dialog`, `browser_network`, `browser_storage`,
  `browser_save`), `browser_find_elements` lists a page's controls and `browser_get_page_info`
  stands in for `browser_get_context`. Every argument came along, but the old names are gone: a
  tool switched off in Settings → Tools and a permission rule that names one have to be set again
  under the new name. New tools: `browser_outline` (what can be clicked or filled in, with refs
  that work as selectors), `browser_fetch_page` (a page or a PDF as Markdown without the browser
  window), `browser_extract_data`, `browser_get_page_data`, `browser_list_site_urls`,
  `browser_crawl_site`, `browser_check_changes`, `browser_storage_state`, `browser_emulate` and
  `browser_route_requests`. `browser_get_page_content` reads only what a visitor of the page sees.

### Fixed

- On Windows the agent did not start beside langchain 1.6, which a new install from source gets:
  the chat stood at “Loading engine configuration”. Loading numpy, which langchain now imports
  with its agents, waits while a thread waits for a line on the program's standard input, and
  the engine reads the app's commands in such a thread. The commands are read from a copy of the
  standard input now, and the standard input itself is pointed at nothing; anything else that
  loaded numpy inside the engine waited for the app's next command the same way.
- The network server read a page with a table inside a table (any Wikipedia article) as
  “Error: IndexError”; such tables are now read without the column padding.
- Lines in Schemes go round the blocks instead of under them, and a link's words sit on a free
  part of its line, over the blocks: a block no longer hides how the work gets to the next one.
- The notebook's pencil opens the note under “Edit note” (it said “Add a note”), and a note is
  written in the window's whole body, with the text taking all of its height, instead of a small
  form at the bottom of the list.
- The cards over the message box (a question, the task list, a hunk review) no longer push it out
  of a small window: the chat keeps a few lines, a card scrolls inside with its buttons in sight,
  and the task list folds to one line while the agent waits for an answer.
- The “/” list works from the keyboard (arrows choose, Enter or Tab puts the command in the
  field), the model list shows every model, and Esc gives the keys back to the menu's button.
- The send key can only be Enter, alone or with a modifier: a plain letter there could no longer
  be typed. The Keyboard shortcuts page has its own description, shows keys as they read (Ctrl+,
  and Alt+↑), and the settings search finds them.
- A window keeps the keyboard: Tab goes round inside it, and Schemes, Tasks and the library take
  the focus when they open.
- Deleting a note, a model server profile, a library document, a queued task, a webhook, a
  channel, a scheme's block or a worktree asks first, in the window itself. Cancel in the trash's
  question no longer closes the trash; Esc asks before text typed in a message edit, the
  project's instructions or a note is thrown away; Esc in the first start keeps the language,
  look and size chosen.
- Settings pages whose buttons act at once say that Cancel does not undo them; Keyboard
  shortcuts and Tools have icons of their own, and the search field's hint fits.
- With a second chat open, the right panel opens over the chats instead of past the window's
  edge; its tabs stay on one row and its branch shows from the start. A chat at work spins in the
  sidebar, told apart from a new answer, and the bar of chosen chats wraps inside the sidebar.
- Answers show a task list's boxes, tables keep words whole (a long path breaks at its slashes),
  and a long line of code no longer runs under the copy button.
- Counts take the right plural forms, sizes are in the interface's units, and the last English
  labels in the interface are translated.
- The task board shows a command waiting for approval whole, a library document that failed says
  why in full, Schemes maximizes to the whole window with a tidy header, errors in webhooks and
  channels read as errors, and Enter in a scheme's task field starts the run.
- An MCP tool's approval shows every argument of the call whole, one row each. It showed them as
  one line cut at 300 characters, so the rest of what was approved stayed out of sight. The phone
  page and the notification channels get the same rows.
- A card of the task board that cannot show the whole of what would run (a long command, an MCP
  call's arguments) opens its chat instead of approving from the board.
- A typed question's second button says “Don't answer”: it said “Cancel”, while the agent went on
  without the answer. “Deny with a reason” asks for the reason in a card of its own, with “Deny”
  and “No reason”.
- An agent's answer that came without a single tool call is marked “no tool calls”: a model can
  report work it never did, and nothing told such an answer from a real one.
- After “Deny”, a deny rule or “Stop tool” the agent is told that this is the user's decision and
  that the same result is not wanted another way. A refusal at the engine's own card (a patch, a
  console command, a deletion) reached the model as “This action requires confirmation”.
- The loop guard takes a command run again for the same call whatever its description says: a
  model that numbered its attempts there ran one failing command thirty times unnoticed.
- A plan to approve is shown as it is written (its lists, its code, every line in its place), not
  as lines taken apart into facts. The engine's own approval card names the tool and shows each
  argument whole; a patch used to be one line with “\n” in it.
- Plan mode chosen in the app takes the agent's plan at once, and after a plan is approved the mode
  picker shows the mode the agent really has.
- An MCP tool's result is shown as its text, not as a Python list with quotes and “\n”.
- “Continue” after “Stop” asks for the next words only, what the continuation repeats at the seam
  is taken out, the two parts read as one text, and a stopped answer no longer carries a mark that
  models copied into their own.
- Research mode reads Wikipedia again: the app names itself the way Wikimedia's robot policy asks
  (every page was refused with 403).
- The cache mark no longer says “another chat took the cache” after an answer with reasoning, nor
  “the tool list changed” after a compaction.
- A turn that begins with a full context no longer asks the model for the same summary twice. An
  attempt that cannot make the context smaller is not repeated by the turn's next steps until the
  context has grown, and old tool results that can be folded are folded instead of ending in
  “nothing to compact”.
- A short answer shows the server's own speed, or none, instead of “0 tok/s”, and a chat's speed
  counts the reasoning it is timed with; the texts of a turn's steps are kept apart in its record.

## [0.7.2] - 2026-12-09

### Changed

- The builds come with Qt 6.12 (PySide6 6.12.1) and paramiko 5.1 for SSH: a post-quantum key
  exchange where the server offers one, and no more SHA-1, so an SSH server that offers nothing
  newer (only very old ones) cannot be reached. The network server runs on curl-cffi 0.17.
- Settings → Connection says where the API key is kept: Windows DPAPI, the system keyring, or, on a
  computer without a keyring, settings.json that only your user account can read, with how to move
  it into a keyring.

### Fixed

- “Choose” beside the engine's Python in Settings showed an error instead of the file dialog.

## [0.7.1] - 2026-12-09

### Security

- A project's own git settings no longer run programs when the app looks at the project: the
  app's git commands turn off `core.fsmonitor`, and its diffs use no external diff tool or text
  converter. In “Accept edits” a change inside `.git` asks first.
- Paths on another computer (`\\server\share`, `//host/…`) are refused before anything is opened:
  on Windows, merely looking at such a path sends your sign-in to that computer. This holds for the
  agent's file tools and permission rules, for pictures and media in the chat and for the
  project's instructions file, which is also not read through a link that leads outside the project.
- Permission rules hold for every tool of their kind. A rule that refuses a path, or asks before it
  is written, covers `write_file`, `edit_file`, `multi_edit` and the files an `apply_patch` names; a
  rule on reading covers the tools that write as well; `grep_search` leaves out the files the rules
  block; a `run_command` pattern covers the terminal tool. A tool switched off in Settings stays off
  for subagents and after the MCP servers reload.
- A file that changed while its approval was open is not overwritten: the agent is told to read it
  again.
- A model judging a subagent's approval approves only with an answer that starts with its verdict:
  an “ALLOW:” quoted from the command, or one in its reasoning, no longer counts.
- Research takes as seen only the addresses from MCP tools (a search, the browser) and from your
  answers, not ones in a file or a command's output that the model could have written itself; and
  it reads a page only from the address it checked, so a name that turns into a local address a
  moment later is refused.
- A settings file no longer carries hooks, MCP servers and their settings, schedules, permission
  rules and mode, or the terminal's shell, and schemes come without their commands. Importing one
  that points the chats at another server clears the key stored here instead of sending it there.
- Each secret has its own slot in the system keyring: saving a channel's token or a profile's key
  can no longer replace the main API key. The terminal and the console start without the app's
  keys in their environment.
- The setup check, the research test and the list of models send a stored key only to the address
  it was saved for, and follow no redirect with it. The values of MCP servers' environment and
  headers reach the page masked.
- Webhooks and the phone page check the token before they read a request, refuse a negative length
  and drop a connection that stalls for 20 seconds.
- An update is downloaded only from this project's own releases on GitHub.
- The agent's internet tools no longer reach this computer or the local network unseen: a page the
  agent reads cannot send it to the router, a NAS or a local model server. The first time the agent
  wants such an address, a card names it and asks: once, for the rest of the session, or always.
  Addresses allowed always are listed in Settings → Permissions → Local addresses, where you can add
  your own (`nas.local`, `192.168.1.20:8080`, a network such as `192.168.1.0/24`) or take them away.
  Full access does not ask; cloud metadata and link-local addresses stay blocked. Every redirect of
  a download is checked like the first address, and so is a proxy the agent names; a name whose
  address cannot be checked is refused, and the request goes to the very addresses that were
  checked.
- The browser server opens local files (`file://`) and uploads files only from the project, its own
  downloads and screenshots and the folders in `BROWSER_MCP_FILE_ROOTS`; it shows no folder
  listings, and downloads are off while a local page is open.
- desktop-pilot never clicks or types in the app's own windows (its approval cards and Settings).
  Typing stops when another window comes to the front, and while the emergency stop is on, the open
  windows are not listed. It starts without the current folder on Python's path, and `launch` looks
  a program up by name only outside the project, so a file in the project can stand in neither for
  one of its modules nor for a program.
- The Windows installer no longer deletes the whole folder it was installed in when it is
  uninstalled, only its own `app` and `runtime` folders, and it refuses a folder that already holds
  other files.
- Release builds take only the files git tracks, and every one of them passes the commit check; the
  AppImage tools are pinned with their checksums, and the workflows leave no token in the checkout.
  The commit check finds more kinds of keys (cloud providers, notification webhooks, private keys,
  keys named in settings files), reads UTF-16 files and stops binary files that are not pictures,
  fonts or media.
- Release builds install exactly the package versions in `packaging/locks/`, each file checked
  against its sha256 and only as a ready-made wheel, so a package replaced on PyPI cannot slip into
  a build (`python packaging/lock.py` writes the locks again). Every action the workflows use is
  pinned to a commit, and each released file gets GitHub's signed build provenance:
  `gh attestation verify <file> --repo NjProVk/workroom-agent` shows that this repository's release
  workflow built it.

### Changed

- The servers that come with the app are browser-mcp 0.2.0 and desktop-pilot 0.2.0. The browser
  server now runs on leanpage, installed from PyPI with its other packages, instead of a browser
  engine copied into it.
- The MCP servers of a chat start side by side, so a chat waits for the slowest one rather than for
  all of them in turn. A tool call that gets no answer within an hour ends with an error; a
  server's `call_timeout` in `mcp_servers.json`, or `AGENT_SIM_MCP_CALL_TIMEOUT`, sets another limit
  (`0` for none).
- A RAG import leaves out files over 20 MB (`AGENT_SIM_RAG_MAX_FILE_MB` sets another limit).
- `psutil` is installed with the app: on macOS and Linux the shell tool now finds what a command
  left running and stops it.
- Dependabot also proposes updates of the Python packages of the app, the engine and the network
  server, beside those of the workflows' actions.

### Fixed

- Stop answered “n” to a question that wanted words, and the agent took it as yours. An approval
  is refused, a question gets an empty answer, and a card answered after the stop is ignored.
- An approval card cut a long command short; it now shows the command whole (up to 4,000
  characters), on the phone and in the channels too.
- A click on a card that had just appeared under the pointer answered it unseen: a click on another
  card within 0.6 seconds of an answer is ignored, while a key (1–9) answers the card in view.
- A message sent to a chat after its first turn used the default model and permission mode instead
  of the chat's own.
- What commands changed is taken when the turn ends, so the files under the answer and “Revert”
  include it, the terminal tool's commands too. “Revert” puts back all of a turn's files or none of
  them, and refuses a turn whose list of files is incomplete.
- A file in another encoding, or with Windows line endings, keeps them when the agent edits it; and
  every write goes through a temporary file, so a failure leaves the old file whole.
- A tool call cut off by the model's output limit is refused with a note instead of running with
  half its arguments; after a steering message or a tool error, every call of the model's last
  message gets an answer.
- A file read is capped by the model's context as well as by the setting.
- A command with a line break or a single `&` was judged by its first part only: every part is
  judged now, and a command with `$`, backticks, redirections or brackets is never allowed by a
  rule without asking.
- Streams with Windows line endings lost events, and an error answer to a continuation request was
  read as text.
- Background commands stop with the engine; on macOS and Linux a stopped command's child processes
  stop with it, and so does what a finished command left in its process group.
- A chat could stay unsaved after a failed write: the write is retried, the writer starts again if
  it stopped, and a large chat that is running is saved every 15 seconds.
- Settings are written to a temporary file and swapped in, with the previous copy kept: a damaged
  settings file is set aside and the previous copy is used.
- Model servers: restarting a profile stops a process that still runs; the command line is split as
  Windows splits it, the Strata launcher runs directly, and arguments with `&`, `|`, `%` or brackets
  are quoted in the shown command.
- Closing the terminal stops the command's whole process group on macOS and Linux, and the output of
  a closed terminal no longer appears in the next one.
- Research slowed down on large sites while keeping its lists of pages and links.
- Project library: a document that failed to import leaves no copy behind, and removing one removes
  all of its files.
- A webhook whose chat took long to start answered with an error, and a retry started the task
  twice; it now answers that the task is starting.
- A task a slash command hands to a new chat was read there as another slash command.
- In “Accept edits”, “Check before the answer” no longer runs changes nobody approved: a note says
  to run it from the chat's menu.
- Phone page: tapping an offered answer sent nothing; “Revert” put back whichever turn had ended
  last, even one the phone had not shown; a link with `%` in its address broke the page.
- A picture pasted into one chat's message went with the next message of another chat.
- An icon named like `constructor` in a visual stopped the answer from showing.
- Builds carry the format guides the app hands to an AI (channels, extensions, schemes, webhooks,
  themes); the scripts in the light archive unpack executable on macOS and Linux, and `setup.sh`
  makes the commit hook executable.
- RAG reads UTF-16 files without a byte-order mark and text in Windows code pages as it is, and
  finds a file's documents directly instead of reading every passage of the base.

## [0.7.0] - 2026-12-08

### Added

- Settings → Model servers. A profile starts a model server on this computer: the app runs its
  command, shows whether the server answers, keeps what it prints, and stops it when the app
  closes; a profile can start with the app or be left running. For llama.cpp, Strata, Ollama,
  LM Studio, KoboldCpp and vLLM you pick a ready setting (one chat with the whole context, several
  chats and subagents, little video memory, processor only), the program, the model and the
  context, and the app writes the command and shows it as it will run; “Write the command myself”
  gives it to you. The program and the models are looked for on this computer (where the profile
  says, on PATH and where installers put them), and a model is picked from a list: Strata's own
  models, named by its family and build and asked with its commands that change nothing; Ollama's
  models; GGUF files from LM Studio, Hugging Face, llama.cpp's cache, Strata's data folder and the
  folders the profiles use; Hugging Face's models for vLLM. The file of a model's vision part
  (`mmproj`) is found beside the model, and the page says when it is missing. A command can run
  once the server answers, to load a model. “Use for chats” points the chats at the profile's
  address. Profiles are not carried in a settings file.
- Settings → Experimental, “Task queue” (off). “Tasks” in the sidebar holds tasks the agent does
  one after another, each in a chat of its own: a text, a project folder, a model, a permission
  mode. It starts now or at a set time; a failed task is noted and the next one starts, and a task
  that asks for an approval is set aside while the queue goes on (or the queue stops and waits,
  as you choose). A digest shows what became of each task. The queue is kept across restarts.
- Settings → Experimental, “Task board” (off). The chats in columns by what they are doing: in
  the queue, working, waiting for you, done. An approval is answered on its card.
- Settings → Experimental, “Check before the answer” (off). A project's own commands (a linter,
  tests, a build) run when the agent ends a turn there. What fails goes back to the agent to fix,
  as many times as the project allows, and the answer carries the result; notifications, the
  queue and webhooks wait for it. A line that is an http(s) address is a check of your own.
- Settings → Experimental, “Project library” (off). Documents the agent answers from: PDF, Word,
  text, Markdown and web pages, read into passages that keep their page and heading. The agent
  searches them (`library_search`, `library_read`, `library_list`) and cites what it uses as
  `[1]`; the cited passages are listed under the answer. The search is by words, by meaning
  (vectors from an embeddings address you name) or both. PDF files are read with `pypdf`, now
  among the app's packages.
- Settings → Experimental, “A page for a phone” (off). A small page on the local network: the
  chats, an approval to answer, a message to the agent, stopping a turn, the changed files. A
  phone is let in by a six-digit pairing code shown on the computer (also as a QR code), and its
  access can be taken back; phones can be limited to looking. Plain HTTP, for your own network.
- Answers read aloud (Settings → Voice input, off). A button under an answer reads it and a second
  press stops; code, links and tables are skipped. System voices speak on this computer, and a
  browser's online voices are not used; or name a speech server with an OpenAI-style address, and
  the text goes only there. Each new answer can be read at once.
- Your own slash commands (Settings → Commands). A command is a name and a text with places for
  what is typed after it (`{{args}}`, `{{1}}`, `{{2|default}}`, `{{project}}`, `{{file}}`,
  `{{date}}`). It sends the text to the chat, puts it into the composer, starts a new chat with
  it, or has the agent hand it to a subagent.
- Pinned messages. “Keep when compacting” on a message makes every summary carry it word for
  word; up to 30 in a chat.
- Settings → Agent, “What compaction keeps”: your standing word on what a summary keeps in full
  and what it shortens. `/compact` followed by text says it for one compaction.
- The messages a summary replaces are saved in full in the chat's folder, and the agent is told
  where to search them (Settings → Agent, on).
- Settings → Experimental, “Hide secrets from the model” (off). Keys, tokens and passwords in
  what the model is sent are replaced by placeholders and put back in what it answers, so
  commands and files get the real values. By default only for models outside this computer and
  its local network; local models can be included. Your own texts and patterns can be added.
- Settings → Experimental, “Compaction summary through the chat's cache” (off). When the context
  is compacted, the model is asked for the summary at the end of the chat's own last request, so a
  model server with the conversation in its cache reads only the question, and the chat's cache
  stays in place. Without room left in the context, or when the model calls a tool instead of
  writing, the summary is written the usual way. The compaction's step in the chat says which way
  was used and how many tokens were read anew.

### Changed

- A compaction summary has a section for leads (things noticed and not yet followed up) and lists
  the files where large tool results are saved. A cleared tool result that was saved to a file
  keeps the file's path.
- A tool result too large for the model is always saved whole to a file, with its start in the
  agent's hands, whether automatic compaction is on or not. With compaction off a result comes
  whole up to about 20,000 tokens (a quarter of a smaller context window), a larger one shows that
  much of its start, a batch of calls takes at most half the context, and results that do not fit
  into what is left of the context are shown shorter. With compaction on nothing changes: a short
  preview and the file.

### Fixed

- Each new message in a chat made the model server read the whole conversation again (with
  Strata, or llama.cpp on a hybrid model, a long chat took minutes before the first word). The
  history now keeps the user's message as the turn sent it, with its plan and the working memory,
  so the next request starts with the last one and the server reads only what is new. The working
  memory added to a message covers the last turn; the turns before it are in the history already.
- A finished answer with a note after its text (foreign-script words taken out, a message that
  came too late for the turn) showed all its steps instead of folding them into “Work log”.
- A turn stopped by the user showed the engine's own note “Task completed. [Interrupted by
  user …]” as its answer.
- The context breakdown in Activity reloaded when a turn ended, and pinning Activity beside the
  chat left it empty until the next turn.
- In the side panel, “Back” scrolled away with a long page (diagnostics, a file, a diff).
- The offered answers of a question, its countdown and its note touched the card's edge and each
  other.
- Schemes: a link's words sat under other lines and away from their own when a block moved; they
  now sit at the middle of their line, over every line.
- The Strata desktop app's own address (where `/health` is a web page) is recognized as Strata by
  its list of models.
- Two calls of the same tool in one step could show each other's results in the chat.
- Strata reports a call's token counts twice; each call was counted twice and could be marked as
  having lost the server's cache.
- A command that waited for an approval counted files another chat changed meanwhile as its own.
- The phone page: a stopped turn reads as stopped; an approval cannot be sent twice; the button
  that puts a turn's files back goes once it has; the answer's code blocks are set apart; the
  page has an icon. The Qt window's channel script is no longer asked for in the browser window.
- With automatic compaction off, a result from an MCP server went into the context whole,
  whatever its size, and could overflow it.
- A goal check right after `/compact` goes on from the chat's own conversation, not from the
  request that wrote the summary.
- One translation of the guide showed “§” where code marks belong.

## [0.6.0] - 2026-12-07

### Added

- Research has its own tab in Settings. A profile says what the research is for: its purpose in
  your words, the depth, the form of the answer, where to search, sites to prefer or leave out, and
  whether the project's files come first. Six profiles come with the app (general, technical,
  scientific, comparison, news, OSINT); change them or add your own, and switch the profile in the
  Mode menu.
- Search services. DuckDuckGo, Wikipedia, arXiv, OpenAlex, GitHub and Stack Overflow are built in
  and need no key. Add your own as an address with `{query}` in it: a SearXNG of yours, a paid API
  or a site's search, with ready forms for SearXNG, Brave Search, Tavily, Google, Kagi and Exa and a
  Test button. A key is stored protected and goes only to its own service.
- In research the agent has its own tools: `web_search` runs several queries at once, `read_pages`
  reads several pages as clean text (or only the passages about a question), `research_note` and
  `research_notes` keep findings with quotes outside the context, where compaction cannot lose
  them. The app checks each quote against the page it is said to come from.
- The research brief. Before the first search in a chat the agent shows how it understood the
  question, what it will find out and where it will search. Start it, pick another depth or write
  what to change, in the app, in Telegram or in a channel; the search does not work until you
  answer. A profile can switch the brief off, and runs nobody watches go without it.
- Media in answers. An image, a GIF, a video or a sound the agent names by a path or an address is
  drawn in the chat; pointing at it shows a magnifier, and a click opens it in the middle of the
  window. GIFs can stand still until opened (Settings → Appearance). A file on the web is fetched
  by the app, by default only after your click; the page itself still loads nothing from other
  sites.
- A Sources tab in the side panel of a chat that researched: every page the agent read, whether
  the answer uses it, the notes that cite it and whether their quotes were found on the page;
  below, the notes and the queries. The list copies or saves as Markdown with links.
- A picture a tool returns (a screenshot) opens in the same viewer as media in an answer.
- An Experimental tab in Settings for things that are being tried out. Each has a switch of its
  own, off as it comes, and shows its settings only while it is on.
- Foreign scripts in answers (Settings → Experimental, off). A Chinese or Cyrillic word that a
  local model drops into an answer in another language is cut out as the answer streams, and the
  answer goes on from there: the word reaches neither the chat nor the history. Which scripts are
  yours is taken from what you write in the chat; quotes, translations, code and lines of their
  own are left alone. A call whose file name or command has look-alike letters of another
  alphabet is held back once. The statistics count such words by model.
- A page is opened only if its address appeared in search results, on a page the agent read, in a
  tool's result or in your message, so an address the model made up is refused. Pages cannot send
  the agent into your local network. A link in the answer that appeared nowhere during the research
  is pointed out in the chat.
- A notebook for each project (Settings → Agent, on), next to the one shared by all projects: the
  agent's working notes about the code and the task, which stay when the context is compacted and
  in later chats of the project. The notebook window switches between the two.
- “Answer now” on a running subagent's tab, beside “Stop subagent”: the tool it is running is
  stopped, its further tool calls are refused, and it writes its report from what it has. The task
  is not cancelled, and the main agent gets the report as usual.

### Changed

- Research no longer replaces the system prompt: the agent keeps its usual prompt, tools and MCP
  servers and gets the research rules and tools on top. The switch moved from Settings → Agent to
  Settings → Research.
- Notices in the app no longer cover what you work in: in the chat they appear just above the
  message box, or above a menu open over it, and with Settings or Schemes open, under the window or
  above its footer; with no room there, under the header. A click or their × closes them, they stay
  while the pointer is over them, and a notice of the same kind (research on, then off) takes the
  place of the one before. Switching research in the Mode menu shows no notice: its switch shows it.
- The number on the Mode button counts what is switched on there (research, a system prompt)
  and no longer a plan that is switched off; the button's tip still says so.
- The task list above the message box becomes one line once every task is done, goes away when
  the turn ends and does not come back with the next message.
- A note's edit and delete buttons sit in its title line, so its text has the whole width.
- A tool call in a subagent's messages shows its description in full while the row has room.
- While a visual is still being drawn, the empty button beside “copy” is no longer shown.
- The list of pages in Settings can be made wider or narrower by dragging its edge (or with the
  arrow keys on it; a double-click resets it), and its width is kept. It also grows with the text
  size, and a long page name wraps instead of running out of the list.
- A picture opened in the middle of the window closes on a click on it, as on a click beside it:
  it no longer shows a second magnifier. Full size is a button above a picture larger than the
  window.
- Project instructions added to the context are the file's text as it was when the chat began;
  when the file changes later, the agent gets what changed with the next message.

### Fixed

- A message that waits for the agent's step to end had its “take back” and “send now” buttons
  hidden: they were never shown, pointed at or not. They are plain buttons on the message now. A
  message taken back brings its pictures and dropped files with it; they used to be lost.
- The model server read the whole conversation again where nothing called for it:
  - the note about the project's notes file is the same whether the file exists or not, so the
    agent creating the file no longer changes the system prompt;
  - with project instructions in the context, an edit of the file (the agent's own included) no
    longer changes the system prompt;
  - a turn the app starts itself (a background command ended, a waiting message, a goal, a
    schedule, an answer written again) keeps the system prompt chosen for the chat; it used to
    drop it for that turn and bring it back with the next message;
  - “Answer again” and a message edited and sent again cut the engine's memory at that message
    instead of rebuilding it from the chat, so everything before it stays in the server's cache.

## [0.5.5] - 2026-12-06

### Added

- Visuals in answers (Settings → Agent, on): the agent can draw a mockup, a diagram, options side
  by side or a small chart right in its answer, in your theme's colours and with the app's icons.
  Buttons in a visual put a reply into the message box, after what you have typed; you send it. A
  visual runs in a sandbox that reaches neither the app nor the internet, and its code is one click
  away. Every request carries about 130 tokens for it; the rules for drawing come only when the
  agent draws.
- The agent can say in a few words what a console command is for ("Dev server for the site"). Those
  words head the command in the chat and in the list of background commands, and are a line above
  it on the approval card; the command itself is always shown too.

### Fixed

- A command's approval card read "timeout None s" when the agent gave no time limit; it now says the
  limit the command really gets.

## [0.5.4] - 2026-12-06

### Changed

- Under the prompt, "Plan", "Research" and "Prompts" are one **Mode** button. Its menu switches
  planning and deep research on and off (it stays open while you do) and chooses the system prompt;
  the number on the button counts what differs from the usual.
- The chat column and the prompt box grow with the text size, so a larger text keeps the same
  layout: the model and the send button no longer drop to a second line.

## [0.5.3] - 2026-12-05

### Fixed

- In Settings a field, a button or a note right under a switch sat on the switch's line (the update
  check, the console's fields, the time limit of other models, the compaction threshold and more).
- The switches under the prompt (research, the chosen prompt and the others) ran under the model and
  the send button in a narrow window, at a large interface scale or with large text; they now go on
  to the next line.
- At a large interface scale the layout for a narrow window did not apply, and the right panel went
  past the window's edge. Where the chat and the panel do not fit side by side, the panel now opens
  over the chat.
- A long folder name in the top bar ran under the tabs in a narrow window; it is cut short, and in a
  very narrow window only the folder's icon stays.

## [0.5.2] - 2026-12-05

### Added

- Branches of their own (Settings → Agent → Where new chats in a git project work): each new chat
  on its own branch, or a workspace's chats on one shared branch, in a separate folder (a git
  worktree in the app's data folder). Parallel chats never mix and the project's working copy
  stays as you left it. The chat's header shows the branch; its menu merges it into the project
  (a conflict is taken back) or deletes it with its folder. Schemes and webhooks have the same
  switch for each run, and their Git step then commits and pushes that branch.
- An approval nobody answers in a run nobody watches (a webhook's, a scheme's without you or from
  a webhook) is denied after a time set in Settings → Agent (30 minutes unless changed), so the run
  goes on instead of hanging; the chat and the notification channels say so.

### Changed

- The agent's prompts match the engine: tools are called natively (no XML in text), independent
  calls may go together, the agent finds out what it can before asking and asks when the choice is
  yours, and it verifies what the result depends on instead of always looking things up online.
- The sidebar keeps its chats in sight in a short window or at a large interface scale: the links
  below them turn into a row of icons.

### Fixed

- The cloud API key could be read by the agent's commands and hooks from their environment.
- The Git step after a webhook or a scheme committed and pushed everything changed in the folder,
  your own uncommitted work and files never meant for git too; it now commits only what the run
  changed and says what it left out.
- A scheme read "false" or "no" written as a string in a block's handoff as yes.
- A webhook call with `"wait": true` and a timeout that is not a number started the run and then
  dropped the connection; it is now refused before anything starts.
- Approvals through ntfy: each button carries its card's one-time token, a guessed card key
  approves nothing, the channel's answers switch is respected, and on ntfy.sh answers need an
  access token.
- The agent's notification tool was offered only with Telegram set up, not with a notification
  channel that takes the agent's messages.

## [0.5.1] - 2026-12-04

### Added

- Interface scale (Settings → Appearance): everything larger or smaller, from 70 % to 200 %, as a
  browser's zoom does. The first-run setup's first step tries the scale and the text size on, with
  a sample of how a chat reads.
- A scheme's panel says how the scheme starts (by hand, or from another program by webhook) and
  makes the webhook for it in one click, switching the webhook server on, with its address, its
  token and a ready Python and curl example. It also says what the Finish card will do, one click
  from it. The start block shows when a webhook starts the scheme.
- The Settings and Schemes windows resize from any edge or corner, not only the bottom-right one.

### Changed

- Text size goes from 10 to 24 (was 12 to 20).
- A click beside the Schemes window, or a key for another window, no longer closes it; closing it
  with changes not saved asks first (keep editing, close without saving, save and close).

### Fixed

- Text size did nothing while a theme of your own was on: the theme's own size won.
- The console's time limit for the agent's commands stayed at 600 seconds whatever was set.
- Some fields kept the browser's own look (the hook's time limit, the skill address, check boxes
  in channels, webhooks and schemes), and the scheme panel's switches were larger than its fields.
- The skill address and the skill search ran together on the Skills page.
- The chat's bookmark button sat in the middle of its header, and the header's buttons moved when
  the changes button came and went.

## [0.5.0] - 2026-12-04

### Added

- A webhook can run a scheme instead of the agent (Settings → Webhooks → What a call runs). The
  scheme works in its own folder with its own blocks, checks and steps after the work; the call's
  message, files and data, with the webhook's instructions, become its task, and the status address
  follows the scheme. For example, a parser on a server that breaks posts its log, a scheme fixes
  it, checks it by running it, pushes the fix, puts it back on the server and tells your phone.
- Internet access for the agent comes with the app: the `network` MCP server (`http_request` turns
  pages into clean text and pretty-prints JSON, with redirects, retries, proxies and cookie
  sessions; `dns_lookup`; `check_internet`). Cloud metadata addresses are always blocked. It is on
  after the first-run setup unless unticked there, and in Settings → MCP servers; its tools add
  about 2,000 tokens to every request.
- Strata among the first-run setup's servers. It answers on llama.cpp's address; the setup tells
  the two apart by the server's `/health` and picks Strata's own settings.

### Changed

- The prompts no longer take one tool for granted: deep research opens pages with whichever web
  tool the agent has (`http_request` or the browser) and says so when it has none.

### Removed

- The engine's old wrappers over an outside network server (`agent_sim/tools/internet.py`), which
  worked only where that server's code sat beside the engine.

### Fixed

- An open schemes window shows a run that a webhook started at once, without being opened again.
- A block that answers another block's question keeps its own system prompt: it knows its place in
  the scheme, and the model server can reuse the start of the conversation.
- The cache badge names the real reason a request was read again: the last turn's tool calls left
  the history (as Settings → Agent describes), its reasoning was dropped, or the server gave its
  cache to another chat, instead of "compaction or an edited message".
- A scheme block's chat shows what the block handed on, as a quote, instead of the handoff's JSON.
- The push after a webhook or scheme run works on a branch that was never pushed: it goes to origin
  and tracks it.
- The list of chosen tools in a scheme block's settings is no longer squeezed flat when the panel is
  short.

## [0.4.0] - 2026-12-03

### Added

- Release builds for Windows (installer and portable zip), macOS (Apple silicon and Intel) and
  Linux (AppImage and tar.gz). Each one includes Python, so nothing else has to be installed. A
  source archive is available for running on your own Python.
- First-run setup: language, model server (found on this computer or a cloud provider), project
  folder and a first task.
- Notification channels: ntfy, Gotify, Pushover, Slack, Discord, Mattermost, e-mail, Lark, Feishu,
  Matrix, Zulip and a generic webhook. Two-way channels can answer approvals and the agent's
  questions. A new channel is one Python file.
- Webhooks that start the agent from other services. `main.py --server` runs the app without a
  window.
- Schemes: several agents in one workflow, each block with its own model, prompt and tools, and
  conditions between blocks.
- Console mode: `main.py --cli` (`start-cli`, or `workroom-cli.cmd` in the Windows builds) runs the
  engine in a terminal.
- Interface, engine messages, built-in extensions, README and user guide in 15 languages: English,
  العربية, বাংলা, Deutsch, Español, Français, हिन्दी, 한국어, Polski, Português, Русский, Українська,
  اردو, Tiếng Việt, 中文.
- Extensions can ship their own translations (`locales/<language>.json`, read with
  `Workroom.t(key)`).
- `ask_user` is now built into the engine, so the agent can ask questions (with one-tap answers)
  without a separate MCP server.
- A browser MCP server, [browser-mcp](https://github.com/NjProVk/browser-mcp), comes with the app.
  The agent drives the installed Chrome, Edge or Chromium (pages, forms, frames, screenshots, the
  network log, downloads) on Windows, macOS and Linux, and the browser tab shows the same pages.
  Fingerprint protection is on by default; Settings → Browser can switch it off. The browser itself
  is off until you switch it on, on the last page of the first-run setup or in Settings → MCP
  servers: its tools add about 5,000 tokens to every request.
- [desktop-pilot](https://github.com/NjProVk/desktop-pilot-mcp), an MCP server that lets the agent see
  and use the desktop (screenshots, accessibility trees, mouse, keyboard and windows), comes with the
  app on Windows and Linux. It is off until you switch it on in Settings → MCP servers.
- A deep research switch next to "Plan" under the prompt.
- Statistics: hovering over a day's bar shows its numbers, and clicking it limits the cards below
  to that day.
- Update check against GitHub Releases, and settings export and import (secrets are left out).
- New logo, used for the app icon, the installers, the window and the README. The welcome screen
  shows an animated version unless the system asks for reduced motion.
- Five more themes: Polar Pulse, Signal Orange, Graphite & Ultraviolet, Night Edition and Quiet
  Graphite.
- Apache License 2.0.

### Changed

- Desktop notifications are shown by the app itself, with its name and icon. Clicking one opens
  the chat in the app. Before, they came from the browser, and a click opened a browser page.
- The built-in light and dark themes use the colours of the new logo.
- "Context breakdown" now matches the model server's token count. It also shows how much the last
  turn's tool calls and results took: they stay visible in the chat but are removed from the
  context when the turn ends, unless "Do not shrink the context between messages" is on.
- Deleting a theme asks for confirmation.
- The engine is now part of this repository (`agent_sim/`).
- Approval cards, questions and notices from the engine use the interface language.
- English is the default language; the first-run setup picks the system language.
- Voice input detects the spoken language by default.
- Guides meant for other AI tools (extensions, channels, webhooks, schemes, themes) are in English
  only.
- Engine: LangChain 1.5. The context size is read from llama.cpp, and sampling settings come from
  the app's settings.
- The browser tab works with any copy of browser-mcp, whatever its folder is called, and the guide
  and Settings call the browser server by its name in Settings, `browser`.

### Removed

- The separate Linux transfer archive (`build.bat`, `packaging/linux`): every release has Linux
  builds, an AppImage and a folder with `install-desktop-entry.sh` for the applications menu.

### Fixed

- The taskbar icon on Windows was blurry: it was the page's 16-pixel favicon scaled up. A pinned
  taskbar button now starts Workroom Agent instead of the browser.
- The two text boxes in Settings → "Stop thinking" were unstyled.
- After dragging the chat's scrollbar and releasing it over an extension block or the browser tab,
  the chat kept scrolling with the mouse.
- Text typed while a chat was still loading was replaced by the chat's saved draft.
- "Accept edits" mode still asked before file edits.
- Stopping a command did not wait for its child processes.

## [0.3.0] - 2026-11-27

### Added

- First version in this repository: the desktop workspace for agents on your own GPU, with
  approvals, the turn timeline, changes and undo per turn, themes, extensions and the browser tab.

[Unreleased]: https://github.com/NjProVk/workroom-agent/compare/v0.14.1...HEAD
[0.14.1]: https://github.com/NjProVk/workroom-agent/compare/v0.14.0...v0.14.1
[0.14.0]: https://github.com/NjProVk/workroom-agent/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/NjProVk/workroom-agent/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/NjProVk/workroom-agent/compare/v0.11.1...v0.12.0
[0.11.1]: https://github.com/NjProVk/workroom-agent/compare/v0.11.0...v0.11.1
[0.11.0]: https://github.com/NjProVk/workroom-agent/compare/v0.10.1...v0.11.0
[0.10.1]: https://github.com/NjProVk/workroom-agent/compare/v0.10.0...v0.10.1
[0.10.0]: https://github.com/NjProVk/workroom-agent/compare/v0.9.1...v0.10.0
[0.9.1]: https://github.com/NjProVk/workroom-agent/compare/v0.9.0...v0.9.1
[0.9.0]: https://github.com/NjProVk/workroom-agent/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/NjProVk/workroom-agent/compare/v0.7.2...v0.8.0
[0.7.2]: https://github.com/NjProVk/workroom-agent/compare/v0.7.1...v0.7.2
[0.7.1]: https://github.com/NjProVk/workroom-agent/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/NjProVk/workroom-agent/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/NjProVk/workroom-agent/compare/v0.5.5...v0.6.0
[0.5.5]: https://github.com/NjProVk/workroom-agent/compare/v0.5.4...v0.5.5
[0.5.4]: https://github.com/NjProVk/workroom-agent/compare/v0.5.3...v0.5.4
[0.5.3]: https://github.com/NjProVk/workroom-agent/compare/v0.5.2...v0.5.3
[0.5.2]: https://github.com/NjProVk/workroom-agent/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/NjProVk/workroom-agent/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/NjProVk/workroom-agent/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/NjProVk/workroom-agent/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/NjProVk/workroom-agent/releases/tag/v0.3.0
