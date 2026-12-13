"""Blast radius of a change: the places in the repository it reaches, one advisory section of the PR report.

blast_code and blast_docs find the facts; KINDS rates each one, and the section's rating is the highest.
"""

import posixpath
import re
from collections import Counter
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from .git import files_at, git

LEVELS = ("high", "medium", "low")
REACH_HIGH = 10
SHOWN = 3
RULE = "https://github.com/RamezIssac/qa-gates/blob/main/docs/configuration.md#blast-radius"
TEST_FILE = re.compile(r"^(test_.*|.*_tests?|conftest)\.py$")
# kind: (group, label in the rating line, level); None takes the level from the places outside tests the fact reaches.
KINDS = {
    "default": ("Code", "default value changed", "high"),
    "api-removed": ("Code", "public name removed", "high"),
    "migration-risky": ("Code", "migration that edits history or alters data", "high"),
    "floor-raised": ("Code", "dependency floor raised", "high"),
    "requirement-removed": ("Code", "requirement or extra removed", "high"),
    "template-gone": ("Code", "deleted template still referenced", "high"),
    "reach": ("Code", "changed code with callers or subclasses", None),
    "template": ("Code", "changed template", None),
    "api-changed": ("Code", "public name re-signed", "medium"),
    "migration-new": ("Code", "new migration", "medium"),
    "requirement-changed": ("Code", "requirement or extra added or re-bounded", "medium"),
    "api-added": ("Code", "public name added", "low"),
    "page-gone": ("Docs", "docs page deleted or renamed", "high"),
    "label-dangling": ("Docs", "label removed while pages refer to it", "high"),
    "include-gone": ("Docs", "deleted file a page still includes", "high"),
    "translation-lost": ("Docs", "translated message gone from the source", "high"),
    "label-removed": ("Docs", "label removed", "medium"),
    "toctree-removed": ("Docs", "toctree entry removed", "medium"),
    "section-moved": ("Docs", "section moved to another page", "medium"),
    "include-source": ("Docs", "changed file a page includes", "medium"),
    "docs-config": ("Docs", "Sphinx configuration changed", "medium"),
    "page-added": ("Docs", "docs page added", "low"),
    "toctree-added": ("Docs", "toctree entry added", "low"),
    "include-added": ("Docs", "new include of an unchanged file", "low"),
}


class Fact(NamedTuple):
    """One line of the section: what changed, where, how many places outside tests it reaches, and a group other than its kind's."""

    kind: str
    text: str
    reach: int = 0
    group: str = ""  # pragma: no mutate

    @property
    def level(self):
        """The kind's level; for reach kinds high from REACH_HIGH places outside tests, medium from one, else low."""
        fixed = KINDS[self.kind][2]
        return fixed or ("high" if self.reach >= REACH_HIGH else "medium" if self.reach > 0 else "low")


@dataclass
class Change:
    """The change since base: each changed path with its git status, and file texts at the base and in the working tree."""

    base: str
    settings: dict

    @cached_property
    def statuses(self):
        """Return [(status letter, old path, new path)] from git diff, renames followed; both paths equal unless renamed."""
        tokens = iter(git("-c", "core.quotePath=false", "diff", "--name-status", "-z", "-M", self.base).decode().split("\0")[:-1])
        found = []
        for status in tokens:
            old = next(tokens)
            found.append((status[0], old, next(tokens) if status.startswith("R") else old))
        return found

    @cached_property
    def head_paths(self):
        """The paths git tracks in the working tree."""
        return [path for path in git("-c", "core.quotePath=false", "ls-files", "-z").decode().split("\0") if path]

    @cached_property
    def base_paths(self):
        """The paths at the base commit."""
        return {path for path in git("-c", "core.quotePath=false", "ls-tree", "-r", "-z", "--name-only", self.base).decode().split("\0") if path}

    @cached_property
    def docs_source(self):
        """The Sphinx source directory: the docs-source setting, else the folder of the shallowest conf.py under docs/."""
        configured = posixpath.normpath(self.settings["docs-source"]) if self.settings["docs-source"] else ""
        confs = sorted((path for path in self.head_paths if path.startswith("docs/") and path.endswith("/conf.py")), key=lambda path: (path.count("/"), path))
        return configured or (posixpath.dirname(confs[0]) if confs else "docs")

    def head(self, path):
        """Return the working-tree text of path, empty when the file is gone."""
        file = Path(path)
        return file.read_text(encoding="utf-8", errors="replace") if file.is_file() else ""

    def at_base(self, paths):
        """Return {path: text} at the base commit for the paths that exist there."""
        wanted = sorted({path for path in paths if path in self.base_paths})
        return files_at(self.base, wanted, ("",)) if wanted else {}


def is_test(path):
    """True for a path under a tests directory or a test module."""
    pure = PurePosixPath(path)
    return "tests" in pure.parts[:-1] or bool(TEST_FILE.match(pure.name))


def module_of(path):
    """Return the dotted module of a .py path."""
    return path[:-3].replace("/", ".").removesuffix(".__init__")


def outside_tests(items):
    """Count the (label, path, line) places that are not in tests."""
    return sum(not is_test(path) for _label, path, _line in items)


def count(number, noun):
    """Return the number and the noun, plural unless the number is 1."""
    return f"{number} {noun if number == 1 else noun + ('es' if noun.endswith('s') else 's')}"


def places(items, noun):
    """Render (label, path, line) places as a count of noun, the share in tests and the first few, places outside tests first."""
    items = sorted(set(items), key=lambda item: (is_test(item[1]), item[1], item[2], item[0] or ""))  # pragma: no mutate
    tests = len(items) - outside_tests(items)
    shown = ", ".join(f"{label} (`{path}:{line}`)" if label else f"`{path}:{line}`" for label, path, line in items[:SHOWN])
    more = f" and {len(items) - SHOWN} more" if len(items) > SHOWN else ""
    return f"{count(len(items), noun)}{f' ({tests} in tests)' if tests else ''}: {shown}{more}"


def render(facts):
    """Return the section's markdown lines: the rating and the facts that set it, then the facts per group."""
    lines = ["### Blast radius", ""]
    if not facts:
        return [*lines, "**Low.** The change reaches nothing else in the repository."]
    rating = min((fact.level for fact in facts), key=LEVELS.index)
    grounds = Counter(KINDS[fact.kind][1] for fact in facts if fact.level == rating)
    lines += [f"**{rating.capitalize()}**, set by the facts rated {rating} below: {', '.join(f'{label} ({count})' for label, count in grounds.items())}.", ""]
    lines += [f"Advisory: [the rule]({RULE}) rates each fact and the section takes the highest.", ""]
    order = list(KINDS)
    for group in ("Code", "Docs"):
        rows = sorted((fact for fact in facts if (fact.group or KINDS[fact.kind][0]) == group), key=lambda fact: (LEVELS.index(fact.level), order.index(fact.kind)))
        lines += [f"**{group}**", "", *(f"- **{fact.level}** {fact.text}" for fact in rows), ""] if rows else []
    return lines[:-1]
