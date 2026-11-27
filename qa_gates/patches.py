"""Patch targets in tests: QA501 for a target off the allowlist, QA502 (advisory) for one not resolvable statically."""

import ast
from pathlib import Path

from .findings import Finding, report
from .git import changes
from .source import suppressed

MOCK_MODULES = {"unittest.mock", "mock"}
MOCK_KINDS = ("", "object", "dict", "multiple")
MONKEYPATCH_TARGETED = {"setattr", "delattr"}
MONKEYPATCH_MAPPINGS = {"setitem", "delitem"}
MONKEYPATCH_ENVIRON = {"setenv", "delenv"}
BOUNDARY = (
    "urllib.request", "requests", "httpx", "subprocess", "smtplib", "socket", "os.environ",
    "django.conf.settings", "time", "datetime", "django.utils.timezone",
)


def import_map(tree, parts):
    """Map each name a module imports to its dotted path; `mocker` (pytest-mock) maps to unittest.mock."""
    imports = {"mocker": "unittest.mock"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update({alias.asname or alias.name.split(".")[0]: alias.name if alias.asname else alias.name.split(".")[0] for alias in node.names})
        elif isinstance(node, ast.ImportFrom):
            base = parts[:len(parts) - node.level] + (node.module or "").split(".") if node.level else [node.module]
            imports.update({alias.asname or alias.name: ".".join(filter(None, [*base, alias.name])) for alias in node.names})
    return imports


class Resolver:
    """Resolves names in one test module to dotted paths through its imports, relative imports included."""

    def __init__(self, tree, module):
        self.parts = module.removesuffix(".py").split("/")
        self.local = {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
        self.imports = import_map(tree, self.parts)

    def dotted(self, expr):
        """Return the dotted path an expression names, or None when it is not a static name."""
        attrs = []
        while isinstance(expr, ast.Attribute):
            attrs.insert(0, expr.attr)
            expr = expr.value
        if not isinstance(expr, ast.Name):
            return None
        root = self.imports.get(expr.id) or (".".join([*self.parts, expr.id]) if expr.id in self.local else None)
        return ".".join([root, *attrs]) if root else None

    def with_attribute(self, owner, attribute):
        """Return owner's dotted path plus a constant attribute name, or None when either is dynamic."""
        target = self.dotted(owner)
        static = target and isinstance(attribute, ast.Constant) and isinstance(attribute.value, str)
        return f"{target}.{attribute.value}" if static else None


def string_or_dotted(resolver, node):
    """Return a string constant as is, or the dotted path a name expression resolves to."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return resolver.dotted(node) if node is not None else None


def mock_target(resolver, call):
    """Return (True, target) for a unittest.mock patch call, (False, None) for any other call."""
    func = resolver.dotted(call.func) or ""
    base, kind = (func.removesuffix(".patch"), "") if func.endswith(".patch") else (func.rpartition(".patch.")[::2])
    if base not in MOCK_MODULES or kind not in MOCK_KINDS:
        return False, None
    first = call.args[0] if call.args else next((k.value for k in call.keywords if k.arg == "target"), None)
    if kind == "object":
        return True, resolver.with_attribute(first, call.args[1] if len(call.args) > 1 else None)
    return True, string_or_dotted(resolver, first)


def monkeypatch_target(resolver, call):
    """Return (True, target) for a pytest monkeypatch call that patches something, (False, None) otherwise."""
    func = call.func
    if not (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "monkeypatch"):
        return False, None
    args = call.args
    if func.attr in MONKEYPATCH_ENVIRON:
        return True, "os.environ"
    if func.attr in MONKEYPATCH_MAPPINGS:
        return True, resolver.dotted(args[0]) if args else None
    if func.attr not in MONKEYPATCH_TARGETED:
        return False, None
    by_string = len(args) == (2 if func.attr == "setattr" else 1) and isinstance(args[0], ast.Constant)
    if by_string:
        return True, string_or_dotted(resolver, args[0])
    return True, resolver.with_attribute(args[0], args[1]) if len(args) > 1 else None


def patch_calls(tree, module):
    """Yield (call, target, owner) per patch call; target is the patched dotted path or None, owner the test's name."""
    resolver = Resolver(tree, module)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        is_patch, target = mock_target(resolver, call)
        if not is_patch:
            is_patch, target = monkeypatch_target(resolver, call)
        if not is_patch:
            continue
        owner, parent = [], parents.get(call)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                owner.insert(0, parent.name)
            parent = parents.get(parent)
        yield call, target, ".".join(owner)


def allowed(target, allowlist):
    """True when some dotted suffix of target starts with an allowlist prefix: pkg.models.subprocess.run matches subprocess."""
    parts = target.split(".")
    tails = {".".join(parts[index:]) for index in range(len(parts))}
    return any(tail == prefix or tail.startswith(prefix + ".") for tail in tails for prefix in allowlist)


def patch_findings(path, allowlist, touched):
    """Yield QA501 and QA502 findings for the touched patch calls of one test file."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return
    lines = text.splitlines()
    for call, target, owner in patch_calls(tree, path):
        if not touched.touches(path, call.lineno, call.end_lineno):
            continue
        if target is None:
            shown = ast.unparse(call.args[0]) if call.args else "?"
            yield Finding(path, call.lineno, "QA502", f"patch target {shown} cannot be resolved statically", owner)
        elif not allowed(target, allowlist) and not suppressed(lines[call.lineno - 1], "QA501"):
            message = f"patch target {target} is not on the allowlist, run the real code or patch at the boundary"
            yield Finding(path, call.lineno, "QA501", message, owner)


def run(paths, extra_allowed):
    """Fail touched patch calls whose target is off BOUNDARY plus the --allow prefixes; list unresolvable ones."""
    allowlist, touched = (*BOUNDARY, *extra_allowed), changes(paths)
    found = [finding for path in paths for finding in patch_findings(path, allowlist, touched)]
    return report([f for f in found if f.code == "QA501"], [f for f in found if f.code == "QA502"])
