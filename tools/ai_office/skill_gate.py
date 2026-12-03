#!/usr/bin/python3 -I
"""Scan agent skills with NVIDIA SkillSpector before they are installed or used.

Usage (the Makefile has a target for each one):
  skill_gate.py scan SOURCE [--skill NAME] [--ref REF]      scan a skill, without installing or approving it
  skill_gate.py install SOURCE [--skill NAME] [--ref REF]   scan a skill, then install that same copy
  skill_gate.py update [NAME ...]                           scan new versions, then install them
  skill_gate.py review [NAME_OR_PATH ...]                   scan and approve skills already installed
  skill_gate.py status                                      list installed skills and their approval
  skill_gate.py mode [warn|block]                           show or change what the hook does
  skill_gate.py hook                                        Claude Code hook: reads the payload on stdin

An approval is the hash of a skill folder. Any change to the folder cancels it.
The hook only compares hashes. It never scans, so it stays fast.
Scans are static (--no-llm): file contents stay on this machine.
SkillSpector still sends dependency names and versions to OSV.dev.
State lives in ~/.local/state/skill-gate.
"""

import argparse
import contextlib
import datetime
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

AUTO_APPROVE_MAX = 20  # SkillSpector: 0-20 SAFE
HIGH_RISK_ABOVE = 50  # SkillSpector: 51-100 DO_NOT_INSTALL
SCAN_TIMEOUT = int(os.environ.get("SKILL_GATE_SCAN_TIMEOUT", "1200"))
NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
# Python writes this folder when a skill's script runs, so it cannot count as a change.
IGNORED_DIR = "__pycache__"
# Skills that Claude Code downloads from the claude.ai account.
SYNCED_DIR = "synced"

HOME = Path.home()
AGENTS_SKILLS = HOME / ".agents/skills"
CLAUDE_SKILLS = HOME / ".claude/skills"
SKILLS_CLI_LOCK = HOME / ".agents/.skill-lock.json"
# The user's own skills. They are trusted without a scan.
TRUSTED_SKILLS = HOME / "workspace/ai-office/skills"
STATE_DIR = HOME / ".local/state/skill-gate"
STATE_FILE = STATE_DIR / "state.json"


class GateError(Exception):
    """A problem that stops the operation. The skill is not approved."""


# --- State -----------------------------------------------------------------


def load_state():
    """A missing file means no approvals and block mode. A corrupt file raises."""
    state = {"mode": "block", "approved": {}, "sources": {}}
    if STATE_FILE.exists():
        state.update(json.loads(STATE_FILE.read_text()))
    if state["mode"] not in ("warn", "block"):
        raise GateError(f"unknown mode in {STATE_FILE}")
    return state


def save_state(state):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    temporary = STATE_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
    temporary.replace(STATE_FILE)


# --- Skill folders ---------------------------------------------------------


def walk(root):
    """Every file and link under root, sorted. Links to folders are not followed."""
    entries = []

    def stop(error):
        raise error

    for folder, dirs, files in os.walk(root, onerror=stop):
        dirs[:] = [d for d in dirs if d != IGNORED_DIR or os.path.islink(os.path.join(folder, d))]
        links = [d for d in dirs if os.path.islink(os.path.join(folder, d))]
        entries += [Path(folder, name) for name in files + links]
    return sorted(entries, key=lambda path: os.fsencode(path))


def hash_skill(root):
    """SHA-256 over the path, type, executable bit and content of every file."""
    digest = hashlib.sha256()
    for path in walk(root):
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode):
            kind, content = b"link", os.fsencode(os.readlink(path))
        elif stat.S_ISREG(info.st_mode):
            kind = b"exec" if info.st_mode & stat.S_IXUSR else b"file"
            content = path.read_bytes()
        else:
            raise GateError(f"{path} is not a regular file")
        for field in (os.fsencode(path.relative_to(root)), kind, content):
            digest.update(len(field).to_bytes(8, "big") + field)
    return digest.hexdigest()


