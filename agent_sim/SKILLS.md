# Skills

Skills are Cursor-compatible instruction packs (`SKILL.md`) that extend the agent without code.
The agent sees a short catalog and loads a skill's full text with the `load_skill` tool.

## Format

A folder with a `SKILL.md`:

```
my-skill/
├── SKILL.md          # required
├── reference.md      # optional
└── scripts/          # optional
```

```markdown
---
name: my-skill
description: >-
  What the skill does and when to use it.
  Include the words a request would use, so the agent can match it.
---

# My Skill

## Instructions
Step-by-step guidance for the agent.
```

| Field | Required | Meaning |
|-------|----------|---------|
| `name` | yes | lower case, digits, hyphens |
| `description` | yes | what it does and when to use it |
| `disable-model-invocation` | no | `true`: only through `/skill use`, not in the catalog |

## Where skills are found

| Source | Path | Priority |
|--------|------|----------|
| user | `~/.agent_sim/skills/<name>/` | highest (hides the same name below) |
| extra | `skills_path` in config.ini | middle |
| project | the engine's own skills folder | lowest |

## Console

```bash
python main.py --cli skills list
python main.py --cli skills show my-skill
python main.py --cli skills path

# Install from a folder (copied), or from GitHub (a zip download: no git needed)
python main.py --cli skills install ./path/to/my-skill
python main.py --cli skills install ./path/to/my-skill --user
python main.py --cli skills install https://github.com/owner/repo
python main.py --cli skills install https://github.com/owner/repo/tree/main/skills/foo

python main.py --cli skills uninstall my-skill
```

Skills are on by default (`skills_enabled` in config.ini); `--skills` / `--no-skills` for one run.

| In the chat | Does |
|-------------|------|
| `/skills` | lists them |
| `/skill use <name>` | loads a skill into the next message |
| `/skill install <path\|url>` | installs one |
| `/skill uninstall <name>` | removes one |

## How the agent uses them

1. The system and planning prompts carry an **Available Skills** block (name and description).
2. `load_skill(skill_name)` returns the skill's full text and its folder.
3. The agent follows it, and reads `scripts/` or `reference.md` with the ordinary file tools.
