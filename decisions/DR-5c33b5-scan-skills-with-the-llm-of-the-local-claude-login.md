---
id: DR-5c33b5
title: Scan skills with the LLM of the local Claude login
status: accepted
date: 2026-12-03
---

## Scan skills with the LLM of the local Claude login

### Context

[DR-15056d](DR-15056d-scan-skills-by-others-before-they-are-installed-or-used.md) chose static scans, so file contents stay on the machine.
Static patterns can miss harmful instructions written in plain prose.
SkillSpector 2.12.0 can add an LLM review through the local `claude` login, without an API key.
Its review code never removes a static finding or lowers its confidence.
It runs `claude` without tools, MCP servers or user settings, and with a reduced environment.

### Decision

- The skill gate scans with the LLM by default, with the provider `claude_cli`, whatever `SKILLSPECTOR_PROVIDER` says.
- When the LLM scan fails, or any of its calls fails, the gate prints a warning with the reason and runs the static scan.
  If both scans give a score, the higher one counts.
- After a fallback, a person approves the skill, even with a low score.
  If not, a skill that makes the LLM fail would avoid the stricter check.
- `NO_LLM=1` asks for a static scan, for private skills. The approval rules of DR-15056d apply to it.
- Each new approval records the scan mode. Earlier approvals stay valid.

### Consequences

- The files of a scanned skill go to Anthropic, unless `NO_LLM=1` is set.
- Each LLM call counts against the Claude plan. A large skill can need dozens of calls, and its scan can end up partial.
- Scores can change between two scans of the same files.
- A failed LLM scan can take up to the time limit before the static scan starts, with its own limit.
- The LLM reads text written by the author of the skill, who can try to mislead it. A low score is still not proof that a skill is safe.
