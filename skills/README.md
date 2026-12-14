# Skills

One folder per skill: `skills/<name>/SKILL.md`, in the [Agent Skills](https://agentskills.io) format.
Scripts that a skill needs go in `tools/`, with tests, so the skill stays short.

A skill is a flow with phases and gates.
A gate is a point where the agent stops and waits for a human decision.

Install one skill in another project:

```bash
npx -y skills@1.8.1 add islomar/ai-office --skill <name> -a claude-code
```

## Installed skills

State on 2026-12-14, for Claude Code.
It goes stale: check it against `~/.claude/skills`, `~/.agents/.skill-lock.json` and the settings files before you trust it.

### Global skills

My skills, linked from this folder into `~/.claude/skills` and `~/.agents/skills` by `make link-skills`:

| Skill | Global state |
| --- | --- |
| `analyze-session` | on |
| `commit-and-push` | on |
| `find-external-skill` | on |
| `install-my-skill` | on |
| `list-my-skills` | on |
| `onboard-repo` | on |
| `spec-polish` | on |

Skills by other authors, installed with the skills CLI into `~/.agents/skills` and recorded in `~/.agents/.skill-lock.json`:

| Skill | Source | Global state |
| --- | --- | --- |
| `complexity-review` | `eferro/skill-factory` | on |
| `hamburger-method` | `eferro/skill-factory` | on |
| `small-safe-steps` | `eferro/skill-factory` | on |
| `hexagonal-architecture` | `eferro/skill-factory` | on |
| `mutation-testing` | `eferro/skill-factory` | on |
| `anatomy` | `wheresryan22/anatomy` | off in `skillOverrides` |
| `security-audit` | `cloudflare/security-audit-skill` | off in `skillOverrides` |
| `show-me` | `humanlayer/skills` | off in `skillOverrides` |
| `simple-english` | `AminBlg/SimpleEnglish` | off in `skillOverrides` |
| `grill-with-docs` | `mattpocock/skills` | not linked into `~/.claude/skills`: other agents only |
| `notion-cli` | `makenotion/skills` | not linked into `~/.claude/skills`: other agents only |

Plugins that add skills:

| Plugin | Author | Skills | Global state |
| --- | --- | --- | --- |
| `mattpocock-skills` | Matt Pocock | `tdd`, `diagnosing-bugs`, `prototype`, `research`, `domain-modeling`, `codebase-design`, `code-review`, `pr`, `wizard`, `grilling`, `writing-for-agents` | on |
| `telegram` | Anthropic official marketplace | `access`, `configure` | on |
| `context7` | Upstash | `context7-mcp` | on |
| `remove-ai-marks` | synced from claude.ai, author not recorded | `remove-ai-marks` | on |

`security-guidance` is on too, but it adds hooks, not skills.

Skills synced from claude.ai (`anthropic-skills:*`), by Anthropic:

- On: `chrome-browser`, `deep-research`, `docx`, `google-workspace`, `pdf`, `pptx`, `xlsx`, `skill-creator`, `android-widget-builder`, `iphone-widget-builder`.
- Off in `skillOverrides`: `built-in-browser`, `computer-use`, `docs`, `import-memory`, `morning`.

Claude Code also ships built-in skills, such as `simplify`, `code-review`, `security-review`, `init` and `claude-api`.
They are not installed, so this file does not track them.

### Active per repository

| Repository | Active skills | Project settings |
| --- | --- | --- |
| `ai-office` | Every global skill marked on | No overrides |
| `corporate-hotel-booking` | Every global skill marked on, except `commit-and-push` and `remove-ai-marks`, plus its own `review-acceptance-criteria` | `.claude/settings.json` turns off `commit-and-push`; `.claude/settings.local.json` turns off `remove-ai-marks`; `.claude/skills/review-acceptance-criteria` |
| `coffee-machine-kata-template` | None of the installed skills: only Claude Code built-ins | `.claude/settings.json` denies `Skill(...)` for every skill above |
| `coffee-machine-kata-experiment-baseline` | None of the installed skills: only Claude Code built-ins | Same `.claude/settings.json` as the template |
