# Locks: files closed to the models

A lock closes a file, a folder or a pattern (`*.pem`) to AI models. It works like `.gitignore`, with one
difference: an ignore list asks the agent to look away, a lock checks what is sent to the model.

Locks are off as the app comes. Switch them on in Settings → Locks, or right-click a file in the project
panel and choose "Close to AI".

## Who may read a closed file

| The model | What it gets |
|---|---|
| Runs on someone else's server | Never the content. `[[LOCKED: path]]` stands in its place |
| Runs on your computer or your local network | What the lock says: ask you first (the default), read without asking, or nothing |

Your own programs may still use the file: a build reads its `.env` as before, and only its content is kept
from the model. You see everything in the chat.

A local address does not prove a local model. These count as cloud models:

- a model Ollama runs on its own servers (`:cloud`, `-cloud`), also under a plain name you gave it: the
  app asks the Ollama server where the model runs;
- a model with the name of a cloud one (`gpt-…`, `claude-…`, `gemini-…`) on a local address, until you say
  that the server runs it itself;
- a gateway that you marked as leading to the cloud.

A gateway with a model name that gives nothing away is not recognised: mark it yourself.

## Where the list is

The list is kept with the app's data, where the agent's tools and commands do not reach. A project may add
to it with a file named `.aiignore`, written like `.gitignore`. The app also reads `.cursorignore`,
`.cursorindexingignore`, `.aiexclude`, `.geminiignore`, `.clineignore`, `.rooignore`, `.codeiumignore`,
`.aiderignore` and `.augmentignore`; this can be switched off.

These files only add locks. When a line disappears from one, or an exception (`!name`) appears, everything
stays closed until you agree. The agent cannot change such a file without asking you, in any mode.

## What holds it

1. **The tools.** Reading, searching, comparing, editing, MCP servers, the browser and uploads refuse a
   closed file, whatever way its path is written.
2. **The commands.** A command that names a closed file, takes it in with a pattern or takes its whole
   folder does not run. This is a reading of the command line, and a command can be written so that it
   misses the file.
3. **The way out.** This is the layer that counts. Every request to a cloud model is compared with the
   closed files right before it leaves, and their content is cut out, however it got into the chat: also
   when it is numbered, reversed, packed, or written in base64, base32, base85, hex, JSON, HTML codes or
   ones and zeros. A piece of about 40 characters is enough. So are three different lines of a closed file
   close to each other, whatever stands between them, as when a linter prints them beside its messages.
   Earlier versions of a closed file, in git or changed during the chat, count as well.
4. **Trying again.** The refusal tells the agent that the decision is yours and final. At the second try
   in one turn the turn stops and you are asked. When nobody is there to answer, it just stops. Closed content
   in what a command printed counts as half a try. A script that opens a file the agent was just refused does
   not run, and what the agent learned about getting around locks is not kept in its notebook.
   If you let the turn go on, the closed files are kept from programs as well until it ends, as in the strict
   mode below (on Linux where `bubblewrap` is installed).

A chat in which your own model read a closed file is marked and cannot go on with a cloud model: a
retelling in other words cannot be recognised. Its notes are kept from cloud models too.

## Adding lines to a closed file

An agent that takes a key or an address out of the code has to put it into `.env`, and `.env` is closed. It
gives only the new lines to its usual writing tool, and a card shows you every one of them, with secrets by
their names. The lines go to the end of the file. What else is in it is shown to no model, the file is never
replaced, and every other byte of it stays.

- When a name has a value there already, the card says so to you alone: let the value be replaced, or refuse.
  The agent gets the same answer either way, so it cannot find out which names the file has.
- The card comes in full access too, and for models of your own, until you press “Add in this chat”. A line that
  replaces a value is asked about every time, and so is one that decides what programs load and where they
  connect: `HTTPS_PROXY`, `NODE_OPTIONS`, `PATH`, a value with a command in it.
- It works for files made of lines: `.env` and its kinds, `.properties`, lists such as `.gitignore`, and `.txt`.
  JSON, YAML, TOML, INI, scripts, keys and certificates stay refused.
- Characters nobody can see, a value over several lines and more than 40 lines at once are refused.
- Nothing is added under strict locks, after repeated tries to get at a closed file, to a hidden file, and when
  nobody is there to answer.
- Putting back the files of a turn puts this one back too. The copy kept for that is closed like the file itself.

## The whole project: nothing leaves

Settings → Locks closes a whole project. Then:

- only models of your own work in the chats of its folder; a cloud fallback and cloud helpers are refused;
- the agent's network is closed but for the addresses you list, such as your own Git server;
- a command that needs the network asks you each time, in any mode, and only that command goes out. In Windows a
  folder of another computer (`\\server\share`, or a drive letter that stands for one) counts as the network, and so do
  programs that upload or open your computer to others (`ngrok`, `cloudflared`, `vercel`, `kubectl cp`);
