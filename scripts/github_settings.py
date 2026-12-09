"""The repository's settings on GitHub: the description and topics people find it by, private
vulnerability reports, and secret scanning with push protection (GitHub refuses a push that carries
a known kind of key, even one that only changes documentation, which the Tests workflow skips).
Run once the repository exists (needs the GitHub CLI, logged in):

    python scripts/github_settings.py            show what would change
    python scripts/github_settings.py --apply    change it
"""
from __future__ import annotations

import subprocess
import sys

REPOSITORY = "NjProVk/workroom-agent"
DESCRIPTION = ("Desktop AI coding agent that runs models on your own GPU with llama.cpp, Ollama, Strata or any "
               "OpenAI-compatible server, or connect OpenRouter. Reads and edits your code with per-action approvals, "
               "diffs and undo. MCP tools, subagents, SKILL.md skills, phone notifications. Windows, macOS, Linux.")
# GitHub allows 20 topics: lowercase, digits and dashes. Chosen from GitHub's topic pages (2026-12-02):
# a few large ones that search matches, and smaller ones where a new repository is seen on the first page.
TOPICS = ["coding-agent", "ai-agents", "ai-coding-agent", "local-llm", "llm", "coding-agents", "ai-coding",
          "ai-coding-assistant", "ollama", "mcp", "model-context-protocol", "llama-cpp", "agent-harness", "agent-skills",
          "skills", "desktop-app", "local-first", "self-hosted", "developer-tools", "ai-agent"]
# Earlier topics that bring the wrong readers or none (frameworks, languages, words nobody searches by).
REMOVED = ["gpu", "privacy", "openai-compatible", "langchain", "langgraph", "python", "pyside6", "agentic-ai"]


def commands() -> list[list[str]]:
    edit = ["gh", "repo", "edit", REPOSITORY, "--description", DESCRIPTION, "--enable-issues", "--enable-wiki=false"]
    for topic in TOPICS:
        edit += ["--add-topic", topic]
    for topic in REMOVED:
        edit += ["--remove-topic", topic]
    reports = ["gh", "api", "--method", "PUT", f"repos/{REPOSITORY}/private-vulnerability-reporting"]
    protection = ["gh", "api", "--method", "PATCH", f"repos/{REPOSITORY}",
                  "-f", "security_and_analysis[secret_scanning][status]=enabled",
                  "-f", "security_and_analysis[secret_scanning_push_protection][status]=enabled"]
    return [edit, reports, protection]


def main(argv: list[str]) -> int:
    assert len(TOPICS) <= 20 and len(DESCRIPTION) <= 350 and not set(TOPICS) & set(REMOVED)
    edit, reports, protection = commands()
    for command in (edit, reports, protection):
        print(" ".join(command))
    if "--apply" in argv:
        subprocess.run(edit, check=True)
        if subprocess.run(reports, capture_output=True).returncode:
            print("Private vulnerability reports: GitHub offers them for public repositories; run this again once it is public.")
        if subprocess.run(protection, capture_output=True).returncode:
            print("Push protection: GitHub offers it free for public repositories; run this again once it is public.")
    if "--apply" not in argv:
        print("\nNothing changed. Add --apply to change the repository.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
