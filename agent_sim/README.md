# agent_sim: the engine

The agent behind Workroom Agent, and a console agent of its own: a model on your own server (or an
API) that plans, edits files, runs commands, talks to MCP servers and hands work to subagents,
asking you before anything it may not undo.

Built on LangChain 1.x and LangGraph. The desktop app runs one engine process per chat; the
console is the same engine in your terminal.

## Install

From the repository root, either with the app (`setup.bat` / `./setup.sh`), or for the console only:

```bash
pip install -r agent_sim/requirements.txt
pip install -r agent_sim/requirements-rag.txt   # only for RAG (a searchable document base)
```

## Run the console

```bash
python main.py --cli                  # the agent, in the folder you are in
python main.py --cli --mode chat      # a plain chat, no tools
python main.py --cli --help           # every option
```

Modes: `agent` (plans, then acts with tools), `orchestrator` (planner, developer and reviewer
agents), `chat`, `debug`. A folder in `models/` adds one ([MODELS.md](MODELS.md)).

Useful options: `--think` / `--no-think`, `--mcp` (with `--pick-mcp`, `--mcp-only`, `--mcp-skip`),
`--rag`, `--skills` / `--no-skills`, `--plan-read` (read-only file tools while planning),
`--pick-model`, `--single "message"` (one message and exit), `--debug`.

## Connect a model

`agent_sim/config.ini`, or `~/.agent_sim/config.ini` with a release build (an update replaces the
app's folder). Copy [config.ini.example](config.ini.example); every field is described there.

```ini
[agent_sim]
api_provider = auto              ; auto, llamacpp, strata, openrouter, ollama
ollama_host = http://127.0.0.1:8080/v1
model = my-model
api_key =
```

- **auto**: OpenRouter by its address; an address without `/v1` is Ollama; a `/v1` address is
  llama.cpp, unless its `/health` says it is Strata (asked once per address).
- **The context size** is asked from the server (`/props`, `/slots`, Ollama's `/api/show`): the
  context the model really runs with, not its training maximum. `model_context_tokens` is used when
  the server does not say, or with `context_auto = false`.
- **Generation**: `temperature` (0.6 by default), `top_p`, `top_k`, `min_p`, `repetition_penalty`,
  `presence_penalty`, `frequency_penalty`, `max_tokens`, `seed`; empty leaves the server's own
  default. `sampling_extra` takes any other request field as JSON.
- **model_silence_timeout**: how long the model may send nothing (a long prompt being read,
  thinking) before a step is given up; 600 seconds by default.

Any setting can also come from the environment: `AGENT_SIM_<NAME>` (for example
`AGENT_SIM_MODEL`), which wins over config.ini.

## Language

The console speaks the 15 languages of the app (`locales/`): `language` in config.ini or
`AGENT_SIM_LANGUAGE`, else the system's language, else English. What the model reads (tool
results, errors, its prompts) stays English: models follow it best.

`python scripts/locales.py check --engine` checks the translations; `missing --engine OUT` and
`merge --engine IN` hand out and take back the strings a language lacks.

## You stay in charge

Before a tool changes something, the console asks:

- **y**: this once; **n**: no; **r**: no, with a reason the agent reads; **a**: allow this tool
  for the session (for deleting and other destructive tools, only this exact call).
- **Permission modes** (`/permissions mode <mode>`): `default`; `plan` (reading and planning only,
  until you approve the plan); `acceptEdits` (file edits inside the project run without asking);
  `bypassPermissions`.
- **Rules**: `/permissions allow|ask|deny Tool(pattern)`, for example `run_command(git status)`
  or `edit_file(src/*)`. A deny rule holds in every mode.
- **Outside the project**: reading or writing elsewhere is asked for separately, and a read grant is
  never a write grant. `external_access_mode = deny` refuses it outright.
- `/write-allow <folder>` and `/cmd-allow node npm` skip the question for chosen folders and commands.

While the agent works: **Ctrl+K** stops the running tool (the task goes on), **Ctrl+P** stops the
turn, text + Enter adds context, `/rewind [n]` undoes the last file changes.

`/help` lists every command.

## MCP, subagents, skills, RAG

- **MCP**: servers in `mcp_servers.json` next to this file; `--mcp` connects them. `/mcp list`,
  `/mcp restart SERVER`, `/mcp allow SERVER TOOL` work during the session.
- **Subagents**: `delegate_task` hands a task to a subagent with tools of its own
  (`models/agents/`); `/subagents True` allows them.
- **Skills**: Cursor-compatible `SKILL.md` packs ([SKILLS.md](SKILLS.md)).
- **RAG**: `--rag` gives the agent a search over a local document base;
  `python main.py --cli rag list|ingest|update|delete|search`, or the editor
  (`python main.py --cli rag edit`, `rag_editor.bat`).

## Where it keeps its data

Console sessions, the grants to work outside the project and the last project live in one data
folder: `AGENT_SIM_HOME` if set; else `.agent_sim/` inside the engine when it already exists;
else `~/.agent_sim/`. `core/paths.py` has the details.

## Embedding the engine

An app that runs the engine in a process of its own uses `agent_sim/embed.py`: where the engine
writes (`configure_paths`), the interface language (`set_language`), prompt-cache options,
planning on or off, the context size, the agents a mode is made of. The desktop app is built on it.

## Tests

```bash
python -m pytest -q agent_sim/tests
```

They run against a local scripted model server: no real model is called, and none of your own
engine data is read or written (the repository's `conftest.py` points every path at a temporary folder).