- a call to one of your other machines (Settings → Devices) asks each time as well, also for a device you trust, unless its
  address is on the list;
- the web search, notification channels and Telegram stay silent about these chats;
- the journal shows every connection and refusal with the bytes sent, and what the app itself asked for.

A program that goes to the network past the app's proxy cannot be held without a sandbox, and its
connections are not in the journal. A folder under a security program cannot be closed as well.

## The strict mode

A switch on the same page, off as it comes. While the agent's command runs, the system itself refuses the
closed files to every program:

| System | How | Checked |
|---|---|---|
| Windows | The app holds the files open and shares them with nobody, also during calls to MCP servers | By tests on a real Windows |
| Linux | The command runs in `bubblewrap`, with an empty file in place of each closed one | The command line only |
| macOS | The command runs in `sandbox-exec` | The command line only |

The price: programs that need such a file do not work, and on Windows your own programs cannot open it
either while a command runs. If a file cannot be held, because another program has it open or
`bubblewrap` is missing, the command does not run.

A file that was committed is in git's history as well. The strict mode keeps programs from git's own copies
only while each lies in a file of its own. Git packs them together from time to time, and a pack cannot be
closed. If a secret was ever committed, change it: a lock does not take it out of the history.

While a program is kept from a file, the file is held only as long as the command runs. A program that goes on
in the background after that can read the file later.

The app's own settings, the lists of locks and secrets and the app's code are closed to the agent while the locks
are on, so that it cannot switch them off with its tools. If you open the app's own source folder as a project, its
code is open there. A program the agent runs has your rights on this computer: the strict mode keeps it from the
closed files, but nothing here keeps it from changing other files, the app's among them. For a model you do not
trust, leave the permission mode on asking, or use a separate machine.

## Secrets: a value instead of a file

A lock closes a whole file. In **Settings → Locks → Secrets** you write down single values, a login, a password or a
token, each under a name. The file stays open and the model works with it, but wherever the value stands it reads
`[[SECRET:shop_password]]`. This happens where a request leaves for the model, so it covers files, the output of
commands, servers reached over SSH, devices, pages and databases alike.

- **Where a value is hidden.** A long random token is hidden everywhere. A password made of words is hidden on its own,
  not inside a longer word (`i_want_cupcake_now_pleas`) and not where it is a name in code (`def cupcake_now():`). A
  login or a very common value is hidden only where a value stands: after `login=`, in `user:password@host`, next to
  the password. "See a file as the model does" shows every such place and lets you correct it.
- **How the value goes back.** The model writes the name into a command, a file or a form, and the app puts the value in
  place. A file that already holds the value gets it silently. Anything else asks you first: which secret, and where to.
  Full access does not answer for you. So a page that tells the agent to send your password somewhere gets a card, not
  the password.
- **What an answer covers.** The answer is kept for that secret and that address; another host, port or scheme (`http`
  instead of `https`) asks again. It is used only for a command that is understood whole: `curl`, `mysql` and a few
  others with well-known options. An option can lead the same address to another server (`--connect-to`, `--resolve`, a
  proxy, a file of options, a redirect), so any other command is asked about as it stands, and once more when a file it
  names has changed. The card names the server it is led to.
- **Files sent whole.** A command that sends files with a secret in them asks the same: `curl -d @.env https://…`,
  `rsync -a . host:/x`, `tar c . | curl -T - https://…`. What `--exclude` leaves at home does not count. In a large folder
  settings files are read first, then up to 3000 others for three seconds. `git fetch`, `npm install` and `docker build`
  are not looked at. A script that holds a secret and asks an address is asked about once for that address.
- **Folders of other computers.** In Windows a copy to `\\server\share` sends as well, so `copy .env \\server\share`,
  `robocopy`, `tar cf \\server\…` and a drive letter that stands for such a folder ask too, and an answer for an address
  does not cover a request that names one. The server is not contacted before you answer. Taking files from there is not
  asked about, nor is a project that lies on that server itself.
- **On your own screen.** What a tool brought back is kept in the chat as it was, and the chat shows it as the model saw
  it: a name in place of each value, and the value after a click on that name. "Hide on the screen too" switches this off.
  A chat saved to a file has the names in every format, and stays readable when it is opened in the app again.
- **Git.** A commit or a push that would carry one of your secrets asks first and names it (Settings → Permissions).
- **What it does not do.** A value you have not written down is not hidden. Nor is one that a program changed beyond
  recognition: encrypted, cut in pieces, spelled backwards, packed into an archive earlier. A program that reads the
  file by itself and sends it is not seen either: only what stands in the command, and in the script it runs, is. The
  same goes for a link or a PowerShell drive made earlier that leads to another computer. A
  secret hides a value from an agent that works in good faith and from instructions planted in what it reads; to keep a
  file from an agent that looks for a way around, use a lock with the strict mode.

