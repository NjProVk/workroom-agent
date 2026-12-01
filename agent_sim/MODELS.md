# Modes (models)

Each mode is one folder in `agent_sim/models/`: its prompts (`.md`) and its logic (`run.py`).
The folder's name is the mode's name: `--mode <name>` in the console, the mode list in the app.

## Built in

- **agent**: plans, then carries the plan out with tools (files, console, SSH, MCP, RAG, subagents).
- **orchestrator**: a planner, a developer and a reviewer agent working on one task in turn.
- **chat**: a plain conversation, no tools.
- **debug**: the raw stream with debugging detail.

`models/agents/` holds the subagent types (explore, general-purpose, plan, verification): a
`meta.yaml` and a `prompt.md` each.

## A mode of your own

### 1. The folder

For example `agent_sim/models/code_review/`.

### 2. Prompts (optional)

`system.md`, and any other `.md` the mode loads from its own folder:

```markdown
You are a code review assistant. Analyze the code and suggest improvements.
```

### 3. The logic: `run.py`

A class that inherits `BaseModel`, exported as `MODEL_CLASS`:

```python
"""Code review mode: analyze and suggest improvements."""
from pathlib import Path
from typing import AsyncIterator

from agent_sim.core import StreamEvent, get_settings
from agent_sim.core.chat_client import create_chat_model
from agent_sim.models.base import BaseModel, load_prompt_from_model_dir

_MODEL_DIR = Path(__file__).resolve().parent


class CodeReviewModel(BaseModel):
    def __init__(self, model: str | None = None, use_think: bool = False, **kwargs):
        super().__init__(system_prompt=load_prompt_from_model_dir(_MODEL_DIR, "system"))
        # The provider, address, key and generation parameters come from the settings.
        self._llm = create_chat_model(model or get_settings().model, use_think)

    async def stream(self, user_message: str) -> AsyncIterator[StreamEvent]:
        self.memory.add_user(user_message)
        answer = ""
        try:
            async for chunk in self._llm.astream(self.memory.get_messages_for_llm()):
                if chunk.content:
                    answer += chunk.content
                    yield StreamEvent(type="content", payload=chunk.content)
            yield StreamEvent(type="done", payload=answer)
        except Exception as error:
            yield StreamEvent(type="error", payload=str(error))


MODEL_CLASS = CodeReviewModel
```

### 4. That is all

Every folder in `models/` with a `run.py` that exports `MODEL_CLASS` is found at start-up:

```bash
python main.py --cli --mode code_review
```

## In another project

```python
from agent_sim.models.base import BaseModel, load_prompt_from_model_dir
from agent_sim.core import StreamEvent, get_settings
```

An app that runs the engine in a process of its own reaches it through `agent_sim/embed.py`
(paths, prompt options, planning, the context size) rather than the modules' private names.