def stage_skill(source, staging):
    """Copy a skill to staging. Links that leave the folder are refused: their target is not scanned."""
    root = source.resolve()
    for path in walk(root):
        if path.is_symlink():
            target = os.readlink(path)
            if os.path.isabs(target) or not path.resolve().is_relative_to(root):
                raise GateError(f"{path.relative_to(root)} links outside the skill folder")
        elif not path.is_file():
            raise GateError(f"{path.relative_to(root)} is not a regular file")
    shutil.copytree(root, staging, symlinks=True, ignore=shutil.ignore_patterns(IGNORED_DIR))


def declared_name(skill_dir):
    """The name in the frontmatter of SKILL.md, or an empty string."""
    try:
        text = (skill_dir / "SKILL.md").read_text(errors="replace")
    except OSError:
        return ""
    frontmatter = re.match(r"﻿?---\s*\n(.*?)\n---", text, re.DOTALL)
    name = re.search(r"^name:[ \t]*(.+?)[ \t]*$", frontmatter.group(1), re.MULTILINE) if frontmatter else None
    return name.group(1).strip("\"'") if name else ""


def skills_in(root):
    """The skill folders directly under root."""
    if not root.is_dir():
        return []
    return sorted(d for d in root.iterdir() if d.name != SYNCED_DIR and (d / "SKILL.md").is_file())


def is_trusted(skill_dir):
    """True for the user's own skills and for exact copies of them inside a project."""
    real = skill_dir.resolve()
    trusted = TRUSTED_SKILLS.resolve()
    if real.is_relative_to(trusted):
        return True
    original = trusted / real.name
    return original.is_dir() and hash_skill(original) == hash_skill(real)


def is_approved(skill_dir, state):
    return is_trusted(skill_dir) or hash_skill(skill_dir.resolve()) in state["approved"]


# --- Scan and decision -----------------------------------------------------


def scan(skill_dir, label):
    """Run SkillSpector. Returns the report and its path. Anything but a full report raises."""
    scanner = shutil.which("skillspector") or str(HOME / ".local/bin/skillspector")
    reports = STATE_DIR / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    report_path = reports / f"{label}.json"
    report_path.unlink(missing_ok=True)
    print(f"Scanning {label} (limit {SCAN_TIMEOUT} s)...", flush=True)
    # --use-shipped-baseline stays off: it lets the author of a skill hide findings.
    command = [scanner, "scan", str(skill_dir), "--no-llm", "--format", "json", "--output", str(report_path)]
    try:
        with tempfile.TemporaryDirectory() as neutral_dir:
            result = subprocess.run(
                command, cwd=neutral_dir, timeout=SCAN_TIMEOUT, capture_output=True, text=True, errors="replace"
            )
    except subprocess.TimeoutExpired:
        raise GateError(f"the scan passed {SCAN_TIMEOUT} s. Set SKILL_GATE_SCAN_TIMEOUT to allow more") from None
    except OSError as error:
        raise GateError(f"cannot run SkillSpector: {error}") from None
    if result.returncode not in (0, 1):
        raise GateError(f"SkillSpector failed with exit code {result.returncode}: {printable(result.stderr[-500:])}")
    try:
        report = json.loads(report_path.read_text())
        score = report["risk_assessment"]["score"]
        complete = report["analysis_completeness"]["is_complete"]
        valid = type(score) in (int, float) and type(complete) is bool and report["execution_successful"] is True
    except (OSError, ValueError, KeyError, TypeError):
        valid = False
    if not valid:
        raise GateError("SkillSpector left no usable report")
    return report, report_path


def printable(text):
    """Drop control characters: the text comes from an untrusted skill."""
    return "".join(c if c.isprintable() else " " for c in str(text))


