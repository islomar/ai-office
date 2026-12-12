# <https://lnkd.in/p/exjqr6q3>

```text
Help me set up my first scheduled Claude agent in GitHub Actions. Work step by step. Ask me one question at a time and wait for my answer.

1. Scan this repo: languages, test and lint commands, CI, weak spots (untested files, lint warnings, flaky tests, stale docs).
2. Propose 3 candidate jobs for the first bot and recommend one. Good candidates: the result is checked by a command, the diff is small, the risk is low, the work repeats. Examples: add tests for one untested module, fix one lint warning class, remove one dead export, fix one stale README section.
3. Help me connect Claude to GitHub (/install-github-app, or a CLAUDE_CODE_OAUTH_TOKEN secret).
4. Write .github/workflows/<bot>.yml with anthropics/claude-code-action@v1: a weekly cron plus workflow_dispatch, minimal permissions, a concurrency group, a timeout, a max-turns limit, and a short tool allowlist.
5. Write the bot prompt in .github/prompts/<bot>.md. Rules: one change per run; run the verify command; open a draft PR on branch bot/<bot>/; if nothing is worth doing, stop without a PR; never edit .github/ or secrets.
6. Add guardrails outside the agent: skip if this bot already has an open PR; re-run the verify command after the agent; fail if the diff leaves the allowed paths.
7. Give the bot memory: a ledger issue it reads before work and updates after, so it does not repeat itself.
8. Trigger one manual run with me and review the PR together. Then tune the prompt.
```
