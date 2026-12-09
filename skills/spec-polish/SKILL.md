---
name: spec-polish
description: Condense a Markdown spec or doc and strip AI-writing tells, keeping every decision. Use when the user asks to polish, condense, tighten or de-AI a spec, or says /spec-polish.
argument-hint: "<file.md>"
---

# Polish a spec

Input: one Markdown file. Without one, ask which file.

## 1. Read

Read the whole file. List its decisions, requirements and open questions: none of them may be lost.

## 2. Draft the cuts

- Remove restatement and summary paragraphs that add nothing.
- Merge sections that say the same thing.
- Strip AI-writing tells: filler adjectives, "not just X but Y", em-dash padding, hedging.
- Prefer concrete nouns and short declarative sentences.

## 3. Gate

Show a summary of what you would cut or merge, section by section, and confirm the list from step 1 survives.
Wait for the user's yes before writing.

## 4. Write

Apply the cuts. If the file has a doctoc table of contents, regenerate it with `~/.dotfiles/scripts/generate-markdown-toc.sh <file>`.
Then run the Markdown checker on the file: `~/.dotfiles/scripts/check-markdown.sh <file>`.
