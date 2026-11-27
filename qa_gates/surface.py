"""Public API surface: the public module-level names, classes and methods a change adds, removes or re-signs."""

import ast
import re
from pathlib import PurePosixPath

from .callgraph import read_tree, skipped_dir
from .git import files_at

TEST_MODULE = re.compile(r"^(test_.*|.*_tests?|conftest|setup|manage)\.py$")
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def module_name(path):
    """Return the dotted module of a .py path, or None for private, test, migration and script modules."""
    parts = PurePosixPath(path).parts
    if TEST_MODULE.match(parts[-1]) or any(map(skipped_dir, parts[:-1])):
        return None
    names = [*parts[:-1], *([] if parts[-1] == "__init__.py" else [parts[-1][:-3]])]
    return None if any(name.startswith("_") for name in names) else ".".join(names)


def declared_all(tree):
    """Return the names a literal module-level `__all__` lists, or None when the module has none."""
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else [getattr(node, "target", None)]
        if any(isinstance(target, ast.Name) and target.id == "__all__" for target in targets) and node.value is not None:
            try:
                return set(ast.literal_eval(node.value))
            except ValueError:
                return None
    return None


def signature(node):
    """Return the kind and signature of a function or class, as source text."""
    if isinstance(node, ast.ClassDef):
        return "class", f"({', '.join(map(ast.unparse, node.bases))})"
    returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    return "function", f"({ast.unparse(node.args)}){returns}"


def module_names(node):
    """Yield (name, kind, signature) for each name a module-level statement binds."""
    if isinstance(node, (*FUNCTIONS, ast.ClassDef)):
        yield node.name, *signature(node)
    elif isinstance(node, (ast.Assign, ast.AnnAssign)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        yield from ((name.id, "name", "") for target in targets for name in ast.walk(target) if isinstance(name, ast.Name))
    elif isinstance(node, (ast.Import, ast.ImportFrom)):
        yield from (((alias.asname or alias.name).split(".")[0], "import", "") for alias in node.names)


def surface(texts):
    """Return {dotted name: (kind, signature)} for the public names of {path: text}; `__all__` decides when present."""
    found = {}
    for path, text in texts.items():
        module = module_name(path)
        if module is None:
            continue
        try:
            found.update(module_surface(module, ast.parse(text)))
        except SyntaxError:
            continue
    return found


def module_surface(module, tree):
    """Return {dotted name: (kind, signature)} for the public names and public methods of one parsed module."""
    found, exported = {}, declared_all(tree)
    for node in tree.body:
        for name, kind, sig in module_names(node):
            public = (name in exported) if exported is not None else (not name.startswith("_") and kind != "import")
            if public:
                found[f"{module}.{name}"] = (kind, sig)
                found.update(class_methods(f"{module}.{name}", node) if isinstance(node, ast.ClassDef) else {})
    return found


def class_methods(prefix, node):
    """Return {dotted name: ("method", signature)} for the public methods of a class."""
    return {
        f"{prefix}.{child.name}": ("method", signature(child)[1])
        for child in node.body
        if isinstance(child, FUNCTIONS) and not child.name.startswith("_")
    }


def diff(base, roots):
    """Return (added, removed, changed) lists of (name, kind, signature cell) between the base commit and the working tree."""
    before, after = surface(files_at(base, roots)), surface(read_tree(roots))
    added = [(name, after[name][0], code(after[name][1])) for name in sorted(after.keys() - before.keys())]
    removed = [(name, before[name][0], code(before[name][1])) for name in sorted(before.keys() - after.keys())]
    changed = [
        (name, after[name][0], f"{code(before[name][1])} to {code(after[name][1])}")
        for name in sorted(before.keys() & after.keys())
        if before[name] != after[name]
    ]
    return added, removed, changed


def section(base, roots):
    """Return the markdown section listing the public names added, removed and re-signed since base."""
    added, removed, changed = diff(base, roots)
    lines = ["### Public API", ""]
    if not (added or removed or changed):
        return [*lines, "No public names added, removed or changed."]
    lines.append(f"{len(added)} added, {len(removed)} removed, {len(changed)} changed.")
    for title, rows in (("Added", added), ("Removed", removed), ("Changed", changed)):
        if rows:
            lines += ["", f"**{title}**", "", "| Name | Kind | Signature |", "|---|---|---|"]
            lines += [f"| `{name}` | {kind} | {cell} |" for name, kind, cell in rows]
    return lines


def code(text):
    """Wrap text as inline code for a table cell, escaping pipes; empty stays empty."""
    return f"`{text}`".replace("|", "\\|") if text else ""
