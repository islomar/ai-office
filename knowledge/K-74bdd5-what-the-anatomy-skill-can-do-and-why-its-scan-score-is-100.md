---
id: K-74bdd5
title: What the anatomy skill can do and why its scan score is 100
updated: 2026-12-03
---

## What the anatomy skill can do and why its scan score is 100

A review of [anatomy](https://github.com/wheresryan22/anatomy) on 2026-12-03 found nothing malicious.
SkillSpector scores it 100 because of drawing data and install instructions.
The reviewed copy has the skill gate hash that starts with `6a42d9cb8eda`.

The scan reported 481 findings:

- 462 "context window stuffing": the 12 sampled are repeated SVG coordinates in an example page.
- 2 "obfuscated code": base64 in an example page. `t3Unpack` in `kit/turn.mjs` decodes such strings into numbers, not code.
- 3 about incomplete analysis or references, 12 about install and configuration text in the README and changelog, 1 "without asking" about small figures,
  and 1 about undeclared tools.

Three capabilities matter more than the score:

- `scripts/session.mjs` reads the current Claude Code session log in `~/.claude/projects`, only when publishing a figure.
  It returns the minutes, the token count and the timestamps. `--no-session` turns it off.
- `scripts/publish.mjs --submit` forks, pushes and opens a pull request on a public gallery with the `gh` login.
  It publishes the figure's source, the prompt, the time and the tokens. `--yes` skips its question.
- The capture scripts run headless Chrome with `--no-sandbox` on Linux, with a separate profile.

Limits of the review: the scanner fully inspected 17 of 155 files before its time limit.
The rest was searched for risky calls, outside addresses and hidden text.
`SKILL.md`, `references/publish.md`, `session.mjs` and `publish.mjs` were read. Not every line of the other files was.

### Why

The score will probably stay above 50 in later versions, so it does not tell a safe update from a harmful one.

### How to apply

- Before updating, compare the new version with the installed one, and read what changed in `SKILL.md`, `references/`, `scripts/` and `kit/`:

  ```bash
  new=$(mktemp -d)
  git clone --quiet --depth 1 https://github.com/wheresryan22/anatomy.git "$new/anatomy"
  diff -r --brief --exclude=.git ~/.agents/skills/anatomy "$new/anatomy"
  ```

- Look for new uses of `child_process`, `fetch`, `process.env` and `homedir`, and for new outside addresses.
- Before publishing a figure, check the prompt for private details. Never pass `--yes` without an explicit yes from the user.
- Open only pages that the skill built with its Chrome scripts.
- After accepting a new version, update this record.
