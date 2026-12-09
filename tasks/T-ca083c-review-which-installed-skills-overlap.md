---
id: T-ca083c
title: Review which installed skills overlap
status: validating
created: 2026-11-20
---

## Review which installed skills overlap

### Why

Hypothesis: several installed skills cover the same ground, for example `grilling`, `grill-me` and `grill-with-docs`,
and the plugin copies under `mattpocock-skills:`. Overlaps make the wrong skill fire.

### Steps

1. List every skill in `~/.agents/skills`, `~/.claude/skills` and the enabled plugins.
2. Group them by purpose and mark overlaps.
3. Propose which to uninstall. Uninstall only after my yes.

### Log

- 2026-11-20: created during the review of my other repos (DR-03274c).
- 2026-12-09: review done. Findings and changes in DR-2dbe62.
  - Overlap groups: code review (built-in `/code-review` and `/simplify`, `/ship`, the `code-review` plugin,
    `mattpocock-skills:code-review`, open-code-review), security, grilling, slicing and planning, prose cleanup.
  - Grilling: Claude sees one copy of `grill-with-docs`, the plugin one. The copy in `~/.agents/skills` serves the other agents. Kept.
  - Security: `claude-security` and `security-audit` now turn on per repository. `security-guidance` left as is, pending my answer.
  - Slicing: eferro skills kept, `story-mapping` per repository.
  - Prose: `spec-polish` rewritten with a trigger and a gate.
  - Removed four broken `grilling` and `grill-me` links in other agents' folders, stale `skillOverrides` entries,
    an `@synced` setting that did nothing, and the unused `claude-code-workflows` marketplace.
  - Old plugin versions in the cache carry `.orphaned_at`; Claude Code deletes them 14 days later. Nothing to do.
  - Left: the code review group (open-code-review, the `code-review` plugin), and whether Claude may call `/ship` on its own.
- 2026-12-09: code review group settled: open-code-review and its global `ocr` command removed, the `code-review` plugin off,
  `mattpocock-skills:code-review` kept. `ship` set to `user-invocable-only`.
  Correction: the 57 model calls to `ship` before 2026-11-24 were my own skill, renamed then to `commit-and-push`, not the built-in `/ship`.
