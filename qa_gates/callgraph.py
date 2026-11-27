"""Call-graph rules over a whole source tree, reported when new against the base commit.

QA101 flags a private function called from a registered entry point, QA102 a private module-level function used by
another module, and QA201 a private one-line function called exactly once.
"""

import ast
import os
import tomllib
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .findings import Finding, report
from .git import base_commit, files_at, mode
from .source import suppressed

SKIP_DIRS = {"tests", "migrations", "docs", "node_modules", "build", "dist", "__pycache__"}
FUNCTION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef)
NON_REGISTERING_PREFIXES = ("contextlib.", "functools.", "abc.", "typing.", "transaction.", "django.db.transaction.")
NON_REGISTERING_SUFFIXES = (".setter", ".getter", ".deleter")
HOOK_MARKER = "# hook"


@dataclass
class Function:
    """A function in the tree with the references to its name that the rules count."""

    module: str
    node: ast.FunctionDef
    qualname: str
    class_name: str
    is_hook: bool
    calls: int = 0
    value_references: int = 0
    importing_modules: set = field(default_factory=set)
    registered_callers: set = field(default_factory=set)

    @property
    def is_private(self):
        """True for a single leading underscore, false for dunders."""
        return self.node.name.startswith("_") and not self.node.name.startswith("__")


def dotted(node):
    """Return the dotted name of a Name or Attribute chain, or None for anything else."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.insert(0, node.attr)
        node = node.value
    return ".".join([node.id, *parts]) if isinstance(node, ast.Name) else None


def is_registering(decorator):
    """True for a decorator that registers the function on an object, like @app.get(...) or @register.simple_tag."""
    target = decorator.func if isinstance(decorator, ast.Call) else decorator
    name = dotted(target) if isinstance(target, ast.Attribute) else None
    return bool(name) and not name.startswith(NON_REGISTERING_PREFIXES) and not name.endswith(NON_REGISTERING_SUFFIXES)


def read_tree(roots):
    """Return {path: text} for the .py files under roots in the working tree, skipping tests, migrations and venvs."""
    texts = {}
    for root in roots:
        paths = [Path(root)] if Path(root).is_file() else []
        for directory, subdirs, files in os.walk(root):
            subdirs[:] = sorted(name for name in subdirs if not skipped_dir(name))
            paths += [Path(directory, name) for name in sorted(files) if name.endswith(".py")]
        for path in paths:
            texts[os.path.normpath(path)] = path.read_text(encoding="utf-8", errors="replace")
    return texts


def skipped_dir(name):
    """True for a directory the tree walk skips: tests, migrations, docs, build output, dot-dirs, venvs, egg-info."""
    return name in SKIP_DIRS or name.startswith(".") or "venv" in name or name.endswith(".egg-info")


def entry_points():
    """Return the (module path, function name) pairs named in pyproject.toml [project.scripts]."""
    if not Path("pyproject.toml").exists():
        return set()
    scripts = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8")).get("project", {}).get("scripts", {})
    return {(target.split(":")[0].replace(".", "/") + ".py", target.split(":")[1]) for target in scripts.values()}


def is_hook(node, line, module, scripts):
    """True for dunders, registered functions, `# hook` on the def line and [project.scripts] targets."""
    registered = any(map(is_registering, node.decorator_list))
    return node.name.startswith("__") or registered or HOOK_MARKER in line or (module, node.name) in scripts


def collect_functions(trees, texts):
    """Return a Function for every def in the trees, with its dotted name and hook status."""
    scripts, functions = entry_points(), []

    def visit(module, node, prefix, class_name):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, FUNCTION_NODES):
                line = texts[module].splitlines()[child.lineno - 1]
                functions.append(Function(module, child, prefix + child.name, class_name, is_hook(child, line, module, scripts)))
            if isinstance(child, (*FUNCTION_NODES, ast.ClassDef)):
                visit(module, child, f"{prefix}{child.name}.", child.name if isinstance(child, ast.ClassDef) else "")
            else:
                visit(module, child, prefix, "")

    for module, tree in trees.items():
        visit(module, tree, "", "")
    return functions


def count_references(trees, by_name):
    """Count calls and value references per function name, and record the modules importing private functions."""
    for module, tree in trees.items():
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                record_import(module, node, by_name)
            elif isinstance(node, (ast.Name, ast.Attribute)) and not is_super_call(node):
                record_reference(module, node, parents.get(node), by_name)


def record_reference(module, node, parent, by_name):
    """Count one Name or Attribute as a call or a value reference, and record `module._name` access from elsewhere."""
    is_call = isinstance(parent, ast.Call) and parent.func is node
    owner = dotted(node.value) if isinstance(node, ast.Attribute) else None
    for func in by_name.get(node.id if isinstance(node, ast.Name) else node.attr, ()):
        func.calls += is_call
        func.value_references += not is_call
        if owner and module != func.module and not func.class_name and owner == Path(func.module).stem:
            func.importing_modules.add(module)


def is_super_call(node):
    """True for `super().name`: it reaches the parent's method, not a second call of this one."""
    value = getattr(node, "value", None)
    return isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "super"