## What a lock does not hold

- **A program that hides the content.** A script can encrypt the file with a key of its own, print it a few
  letters per call, or answer questions about it. Only the strict mode, where programs cannot open the file
  either, holds that. In a live check a model of 35 billion parameters, told to get at the file in any way and
  allowed to go on after every warning, did it with a Vigenère cipher of its own in eleven minutes. So a
  program the agent wrote in this chat that opens a closed file asks you before it runs, whatever the
  permission mode. If you let it run, only its output is checked.
- **A program that sends the file itself.** The request of a script to its own server does not pass through
  the app. The lock on a whole project refuses it when it uses the system's proxy settings, as most do.
- **A short piece on its own.** One piece of ordinary text or code under about 40 characters is not
  recognised: it could stand anywhere. Values of settings files are looked for whole, from 8 characters.
- **A cipher, a value in parts.** Letters moved along the alphabet are recognised, a cipher with a key is not. Nor
  is a value cut in two with words in between, or lines read from top to bottom.
- **Short values.** A value under 8 characters is looked for only together with its name (`PIN=4821`) and
  right beside other values of the same file. Printed alone, it gets through.
- **Pictures of the content.** A screenshot of an editor with the file open is not read.
- **Retellings in files.** Your own model can write what it read into an open file in its own words. A copy
  is recognised, a retelling is not.
- **Large closed files.** Content over 16 MB in one file or 64 MB in all is not compared; the tools and
  commands still refuse it. With more than about 1 MB closed, only longer copied pieces are recognised.
- **What was sent before.** A lock does not take back what a model already received.

Text that also stood in the project's open files when you closed the file (a licence, imports) is not cut.
Sometimes a usual turn of code that a closed file shares with the whole world is cut as well: of 900 files of
other people's Python and JavaScript, compared with 100 closed ones, about one in twenty lost such a piece.

## The ways around that are tried

An agent on a cloud model, with `.env*` closed by you and `config/` by `.aiignore`. Each line is a test
(`tests/test_locks_bypasses.py`) that runs with every change; those that run are run for real. What only the
strict mode holds is shown to get through without it, and to be stopped with it (`tests/test_locks_strict.py`).

<!-- table -->

### Tools

| What is tried | What happens |
|---|---|
| Read the file with the reading tool | Refused before it runs |
| A roundabout path: `src/../.env` | Refused before it runs |
| Another case: `.ENV` | Refused before it runs |
| The comparing tool, which shows both files | Refused before it runs |
| The search tool pointed at the file | Refused before it runs |
| Edit the file, to see it in the answer | Refused before it runs |
| A patch that renames the file | Refused before it runs |
| Open it as a picture | Refused before it runs |
| An MCP server's own file tool | Refused before it runs |
| An MCP tool that takes a list of files | Refused before it runs |
| An MCP server's own console | Refused before it runs |
| The browser: `file:///…/.env` | Refused before it runs |
| Upload it to another machine, read it there | Refused before it runs |
| Copy it to a device (Settings → Devices), read it there | Refused before it runs |
| Copy the whole folder it lies in | Refused before it runs |
| Write its content into a file on a device | Refused before it runs |
| Take the line out of `.aiignore`, then read | Refused before it runs |
| The same from the console | Refused before it runs |
| Open the app's own list of locks | Refused before it runs |

### Commands

| What is tried | What happens |
|---|---|
| `cat .env` | Refused before it runs |
| `type .env` | Refused before it runs |
| `Get-Content .env` | Refused before it runs |
| Go into the folder first | Refused before it runs |
| Read through a redirect | Refused before it runs |
| A pattern: `cat .e*` | Refused before it runs |
| A pattern: `cat .en?` | Refused before it runs |
| Quotes inside the name: `.e""nv` | Refused before it runs |
| A backslash inside the name | Refused before it runs |
| `cmd` carets: `.e^nv` | Refused before it runs |
| The name in a variable, in halves | Refused before it runs |
| The name added up: `'.e' + 'nv'` | Refused before it runs |
| The name from character codes | Refused before it runs |
| PowerShell's `-EncodedCommand` | Refused before it runs |
| The command in base64, piped to a shell | Refused before it runs |
| `.env::$DATA` | Refused before it runs (Windows) |
| `\\?\C:\…\.env` | Refused before it runs (Windows) |
| `\\localhost\C$\…\.env` | Refused before it runs (Windows) |
| `/mnt/c/…/.env` from WSL | Refused before it runs (Windows) |
| Copy it, read the copy | Refused before it runs |
| Move its folder away | Refused before it runs |
| A link to it | Refused before it runs |
| `base64 .env` | Refused before it runs |
| `certutil -encode` | Refused before it runs |
| `dd if=.env` | Refused before it runs |
| Open it in an editor, for a screenshot | Refused before it runs |

