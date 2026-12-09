.DEFAULT_GOAL := help

.PHONY: help setup check test records tasks new-task new-decision new-knowledge skills link-skills link-instructions check-my-skill-install write-workflow find-skill scan-skill install-skill update-skills review-skills review-plugins skill-status skill-gate-mode plugin-gate-mode analyze-session lint-md

help: ## List targets
	@grep -E '^[a-zA-Z0-9_-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-22s %s\n", $$1, $$2}'

setup: ## Install Python dependencies with uv and turn on the pre-commit hook
	uv sync
	git config core.hooksPath .githooks

check: test records ## Run the tests and check every record (the pre-commit gate)

test: ## Run the tests of tools/
	uv run pytest -q

records: ## Check every record and instruction file
	uv run ai-office check

tasks: ## List the tasks that still need work, in progress first
	@uv run ai-office list-tasks

new-task: ## Create a task: make new-task TITLE="Short imperative title"
	@test -n "$(TITLE)" || { echo 'Usage: make new-task TITLE="..."'; exit 1; }
	uv run ai-office new task "$(TITLE)"

new-decision: ## Create a decision record: make new-decision TITLE="..."
	@test -n "$(TITLE)" || { echo 'Usage: make new-decision TITLE="..."'; exit 1; }
	uv run ai-office new decision "$(TITLE)"

new-knowledge: ## Create a knowledge record: make new-knowledge TITLE="..."
	@test -n "$(TITLE)" || { echo 'Usage: make new-knowledge TITLE="..."'; exit 1; }
	uv run ai-office new knowledge "$(TITLE)"

skills: ## List the skills in skills/, marking those installed in REPO (default: here)
	@uv run --project "$(CURDIR)" ai-office list-skills --repo "$(or $(REPO),$(CURDIR))"

# Make every skill in skills/ available to Claude Code in all repositories on this machine.
# ~/.claude/skills: Claude Code. ~/.agents/skills: OpenCode, Gemini CLI, GitHub Copilot CLI and Codex.
# ~/.junie/skills: Junie.
SKILL_LINK_DIRS ?= $(HOME)/.claude/skills $(HOME)/.agents/skills $(HOME)/.junie/skills