def record_import(module, node, by_name):
    """Record `from x.mod import name` against module-level functions named name in a module called mod."""
    imported_from = (node.module or "").rsplit(".", 1)[-1]
    for alias in node.names:
        for func in by_name.get(alias.name, ()):
            if module != func.module and not func.class_name and Path(func.module).stem == imported_from:
                func.importing_modules.add(module)


def called_name(node):
    """Return the name a call reaches directly or through self/cls, or None for anything else."""
    target = node.func if isinstance(node, ast.Call) else None
    if isinstance(target, ast.Name):
        return target.id
    through_self = isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id in ("self", "cls")
    return target.attr if through_self else None


def record_registered_callers(functions, by_name):
    """Record, for each function, the registered entry points that call it by name or through self/cls."""
    for caller in functions:
        if not any(map(is_registering, caller.node.decorator_list)):
            continue
        for name in filter(None, map(called_name, ast.walk(caller.node))):
            for callee in by_name.get(name, ()):
                callee.registered_callers.add(caller.qualname)


def findings_for(texts):
    """Return the QA101, QA102 and QA201 findings of a source tree given as {path: text}."""
    trees = {}
    for module, text in texts.items():
        try:
            trees[module] = ast.parse(text)
        except SyntaxError:
            continue
    functions = collect_functions(trees, texts)
    by_name = defaultdict(list)
    for func in functions:
        by_name[func.node.name].append(func)
    count_references(trees, by_name)
    record_registered_callers(functions, by_name)
    # A function named in a string literal may be reached through getattr or a setting.
    strings = {node.value for tree in trees.values() for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    classes_per_method = defaultdict(set)
    for func in functions:
        if func.class_name:
            classes_per_method[func.node.name].add(func.class_name)
    found = []
    for func in functions:
        found += rule_findings(func, strings, len(classes_per_method[func.node.name]) > 1)
    return [finding for finding in found if not suppressed(texts[finding.path].splitlines()[finding.line - 1], finding.code)]


def rule_findings(func, strings, polymorphic):
    """Return the QA101, QA102 and QA201 findings of one function."""
    found, where = [], (func.module, func.node.lineno)
    if func.is_private and func.registered_callers:
        caller = min(func.registered_callers)
        message = f"private function {func.qualname}() is called from the registered entry point {caller}(), make it public"
        found.append(Finding(*where, "QA101", message, func.qualname))
    if func.is_private and func.importing_modules:
        message = f"private function {func.qualname}() is used by {', '.join(sorted(func.importing_modules))}, make it public"
        found.append(Finding(*where, "QA102", message, func.qualname))
    body = func.node.body[1:] if ast.get_docstring(func.node) is not None else func.node.body
    single_call = func.calls == 1 and not func.value_references
    one_line = len(body) == 1 and body[0].end_lineno == body[0].lineno
    if func.is_private and single_call and one_line and not (func.is_hook or polymorphic or func.node.name in strings):
        found.append(Finding(*where, "QA201", f"one-line function {func.qualname}() is called once, inline it", func.qualname))
    return found


def run(roots, select):
    """Report the selected call-graph rules: findings new against the base commit, or all of them in files mode."""
    select = set(select.split(","))
    head = [finding for finding in findings_for(read_tree(roots)) if finding.code in select]
    base = base_commit()
    if mode() == "files" or base is None:
        return report(head)
    base_texts = {path: text for path, text in files_at(base, roots).items() if not any(map(skipped_dir, Path(path).parts[:-1]))}
    known = {(finding.code, finding.key) for finding in findings_for(base_texts)}
    return report([finding for finding in head if (finding.code, finding.key) not in known])
