"""The repository's settings on GitHub: the description and topics people find it by, private
vulnerability reports. Run once the repository exists (needs the GitHub CLI, logged in):

    python scripts/github_settings.py            show what would change
    python scripts/github_settings.py --apply    change it
"""
from __future__ import annotations

import subprocess
import sys

REPOSITORY = "NjProVk/workroom-agent"
DESCRIPTION = ("Desktop workspace for AI coding agents on your own GPU: llama.cpp, Strata, Ollama or any "
               "OpenAI-compatible model. Approvals, diffs and undo, MCP tools, subagents, 15 languages.")
# GitHub allows 20 topics: lowercase, digits and dashes.
TOPICS = ["ai-agent", "coding-agent", "ai-coding-assistant", "agentic-ai", "llm", "local-llm", "llama-cpp", "ollama",
          "openai-compatible", "mcp", "model-context-protocol", "langchain", "langgraph", "desktop-app", "pyside6",
          "python", "self-hosted", "privacy", "developer-tools", "gpu"]


def commands() -> list[list[str]]:
    edit = ["gh", "repo", "edit", REPOSITORY, "--description", DESCRIPTION, "--enable-issues", "--enable-wiki=false"]
    for topic in TOPICS:
        edit += ["--add-topic", topic]
    reports = ["gh", "api", "--method", "PUT", f"repos/{REPOSITORY}/private-vulnerability-reporting"]
    return [edit, reports]


def main(argv: list[str]) -> int:
    assert len(TOPICS) <= 20 and len(DESCRIPTION) <= 350
    edit, reports = commands()
    for command in (edit, reports):
        print(" ".join(command))
    if "--apply" in argv:
        subprocess.run(edit, check=True)
        if subprocess.run(reports, capture_output=True).returncode:
            print("Private vulnerability reports: GitHub offers them for public repositories; run this again once it is public.")
    if "--apply" not in argv:
        print("\nNothing changed. Add --apply to change the repository.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
