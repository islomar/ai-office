---
id: DR-2dbe62
title: Load skills globally only when used across projects, and link my skills into every agent
status: accepted
date: 2026-12-09
---

## Load skills globally only when used across projects, and link my skills into every agent

### Context

A review of every installed skill on 2026-12-09 (task T-ca083c) found:

- Claude Code lists skill names and descriptions within a budget of 1% of the context window.
  Over the budget it drops descriptions, starting with the least used skills.
  In that session 12 skills had lost their description, so Claude could not choose them on its own.
- Two months of transcripts show that `commit-and-push` (called `ship` until 2026-11-24), the browser skills, `update-config` and the grilling skills
  carry almost all use. Story mapping, the plugin code reviewers and several others had none.
- My own skills were linked only into `~/.claude/skills`, so OpenCode, Gemini CLI and Copilot CLI did not see them.

Tested on Claude Code with headless runs:

- `skillOverrides` with the bare name turns off a skill synced from claude.ai, such as `pdf`.
  `enabledPlugins` with `<name>@synced` does not.
- `skillOverrides` and `enabledPlugins` merge key by key: a project can turn one skill or plugin on,
  and the other user-level entries still apply.

### Decision

- A skill or plugin stays on in user settings only when I use it in three or more projects.
  The rest is off in user settings and turned on in the `.claude/settings.json` of the repository that needs it:

  ```json
  {"skillOverrides": {"anatomy": "on"}, "enabledPlugins": {"story-mapping@story-mapping": true}}
  ```

- Off in user settings: `anatomy`, `security-audit`, the `story-mapping` and `claude-security` plugins,
  and the synced skills that need the desktop app or have no use in a terminal
  (`computer-use`, `built-in-browser`, `morning`, `import-memory`, `docs`).
- `list-my-skills`, `install-my-skill` and `find-external-skill` first had `disable-model-invocation: true`, to save listing budget.
  On 2026-12-14 I removed it so Claude can start them when a request fits, at the cost of three descriptions in the listing.
- `make link-skills` links my skills into `~/.claude/skills`, `~/.agents/skills` and `~/.junie/skills`.
  `~/.agents/skills` is read by OpenCode, Gemini CLI, Copilot CLI and Codex.

### Consequences

- A new repository gets only the global set. Turning on a per-repository skill is one line in its settings.
- Committing a skill into a repository with `/install-my-skill` stays for repositories that other people or cloud sessions open.
- The skill gate guards only Claude Code. Other agents load the skills in `~/.agents/skills` without it.
- OpenCode reads both `~/.claude/skills` and `~/.agents/skills`, so it finds each of my skills twice, through links to the same folder.
