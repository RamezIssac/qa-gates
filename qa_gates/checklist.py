"""The qa-checklist skill's helpers: the ordered checklist from the project settings, custom command steps, the fallback proof."""

import datetime
import re
import subprocess
from pathlib import Path

from . import config

TAIL_LINES = 20
REPORT_SUMMARY = re.compile(r"^(Changed lines \*\*.*|\d+ mutants on the changed lines.*|Skipped: .*)$", re.MULTILINE)


def checklist_line(step, source):
    """One unticked checklist line; a skipped step reads as skipped, with the settings file that skips it."""
    if step.skipped:
        return f"- [-] {step.name}: skipped by {source} [checklist] skip"
    detail = {"builtin": "", "command": f" (command{'' if step.required else ', advisory'}): {step.run}",
              "instruction": f" (instruction{'' if step.required else ', advisory'}): {step.instruction}"}[step.kind]
    return f"- [ ] {step.name}{detail}"


def show():
    """Print the project's checklist in order, one line per step, ready to tick in the final report."""
    settings = config.load()
    print(f"qa-checklist ({settings.source if settings.source else 'built-in steps, no settings file'})")
    for step in settings.steps:
        print(checklist_line(step, settings.source))
    return 0


def run_step(name):
    """Run the custom command step `name`, print its ticked or unticked line, return 1 when a required step fails."""
    settings = config.load()
    step = next((step for step in settings.steps if step.name == name), None)
    if step is None or step.kind != "command":
        raise SystemExit(f"qa-gates checklist: {name!r} is not a command step of this project")
    done = subprocess.run(step.run, shell=True, capture_output=True, text=True, check=False)
    if done.returncode == 0:
        print(f"- [x] {name}: passed, exit 0")
        return 0
    print(f"- [ ] {name}: failed, exit {done.returncode}{'' if step.required else ' (advisory)'}")
    print("\n".join((done.stdout + done.stderr).splitlines()[-TAIL_LINES:]))
    return 1 if step.required else 0


def proof(topic, checklist, test_command, report, shortstats):
    """Write proofs/<date>_<topic>/index.md: the checklist, the tests and their output tail, the report summary, shortstats."""
    folder = Path("proofs", f"{datetime.date.today():%Y-%m-%d}_{topic}")
    folder.mkdir(parents=True, exist_ok=True)
    tests = subprocess.run(test_command, shell=True, capture_output=True, text=True, check=False)
    tail = "\n".join((tests.stdout + tests.stderr).splitlines()[-TAIL_LINES:])
    summary = REPORT_SUMMARY.findall(Path(report).read_text(encoding="utf-8")) if Path(report).exists() else []
    before, after = shortstats
    page = "\n".join([
        f"# Proof: {topic}", "", "## Checklist", "", "```text", Path(checklist).read_text(encoding="utf-8").strip(), "```", "",
        "## Tests", "", f"`{test_command}` exited {tests.returncode}.", "", "```text", tail, "```", "",
        "## Coverage and mutation testing", "", *(f"- {line}" for line in summary or [f"no summary found in {report}"]), "",
        "## Simplify pass", "", "| | git diff --shortstat |", "|---|---|", f"| before | {before} |", f"| after | {after} |", "",
    ])
    (folder / "index.md").write_text(page, encoding="utf-8")
    print(f"wrote {folder / 'index.md'}")
    if subprocess.run(["git", "check-ignore", "-q", "proofs/"], check=False).returncode != 0:
        print("note: proofs/ is not gitignored; add it to .gitignore and keep the proof out of the commit")
    return 0
