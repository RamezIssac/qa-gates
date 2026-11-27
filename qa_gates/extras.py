"""Opt-in extras: new duplicate code (jscpd), new dead code (vulture, advisory), dependency issues (deptry, advisory)."""

import json
import re
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

from .findings import Finding, report
from .git import base_commit, files_at, mode

SCRIPTS = Path(sysconfig.get_path("scripts"))
IGNORED = "**/migrations/**,**/tests/**,**/.venv/**,**/venv/**,**/node_modules/**"
VULTURE_CONFIDENCE = 60
VULTURE_LINE = re.compile(r"^(?P<path>.+?):(?P<line>\d+): (?P<message>.+)$")


def duplicates(ignore):
    """Fail on clones that are new against the base commit (every clone in files mode), as jscpd finds them."""
    base = base_commit()
    compare = ["--baseline-from-ref", base, "--fail-on-new-clones=0"] if mode() == "lines" and base else []
    with tempfile.TemporaryDirectory() as output:
        command = [str(SCRIPTS / "jscpd"), "--format", "python", "--reporters", "json", "--output", output, "--ignore", ",".join([IGNORED, *ignore])]
        run = subprocess.run([*command, *compare, "."], check=False, capture_output=True, text=True)
        report_file = Path(output, "jscpd-report.json")
        if not report_file.exists():
            print(run.stdout + run.stderr)
            return 1
        clones = json.loads(report_file.read_text(encoding="utf-8"))["duplicates"]
    findings = []
    for clone in clones:
        if compare and not clone["isNew"]:
            continue
        first, second = clone["firstFile"], clone["secondFile"]
        message = f"{clone['lines']} lines duplicate {second['name']}:{second['start']}-{second['end']}"
        findings.append(Finding(first["name"], first["start"], "duplicate", message))
    return report(findings)


def vulture_findings(roots, cwd):
    """Return {path: message without line number: Finding} for vulture's report on roots under cwd."""
    command = [sys.executable, "-m", "vulture", *roots, f"--min-confidence={VULTURE_CONFIDENCE}", "--exclude=*/migrations/*,*/tests/*,*venv*"]
    out = subprocess.run(command, check=False, capture_output=True, text=True, cwd=cwd).stdout
    found = {}
    for row in out.splitlines():
        match = VULTURE_LINE.match(row)
        if match:
            found[f"{match['path']}: {match['message']}"] = Finding(match["path"], int(match["line"]), "dead-code", match["message"])
    return found


def dead_code(roots):
    """List the unused code vulture reports that is new against the base commit (all of it in files mode); always passes."""
    head = vulture_findings(roots, ".")
    base = base_commit()
    if mode() == "files" or base is None:
        return report((), head.values())
    with tempfile.TemporaryDirectory() as tree:
        for path, text in files_at(base, roots).items():
            Path(tree, path).parent.mkdir(parents=True, exist_ok=True)
            Path(tree, path).write_text(text, encoding="utf-8")
        known = vulture_findings(roots, tree)
    return report((), [finding for key, finding in head.items() if key not in known])


def deptry(python):
    """Run deptry with the project's interpreter, so it sees the installed packages; prints issues and passes."""
    if not Path(python).exists():
        print(f"deptry needs the project installed: {python} does not exist, pass --python=<interpreter of the project env>")
        return 1
    hook_site = sysconfig.get_path("purelib")
    with tempfile.TemporaryDirectory() as output:
        report_file = Path(output, "deptry.json")
        program = (
            f"import sys; sys.path.append({hook_site!r}); from deptry.cli import deptry; "
            f"sys.argv = ['deptry', '.', '--json-output', {str(report_file)!r}]; deptry()"
        )
        run = subprocess.run([python, "-c", program], check=False, capture_output=True, text=True)
        if not report_file.exists():
            print(run.stdout + run.stderr)
            return 1
        issues = json.loads(report_file.read_text(encoding="utf-8"))
    findings = [
        Finding(issue["location"]["file"], issue["location"]["line"] or 1, issue["error"]["code"], issue["error"]["message"])
        for issue in issues
    ]
    return report((), findings)
