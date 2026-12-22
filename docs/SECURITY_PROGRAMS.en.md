# Workroom Agent: security programs

Limits for authorised security testing: what may be touched, from where, how fast, and a journal of what
was done. They serve a bug bounty program and a test by contract alike. The app adds no attack tools: the
limits hold the tools you already have.

Everything is in **Settings → Bug bounty**. The mode is off as it comes. While it is off, or for a folder
that has no program, the app works exactly as before.

## A program

A program belongs to one or more **project folders**. The chats of those folders live by it, and so do
their subagents, their schemes, schedules and webhooks, and the sessions their agent opens elsewhere.
Chats of other folders notice nothing.

Only you change a program, and only on this page. The agent has no tool for it, and its file tools and
commands are refused the folder where programs are kept. When a program is switched on for the first
time, the app asks once whether you are allowed to test these targets.

A program lets nothing through while something in it is wrong: a list with no targets cannot be switched
on, and a file that cannot be read closes every chat until it is put right (the page offers the copy from
before the last change).

### What a line means

| line | what it covers |
|---|---|
| `example.com` | only itself |
| `*.example.com` | everything under it, however deep, but not itself |
| `example.com:8443` | that port alone |
| `https://example.com/app/*` | the pages under `/app/`, over https |
| `198.51.100.7`, `203.0.113.0/24`, `203.0.113.5-20` | an address, a network, a range |

After `#` comes your remark. A line that would open a whole zone (`*.com`, `*.github.io`) is refused.

**Exclusions** are written the same way, are always stronger than targets, and are read the wide way: a
name closes everything under it too. An address with `https://` closes only that site or that page, on
every port unless it names one, so `*.example.com` as a target with `https://www.example.com/` as an
exclusion leaves out that one site alone.

**Helpers** are not targets, but the work needs them: documentation, package registries, CDNs, a sign-in
page. They may only be read (`GET` and `HEAD`). A new program starts with a ready list, which you can see
and change.

An address is compared after it is brought to one form: letter case, a final dot, international names,
every way to write an IPv4 address. One that different programs read differently
(`https://target@elsewhere`, a backslash in the host) is refused. Every step of a redirect is checked
again. An address in your own network stays closed unless a line names it, and a cloud's metadata services
are closed whatever a line says. This computer itself (`localhost`) stays open: the agent runs its own
servers there.

**Try an address** below the list says what the rules decide and by which line.

### Targets from the platform

**Take from a file or a list** fills the form from what the platform gives:

- text copied from the program's page: a heading such as “Out of scope” starts the exclusions, and in a
  table the columns tell the side (“In scope: no”, “Eligible: ❌”, or a column for each side). A saved HTML
  page and a list in JSON or YAML are read the same way;
- HackerOne's CSV table, or a Burp Suite project file with a target scope;
- a program found by its name in the open lists of
  [bounty-targets-data](https://github.com/arkadiyt/bounty-targets-data) (HackerOne, Bugcrowd, Intigriti,
  YesWeHack). The list is downloaded when you press **Find**; the name you look for stays on this
  computer.

What was found is shown first. Apps, source code, names the platform covers and anything that is not
surely an address are left out and listed with the reason. A pattern that cannot be said exactly is left
out too: nothing is made wider than it was written. Rules given in words (“no social engineering”) can go
into **What is not allowed**. If an exclusion closes one of the targets, the page points at it.

Two things ask for your eyes. **Look at these yourself** lists what is out of scope and fits no line
exactly, such as a page told apart only by its parameters: nothing in the program will hold it. And when
the text leaves it unclear on which side an address stands (a plain “no” beside it that may be about
anything), it is taken as an exclusion, and the page says so. An address that is struck through, or said to
be retired, removed or paused, is an exclusion too. One that may only be read stays a target and is listed
there as well: the agent reads the rule, but nothing enforces it.

### Where the work goes from

Tick this computer, your other devices, or both. A device that is not ticked is closed to the program's
chats. **My addresses** are the ones your tests come from: platforms often ask for them, they go into the
reports, and the agent may connect to them over SSH.

### How

- **Rate**: requests a second to one host, a burst, and how many at once. All chats, subagents and scheme
  blocks of the program share it, and `Retry-After` is respected.
- **Automatic scanners**: allowed, forbidden (the agent tests by hand), or not said in the rules, and then
  the agent asks you before it runs one.
- **Way out**: the proxies of Settings → Proxies, straight out, or a proxy for this program alone.
- **Headers of every request** and **User-Agent**, such as `X-Bug-Bounty: my-handle`.
- **What is not allowed**: the program's rules in words. The agent reads them.

## What holds where

