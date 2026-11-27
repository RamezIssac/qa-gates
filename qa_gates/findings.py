"""Findings in ruff's `path:line: CODE message` shape, the qa-exceptions.toml entries that waive them, and exit codes."""

import datetime
import tomllib
from dataclasses import dataclass
from pathlib import Path

EXCEPTIONS_FILE = "qa-exceptions.toml"
EXCEPTION_FIELDS = {"function", "rule", "reason", "date"}


@dataclass(frozen=True)
class Finding:
    """One rule violation; `function` is the dotted name of the enclosing function or class, empty at module level."""

    path: str
    line: int
    code: str
    message: str
    function: str = ""

    def __str__(self):
        return f"{self.path}:{self.line}: {self.code} {self.message}"

    @property
    def key(self):
        """The `function` value an exception entry uses: `path::Class.method`, or the bare path at module level."""
        return f"{self.path}::{self.function}" if self.function else self.path


def load_exceptions(path=EXCEPTIONS_FILE):
    """Return the waived (function, rule) pairs; a malformed entry stops the hook with its position."""
    if not Path(path).exists():
        return set()
    data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    if set(data) - {"exception"}:
        raise SystemExit(f"{path}: only [[exception]] tables are allowed, found {sorted(set(data) - {'exception'})}")
    waived = set()
    for number, entry in enumerate(data.get("exception", []), start=1):
        problems = [f"missing {name}" for name in sorted(EXCEPTION_FIELDS - set(entry))]
        problems += [f"unknown key {name}" for name in sorted(set(entry) - EXCEPTION_FIELDS)]
        if not problems and not str(entry["reason"]).strip():
            problems.append("empty reason")
        if not problems and not isinstance(entry["date"], datetime.date):
            problems.append("date must be a TOML date such as 2026-11-27")
        if problems:
            raise SystemExit(f"{path}: exception {number}: {', '.join(problems)}")
        waived.add((entry["function"], entry["rule"]))
    return waived


def report(gating, advisory=(), notes=()):
    """Print the findings no exception waives, advisory ones marked, and return 1 when a gating finding is left."""
    waived = load_exceptions()
    kept = sorted({finding for finding in gating if (finding.key, finding.code) not in waived}, key=sort_key)
    advice = sorted({finding for finding in advisory if (finding.key, finding.code) not in waived}, key=sort_key)
    for finding in kept:
        print(finding)
    for finding in advice:
        print(f"{finding} (advisory)")
    for note in notes:
        print(f"note: {note}")
    return 1 if kept else 0


def sort_key(finding):
    """Order findings by path, line and code."""
    return finding.path, finding.line, finding.code
