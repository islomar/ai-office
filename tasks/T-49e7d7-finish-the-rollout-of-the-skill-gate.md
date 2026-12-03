---
id: T-49e7d7
title: Finish the rollout of the skill gate
status: open
created: 2026-12-02
---

## Finish the rollout of the skill gate

### Why

Hypothesis: with the gate from DR-15056d in block mode, no skill by someone else runs without a scan and an approval.

### Steps

1. Run `make review-skills` in a terminal. Read each report before approving.
2. Uninstall the skills that are not worth approving.
3. Run `make skill-status`, then `make skill-gate-mode MODE=block`.
4. Decide whether to cover plugins: marketplace sources and automatic updates.

### Log

- 2026-12-02: gate, tests and hooks written.
- 2026-12-03: steps 1 to 3 done. `make skill-status` shows block mode and no unapproved skill.
- 2026-12-03: scans now use an LLM, with a static fallback (DR-5c33b5). Approvals from before that rest on static scans.
  A new scan of the automatic ones found nothing malicious.
- 2026-12-03: added `scan-skill`, `find-skill` and the `find-external-skill` skill.
- Left: step 4, decide whether to cover plugins.
