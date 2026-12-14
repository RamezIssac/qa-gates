"""Docs language on Markdown, reST and docs/ pages: prohibitions (QA801), em dashes (QA402) and EN/AR twin parity (QA802)."""

import re
from pathlib import Path

from . import config
from .findings import Finding, report
from .git import changes
from .prose import em_dash_findings
from .source import suppressed

PROHIBITION = re.compile(
    r"(?<!\w)(never|don[’']?t|do not|must not|mustn[’']?t|forbidden|not allowed|under no circumstances"
    r"|أبدا|ابدا|ممنوع|لا يجوز|غير مسموح|إياك)(?!\w)",
    re.IGNORECASE,
)
ARABIC_MARKS = re.compile("[ؐ-ًؚ-ٰٟـ]")
INLINE_CODE = re.compile(r"(`+).+?\1")
FENCE = re.compile(r"^\s*(```|~~~)")
LITERAL_BLOCK = re.compile(r"^\s*\.\. (code-block|code|sourcecode|literalinclude)::|::\s*$")
ATX_HEADING = re.compile(r"^ {0,3}#{1,6}(\s|$)")
ADORNMENT = re.compile(r"^([=\-~^\"'`#*+:.])\1{2,}\s*$")
FIX_HINT = 'state what the product does, or write "Note: do X, and not Y, because Z."'
AR_DIR = "ar"
MARKDOWN = (".md", ".markdown")


def prose_lines(lines, suffix):
    """Yield (number, line) outside Markdown fences (.md) and reST literal blocks (.rst), with inline code removed."""
    code = markdown_code(lines) if suffix in MARKDOWN else rst_code(lines) if suffix == ".rst" else set()
    for number, line in enumerate(lines, start=1):
        if number not in code:
            yield number, INLINE_CODE.sub("", line)


def markdown_code(lines):
    """Return the line numbers of fenced code blocks, fences included."""
    code, fence = set(), None
    for number, line in enumerate(lines, start=1):
        opener = FENCE.match(line)
        if fence:
            code.add(number)
            fence = None if opener and opener[1] == fence else fence
        elif opener:
            code.add(number)
            fence = opener[1]
    return code


def rst_code(lines):
    """Return the line numbers of reST literal blocks: the blank or deeper-indented lines after `::` or a code directive."""
    code, block_indent = set(), None
    for number, line in enumerate(lines, start=1):
        indent = len(line) - len(line.lstrip())
        if block_indent is not None and (not line.strip() or indent > block_indent):
            code.add(number)
            continue
        block_indent = indent if LITERAL_BLOCK.search(line) else None
    return code


def prohibition_findings(path, lines, touched):
    """Yield a QA801 finding for each touched prose line phrased as a prohibition, in English or Arabic."""
    for number, line in prose_lines(lines, Path(path).suffix):
        match = PROHIBITION.search(ARABIC_MARKS.sub("", line))
        if match and touched.touches(path, number):
            yield Finding(path, number, "QA801", f'prohibition "{match[1]}": {FIX_HINT}')


def headings(lines, suffix):
    """Yield (line number, title) for Markdown `#` headings and underlined (setext or reST) headings outside code blocks."""
    previous = (0, "")  # pragma: no mutate
    for number, line in prose_lines(lines, suffix):
        if atx := ATX_HEADING.match(line):
            yield number, line[atx.end():].strip()
        elif ADORNMENT.match(line) and previous[1].strip() and not ADORNMENT.match(previous[1]):
            yield previous[0], previous[1].strip()
        previous = (number, line)


def heading_count(lines, suffix):
    """Count the headings of a page."""
    return sum(1 for _heading in headings(lines, suffix))


def twin(path):
    """Return the other-language path of a page: `ar/` removed from an Arabic page, inserted for an English one.

    An English page has a twin only when an `ar/` directory holding pages of its kind sits at one of its ancestors.
    """
    parts = Path(path).parts
    if AR_DIR in parts[:-1]:
        index = len(parts) - 2 - parts[-2::-1].index(AR_DIR)
        return Path(*parts[:index], *parts[index + 1:])
    for index in range(len(parts) - 1, -1, -1):
        ar_dir = Path(*parts[:index], AR_DIR)
        if ar_dir.is_dir() and next(ar_dir.rglob(f"*{Path(path).suffix}"), None):
            return Path(*parts[:index], AR_DIR, *parts[index:])
    return None


def parity_findings(path, lines):
    """Yield a QA802 finding when a page's EN/AR twin is missing or holds a different number of headings."""
    other = twin(path)
    if other is None:
        return
    if not other.exists():
        yield Finding(path, 1, "QA802", f"twin page {other} is missing")
        return
    theirs = heading_count(other.read_text(encoding="utf-8", errors="replace").splitlines(), other.suffix)
    mine = heading_count(lines, other.suffix)
    if mine != theirs:
        yield Finding(path, 1, "QA802", f"{mine} headings, its twin {other} has {theirs}")


def run(paths):
    """Report prohibitions and em dashes (when enabled) on the touched lines of docs pages, and EN/AR parity of each page."""
    settings, touched, findings = config.load(), changes(paths), []
    for path in paths:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
        found = [*prohibition_findings(path, lines, touched), *em_dash_findings(path, lines, touched), *parity_findings(path, lines)]
        found = [finding for finding in found if settings.enabled(finding.code)]
        findings += [finding for finding in found if not (lines and suppressed(lines[finding.line - 1], finding.code))]
    return report(findings)
