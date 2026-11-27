"""Cognitive complexity (QA601): new and changed functions stay at or under the limit, baseline functions never rise."""

import json
import subprocess
from pathlib import Path

import complexipy

from .findings import Finding, report
from .git import base_commit, changes, git

LIMIT = 15
BASELINE_FILE = "qa-baseline.json"
BASELINE_KEY = "QA601"


def scores(text):
    """Map each function's dotted name to (score, first line, last line); inline ignore comments are disregarded."""
    try:
        result = complexipy.code_complexity(text, no_ignore=True, with_plans=False)
    except ValueError:
        return {}
    return {item.name.replace("::", "."): (item.complexity, item.line_start, item.line_end) for item in result.functions}


def load_baseline():
    """Return the allowed score per path::function: the base commit's entry, lowered by the working tree's.

    A change cannot add or raise its own entries; the working-tree file counts alone only when the base has none (adoption).
    """
    path = Path(BASELINE_FILE)
    current = json.loads(path.read_text(encoding="utf-8")).get(BASELINE_KEY, {}) if path.exists() else {}
    base = base_commit()
    try:
        at_base = json.loads(git("show", f"{base}:{BASELINE_FILE}")).get(BASELINE_KEY, {}) if base else None
    except subprocess.CalledProcessError:
        at_base = None
    if at_base is None:
        return current
    return {key: min(score, current.get(key, score)) for key, score in at_base.items()}


def run(paths):
    """Fail a function over LIMIT the change adds or edits, or a baseline function whose score rose."""
    baseline, touched = load_baseline(), changes(paths)
    findings, notes = [], []
    for path in paths:
        for name, (score, first, last) in scores(Path(path).read_text(encoding="utf-8", errors="replace")).items():
            allowed = baseline.get(f"{path}::{name}")
            if allowed is not None and score > allowed:
                message = f"cognitive complexity of {name} rose from {allowed} (baseline) to {score}"
                findings.append(Finding(path, first, "QA601", message, name))
            elif allowed is not None and score < allowed:
                notes.append(f"{path}::{name} dropped from {allowed} to {score}: run the complexity-baseline hook to lock it in")
            elif allowed is None and score > LIMIT and touched.touches(path, first, last):
                findings.append(Finding(path, first, "QA601", f"cognitive complexity of {name} is {score}, the limit is {LIMIT}", name))
    return report(findings, notes=notes)


def update_baseline(paths):
    """Write every function over LIMIT in paths (default: all tracked .py files) to qa-baseline.json."""
    paths = paths or [path for path in git("ls-files", "-z", "--", "*.py").decode().split("\0") if path]
    entries = {}
    for path in paths:
        if "/migrations/" in f"/{path}" or not Path(path).exists():
            continue
        for name, (score, _first, _last) in scores(Path(path).read_text(encoding="utf-8", errors="replace")).items():
            if score > LIMIT:
                entries[f"{path}::{name}"] = score
    Path(BASELINE_FILE).write_text(json.dumps({BASELINE_KEY: dict(sorted(entries.items()))}, indent=2) + "\n", encoding="utf-8")
    print(f"{BASELINE_FILE}: {len(entries)} functions over {LIMIT}")
    return 0


def function_commits(path, first, last, since):
    """Count the commits since `since` that touched lines first to last of path, following the range back in history."""
    log = subprocess.run(
        ["git", "log", "--no-merges", f"--since={since}", "--format=%H", "-s", f"-L{first},{last}:{path}"],
        check=False, capture_output=True, text=True,
    )
    return len(log.stdout.split())


def hotspots(paths, since, top):
    """Print the functions in paths ranked by cognitive complexity times commits since `since`; always passes."""
    ranked = []
    for path in paths:
        for name, (score, first, last) in scores(Path(path).read_text(encoding="utf-8", errors="replace")).items():
            commits = function_commits(path, first, last, since) if score else 0
            if score and commits:
                ranked.append((score * commits, score, commits, f"{path}:{first} {name}"))
    ranked.sort(reverse=True)
    print(f"hotspots: cognitive complexity x commits since {since}, top {min(top, len(ranked))} of {len(ranked)}")
    for product, score, commits, where in ranked[:top]:
        print(f"  {product:>5}  {where}  (cognitive {score}, {commits} commits)")
    return 0
