---
id: T-35e30a
title: Build a session analysis tool and skill
status: done
created: 2026-11-16
---

## Build a session analysis tool and skill

### Why

Hypothesis: a factual list of what ran in a session makes it easier to see why a skill did not fire or a hook misbehaved.
The list covers skills, hooks, subagents and MCP calls.
Paired with a retrospective, that list turns into concrete fixes to skills, hooks and instructions.

No existing skill does both parts.
Candidates reviewed on 2026-11-16:

- `session-transcript-analyzer` (agent-studio repository): no hook names or exit codes, no suggestions, tied to its repository layout.
- `transcript-analysis` (kaizen plugin): source repository deleted; depends on a custom MCP server whose code went with the repository.
- `diagnosing-superpowers` (Superpowers): scoped to Superpowers failures, proposes no fixes, does not cover hooks.
- `retro` (`mattpocock-skills` plugin): ranks environment improvements, but does not list which skills or hooks ran.

### Plan

1. Add a deterministic tool in `tools/` that reads one transcript JSONL and prints a report:
   - `Skill` tool calls and the skill names they loaded.
   - Hook runs from `attachment` records (`hook_success` and error variants): `hookName`, `hookEvent`, `exitCode`.
   - `stop_hook_summary` system records.
   - `Agent` calls with `subagent_type`.
   - MCP tool calls (`mcp__<server>__<tool>`).
2. Add tests in `tests/` with small fixture transcripts.
3. Add a skill that runs the tool, then follows the `retro` categories to propose improvements.
4. Optional: compare against OpenTelemetry events (`claude_code.skill_activated`, `claude_code.hook_execution_complete`) as a more stable source.

### Risks

- The transcript format is internal to Claude Code and can change between versions.
  The tool must fail loudly on unknown record shapes, and the tests must pin the shapes it relies on.
- Hook stderr is only in the `--debug` log, not in the transcript.
- Error-variant hook attachments are not yet confirmed; check a session with a failing hook.

### Log

- 2026-11-16: Task created after reviewing existing skills.
- 2026-11-20: `~/workspace/dotfiles/scripts/claude-session-export` already turns a transcript into Markdown. Reuse it or build on it.
- 2026-12-09: built `tools/ai_office/session.py`, `make analyze-session` and the `analyze-session` skill, with one reader per agent
  (Claude Code only). It read all 326 local transcripts without a shape error. It also reports the slowest run of each hook
  and the skills listed without a description. `retro` and `ce-retro` judge the conversation, but list neither hooks nor skills.
  Left: run `/analyze-session` on a real session and check its proposals.
- 2026-12-09: ran `/analyze-session` on a real session. It found four fixes, all applied: the RTK hook against auto mode,
  file names with spaces in the `commit-and-push` lint, a skipped pending-work step, and Stop hooks named by command.
