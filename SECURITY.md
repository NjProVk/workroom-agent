# Security

## Supported versions

Fixes go into the latest release. Please update before reporting.

## Reporting a vulnerability

Please report it privately: **Security → Report a vulnerability** on the repository page
([direct link](https://github.com/NjProVk/workroom-agent/security/advisories/new)). Do not open a
public issue.

Say what can happen, how to reproduce it, and which version and system you use. You will get an
answer within a week.

## What Workroom Agent does to keep you safe

- The app and the engine run on your computer. Data goes only where you point it: your model
  server, the MCP servers and notification channels you set up, and GitHub when the app checks for
  updates.
- API keys and tokens stay in the app's Python process, protected by the system's key store; the
  page, the engine and the logs never see them.
- Every file write, command and MCP tool call asks first unless you allow it, with rules you set.
- The local page talks to the app over a socket bound to `127.0.0.1` with a per-run token, under a
  strict content security policy. Extensions run in a sandboxed frame with no network access.
