---
name: analyze-session
description: "Analyze one finished agent session: list which skills, hooks, subagents and MCP calls ran, find the friction, and propose fixes to skills, hooks and instructions. Use when the user asks why a skill did not fire, why a hook misbehaved, for a retrospective of a session, or says /analyze-session."
argument-hint: "[session id or transcript path]"
---

# Analyze a session

Input: a session id or a transcript path. Without one, take the newest finished session of the current project.
The tool reads Claude Code transcripts only, so far.

The transcript is private. Keep the report and every quote from it in the chat.
Write nothing from it into a public repository: `~/workspace/ai-office` and `~/.dotfiles` are public.

## 1. Facts

Run from the project the session ran in:

```bash
make -s -C ~/workspace/ai-office analyze-session REPO="$PWD" [SESSION=<id or path>]
```

To choose another session, list them with `LIST=1` and ask which one.
If the tool stops on a record with an unexpected shape, report the line and stop: the transcript format changed, and the tool needs a fix first.

## 2. Conversation

Export the conversation to read it without the tool noise:

```bash
~/.dotfiles/scripts/claude-session-export <transcript> "$(mktemp -d)"
```

It prints the Markdown file it wrote. Read it, and look for friction:

- the user corrects the agent, repeats a request, or undoes a change;
- the agent retries the same step, or a tool call is denied or fails;
- a skill that fits a request did not run, or one ran that did not fit;
- a rule from the instructions was broken.

## 3. Diagnosis

Join the facts and the friction. For each problem, state the cause in one sentence, with its evidence:
a line of the report or a short quote of the conversation.

Look in particular at:

- skills listed without a description: they cannot be chosen by the model;
- hook problems, and hooks whose slowest run takes seconds;
- tool errors that repeat;
- a rule broken more than once: per `~/workspace/ai-office/AGENTS.md`, it should become a check or a tool, not more prose.

## 4. Proposals

Propose at most five fixes, the most useful first. For each one: the problem, the file to change, the change, and the evidence.
Targets are skills, hooks, settings, instruction files and tools.
Say which fixes you could not verify.

## 5. Gate

Stop and ask which fixes to apply. Change nothing before the user's yes.
Apply each approved fix in the repository it belongs to. To leave one for later, record it where pending work lives:

- for `~/workspace/ai-office`: `make -C ~/workspace/ai-office new-task TITLE="..."`;
- for any other repository: `~/.dotfiles/TODO.md`, following the rules at its top;
- private details: `~/workspace/dotfiles-private/TODO.md`, committed and pushed on `main` of that repository.
