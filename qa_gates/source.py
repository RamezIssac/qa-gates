"""Source helpers the checks share: the definitions in a module and `# noqa` comments."""

import ast
import re
from dataclasses import dataclass

DEFINITION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
NOQA = re.compile(r"(?:#|<!--|\.\.)\s*noqa(?::\s*(?P<codes>[A-Z0-9, ]+))?")


@dataclass(frozen=True)
class Definition:
    """A function or class: dotted name, the def/class line to the last line, and the last line of its signature."""

    qualname: str
    first: int
    last: int
    signature_last: int


def definitions(tree):
    """Return a Definition for every function and class in the tree, nested ones included."""
    found = []

    def visit(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, DEFINITION_NODES):
                qualname = prefix + child.name
                signature_last = max(child.lineno, child.body[0].lineno - 1)
                found.append(Definition(qualname, child.lineno, child.end_lineno, signature_last))
                visit(child, qualname + ".")
            else:
                visit(child, prefix)

    visit(tree, "")
    return found


def enclosing(defs, line):
    """Return the innermost Definition whose lines hold line, or None at module level."""
    holding = [definition for definition in defs if definition.first <= line <= definition.last]
    return max(holding, key=lambda definition: definition.first, default=None)


def suppressed(source_line, code):
    """True when the line carries `# noqa` or `# noqa: CODE` naming code (`<!-- noqa -->` or `.. noqa` in docs)."""
    noqa = NOQA.search(source_line)
    return bool(noqa) and (not noqa["codes"] or code in re.split(r"[,\s]+", noqa["codes"]))