def print_report(label, report, report_path):
    risk, coverage = report["risk_assessment"], report["analysis_completeness"]
    print(f"\n{label}: score {risk['score']}/100, {risk.get('severity')}, {risk.get('recommendation')}")
    if not coverage["is_complete"]:
        print(f"  Partial scan: {coverage.get('coverage_percent')}% of the files fully inspected")
    for issue in report.get("issues", []):
        location = issue.get("location") or {}
        place = f"{location.get('file')}:{location.get('start_line')}"
        print(printable(f"  {issue.get('severity')} {issue.get('id')} {issue.get('pattern')} - {place}"))
        print(printable(f"      {str(issue.get('finding'))[:160]}"))
    print(f"  Full report: {report_path}")


def decide(label, report, accept_high_risk):
    """Returns the reason for the approval, or raises GateError."""
    score, complete = report["risk_assessment"]["score"], report["analysis_completeness"]["is_complete"]
    if score <= AUTO_APPROVE_MAX and complete:
        return "automatic: low score and full scan"
    if score > HIGH_RISK_ABOVE and not accept_high_risk:
        raise GateError(f"score {score} is above {HIGH_RISK_ABOVE}. After reading the report, HIGH_RISK=1 lets you approve it")
    if not sys.stdin.isatty():
        raise GateError("this approval needs a person at a terminal")
    if score > HIGH_RISK_ABOVE:
        if input(f"High risk. Type the skill name ({label}) to approve it: ").strip() != label:
            raise GateError("not approved")
        reason = input("Reason: ").strip()
        if not reason:
            raise GateError("a high-risk approval needs a reason")
        return f"high risk accepted: {reason}"
    if input(f"Approve {label}? [y/N] ").strip().lower() not in ("y", "yes"):
        raise GateError("not approved")
    return "approved by hand"


def scan_and_approve(staged, label, state, accept_high_risk):
    """Returns the hash of the staged copy once it is approved."""
    digest = hash_skill(staged)
    if digest in state["approved"]:
        return digest
    report, report_path = scan(staged, label)
    print_report(label, report, report_path)
    reason = decide(label, report, accept_high_risk)
    if hash_skill(staged) != digest:
        raise GateError("the staged copy changed during the scan")
    state["approved"][digest] = {
        "name": label,
        "score": report["risk_assessment"]["score"],
        "complete": report["analysis_completeness"]["is_complete"],
        "reason": reason,
        "date": datetime.date.today().isoformat(),
    }
    return digest


# --- Download --------------------------------------------------------------


def source_url(source):
    if re.fullmatch(r"[A-Za-z0-9][\w.-]*/[\w.-]+", source) and not Path(source).exists():
        return f"https://github.com/{source}.git"
    if source.startswith("https://"):
        return source
    local = Path(source).expanduser()
    if local.is_dir():
        return str(local.resolve())
    raise GateError("the source must be owner/repository, an https URL or a local folder")


def download(url, ref, target):
    """Fetch one commit, with Git hooks off. Returns the commit, or None for a plain local folder."""
    if url.startswith("/") and not Path(url, ".git").exists():
        if ref:
            raise GateError("REF needs a Git repository")
        shutil.copytree(url, target, symlinks=True)
        return None
    if ref.startswith("-"):
        raise GateError("invalid REF")

    def git(*arguments):
        command = ["git", "-c", "core.hooksPath=/dev/null", "-C", str(target), *arguments]
        environment = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        result = subprocess.run(command, capture_output=True, text=True, errors="replace", env=environment)
        if result.returncode != 0:
            raise GateError(f"git {arguments[0]} failed: {printable(result.stderr.strip())}")
        return result.stdout.strip()

    target.mkdir()
    git("init", "--quiet", "--template=")
    git("fetch", "--quiet", "--depth", "1", url, ref or "HEAD")
    git("checkout", "--quiet", "--detach", "FETCH_HEAD")
    commit = git("rev-parse", "HEAD")
    shutil.rmtree(target / ".git")
    return commit


