---
id: DR-15056d
title: Scan skills by others before they are installed or used
status: accepted
date: 2026-12-02
---

## Scan skills by others before they are installed or used

### Context

A skill by someone else is text and code that an agent follows with my permissions.
[SkillSpector](https://github.com/NVIDIA/SkillSpector) scans a skill for risks, but nothing makes me run it.
Claude Code has no documented hook that runs before a skill is installed.
A hook on the install command would miss my own terminal, a `git clone`, and repositories that bring their own skills.

### Decision

- `tools/ai_office/skill_gate.py` downloads one commit, scans it, and installs that same copy.
  It copies the files itself: the skills CLI would download them again after the scan.
- An approval is the hash of the skill folder. Any change cancels it.
- Claude Code hooks (`PreToolUse` on `Skill`, and `UserPromptExpansion`) compare the hash each time a skill is used.
  This covers every way a skill can arrive.
- Score 0 to 20 with a full scan: approved automatically.
  Score 21 to 50, or a partial scan: a person approves it at a terminal.
  Above 50: blocked, unless a person passes `HIGH_RISK=1`, types the skill name and gives a reason.
- An error, a timeout or a missing report is never an approval.
- Scans are static, so file contents stay on the machine.
  Replaced by [DR-5c33b5](DR-5c33b5-scan-skills-with-the-llm-of-the-local-claude-login.md): scans use an LLM by default.
- My own skills in `skills/`, and exact copies of them, are trusted without a scan.
- The script uses only the Python standard library, so the hook starts fast and does not need uv.

### Consequences

- The scanner flags skills that describe attacks, such as security guides. Those need a manual review.
- Not covered: plugins, skills synced from claude.ai, files in `.claude/commands`, and agents other than Claude Code.
- The description of an unapproved skill still loads, and an agent can still read its files directly.
- The terminal check stops an agent from approving a skill by accident. It is not a sandbox.
- SkillSpector sends dependency names and versions to OSV.dev, even in a static scan.
- `npx skills update -g` still works, but the hook then treats each changed skill as unapproved.
