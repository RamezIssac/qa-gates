"""The ruff-based hooks: one rule selection, kept where a change touches the line, signature or function body."""

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

from .findings import Finding, report
from .git import changes
from .source import definitions, enclosing

LIMITS = (
    "lint.pylint.max-positional-args=5",
    "lint.pylint.max-returns=6",
    "lint.pylint.max-branches=12",
    "lint.pylint.max-statements=50",
)
ANCHORS = ("line", "signature", "function")


def ruff_rows(paths, select, *, ignore_noqa=False):
    """Run ruff with only the selected rules and the limits above, ignoring the repository's own ruff settings."""
    command = [
        sys.executable, "-m", "ruff", "check", "--isolated", "--no-cache", "--exit-zero", "--output-format=json",
        f"--select={select}", *(f"--config={limit}" for limit in LIMITS), *(["--ignore-noqa"] if ignore_noqa else []),
    ]
    return json.loads(subprocess.run([*command, "--", *paths], capture_output=True, text=True, check=True).stdout)


def anchor_span(defs, line, anchor):
    """Return (owner, first, last): the enclosing definition and the lines that must change for its finding to count."""
    owner = enclosing(defs, line)
    if owner and anchor == "signature" and line <= owner.signature_last:
        return owner, owner.first, owner.signature_last
    if owner and anchor == "function":
        return owner, owner.first, owner.last
    return owner, line, line


def run(paths, select, anchor, *, advisory=False, ignore_noqa=False):
    """Report the selected ruff rules on the definitions or lines the change touches; advisory runs always pass."""
    if not paths:
        return 0
    touched, trees, findings = changes(paths), {}, []
    for row in ruff_rows(paths, select, ignore_noqa=ignore_noqa):
        path, line = os.path.relpath(row["filename"]), row["location"]["row"]
        if path not in trees:
            try:
                trees[path] = definitions(ast.parse(Path(path).read_text(encoding="utf-8")))
            except SyntaxError:
                trees[path] = []
        owner, first, last = anchor_span(trees[path], line, anchor)
        if touched.touches(path, first, last):
            code = row["code"] or "syntax-error"
            findings.append(Finding(path, line, code, row["message"], owner.qualname if owner else ""))
    return report((), findings) if advisory else report(findings)