def find_skill(repository, wanted):
    """Find one skill by folder name, declared name or path. Returns its folder and its name."""
    found = {}
    for manifest in sorted(repository.rglob("SKILL.md")):
        folder = manifest.parent
        relative = folder.relative_to(repository).as_posix()
        name = declared_name(folder) if relative == "." else folder.name
        if not wanted or wanted in (relative, name, declared_name(folder)):
            found[relative] = (folder, name)
    if not found:
        raise GateError(f"no skill {wanted!r} in the source" if wanted else "no SKILL.md in the source")
    if len(found) > 1:
        paths = "\n  ".join(printable(path) for path in found)
        raise GateError(f"several skills match. Set SKILL to one of:\n  {paths}")
    folder, name = next(iter(found.values()))
    return folder, name


def check_name(name):
    if not NAME_PATTERN.fullmatch(name) or name == SYNCED_DIR:
        raise GateError(f"invalid skill name {name!r}")


# --- Commands --------------------------------------------------------------


def put_in_place(staged, name, digest):
    """Replace ~/.agents/skills/<name>. The old version moves to the state folder."""
    AGENTS_SKILLS.mkdir(parents=True, exist_ok=True)
    target = AGENTS_SKILLS / name
    incoming = AGENTS_SKILLS / f".{name}.incoming"
    shutil.rmtree(incoming, ignore_errors=True)
    shutil.copytree(staged, incoming, symlinks=True)
    if hash_skill(incoming) != digest:
        shutil.rmtree(incoming)
        raise GateError("the copy does not match the scanned version")
    if target.exists():
        previous = STATE_DIR / "previous" / name
        shutil.rmtree(previous, ignore_errors=True)
        previous.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(target, previous)
    incoming.rename(target)


def scan_only(args):
    """Scan and report. It never writes the state, so nothing is approved."""
    url = source_url(args.source)
    with tempfile.TemporaryDirectory(prefix="skill-gate-") as work:
        repository, staged = Path(work, "repository"), Path(work, "staged")
        commit = download(url, args.ref, repository)
        folder, name = find_skill(repository, args.skill)
        check_name(name)
        stage_skill(folder, staged)
        # Its own label keeps the report behind an earlier approval of the same skill.
        report, report_path = scan(staged, f"{name}.scan-only")
    print_report(name, report, report_path)
    score, complete = report["risk_assessment"]["score"], report["analysis_completeness"]["is_complete"]
    if score > HIGH_RISK_ABOVE:
        verdict = "block it, unless you pass HIGH_RISK=1"
    elif score > AUTO_APPROVE_MAX or not complete:
        verdict = "ask for your approval"
    else:
        verdict = "install it without asking"
    print(f"\nNothing was installed or approved. install-skill would {verdict}.")
    # Only the user's own arguments and the checked name go in a command to paste, never a path from the source.
    command = ["make", "install-skill", f"SRC={args.source}", f"SKILL={args.skill or name}"]
    if commit:
        print(f"Scanned commit: {commit}")
        command.append(f"REF={commit}")
    print(f"To install this version: {shlex.join(command)}")
    return 0


def install(args):
    state = load_state()
    url = source_url(args.source)
    with tempfile.TemporaryDirectory(prefix="skill-gate-") as work:
        repository, staged = Path(work, "repository"), Path(work, "staged")
        commit = download(url, args.ref, repository)
        folder, name = find_skill(repository, args.skill)
        check_name(name)
        link = CLAUDE_SKILLS / name
        for path in (AGENTS_SKILLS / name, link):
            if path.exists() or path.is_symlink():
                raise GateError(f"{path} already exists. Use update for a new version")
        stage_skill(folder, staged)
        digest = scan_and_approve(staged, name, state, args.accept_high_risk)
        put_in_place(staged, name, digest)
        path = folder.relative_to(repository).as_posix()
    state["sources"][name] = {"url": url, "path": path, "ref": args.ref, "commit": commit}
    save_state(state)
    CLAUDE_SKILLS.mkdir(parents=True, exist_ok=True)
    link.symlink_to(os.path.relpath(AGENTS_SKILLS / name, CLAUDE_SKILLS))
    print(f"Installed {name} from {url} at {commit or 'a local folder'}")
    return 0


