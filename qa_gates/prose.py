"""Prose rules: comment blocks over 2 lines (QA401), em dashes (QA402) and docstring sentence count (QA403)."""

import ast
import io
import re
import tokenize
from dataclasses import replace
from pathlib import Path

from .findings import Finding, report
from .git import changes
from .source import definitions, enclosing, suppressed

EM_DASH = "\u2014"
MAX_COMMENT_LINES = 2
MIN_SENTENCES, MAX_SENTENCES = 1, 3
SECTION = re.compile(
    r"^\s*(Args|Arguments|Parameters|Params|Returns?|Yields?|Raises?|Examples?|Attributes|Notes?|Warnings?|See Also"
    r"|Todo|References|Keyword Args|Keyword Arguments|Other Parameters|Methods)\s*:?\s*$"
    r"|^\s*:(param|parameter|arg|argument|key|keyword|type|returns?|rtype|raises?|except|exception|var|ivar|cvar|yields?)\b"
    r"|^\s*-{3,}\s*$|^\s*>>>",
    re.IGNORECASE,
)
ABBREVIATION = re.compile(r"\b(e\.g|i\.e|etc|vs|cf)\.", re.IGNORECASE)
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")
DOCSTRING_OWNERS = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


def comment_blocks(text):
    """Yield (start_line, length) for each run of consecutive comment-only lines."""
    comment_lines = sorted(
        token.start[0]
        for token in tokenize.generate_tokens(io.StringIO(text).readline)
        if token.type == tokenize.COMMENT and token.line.strip().startswith("#")
    )
    start = previous = None
    for line in [*comment_lines, None]:
        if start is not None and line != previous + 1:
            yield start, previous - start + 1
            start = None
        if line is not None and start is None:
            start = line
        previous = line


def sentence_count(docstring):
    """Count the sentences of the prose before the first section (Args:, Returns:, :param, a numpy rule, >>>)."""
    prose = []
    for line in docstring.splitlines():
        if SECTION.match(line):
            break
        prose.append(line)
    text = ABBREVIATION.sub(lambda match: match[1].replace(".", ""), " ".join(prose)).strip()
    return len([part for part in SENTENCE_BREAK.split(text) if part.strip()])


def python_findings(path, text, select, touched):
    """Return the selected QA401, QA402 and QA403 findings of one Python file, each named after its enclosing definition."""
    tree = ast.parse(text)
    defs, lines, found = definitions(tree), text.splitlines(), []
    if "QA401" in select:
        found += comment_findings(path, text, touched)
    if "QA402" in select:
        found += em_dash_findings(path, lines, touched)
    if "QA403" in select:
        found += docstring_findings(path, tree, touched)
    return [
        replace(finding, function=getattr(enclosing(defs, finding.line), "qualname", ""))
        for finding in found
        if not suppressed(lines[finding.line - 1], finding.code)
    ]


def comment_findings(path, text, touched):
    """Yield a QA401 finding for each touched comment block longer than MAX_COMMENT_LINES."""
    for start, length in comment_blocks(text):
        if length > MAX_COMMENT_LINES and touched.touches(path, start, start + length - 1):
            yield Finding(path, start, "QA401", f"comment block of {length} lines, the limit is {MAX_COMMENT_LINES}")


def docstring_findings(path, tree, touched):
    """Yield a QA403 finding for each touched docstring whose prose holds too few or too many sentences."""
    for node in ast.walk(tree):
        docstring = ast.get_docstring(node) if isinstance(node, DOCSTRING_OWNERS) else None
        if docstring is None:
            continue
        expr, count = node.body[0], sentence_count(docstring)
        if not MIN_SENTENCES <= count <= MAX_SENTENCES and touched.touches(path, expr.lineno, expr.end_lineno):
            expected = f"{MIN_SENTENCES} to {MAX_SENTENCES} expected before Args:/Returns:"
            yield Finding(path, expr.lineno, "QA403", f"docstring has {count} sentences, {expected}")


def em_dash_findings(path, lines, touched):
    """Yield a QA402 finding for each touched line holding an em dash."""
    for number, line in enumerate(lines, start=1):
        if EM_DASH in line and touched.touches(path, number):
            yield Finding(path, number, "QA402", "em dash, use a colon, a comma, parentheses or two sentences")


def run(paths, select):
    """Report the selected prose rules (QA401, QA402, QA403) on the lines the change touches."""
    select = set(select.split(","))
    touched, findings = changes(paths), []
    for path in paths:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        if not path.endswith(".py"):
            findings += em_dash_findings(path, text.splitlines(), touched) if "QA402" in select else []
            continue
        try:
            findings += python_findings(path, text, select, touched)
        except (SyntaxError, tokenize.TokenError):
            print(f"{path}: not checked, it does not parse")
    return report(findings)
