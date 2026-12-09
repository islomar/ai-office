"""List what ran in one agent session: skills, commands, hooks, subagents, MCP calls and tool errors.

One reader per agent. Claude Code is the only one so far: its transcripts are JSONL files in
~/.claude/projects/<project folder>/<session id>.jsonl. The format is internal to Claude Code and changes
between versions, so a record the report relies on must have the expected shape, or the reader stops with
the line number. Record types the reader does not use are counted, not checked.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

CLAUDE_PROJECTS = Path.home() / ".claude" / "projects"
COMMAND_NAME = re.compile(r"<command-name>/?([^<]+)</command-name>")
TITLE_TYPES = ("ai-title", "custom-title", "summary")
EXCERPT = 160
STOP_HOOK_WIDTH = 70


class ShapeError(Exception):
    """A record the report relies on does not have the expected shape."""


@dataclass
class Report:
    path: Path
    session_id: str = ""
    cwd: str = ""
    title: str = ""
    started: str = ""
    ended: str = ""
    prompts: int = 0
    skills: Counter = field(default_factory=Counter)  # (name, "model" or "typed")
    commands: Counter = field(default_factory=Counter)  # typed slash commands that are not skills
    hooks: Counter = field(default_factory=Counter)  # (hook name, outcome)
    hook_problems: list[str] = field(default_factory=list)
    hook_slowest_ms: dict = field(default_factory=dict)  # hook name -> slowest run
    subagents: Counter = field(default_factory=Counter)
    mcp_calls: Counter = field(default_factory=Counter)
    tools: Counter = field(default_factory=Counter)
    tool_errors: Counter = field(default_factory=Counter)
    error_examples: list[str] = field(default_factory=list)
    skills_without_description: list[str] = field(default_factory=list)
    other_records: Counter = field(default_factory=Counter)


# --- Finding a transcript ---------------------------------------------------


def project_folder(cwd: Path, projects: Path = CLAUDE_PROJECTS) -> Path:
    """Claude Code names a project folder after its path, with every other character than a letter or digit as '-'."""
    return projects / re.sub(r"[^A-Za-z0-9]", "-", str(cwd))


def sessions(cwd: Path, current: str = "", projects: Path = CLAUDE_PROJECTS) -> list[Path]:
    """The transcripts of a project, newest first, without the running session."""
    folder = project_folder(cwd, projects)
    found = [path for path in folder.glob("*.jsonl") if path.stem != current] if folder.is_dir() else []
    return sorted(found, key=lambda path: path.stat().st_mtime, reverse=True)


def find_transcript(session: str, cwd: Path, current: str = "", projects: Path = CLAUDE_PROJECTS) -> Path:
    """A path, a session id, or empty for the newest finished session of the project in cwd."""
    if session:
        path = Path(session).expanduser()
        if path.is_file():
            return path
        matches = sorted(projects.glob(f"*/{session}.jsonl"))
        if not matches:
            raise FileNotFoundError(f"no transcript for session {session} in {projects}")
        return matches[0]
    found = sessions(cwd, current, projects)
    if not found:
        raise FileNotFoundError(f"no finished session for {cwd} in {project_folder(cwd, projects)}")
    return found[0]


def title_of(path: Path) -> str:
    title = ""
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if any(f'"type":"{kind}"' in line for kind in TITLE_TYPES):
                record = json.loads(line)
                title = record.get("aiTitle") or record.get("customTitle") or record.get("summary") or title
    return title


# --- Claude Code reader -----------------------------------------------------


def need(record: dict, number: int, *keys: str) -> None:
    missing = [key for key in keys if key not in record]
    if missing:
        raise ShapeError(f"line {number}: a {record.get('type')} record has no {', '.join(missing)}")


def excerpt(text: object) -> str:
    if isinstance(text, list):
        text = " ".join(str(part.get("text", "")) if isinstance(part, dict) else str(part) for part in text)
    return " ".join(str(text).split())[:EXCERPT]


class ClaudeCodeReader:
    def read(self, path: Path) -> Report:
        report = Report(path=path)
        tool_names: dict[str, str] = {}
        with path.open(encoding="utf-8") as lines:
            for number, line in enumerate(lines, start=1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as error:
                    raise ShapeError(f"line {number}: not JSON ({error.msg})") from error
                self.record(report, record, number, tool_names)
        report.title = report.title or title_of(path)
        return report

    def record(self, report: Report, record: dict, number: int, tool_names: dict[str, str]) -> None:
        kind = record.get("type")
        if "timestamp" in record:
            report.started = report.started or record["timestamp"]
            report.ended = record["timestamp"]
        report.session_id = report.session_id or record.get("sessionId", "")
        report.cwd = report.cwd or record.get("cwd", "")
        if kind == "assistant":
            need(record, number, "message")
            self.assistant(report, record["message"], tool_names)
        elif kind == "user":
            need(record, number, "message")
            self.user(report, record, tool_names)
        elif kind == "attachment":
            need(record, number, "attachment")
            self.attachment(report, record["attachment"], number)
        elif kind == "system" and record.get("subtype") == "stop_hook_summary":
            need(record, number, "hookInfos", "hookErrors")
            for info in record["hookInfos"]:
                command = info.get("command", "?") if isinstance(info, dict) else str(info)
                report.hooks[(f"Stop: {excerpt(command)[:STOP_HOOK_WIDTH]}", "ran")] += 1
            report.hook_problems += [f"Stop: {excerpt(error)}" for error in record["hookErrors"]]
        elif kind in TITLE_TYPES:
            report.title = record.get("aiTitle") or record.get("customTitle") or record.get("summary") or report.title
        else:
            report.other_records[f"{kind}:{record['subtype']}" if "subtype" in record else str(kind)] += 1

    def assistant(self, report: Report, message: dict, tool_names: dict[str, str]) -> None:
        for block in message.get("content") or []:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            name, arguments = block["name"], block.get("input") or {}
            tool_names[block["id"]] = name
            report.tools[name] += 1
            if name == "Skill":
                report.skills[(arguments.get("skill", "?"), "model")] += 1
            elif name in ("Agent", "Task"):
                report.subagents[arguments.get("subagent_type") or "general-purpose"] += 1
            elif name.startswith("mcp__"):
                _, server, tool = name.split("__", 2)
                report.mcp_calls[f"{server}:{tool}"] += 1

    def user(self, report: Report, record: dict, tool_names: dict[str, str]) -> None:
        content = record["message"].get("content")
        if isinstance(content, str):
            typed = COMMAND_NAME.search(content)
            if typed:
                report.commands[typed.group(1)] += 1
            elif not record.get("isMeta") and not content.startswith("<"):
                report.prompts += 1
            return
        for block in content or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text" and not record.get("isMeta") and not block.get("text", "").startswith("<"):
                report.prompts += 1
            if block.get("type") == "tool_result" and block.get("is_error"):
                name = tool_names.get(block.get("tool_use_id", ""), "?")
                report.tool_errors[name] += 1
                report.error_examples.append(f"{name}: {excerpt(block.get('content', ''))}")

    def attachment(self, report: Report, attachment: dict, number: int) -> None:
        kind = attachment.get("type", "")
        if kind.startswith("hook_"):
            need(attachment | {"type": f"attachment {kind}"}, number, "hookName")
            outcome = {"hook_success": "ok", "hook_additional_context": "added context", "hook_system_message": "message"}
            if kind in outcome:
                result = outcome[kind]
                if kind == "hook_success" and str(attachment.get("exitCode", "0")) != "0":
                    result = f"exit {attachment['exitCode']}"
                if "durationMs" in attachment:
                    name, duration = attachment["hookName"], int(attachment["durationMs"])
                    report.hook_slowest_ms[name] = max(duration, report.hook_slowest_ms.get(name, 0))
            else:
                result = kind.removeprefix("hook_").replace("_", " ")
                detail = attachment.get("blockingError") or attachment.get("stderr") or attachment.get("content") or ""
                report.hook_problems.append(f"{attachment['hookName']} ({result}): {excerpt(detail)}")
            report.hooks[(attachment["hookName"], result)] += 1
        elif kind == "skill_listing":
            need(attachment | {"type": "attachment skill_listing"}, number, "content")
            report.skills_without_description = [
                line[2:].strip()
                for line in attachment["content"].splitlines()
                if line.startswith("- ") and ": " not in line
            ]
        else:
            report.other_records[f"attachment:{kind}"] += 1


READERS = {"claude-code": ClaudeCodeReader}


# --- Output -----------------------------------------------------------------


def typed_skills(report: Report, skill_names: set[str]) -> None:
    """A typed command that names a skill counts as a skill typed by the user."""
    for command, count in list(report.commands.items()):
        if command in skill_names or command.split(":")[-1] in skill_names:
            report.skills[(command, "typed")] += count
            del report.commands[command]


def format_report(report: Report) -> str:
    def table(title: str, counter: Counter, label=str) -> list[str]:
        if not counter:
            return [f"## {title}", "", "None.", ""]
        rows = [f"- {label(key)}: {count}" for key, count in sorted(counter.items(), key=lambda item: (-item[1], str(item[0])))]
        return [f"## {title}", "", *rows, ""]

    lines = [
        f"# Session {report.session_id or report.path.stem}",
        "",
        f"- Title: {report.title or '-'}",
        f"- Project: {report.cwd or '-'}",
        f"- From {report.started or '?'} to {report.ended or '?'}",
        f"- Prompts typed: {report.prompts}",
        f"- Transcript: {report.path}",
        "",
    ]
    lines += table("Skills", report.skills, lambda key: f"{key[0]} ({key[1]})")
    lines += table("Typed commands", report.commands)
    lines += table("Hooks", report.hooks, lambda key: f"{key[0]} ({key[1]})")
    if report.hook_slowest_ms:
        slowest = sorted(report.hook_slowest_ms.items(), key=lambda item: -item[1])
        lines += ["## Slowest run of each hook", "", *[f"- {name}: {ms} ms" for name, ms in slowest], ""]
    if report.hook_problems:
        lines += ["## Hook problems", "", *[f"- {problem}" for problem in report.hook_problems], ""]
    lines += table("Subagents", report.subagents)
    lines += table("MCP calls", report.mcp_calls)
    lines += table("Tool calls", report.tools)
    lines += table("Tool errors", report.tool_errors)
    if report.error_examples:
        lines += ["## Tool error examples", "", *[f"- {example}" for example in report.error_examples[:10]], ""]
    if report.skills_without_description:
        lines += ["## Skills listed without a description", "", *[f"- {name}" for name in report.skills_without_description], ""]
    lines += [f"Records this report does not use: {sum(report.other_records.values())}, of {len(report.other_records)} types.", ""]
    return "\n".join(lines)


def format_sessions(paths: list[Path], limit: int) -> str:
    rows = [f"{path.stem}  {title_of(path) or '-'}" for path in paths[:limit]]
    return "\n".join(rows) if rows else "No finished sessions."


def skill_names_seen(path: Path) -> set[str]:
    """Names in the skill listings of a transcript, to tell typed skills from other commands."""
    names: set[str] = set()
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if '"skill_listing"' in line:
                attachment = json.loads(line).get("attachment", {})
                names.update(attachment.get("names") or [])
    return names | {name.split(":")[-1] for name in names}
