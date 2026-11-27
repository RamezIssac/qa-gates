"""Private project, client and server names in a public repository (QA701), from a deny list kept outside it."""

import os
import re
import subprocess
from pathlib import Path

from .findings import Finding, report
from .git import changes

NAMES_ENV = "QA_PRIVATE_NAMES"
FILE_ENV = "QA_PRIVATE_NAMES_FILE"
DEFAULT_FILE = "~/.config/qa-gates/private-names"
SEPARATOR = re.compile(r"[-_ .]")


def load_names():
    """Return the deny list: QA_PRIVATE_NAMES (comma separated) plus the names file, one per line or comma separated."""
    entries = os.environ.get(NAMES_ENV, "").split(",")
    names_file = Path(os.environ.get(FILE_ENV) or DEFAULT_FILE).expanduser()
    if names_file.is_file():
        if is_tracked(names_file):
            raise SystemExit(f"{names_file} is tracked by git: keep the private names list out of the repository")
        for row in names_file.read_text(encoding="utf-8").splitlines():
            entries += [] if row.lstrip().startswith("#") else row.split(",")
    return list(dict.fromkeys(entry.strip() for entry in entries if entry.strip()))


def is_tracked(path):
    """True when path is a file git tracks in the current repository."""
    found = subprocess.run(["git", "ls-files", "--error-unmatch", "--", str(path.resolve())], check=False, capture_output=True)
    return found.returncode == 0


def name_pattern(name):
    """Match name case-insensitively as a whole word; `-`, `_`, space and `.` inside it match each other or nothing."""
    body = "[-_ .]?".join(re.escape(part) for part in SEPARATOR.split(name))
    return re.compile(rf"(?<![a-z0-9]){body}(?![a-z0-9])", re.IGNORECASE)


def run(paths):
    """Fail on a touched line holding a deny-listed name; the finding gives the list position, not the name."""
    names = load_names()
    if not names:
        print(f"name-leak: no private names configured ({NAMES_ENV} or {DEFAULT_FILE}), nothing checked")
        return 0
    patterns = [name_pattern(name) for name in names]
    touched, findings = changes(paths), []
    for path in paths:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
        for number, line in enumerate(lines, start=1):
            hits = [index for index, pattern in enumerate(patterns, start=1) if pattern.search(line)]
            if hits and touched.touches(path, number):
                findings.append(Finding(path, number, "QA701", f"holds private name #{hits[0]} of the deny list"))
    return report(findings)