| the way out | address | page and method | rate | headers |
|---|---|---|---|---|
| the app's network server, reading pages | yes | yes | each request | yes |
| browser | yes | http only | connections | http only |
| commands and your MCP servers through the proxy | yes | http only | connections | http only |
| commands and code past the proxy: `nmap`, `ping`, `ssh`, a socket, a folder of another computer | asks you | no | no | no |
| commands on another device | by its text, asks | no | no | no |
| an MCP server that sends by itself, the desktop | by the call | no | no | no |

The chats of a program go out through ports of the app's own, whether or not you use proxies. The app does
not look inside https and does not replace certificates, so for a browser or a command it sees the host
and the port, not the page. A command that goes past the proxy, and any command with a target on another
device, asks you with the targets named on the card, full access or not.

What goes past the proxy is read in the command itself: a scanner or a console client by whatever path or
variable it is called, also inside WSL, `ssh`, `docker` or `uv run`; code that opens a connection, starts a
browser or runs such a command (`socket`, `aiohttp`, `paramiko`, PowerShell's `TcpClient`); a command kept
for later or given to another user (`schtasks`, `crontab`, `runas`), which has no proxy there; and on
Windows a path such as `\\server\share`, in a file tool as well. An address outside the program is refused
there too, and what cannot be read is said on the card.

There is no firm guarantee. The app does not see a program whose name it does not know and that ignores the
proxy, a name or an address put together while the command runs, a command inside a build file or an editor
(`make`, `vim`), nor what an older Node.js asks for, which takes no proxy from its environment. If you need
certainty, run the work in a virtual machine whose network only lets the targets through.

## In a chat

The badge above the chat names the program and the device the work goes from. A click shows the numbers,
the hosts that rest, and the way to this chat's journal.

When the agent is refused an address, the answer gets a notice: which address, and which line decided. A
button there adds the address to the helpers; only you can press it. The agent is told the reason in
words, so it can go on without that address.

The agent learns the rules with a tool, `program_rules`. They are never put into the system prompt, so a
change of the program in the middle of a chat does not make the model read the whole chat anew.

**A target that answers with errors** (five answers of 429 or 5xx in a row) is left alone for a minute,
then gets one more try. If that fails too, the app asks you.

## The journal

One line for every network action and every refusal: the time, the chat, who did it (the agent, a
subagent, a scheme's block and its round), the tool, the device, the address, the result and the line that
decided. Keys, tokens, passwords and cookies are masked. It can be filtered and saved as CSV or JSON Lines.

Every line carries the hash of the one before it, so an accidental or a late change shows. It is no proof
against the owner of the computer.

## Findings

The agent writes down what it finds with `finding_save`: the title, the target, the page, the class, the
steps, the harm, the fix, a CVSS score and evidence. The same thing found again, by another block or in
another round, is added to the finding that is there. The **Findings** tab of the side panel shows them
all, the gravest first.

- **The score** is put together by questions, in CVSS 4.0 or 3.1; the vector and the number follow.
- **The class** is shown by its CWE number, its category in Bugcrowd's taxonomy and its test in the OWASP
  Web Security Testing Guide.
- **Evidence** is a request with its answer, a command with its output, a HAR recording or a picture. Each
  piece has its time, its device and its SHA-256.
- **Secrets** are taken out before anything is kept: keys, tokens, passwords and cookies, by the names they
  are given to and by their looks. An attack typed into such a field (`password=' OR '1'='1`) stays, since it
  is the proof. A picture is kept as it is, and personal data in an answer is not recognised: look the
  evidence over before you send it.
- **The state** is yours: a finding stays a draft until you confirm it. The agent cannot confirm one, and
  cannot change one you have confirmed. After that you mark it as sent or closed.
- **Own** adds a finding of your own.

**Copy the report** gives one finding laid out the way HackerOne, Bugcrowd or Intigriti asks for it.
**Export** saves all of them: a report for a platform, an archive with the evidence, JSON, or SARIF 2.1.0.
A report says which findings nobody has confirmed yet. Nothing is sent anywhere: the app only copies and
saves files.

## In schemes

Every block of a [scheme](SCHEMES.en.md#security-programs) in a program's folder works under the program,
with one rate and one permission for the whole scheme. A block may be given only a part of the program: it
never reaches beyond it. The program's page has three ready schemes: one pass, a loop that ends when every
finding is reproduced, and a checklist through the OWASP guide.

## Hiding the targets from a cloud model

With **Hide the targets from a cloud model** a model on somebody else's server sees placeholders such as
`[[SECRET_3f9a12cd]]` instead of the names and addresses of the targets and exclusions
(`api.[[SECRET_3f9a12cd]]` is a host under such a name). The tools get the real ones, and you see them in
the chat. A model on this computer or in your local network sees everything.

What this cannot hide: pictures of pages, and names without an address, such as a company's name in the
text of a page or in the name of your folder.

## Where it is kept

In `programs` inside the data folder: `programs.json` with the programs, and for each program a folder
with `journal.jsonl`, `findings.json` and the evidence. When a program is deleted, its journal and findings
stay on the disk.