def known_sources(state):
    """Sources recorded by this script, plus the skills installed earlier with the skills CLI."""
    sources = {}
    if SKILLS_CLI_LOCK.exists():
        for name, entry in json.loads(SKILLS_CLI_LOCK.read_text()).get("skills", {}).items():
            path = Path(entry.get("skillPath") or "SKILL.md").parent.as_posix()
            sources[name] = {"url": entry.get("sourceUrl", ""), "path": path, "ref": entry.get("ref") or ""}
    sources.update(state["sources"])
    return {name: entry for name, entry in sources.items() if (AGENTS_SKILLS / name).is_dir()}


def update(args):
    state = load_state()
    sources = known_sources(state)
    failed = False
    for name in args.names or sorted(sources):
        try:
            if name not in sources:
                raise GateError("no known source")
            check_name(name)
            source = sources[name]
            with tempfile.TemporaryDirectory(prefix="skill-gate-") as work:
                repository, staged = Path(work, "repository"), Path(work, "staged")
                commit = download(source_url(source["url"]), source["ref"], repository)
                folder = repository / source["path"]
                if not folder.resolve().is_relative_to(repository.resolve()) or not (folder / "SKILL.md").is_file():
                    raise GateError(f"{source['path']} is no longer in the source")
                stage_skill(folder, staged)
                if hash_skill(staged) == hash_skill(AGENTS_SKILLS / name):
                    print(f"{name}: no changes")
                    continue
                digest = scan_and_approve(staged, name, state, args.accept_high_risk)
                put_in_place(staged, name, digest)
            state["sources"][name] = {**source, "commit": commit}
            save_state(state)
            print(f"{name}: updated to {commit}")
        except (GateError, OSError) as error:
            failed = True
            print(f"{name}: NOT updated, the installed version stays. {error}", file=sys.stderr)
    return 1 if failed else 0


def installed_skills():
    """Installed skills by real folder, so a skill with a link is listed once."""
    folders = {d.resolve(): d.name for root in (CLAUDE_SKILLS, AGENTS_SKILLS) for d in skills_in(root)}
    return sorted(folders.items(), key=lambda item: item[1])


def review(args):
    state = load_state()
    skills = installed_skills()
    failed = False
    if args.names:
        # A skill can have two separate copies, one in each folder: review both.
        wanted = [[skill for skill in skills if skill[1] == n] for n in args.names]
        paths = [[(Path(n).expanduser().resolve(), Path(n).name)] for n in args.names]
        skills = [skill for found, path in zip(wanted, paths) for skill in found or path]
    for folder, name in skills:
        try:
            if not (folder / "SKILL.md").is_file():
                raise GateError("no such skill")
            if is_approved(folder, state):
                print(f"{name}: already approved")
                continue
            with tempfile.TemporaryDirectory(prefix="skill-gate-") as work:
                staged = Path(work, "staged")
                stage_skill(folder, staged)
                scan_and_approve(staged, name, state, args.accept_high_risk)
            save_state(state)
            print(f"{name}: approved")
        except (GateError, OSError) as error:
            failed = True
            print(f"{name}: NOT approved. {error}", file=sys.stderr)
    return 1 if failed else 0


def status(_args):
    state = load_state()
    print(f"Hook mode: {state['mode']}")
    for folder, name in installed_skills():
        if is_trusted(folder):
            result = "trusted (own skill)"
        else:
            approval = state["approved"].get(hash_skill(folder))
            result = f"approved, score {approval['score']}, {approval['reason']}" if approval else "NOT APPROVED"
        print(f"  {name:<22} {result}")
    return 0