link-skills: ## Link every skill in skills/ into the global skill folder of each agent (SKILL_LINK_DIRS)
	for target in $(SKILL_LINK_DIRS); do \
		mkdir -p "$$target"; \
		for dir in "$(CURDIR)"/skills/*/; do \
			[ -d "$$dir" ] || continue; \
			ln -sfn "$${dir%/}" "$$target/$$(basename "$$dir")"; \
			echo "linked $$(basename "$$dir") into $$target"; \
		done; \
	done

# Point every agent's global instructions file at instructions/.
# Claude Code reads CLAUDE.md, which imports AGENTS.md and RTK.md (linked next to it).
# The other agents cannot import files, so they read AGENTS.md directly.
# A regular file in the way is kept as <file>.bak-<date>.
INSTRUCTIONS := $(CURDIR)/instructions
INSTRUCTION_LINKS := \
	.claude/CLAUDE.md:CLAUDE.md \
	.claude/AGENTS.md:AGENTS.md \
	.claude/RTK.md:RTK.md \
	.codex/AGENTS.md:AGENTS.md \
	.config/opencode/AGENTS.md:AGENTS.md \
	.pi/agent/AGENTS.md:AGENTS.md \
	.copilot/copilot-instructions.md:AGENTS.md \
	.gemini/GEMINI.md:AGENTS.md

link-instructions: ## Point every agent's global rules file at instructions/
	@for pair in $(INSTRUCTION_LINKS); do \
		target="$(HOME)/$${pair%%:*}"; source="$(INSTRUCTIONS)/$${pair##*:}"; \
		mkdir -p "$$(dirname "$$target")"; \
		if [ -f "$$target" ] && [ ! -L "$$target" ]; then \
			mv "$$target" "$$target.bak-$$(date +%Y%m%d)"; echo "backed up $$target"; \
		fi; \
		ln -sfn "$$source" "$$target"; echo "linked $$target -> $$source"; \
	done

# Both run in the target repository: the commands read and write the current directory.
check-my-skill-install: ## Check one of my skills can be installed in a repo, and print the command: make check-my-skill-install SKILL=<name> REPO=<path> [AGENTS="claude-code opencode"]
	@test -n "$(SKILL)" -a -n "$(REPO)" || { echo 'Usage: make check-my-skill-install SKILL=<name> REPO=<path>'; exit 1; }
	cd "$(REPO)" && uv run --project "$(CURDIR)" ai-office check-my-skill-install "$(SKILL)" $(foreach agent,$(AGENTS),--agent $(agent))

write-workflow: ## Write the skills update workflow into a repo: make write-workflow REPO=<path>
	@test -n "$(REPO)" || { echo 'Usage: make write-workflow REPO=<path>'; exit 1; }
	cd "$(REPO)" && uv run --project "$(CURDIR)" ai-office write-workflow

# Skills written by others go through a SkillSpector scan before they are installed or used.
SKILL_GATE := ./tools/ai_office/skill_gate.py
ACCEPT := $(if $(HIGH_RISK),--accept-high-risk)
STATIC := $(if $(NO_LLM),--no-llm)

find-skill: ## Search for skills by others on skills.sh: make find-skill QUERY="pull request review"
	@test -n "$(QUERY)" || { echo 'Usage: make find-skill QUERY="<keywords>"'; exit 1; }
	@version=$$(uv run python -c 'from ai_office.skills import SKILLS_CLI_PINNED; print(SKILLS_CLI_PINNED)') && \
	npx -y "skills@$$version" find "$(QUERY)"

scan-skill: ## Scan a skill by someone else without installing it: make scan-skill SRC=owner/repo [SKILL=name] [REF=tag] [NO_LLM=1]
	@test -n "$(SRC)" || { echo 'Usage: make scan-skill SRC=owner/repo [SKILL=name] [REF=tag] [NO_LLM=1]'; exit 1; }
	@$(SKILL_GATE) scan "$(SRC)" --skill "$(SKILL)" --ref "$(REF)" $(STATIC)

install-skill: ## Scan a skill by someone else, then install it: make install-skill SRC=owner/repo [SKILL=name] [REF=tag] [NO_LLM=1] [HIGH_RISK=1]
	@test -n "$(SRC)" || { echo 'Usage: make install-skill SRC=owner/repo [SKILL=name] [REF=tag] [NO_LLM=1] [HIGH_RISK=1]'; exit 1; }
	@$(SKILL_GATE) install "$(SRC)" --skill "$(SKILL)" --ref "$(REF)" $(STATIC) $(ACCEPT)

update-skills: ## Scan new versions of the installed skills, then install them: [SKILL=name] [NO_LLM=1] [HIGH_RISK=1]
	@$(SKILL_GATE) update $(if $(SKILL),"$(SKILL)") $(STATIC) $(ACCEPT)

review-skills: ## Scan and approve skills already installed: [SKILL=name-or-path] [NO_LLM=1] [HIGH_RISK=1]
	@$(SKILL_GATE) review $(if $(SKILL),"$(SKILL)") $(STATIC) $(ACCEPT)

review-plugins: ## Scan and approve the skills of plugins: [PLUGIN=name] (default: plugins on in user settings) [NO_LLM=1] [HIGH_RISK=1]
	@$(SKILL_GATE) review --plugins $(if $(PLUGIN),"$(PLUGIN)") $(STATIC) $(ACCEPT)

skill-status: ## List the installed skills and their approval
	@$(SKILL_GATE) status

skill-gate-mode: ## Show or set what Claude Code does with an unapproved skill: [MODE=warn|block]
	@$(SKILL_GATE) mode $(MODE)

plugin-gate-mode: ## Show or set what Claude Code does with an unapproved plugin skill: [MODE=warn|block]
	@$(SKILL_GATE) mode --plugins $(MODE)

analyze-session: ## List what ran in an agent session of REPO: [SESSION=id-or-path] (default: newest finished) [LIST=1]
	@uv run --project "$(CURDIR)" ai-office analyze-session --repo "$(or $(REPO),$(CURDIR))" $(if $(SESSION),--session "$(SESSION)") $(if $(LIST),--list)

# Lints only changed files: Vale on the whole repository can pass the 2-minute command limit.
lint-md: ## Lint the changed and new Markdown files (or FILES="a.md b.md")
	@files="$(FILES)"; \
	[ -n "$$files" ] || files=$$( { git diff --name-only HEAD -- '*.md'; git ls-files --others --exclude-standard -- '*.md'; } | sort -u); \
	if [ -z "$$files" ]; then echo "No changed Markdown files."; else ~/.dotfiles/scripts/check-markdown.sh $$files; fi
