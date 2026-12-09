"""Tests for tools/ai_office/session.py, with small transcripts in the shape Claude Code writes."""

import json
import os
from pathlib import Path

import pytest

from ai_office import session

SESSION_ID = "11111111-2222-3333-4444-555555555555"


def record(kind, **fields):
    return {"type": kind, "sessionId": SESSION_ID, "cwd": "/work/demo", "timestamp": "2026-12-09T10:00:00Z", **fields}


def tool_use(tool_id, name, arguments):
    return record("assistant", message={"content": [{"type": "tool_use", "id": tool_id, "name": name, "input": arguments}]})


def write(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(item) + "\n" for item in records))
    return path


TRANSCRIPT = [
    {"type": "ai-title", "aiTitle": "Fix the build", "sessionId": SESSION_ID},
    record("attachment", attachment={"type": "skill_listing", "content": "- commit-and-push: Lint and push\n- pdf\n- story:map",
                                     "names": ["commit-and-push", "pdf", "story:map"]}),
    record("user", message={"content": "fix the build"}),
    record("user", message={"content": "<command-name>/commit-and-push</command-name>"}),
    record("user", message={"content": "<command-name>/clear</command-name>"}),
    record("user", isMeta=True, message={"content": [{"type": "text", "text": "skill body"}]}),
    tool_use("t1", "Skill", {"skill": "grilling"}),
    tool_use("t2", "Agent", {"subagent_type": "Explore", "description": "find"}),
    tool_use("t3", "mcp__context7__query-docs", {}),
    tool_use("t4", "Bash", {"command": "make"}),
    record("user", message={"content": [{"type": "tool_result", "tool_use_id": "t4", "is_error": True, "content": "make: *** failed"}]}),
    record("attachment", attachment={"type": "hook_success", "hookName": "PreToolUse:Bash", "hookEvent": "PreToolUse", "exitCode": 0,
                                     "durationMs": 62}),
    record("attachment", attachment={"type": "hook_blocking_error", "hookName": "PostToolUse:Edit", "hookEvent": "PostToolUse",
                                     "blockingError": "rumdl found issues"}),
    record("system", subtype="stop_hook_summary", hookInfos=[{"command": "paplay"}], hookErrors=[]),
    record("permission-mode", permissionMode="auto"),
]


def test_reports_skills_hooks_subagents_mcp_calls_and_errors(tmp_path):
    path = write(tmp_path / "s.jsonl", TRANSCRIPT)
    report = session.ClaudeCodeReader().read(path)
    session.typed_skills(report, session.skill_names_seen(path))

    assert report.session_id == SESSION_ID
    assert report.title == "Fix the build"
    assert report.prompts == 1
    assert report.skills == {("grilling", "model"): 1, ("commit-and-push", "typed"): 1}
    assert report.commands == {"clear": 1}
    assert report.subagents == {"Explore": 1}
    assert report.mcp_calls == {"context7:query-docs": 1}
    assert report.tool_errors == {"Bash": 1}
    assert report.error_examples == ["Bash: make: *** failed"]
    assert report.hooks == {("PreToolUse:Bash", "ok"): 1, ("PostToolUse:Edit", "blocking error"): 1, ("Stop: paplay", "ran"): 1}
    assert report.hook_problems == ["PostToolUse:Edit (blocking error): rumdl found issues"]
    assert report.hook_slowest_ms == {"PreToolUse:Bash": 62}
    assert report.skills_without_description == ["pdf", "story:map"]
    assert report.other_records == {"permission-mode": 1}


def test_the_report_names_every_section(tmp_path):
    text = session.format_report(session.ClaudeCodeReader().read(write(tmp_path / "s.jsonl", TRANSCRIPT)))
    for heading in ("## Skills", "## Hooks", "## Hook problems", "## Subagents", "## MCP calls", "## Tool errors",
                    "## Skills listed without a description"):
        assert heading in text


@pytest.mark.parametrize("broken", [
    record("attachment", attachment={"type": "hook_success", "hookEvent": "Stop"}),
    record("attachment", attachment={"type": "skill_listing"}),
    record("system", subtype="stop_hook_summary"),
    {"type": "assistant"},
])
def test_stops_on_a_record_it_relies_on_with_an_unexpected_shape(tmp_path, broken):
    path = write(tmp_path / "s.jsonl", [record("user", message={"content": "hi"}), broken])
    with pytest.raises(session.ShapeError, match="line 2"):
        session.ClaudeCodeReader().read(path)


def test_counts_record_types_it_does_not_use(tmp_path):
    path = write(tmp_path / "s.jsonl", [{"type": "something-new"}, record("attachment", attachment={"type": "date"})])
    assert session.ClaudeCodeReader().read(path).other_records == {"something-new": 1, "attachment:date": 1}


def test_picks_the_newest_finished_session_of_the_project(tmp_path):
    projects = tmp_path / "projects"
    folder = session.project_folder(Path("/home/me/work/my.repo"), projects)
    assert folder.name == "-home-me-work-my-repo"
    older = write(folder / "older.jsonl", TRANSCRIPT)
    newer = write(folder / "newer.jsonl", TRANSCRIPT)
    running = write(folder / "running.jsonl", TRANSCRIPT)
    for age, path in enumerate((running, newer, older)):
        os.utime(path, (1_000_000 - age, 1_000_000 - age))

    assert session.find_transcript("", Path("/home/me/work/my.repo"), "running", projects) == newer
    assert session.find_transcript("older", Path("/elsewhere"), "", projects) == older
    assert session.find_transcript(str(running), Path("/elsewhere"), "running", projects) == running
    with pytest.raises(FileNotFoundError):
        session.find_transcript("", Path("/elsewhere"), "", projects)