def mode(args):
    state = load_state()
    if args.value and args.value != state["mode"]:
        if args.value == "warn" and STATE_FILE.exists() and not sys.stdin.isatty():
            raise GateError("only a person at a terminal can turn blocking off")
        state["mode"] = args.value
        save_state(state)
    print(f"Hook mode: {state['mode']}")
    return 0


# --- Hook ------------------------------------------------------------------


def skill_folders(command, directories):
    """Every folder Claude Code could load for this skill name.

    The name can be the folder name or the one in the frontmatter, so both count.
    "apps/web:deploy" is the skill "deploy" in apps/web/.claude/skills.
    Plugin, synced and built-in skills have no folder in these places, so they return nothing.
    """
    prefix, _, name = command.lstrip("/").rpartition(":")
    roots = set() if prefix else {CLAUDE_SKILLS}
    for directory in directories:
        for parent in (directory, *directory.parents):
            roots.add(parent / prefix / ".claude/skills")
    return sorted(
        folder
        for root in roots
        for folder in skills_in(root)
        if name.lower() in (folder.name.lower(), declared_name(folder).lower())
    )


def unapproved_message(payload, state):
    """Returns the message for an unapproved skill, or None when the skill may run."""
    if payload["hook_event_name"] == "PreToolUse":
        command = payload["tool_input"]["skill"]
    else:
        command = payload["command_name"]
    directories = {Path(d).resolve() for d in (payload.get("cwd"), os.environ.get("CLAUDE_PROJECT_DIR")) if d}
    rejected = [folder for folder in skill_folders(command, directories) if not is_approved(folder, state)]
    if not rejected:
        return None
    folders = ", ".join(printable(folder) for folder in rejected)
    return (
        f"Skill gate: {printable(command)} is new or changed since its approval ({folders}). "
        "The user can scan and approve it in a terminal: "
        f"make -C ~/workspace/ai-office review-skills SKILL='{printable(rejected[0])}'"
    )


def hook(_args):
    """Exit 2 blocks the skill. A crash also blocks it, except in warn mode."""
    current_mode = "block"
    try:
        state = load_state()
        current_mode = state["mode"]
        message = unapproved_message(json.load(sys.stdin), state)
    except Exception as error:  # noqa: BLE001 - any failure must reach the decision below
        message = f"Skill gate failed: {type(error).__name__}: {printable(error)}"
    if message is None:
        return 0
    if current_mode == "warn":
        print(json.dumps({"systemMessage": f"{message} (warning only)"}))
        return 0
    print(message, file=sys.stderr)
    return 2


def parse_arguments(arguments):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    high_risk = {"action": "store_true", "help": f"allow a manual approval above score {HIGH_RISK_ABOVE}"}

    for name, function in (("scan", scan_only), ("install", install)):
        command = commands.add_parser(name)
        command.add_argument("source")
        command.add_argument("--skill", default="")
        command.add_argument("--ref", default="")
        command.set_defaults(run=function)
    command.add_argument("--accept-high-risk", **high_risk)

    for name, function in (("update", update), ("review", review)):
        command = commands.add_parser(name)
        command.add_argument("names", nargs="*")
        command.add_argument("--accept-high-risk", **high_risk)
        command.set_defaults(run=function)

    commands.add_parser("status").set_defaults(run=status)
    commands.add_parser("hook").set_defaults(run=hook)
    command = commands.add_parser("mode")
    command.add_argument("value", nargs="?", choices=("warn", "block"))
    command.set_defaults(run=mode)
    return parser.parse_args(arguments)


def main(arguments=None):
    args = parse_arguments(arguments)
    try:
        return args.run(args)
    except (GateError, OSError, ValueError) as error:
        print(f"BLOCKED: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        sys.exit(main())
    sys.exit(130)
