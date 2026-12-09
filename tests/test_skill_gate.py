"""Tests for tools/ai_office/skill_gate.py. Each test has its own home folder and a fake SkillSpector."""

import json
import os
import pty
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "tools/ai_office/skill_gate.py"

# Reads the result to give from $HOME/scanner.json and logs each call.
FAKE_SCANNER = """#!/usr/bin/python3 -I
import json, os, sys, time
home = os.environ["HOME"]
plan = json.load(open(home + "/scanner.json"))
if "--no-llm" not in sys.argv:
    plan.update(plan.get("llm", {}))
open(home + "/scans.log", "a").write(" ".join([os.environ.get("SKILLSPECTOR_PROVIDER", "-"), *sys.argv[1:]]) + "\\n")
time.sleep(plan.get("sleep", 0))
if plan.get("report", True):
    json.dump({
        "risk_assessment": {"score": plan["score"], "severity": "X", "recommendation": "X"},
        "analysis_completeness": {"is_complete": plan.get("complete", True), "coverage_percent": 50},
        "execution_successful": True,
        "metadata": plan.get("metadata", {"llm_available": True, "llm_calls_attempted": 2, "llm_calls_succeeded": 2}),
        "issues": [{"severity": "HIGH", "id": "T1", "pattern": "p", "finding": "\\x1b[2Jhidden", "location": {}}],
    }, open(sys.argv[sys.argv.index("--output") + 1], "w"))
sys.exit(plan.get("exit", 1 if plan["score"] > 50 else 0))
"""


class SkillGateTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        scanner = self.home / "bin/skillspector"
        scanner.parent.mkdir()
        scanner.write_text(FAKE_SCANNER)
        scanner.chmod(0o755)
        claude = scanner.parent / "claude"
        claude.write_text("#!/bin/sh\n")
        claude.chmod(0o755)
        self.env = {"HOME": str(self.home), "PATH": f"{scanner.parent}:/usr/bin:/bin", "SKILL_GATE_SCAN_TIMEOUT": "5"}
        self.agents = self.home / ".agents/skills"
        self.claude = self.home / ".claude/skills"
        self.scanner(score=0)

    def scanner(self, **plan):
        (self.home / "scanner.json").write_text(json.dumps(plan))

    def scans(self):
        log = self.home / "scans.log"
        return log.read_text().splitlines() if log.exists() else []

    def skill(self, folder, name="demo", text="Do it"):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: d\n---\n{text}\n")
        return folder

    def gate(self, *arguments, stdin="", answers=None):
        """With answers, the script gets a terminal as stdin and reads them from it."""
        if answers is None:
            return subprocess.run([SCRIPT, *arguments], input=stdin, env=self.env, capture_output=True, text=True)
        controller, terminal = pty.openpty()
        os.write(controller, answers.encode())
        try:
            return subprocess.run([SCRIPT, *arguments], stdin=terminal, env=self.env, capture_output=True, text=True)
        finally:
            os.close(controller)
            os.close(terminal)

    def hook(self, name, event="PreToolUse", cwd=None):
        payload = {"hook_event_name": event, "cwd": str(cwd or self.home)}
        payload.update({"tool_input": {"skill": name}} if event == "PreToolUse" else {"command_name": name})
        return self.gate("hook", stdin=json.dumps(payload))

    # Scan only

    def test_scan_reports_without_installing_or_approving(self):
        source = str(self.skill(self.home / "src/demo").parent)
        cases = {
            "install it without asking": {"score": 20},
            "ask for your approval": {"score": 0, "complete": False},
            "block it": {"score": 51},
        }
        for verdict, plan in cases.items():
            with self.subTest(verdict):
                self.scanner(**plan)
                result = self.gate("scan", source)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"install-skill would {verdict}", result.stdout)
                self.assertFalse((self.agents / "demo").exists())
                self.assertFalse((self.claude / "demo").is_symlink())
                self.assertFalse((self.home / ".local/state/skill-gate/state.json").exists())
        self.scanner(score=0)
        self.assertEqual(self.gate("install", source).returncode, 0)
        self.assertEqual(len(self.scans()), len(cases) + 1)

    def test_scan_fails_without_a_usable_report(self):
        source = self.skill(self.home / "src/demo").parent
        self.scanner(score=0, report=False)
        result = self.gate("scan", str(source))
        self.assertEqual(result.returncode, 1)
        self.assertIn("BLOCKED", result.stderr)

    def test_scan_prints_the_commit_to_install(self):
        source = self.skill(self.home / "src/demo").parent
        git = ["git", "-C", str(source), "-c", "user.name=t", "-c", "user.email=t@example.com"]
        for arguments in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
            subprocess.run([*git, *arguments], env=self.env, check=True)
        commit = subprocess.run([*git, "rev-parse", "HEAD"], env=self.env, capture_output=True, text=True).stdout.strip()
        self.assertIn(f"SKILL=demo REF={commit}", self.gate("scan", str(source)).stdout)
        self.assertEqual(self.gate("install", str(source), "--skill", "demo", "--ref", commit).returncode, 0)

    # LLM and fallback

    def test_a_failed_llm_scan_falls_back_to_the_static_scan_and_asks(self):
        source = str(self.skill(self.home / "src/demo").parent)
        calls = {"llm_available": True, "llm_calls_attempted": 2, "llm_calls_succeeded": 2}
        cases = {
            "scanner error": {"exit": 2},
            "scanner error with a reason": {"exit": 2, "metadata": {"llm_error": "3 of 3 calls failed"}},
            "no report": {"report": False},
            "timeout": {"sleep": 30},
            "not available": {"metadata": {**calls, "llm_available": False, "llm_error": "\x1b[2Jno login"}},
            "a failed call": {"metadata": {**calls, "llm_calls_succeeded": 1}},
            "degraded": {"metadata": {**calls, "llm_degraded": True}},
            "no calls": {"metadata": {"llm_available": True}},
            "no metadata": {"metadata": None},
        }
        self.env["SKILL_GATE_SCAN_TIMEOUT"] = "1"
        for case, llm in cases.items():
            with self.subTest(case):
                self.scanner(score=0, llm=llm)
                before = len(self.scans())
                result = self.gate("install", source)
                self.assertEqual(result.returncode, 1)
                self.assertIn("WARNING: LLM scan failed (", result.stdout)
                self.assertNotIn("\x1b", result.stdout)
                self.assertIn("needs a person", result.stderr)
                self.assertEqual(["--no-llm" in scan for scan in self.scans()[before:]], [False, True])
                self.assertFalse((self.agents / "demo").exists())
        self.assertIn("would ask for your approval", self.gate("scan", source).stdout)
        self.assertEqual(self.gate("install", source, answers="y\n").returncode, 0)

    def test_the_fallback_says_why_the_llm_failed(self):
        source = str(self.skill(self.home / "src/demo").parent)
        self.scanner(score=0, llm={"exit": 2, "metadata": {"llm_error": "3 of 3 calls failed"}})
        self.assertIn("exit code 2: 3 of 3 calls failed)", self.gate("scan", source).stdout)
        (self.home / "bin/claude").unlink()
        self.assertIn("(claude is not on the PATH)", self.gate("scan", source).stdout)

    def test_the_higher_score_counts_after_a_fallback(self):
        source = str(self.skill(self.home / "src/demo").parent)
        failed = {"llm_available": True, "llm_calls_attempted": 2, "llm_calls_succeeded": 1}
        for static_score, llm_score in ((0, 80), (80, 0)):
            with self.subTest(static=static_score, llm=llm_score):
                self.scanner(score=static_score, llm={"score": llm_score, "metadata": failed})
                result = self.gate("install", source, answers="y\n")
                self.assertEqual(result.returncode, 1)
                self.assertIn("score 80 is above", result.stderr)

    def test_no_llm_runs_one_static_scan_with_the_usual_rules(self):
        source = str(self.skill(self.home / "src/demo").parent)
        self.scanner(score=0, llm={"exit": 2})
        self.assertIn("NO_LLM=1", self.gate("scan", source, "--no-llm").stdout)
        result = self.gate("install", source, "--no-llm")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("WARNING", result.stdout)
        self.assertTrue(all("--no-llm" in scan for scan in self.scans()))
        self.assertEqual(len(self.scans()), 2)

    # Install

    def test_installs_a_low_risk_skill_and_the_hook_accepts_it(self):
        source = self.skill(self.home / "src/demo")
        result = self.gate("install", str(source.parent))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.claude / "demo").resolve(), self.agents / "demo")
        self.assertEqual(self.hook("demo").returncode, 0)
        self.assertEqual(len(self.scans()), 1)
        self.assertTrue(self.scans()[0].startswith("claude_cli "))
        self.assertNotIn("--no-llm", self.scans()[0])
        self.assertNotIn("--use-shipped-baseline", self.scans()[0])

    def test_refuses_to_install(self):
        self.skill(self.home / "src/demo")
        cases = {
            "high score": {"score": 51},
            "medium score without a terminal": {"score": 21},
            "partial scan without a terminal": {"score": 0, "complete": False},
            "scanner error": {"score": 0, "exit": 2},
            "no report": {"score": 0, "report": False},
            "timeout": {"score": 0, "sleep": 30},
        }
        self.env["SKILL_GATE_SCAN_TIMEOUT"] = "1"
        for case, plan in cases.items():
            with self.subTest(case):
                self.scanner(**plan)
                result = self.gate("install", str(self.home / "src"))
                self.assertEqual(result.returncode, 1)
                self.assertIn("BLOCKED", result.stderr)
                self.assertFalse((self.agents / "demo").exists())
                self.assertFalse((self.claude / "demo").is_symlink())

    def test_a_person_can_approve_a_medium_score(self):
        self.skill(self.home / "src/demo")
        self.scanner(score=43, complete=False)
        self.assertEqual(self.gate("install", str(self.home / "src"), answers="n\n").returncode, 1)
        result = self.gate("install", str(self.home / "src"), answers="y\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("\x1b", result.stdout)

    def test_a_high_score_needs_the_flag_the_name_and_a_reason(self):
        source = self.skill(self.home / "src/demo").parent
        self.scanner(score=100)
        self.assertEqual(self.gate("install", str(source), answers="demo\nread it\n").returncode, 1)
        high_risk = ("install", str(source), "--accept-high-risk")
        self.assertEqual(self.gate(*high_risk, answers="y\nread it\n").returncode, 1)
        self.assertEqual(self.gate(*high_risk, answers="demo\n\n").returncode, 1)
        self.assertEqual(self.gate(*high_risk, answers="demo\nread it\n").returncode, 0)

    def test_refuses_links_that_leave_the_skill(self):
        source = self.skill(self.home / "src/demo")
        (self.home / "secret").write_text("x")
        (source / "notes.md").symlink_to("../../secret")
        result = self.gate("install", str(source.parent))
        self.assertIn("links outside", result.stderr)
        self.assertEqual(self.scans(), [])

    def test_refuses_unsafe_names_and_existing_skills(self):
        self.skill(self.home / "src", name="../../evil")
        self.assertIn("invalid skill name", self.gate("install", str(self.home / "src")).stderr)
        self.skill(self.home / "other/demo")
        self.skill(self.claude / "demo", text="mine")
        self.assertIn("already exists", self.gate("install", str(self.home / "other")).stderr)

    def test_asks_which_skill_when_there_are_several(self):
        self.skill(self.home / "src/one", name="one")
        self.skill(self.home / "src/two", name="two")
        self.assertIn("several skills match", self.gate("install", str(self.home / "src")).stderr)
        self.assertEqual(self.gate("install", str(self.home / "src"), "--skill", "two").returncode, 0)
        self.assertEqual([d.name for d in self.agents.iterdir()], ["two"])

    # Update

    def git(self, *arguments):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", "-C", self.home / "repo", *identity, *arguments], check=True, env=self.env, capture_output=True)

    def test_update_scans_new_versions_and_keeps_the_old_one_when_refused(self):
        source = self.skill(self.home / "repo/skills/demo")
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "one")
        self.assertEqual(self.gate("install", str(self.home / "repo")).returncode, 0)
        self.assertIn("no changes", self.gate("update").stdout)
        self.assertEqual(len(self.scans()), 1)

        self.skill(source, text="Version two")
        self.git("commit", "-qam", "two")
        self.scanner(score=80)
        self.assertEqual(self.gate("update").returncode, 1)
        self.assertNotIn("Version two", (self.agents / "demo/SKILL.md").read_text())
        self.scanner(score=0)
        self.assertEqual(self.gate("update").returncode, 0)
        self.assertIn("Version two", (self.agents / "demo/SKILL.md").read_text())
        self.assertEqual(self.hook("demo").returncode, 0)

    def test_update_reads_the_lock_file_of_the_skills_cli(self):
        self.skill(self.home / "repo/skills/demo", text="New")
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "one")
        self.skill(self.agents / "demo", text="Old")
        entry = {"sourceUrl": str(self.home / "repo"), "skillPath": "skills/demo/SKILL.md"}
        (self.home / ".agents/.skill-lock.json").write_text(json.dumps({"skills": {"demo": entry}}))
        self.assertEqual(self.gate("update").returncode, 0)
        self.assertIn("New", (self.agents / "demo/SKILL.md").read_text())

    # Review and hook

    def test_any_change_cancels_the_approval(self):
        folder = self.skill(self.claude / "demo")
        self.assertEqual(self.hook("demo").returncode, 2)
        self.assertEqual(self.gate("review").returncode, 0)
        self.assertEqual(self.hook("demo").returncode, 0)
        (folder / "__pycache__").mkdir()
        (folder / "__pycache__/a.pyc").write_text("x")
        self.assertEqual(self.hook("demo").returncode, 0)
        (folder / "run.sh").write_text("echo hi")
        self.assertEqual(self.hook("demo").returncode, 2)

    def test_review_by_name_covers_both_copies_and_accepts_a_path(self):
        self.skill(self.claude / "demo", text="one")
        self.skill(self.agents / "demo", text="two")
        self.assertEqual(self.gate("review", "demo").returncode, 0)
        self.assertNotIn("NOT APPROVED", self.gate("status").stdout)
        project = self.skill(self.home / "project/.claude/skills/other")
        self.assertEqual(self.gate("review", str(project)).returncode, 0)
        self.assertEqual(self.hook("other", cwd=self.home / "project").returncode, 0)

    def test_hook_covers_typed_commands_project_skills_and_declared_names(self):
        project = self.home / "project"
        self.skill(project / ".claude/skills/folder", name="alias")
        self.skill(project / "apps/web/.claude/skills/deploy", name="deploy")
        for name in ("folder", "alias", "apps/web:deploy"):
            with self.subTest(name):
                self.assertEqual(self.hook(name, "UserPromptExpansion", project / "src").returncode, 2)
                self.assertEqual(self.hook(name, "PreToolUse", project).returncode, 2)

    def test_hook_ignores_skills_without_a_folder(self):
        for name in ("code-review", "plugin:skill"):
            self.assertEqual(self.hook(name).returncode, 0)

    def test_own_skills_and_exact_copies_are_trusted(self):
        own = self.skill(self.home / "workspace/ai-office/skills/demo")
        self.claude.mkdir(parents=True)
        (self.claude / "demo").symlink_to(own)
        self.assertEqual(self.hook("demo").returncode, 0)
        copy = self.skill(self.home / "project/.claude/skills/demo")
        self.assertEqual(self.hook("demo", cwd=self.home / "project").returncode, 0)
        (copy / "extra.md").write_text("x")
        self.assertEqual(self.hook("demo", cwd=self.home / "project").returncode, 2)

    def test_warn_mode_lets_the_skill_run_with_a_message(self):
        self.skill(self.claude / "demo")
        self.assertEqual(self.gate("mode", "warn").returncode, 0)
        result = self.hook("demo")
        self.assertEqual(result.returncode, 0)
        self.assertIn("demo is new or changed", json.loads(result.stdout)["systemMessage"])
        self.assertEqual(self.gate("mode", "block").returncode, 0)
        self.assertEqual(self.hook("demo").returncode, 2)
        self.assertEqual(self.gate("mode", "warn").returncode, 1)

    def test_hook_blocks_when_it_cannot_decide(self):
        self.assertEqual(self.gate("hook", stdin="not json").returncode, 2)
        state = self.home / ".local/state/skill-gate/state.json"
        state.parent.mkdir(parents=True)
        state.write_text("{broken")
        self.assertEqual(self.hook("demo").returncode, 2)

    # Plugins

    def plugin(self, name, skills=("demo",), listed=None, enabled=True):
        """Installs a fake plugin. listed: the skill paths its manifest names."""
        root = self.home / f".claude/plugins/cache/market/{name}/1.0"
        for skill in skills:
            self.skill(root / "skills" / skill, name=skill, text=f"{name} {skill}")
        if listed is not None:
            (root / ".claude-plugin").mkdir(parents=True)
            (root / ".claude-plugin/plugin.json").write_text(json.dumps({"name": name, "skills": listed}))
        record = self.home / ".claude/plugins/installed_plugins.json"
        data = json.loads(record.read_text()) if record.exists() else {"version": 2, "plugins": {}}
        data["plugins"][f"{name}@market"] = [{"scope": "user", "installPath": str(root)}]
        record.write_text(json.dumps(data))
        settings = self.home / ".claude/settings.json"
        current = json.loads(settings.read_text()) if settings.exists() else {"enabledPlugins": {}}
        current["enabledPlugins"][f"{name}@market"] = enabled
        settings.write_text(json.dumps(current))
        return root

    def test_plugin_skills_warn_by_default_and_block_when_asked(self):
        self.plugin("tools")
        result = self.hook("tools:demo")
        self.assertEqual(result.returncode, 0)
        message = json.loads(result.stdout)["systemMessage"]
        self.assertIn("tools:demo is new or changed", message)
        self.assertIn("review-plugins PLUGIN=tools", message)
        self.assertEqual(self.gate("mode", "--plugins", "block").returncode, 0)
        self.assertEqual(self.hook("tools:demo", "UserPromptExpansion").returncode, 2)
        self.assertIn("Hook mode: block", self.gate("mode").stdout)
        self.assertEqual(self.gate("mode", "--plugins", "warn").returncode, 1)

    def test_skills_keep_their_own_mode_when_plugins_warn(self):
        self.skill(self.claude / "demo")
        self.assertEqual(self.hook("demo").returncode, 2)

    def test_review_plugins_approves_their_skills_and_any_change_cancels_it(self):
        root = self.plugin("tools", skills=("demo", "other"))
        self.plugin("unused", enabled=False)
        self.assertEqual(self.gate("mode", "--plugins", "block").returncode, 0)
        self.assertEqual(self.gate("review", "--plugins").returncode, 0)
        self.assertEqual(self.hook("tools:demo").returncode, 0)
        self.assertEqual(self.hook("tools:other").returncode, 0)
        self.assertEqual(self.hook("unused:demo").returncode, 2)
        self.assertEqual(len(self.scans()), 2)
        self.assertEqual(self.gate("review", "--plugins", "unused").returncode, 0)
        self.assertEqual(self.hook("unused:demo").returncode, 0)
        (root / "skills/demo/run.sh").write_text("echo hi")
        self.assertEqual(self.hook("tools:demo").returncode, 2)

    def test_plugin_skills_are_the_skills_folder_and_the_paths_the_manifest_adds(self):
        root = self.plugin("tools", skills=("demo",), listed=["./extra/more"])
        self.skill(root / "extra/more", name="more", text="tools more")
        self.assertEqual(self.gate("mode", "--plugins", "block").returncode, 0)
        self.assertEqual(self.hook("tools:demo").returncode, 2)
        self.assertEqual(self.hook("tools:more").returncode, 2)
        self.assertEqual(self.gate("review", "--plugins").returncode, 0)
        self.assertEqual(len(self.scans()), 2)
        self.assertEqual(self.hook("tools:more").returncode, 0)

    def test_an_unknown_name_in_an_installed_plugin_is_reported_but_its_commands_are_not(self):
        root = self.plugin("tools")
        (root / "commands").mkdir()
        (root / "commands/run.md").write_text("Run it")
        self.assertEqual(self.gate("mode", "--plugins", "block").returncode, 0)
        result = self.hook("tools:hidden")
        self.assertEqual(result.returncode, 2)
        self.assertIn("not a skill or command that the gate can find", result.stderr)
        self.assertEqual(self.hook("tools:run").returncode, 0)
        self.assertEqual(self.hook("other-plugin:anything").returncode, 0)

    def test_the_strictest_mode_of_the_rejected_kinds_applies(self):
        self.plugin("tools")
        self.skill(self.home / "project/tools/.claude/skills/demo", text="nested")
        self.assertEqual(self.gate("mode", "warn", answers="").returncode, 0)
        self.assertEqual(self.gate("mode", "--plugins", "block").returncode, 0)
        self.assertEqual(self.hook("tools:demo", cwd=self.home / "project").returncode, 2)

    def test_a_broken_plugin_record_follows_the_plugin_mode_and_spares_other_skills(self):
        own = self.skill(self.home / "workspace/ai-office/skills/demo")
        self.claude.mkdir(parents=True)
        (self.claude / "demo").symlink_to(own)
        root = self.plugin("tools")
        (root / ".claude-plugin").mkdir()
        (root / ".claude-plugin/plugin.json").write_text(json.dumps({"skills": ["../../elsewhere"]}))
        result = self.hook("tools:demo")
        self.assertEqual(result.returncode, 0)
        self.assertIn("Skill gate failed on plugin tools", json.loads(result.stdout)["systemMessage"])
        (self.home / ".claude/plugins/installed_plugins.json").write_text("{broken")
        self.assertEqual(self.hook("demo").returncode, 0)
        self.assertEqual(self.hook("tools:demo").returncode, 0)
        self.assertEqual(self.gate("mode", "--plugins", "block").returncode, 0)
        self.assertEqual(self.hook("tools:demo").returncode, 2)

    def test_status_lists_plugin_skills_and_their_approval(self):
        self.plugin("tools")
        self.plugin("unused", enabled=False)
        output = self.gate("status").stdout
        self.assertIn("Hook mode for plugin skills: warn", output)
        self.assertRegex(output, r"tools:demo +NOT APPROVED\n")
        self.assertIn("unused:demo", output)
        self.assertIn("(plugin off in user settings)", output)


if __name__ == "__main__":
    unittest.main()
