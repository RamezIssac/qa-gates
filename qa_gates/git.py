"""Git queries the hooks share: the base commit, the lines a change touches, and file texts at the base."""

import os
import re
import subprocess
from dataclasses import dataclass, field

HUNK = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@")
MODES = ("lines", "files")


def git(*args, stdin=None):
    """Run git in the current directory and return its stdout as bytes."""
    return subprocess.run(["git", *args], input=stdin, capture_output=True, check=True).stdout


def base_commit():
    """Return the commit a change is measured against, or None in a repository without commits.

    Under `pre-commit run --from-ref A --to-ref B` it is the merge base of A and B, where pre-commit takes its files from.
    Otherwise it is HEAD: at commit time pre-commit has stashed unstaged edits, and the working tree holds the staged change.
    """
    from_ref, to_ref = os.environ.get("PRE_COMMIT_FROM_REF"), os.environ.get("PRE_COMMIT_TO_REF")
    if from_ref and to_ref:
        found = subprocess.run(["git", "merge-base", from_ref, to_ref], check=False, capture_output=True, text=True)
        return found.stdout.strip() or from_ref
    head = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "HEAD"], check=False, capture_output=True, text=True)
    return head.stdout.strip() or None


def mode():
    """Return QA_GATES_MODE (lines by default); the reusable workflow sets it from its mode input."""
    value = os.environ.get("QA_GATES_MODE") or "lines"
    if value not in MODES:
        raise SystemExit(f"QA_GATES_MODE is {value!r}, expected one of: {', '.join(MODES)}")
    return value


@dataclass
class Changes:
    """The lines a change adds or edits per path; `everything` marks files mode or a repository without commits."""

    lines: dict = field(default_factory=dict)
    new_files: set = field(default_factory=set)
    everything: bool = False

    def touches(self, path, first, last=None):
        """True when any line from first to last (inclusive) is added or edited."""
        if self.everything or path in self.new_files:
            return True
        return not self.lines.get(path, set()).isdisjoint(range(first, (last or first) + 1))


def changes(paths):
    """Return the Changes for paths: every line in files mode, else the lines added or edited since base_commit().

    A path unknown to git at the base (untracked or added) counts as wholly new.
    """
    base = base_commit()
    if mode() == "files" or base is None:
        return Changes(everything=True)
    lines = added_lines(base)
    at_base = set(git("ls-tree", "-r", "-z", "--name-only", base).decode().split("\0"))
    return Changes(lines, {path for path in paths if path not in lines and path not in at_base})


def added_lines(base):
    """Return {path: line numbers} the working tree adds or edits since base, following renames."""
    diff = git("-c", "core.quotePath=false", "diff", "-U0", "--no-ext-diff", "--no-color", "-M", base)
    lines, current = {}, None
    for row in diff.decode(errors="replace").splitlines():
        if row.startswith("+++ "):
            current = row[6:] if row.startswith("+++ b/") else None
            if current:
                lines.setdefault(current, set())
        elif current and (hunk := HUNK.match(row)):
            start, count = int(hunk[1]), int(hunk[2] or 1)
            lines[current].update(range(start, start + count))
    return lines


def files_at(commit, roots, suffixes=(".py",)):
    """Return {path: text} for the files ending in suffixes under roots (paths relative to the repository root) at commit."""
    listed = git("ls-tree", "-r", "-z", "--name-only", commit, "--", *roots).decode().split("\0")
    paths = [path for path in listed if path and path.endswith(suffixes)]
    if not paths:
        return {}
    out = git("cat-file", "--batch", stdin="".join(f"{commit}:{path}\n" for path in paths).encode())
    texts, offset = {}, 0
    for path in paths:
        header_end = out.index(b"\n", offset)
        start = header_end + 1
        size = int(out[offset:header_end].split()[2])
        texts[path] = out[start:start + size].decode("utf-8", errors="replace")
        offset = start + size + 1
    return texts
