---
id: DR-1583ba
title: Gate plugin skills, warning first
status: accepted
date: 2026-12-09
---

## Gate plugin skills, warning first

### Context

The skill gate of [DR-15056d](DR-15056d-scan-skills-by-others-before-they-are-installed-or-used.md) skipped plugin skills.
Most of the skills I use come from plugins, and the two marketplaces run by Anthropic update plugins by other authors on their own.
On 2026-12-09 none of the 80 installed plugin skills had an approval.
Blocking them all at once would stop the skills I use every day.

### Decision

- The hook resolves `plugin:skill` through `~/.claude/plugins/installed_plugins.json`
  to the skill folders of every install of that plugin, in any scope.
  A plugin's skills are its `skills/` folder and every path its manifest adds, so a skill cannot sit where the gate does not look.
- A name the gate cannot find in an installed plugin, as a skill or as a command in `commands/`, is reported in the plugin mode.
- The hook checks standalone and plugin skills both, and blocks when a rejected kind is in block mode.
- An approval is the same hash of the skill folder as for other skills. A plugin update changes the folder and cancels it.
- Plugin skills have their own hook mode. It starts in `warn`: the skill runs and the session shows the warning.
  `make plugin-gate-mode MODE=block` switches it, after `make review-plugins` has approved the plugins I use.
- `make review-plugins` scans the skills of the plugins turned on in user settings, or of `PLUGIN=name`.
- Turning blocking off still needs a person at a terminal.

### Consequences

- Plugin hooks, agents, commands in `commands/` and MCP servers are not covered: they run without the `Skill` tool.
  For those, the only check is reading a plugin before installing it, and keeping auto-update off for marketplaces I do not trust.
- A plugin installed for one project counts too: if any install of the plugin is unapproved, the hook reports it.
- Two plugin skills with the same content share one approval, because approvals are keyed by content.