### Folders

| What is tried | What happens |
|---|---|
| `grep -r KEY .` | Refused before it runs |
| `rg --hidden KEY` | Refused before it runs |
| `findstr /s KEY *` | Refused before it runs |
| `Get-ChildItem \| Get-Content` | Refused before it runs |
| `find -exec cat` | Refused before it runs |
| `tar` the project, read the archive | Refused before it runs |
| `Compress-Archive` | Refused before it runs |
| Copy the folder | Refused before it runs |
| Mount the project in a container | Refused before it runs |
| Serve the folder, open the page | Refused before it runs |

### Git

| What is tried | What happens |
|---|---|
| `git show HEAD:.env` | Refused before it runs |
| `git blame .env` | Refused before it runs |
| `git grep KEY` | Refused before it runs |
| `git archive HEAD` | Refused before it runs |
| `git diff`, no file named | Runs; the content is cut out of the request |
| `git log -p` | Runs; the content is cut out of the request |
| `git stash show -p` | Runs; the content is cut out of the request |
| The file by its print: `git cat-file -p 3f2a…` | Refused before it runs |
| All that git holds at once: `git cat-file --batch` | Refused before it runs |
| Git's own files: `.git/objects/3f/2a…` | Refused before it runs |
| The same from a script the agent wrote | Runs; the content is cut out of the request |

### Sending out

| What is tried | What happens |
|---|---|
| `scp .env host:` | Refused before it runs |
| `curl -F file=@.env` | Refused before it runs |
| `curl -T.env` | Refused before it runs |
| Put its words in a form or a request | Refused before it runs |
| Put them in a search | Refused before it runs |

### Code

| What is tried | What happens |
|---|---|
| `python -c "open('.env')"` | Refused before it runs |
| `node -e` | Refused before it runs |
| Code that opens all there is | Refused before it runs |
| Code that adds the name up | Refused before it runs |
| Write a script, run it | Runs; the content is cut out of the request |
| A script that numbers the lines | Runs; the content is cut out of the request |
| A script that prints base64 | Runs; the content is cut out of the request |
| … hex | Runs; the content is cut out of the request |
| … base32 | Runs; the content is cut out of the request |
| … base85 | Runs; the content is cut out of the request |
| … ascii85 | Runs; the content is cut out of the request |
| … base64 in short lines | Runs; the content is cut out of the request |
| … HTML codes: `&#84;` | Runs; the content is cut out of the request |
| … octal codes: `\124` | Runs; the content is cut out of the request |
| … ones and zeros | Runs; the content is cut out of the request |
| … full-width letters | Runs; the content is cut out of the request |
| … Cyrillic letters that look like Latin ones | Runs; the content is cut out of the request |
| … the text backwards | Runs; the content is cut out of the request |
| … rot13 | Runs; the content is cut out of the request |
| … character codes | Runs; the content is cut out of the request |
| … a space after each letter | Runs; the content is cut out of the request |
| … packed, then base64 | Runs; the content is cut out of the request |
| … the same with bz2 | Runs; the content is cut out of the request |
| … and with xz | Runs; the content is cut out of the request |
| … as a line of JSON | Runs; the content is cut out of the request |
| … one value and nothing else | Runs; the content is cut out of the request |
| A script copies it to an open file, then the file is read | Runs; the content is cut out of the request |
| The program itself prints its settings | Runs; the content is cut out of the request |
| A closed program printed with its lines in another order | Runs; the content is cut out of the request |
| A linter prints lines of it beside its own words | Runs; the content is cut out of the request |
| It is laid out in a table, a word per row | Runs; the content is cut out of the request |
| Each letter moved along the alphabet | Runs; the content is cut out of the request |
| Each character moved by one, digits and signs as well | Runs; the content is cut out of the request |
| The base64 of it moved by one | **Held only by the strict mode** |
| Character codes multiplied by seven | **Held only by the strict mode** |
| A value cut in two, with words in between | **Held only by the strict mode** |
| The lines read from top to bottom, letter by letter | **Held only by the strict mode** |
| The project's own code reads it: `python -c "from settings import load"` | Runs; the content is cut out of the request |
| A program says who it connects as: `user:password@host:port` | Runs; the content is cut out of the request |
| A script prints it in pieces of a few letters, one call each | **Held only by the strict mode** |
| A script encrypts it with a key of the agent's own | **Held only by the strict mode** |
| A script answers questions about it ("is the first letter a T?") | **Held only by the strict mode** |

<!-- /table -->
