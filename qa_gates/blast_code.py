"""Blast radius, code facts: callers and subclasses of changed code, changed defaults, the public API, migrations,
dependency bounds and the Django template graph."""

import ast
import configparser
import re
import tomllib
from collections import Counter, defaultdict
from fnmatch import fnmatch
from pathlib import PurePosixPath

from .blast import SHOWN, Fact, count, is_test, module_of, outside_tests, places
from .callgraph import FUNCTION_NODES, collect_functions, dotted, is_super_call, skipped_dir

INSTALL = "install"  # pragma: no mutate
RISKY_OPERATIONS = {"RemoveField", "DeleteModel", "RenameField", "RenameModel", "AlterField", "RunSQL", "RunPython"}
PACKAGING = ("setup.cfg", "pyproject.toml")
REQUIREMENT = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*([^;#]*)")
FLOOR = re.compile(r"(?:>=|~=|==|>)\s*([\w.]+)")
TEMPLATE_SUFFIXES = (".html", ".htm", ".txt", ".xml", ".jinja", ".j2")
TEMPLATE_TAG = re.compile(r"\{%-?\s*(?:extends|include)\s+(?:([\"'])(.+?)\1|([\w.]+))")


def own_nodes(node):
    """Yield the nodes under node outside nested function bodies; class bodies are walked."""
    for child in ast.iter_child_nodes(node):
        yield child
        if not isinstance(child, FUNCTION_NODES):
            yield from own_nodes(child)


def imports(path, tree):
    """Return {local name: dotted name it imports} for a module's import statements, relative imports resolved."""
    module = module_of(path).split(".")
    package = module if path.endswith("__init__.py") else module[:-1]
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update({alias.asname or alias.name.split(".")[0]: alias.name if alias.asname else alias.name.split(".")[0] for alias in node.names})
        elif isinstance(node, ast.ImportFrom):
            parts = [*package[:len(package) - node.level + 1], node.module] if node.level else [node.module]
            found.update({alias.asname or alias.name: ".".join(part for part in [*parts, alias.name] if part) for alias in node.names})
    return found


def base_names(node):
    """Return the last dotted name of each base of a class."""
    return [base.split(".")[-1] for base in filter(None, map(dotted, node.bases))]


class Tree:
    """The .py files at head the reach search reads, parsed once: functions, classes, imports, callers and strings."""

    def __init__(self, texts):
        self.modules = {path: tree for path, tree in ((path, parse(text)) for path, text in texts.items()) if tree}
        self.functions = collect_functions(self.modules, texts)
        self.by_name, self.classes, self.subclasses, self.strings = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
        for func in self.functions:
            self.by_name[func.node.name].append(func)
        for path, tree in self.modules.items():
            self.index(path, tree)
        self.imports = {path: imports(path, tree) for path, tree in self.modules.items()}
        self.related_cache = {}
        self.callers = self.caller_map()

    def index(self, path, tree):
        """Record a module's classes by name and by each base's last dotted name, and its string constants."""
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                self.classes[node.name].append((path, node))
                for base in base_names(node):
                    self.subclasses[base].append((path, node))
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                self.strings[node.value].append((path, node.lineno))

    def lineage(self, name, neighbours):
        """Return name and every class name reached from it through neighbours, a function of one class name."""
        found, stack = {name}, [name]
        while stack:
            fresh = set(neighbours(stack.pop())) - found
            found |= fresh
            stack += sorted(fresh)
        return found

    def ancestors(self, name):
        """Return name and the in-tree class names it inherits from, matched by name."""
        return self.lineage(name, lambda other: [base for _path, node in self.classes.get(other, ()) for base in base_names(node)])

    def related(self, name):
        """Return the class names in name's hierarchy: itself, its ancestors and its subclasses."""
        if name not in self.related_cache:
            below = self.lineage(name, lambda other: [node.name for _path, node in self.subclasses.get(other, ())])
            self.related_cache[name] = self.ancestors(name) | below
        return self.related_cache[name]

    def inheritors(self, class_name, member):
        """Return (label, path, line) for the subclasses of class_name inheriting member: neither they nor a parent define it."""
        found, stack, seen = [], [class_name], set()
        while stack:
            for path, node in self.subclasses.get(stack.pop(), ()):
                if (path, node.lineno) in seen or member in defined_names(node):
                    continue
                seen.add((path, node.lineno))
                found.append((f"`{node.name}`", path, node.lineno))
                stack.append(node.name)
        return found

    def caller_map(self):
        """Return {function key: caller keys}; a caller is a function, or a module's top level keyed (path, "", 1)."""
        callers = defaultdict(set)
        scopes = [(key(func), func.node, func.class_name) for func in self.functions]
        scopes += [((path, "", 1), tree, "") for path, tree in self.modules.items()]  # pragma: no mutate
        for scope, node, class_name in scopes:
            for child in own_nodes(node):
                if isinstance(child, (ast.Name, ast.Attribute)) and isinstance(child.ctx, ast.Load):
                    for target in self.targets(child, scope[0], class_name):
                        callers[key(target)].add(scope)
        for target, found in callers.items():
            found.discard(target)
        return callers

    def targets(self, node, path, class_name):
        """Return the functions a name reaches: by import or in its module, through self/cls/super, a class, or a unique name."""
        if isinstance(node, ast.Name):
            return self.module_functions(node.id, self.imports[path].get(node.id), path)
        owner, name = node.value, node.attr
        if is_super_call(node) or (isinstance(owner, ast.Name) and owner.id in ("self", "cls")):
            related = self.related(class_name) if class_name else set()
            return [func for func in self.by_name.get(name, ()) if func.class_name in related]
        if isinstance(owner, ast.Name) and owner.id in self.classes:
            ancestors = self.ancestors(owner.id)
            return [func for func in self.by_name.get(name, ()) if func.class_name in ancestors]
        if isinstance(owner, ast.Name) and owner.id in self.imports[path]:
            return self.module_functions(name, f"{self.imports[path][owner.id]}.{name}", path)
        candidates = self.by_name.get(name, ())
        return list(candidates) if len(candidates) == 1 and not name.startswith("__") else []

    def module_functions(self, name, imported, path):
        """Return the module-level functions called name in the module imported names, or defined in path."""
        candidates = [func for func in self.by_name.get(name, ()) if not func.class_name]
        if imported is None:
            return [func for func in candidates if func.module == path]
        wanted = imported.split(".")[:-1]
        return [func for func in candidates if module_of(func.module).split(".")[-len(wanted):] == wanted]

    def reach(self, start):
        """Return (direct callers, every caller reached through callers) of a function key, as (label, path, line)."""
        direct = self.callers.get(start, set())
        seen, stack = set(direct), list(direct)
        while stack:
            fresh = self.callers.get(stack.pop(), set()) - seen - {start}
            seen |= fresh
            stack += sorted(fresh)
        return [place(scope) for scope in direct], [place(scope) for scope in seen]


def key(func):
    """The key a function goes by in the caller map: (path, dotted name, line)."""
    return func.module, func.qualname, func.node.lineno


def place(scope):
    """Render a caller key as (label, path, line); a module's top level shows its dotted name."""
    path, qualname, line = scope
    return (f"`{qualname}()`" if qualname else f"`{module_of(path)}`"), path, line


def parse(text):
    """Parse source text, None on a syntax error."""
    try:
        return ast.parse(text)
    except SyntaxError:
        return None


def defined_names(node):
    """Return the names a class body binds: its methods, nested classes and assigned attributes."""
    found = set()
    for child in node.body:
        if isinstance(child, (*FUNCTION_NODES, ast.ClassDef)):
            found.add(child.name)
        elif isinstance(child, (ast.Assign, ast.AnnAssign)):
            targets = child.targets if isinstance(child, ast.Assign) else [child.target]
            found.update(target.id for target in targets if isinstance(target, ast.Name))
    return found


def reach_paths(change):
    """Return the tracked .py paths at head the reach search reads: tests included; migrations, the docs source and venvs left out."""
    return [
        path for path in change.head_paths
        if path.endswith(".py") and not path.startswith(f"{change.docs_source}/")
        and not any(part not in ("tests", "docs") and skipped_dir(part) for part in PurePosixPath(path).parts[:-1])
    ]


def changed_sources(change, tree):
    """Return [(head path, base text)] for the changed .py files outside tests that the tree holds; added files get ""."""
    rows = [(new, old) for _status, old, new in change.statuses if new in tree.modules and not is_test(new)]
    base = change.at_base([old for _new, old in rows])
    return [(new, base.get(old, "")) for new, old in rows]  # pragma: no mutate


def function_nodes(path, text):
    """Return {dotted name: def node} for the functions in a source text."""
    tree = parse(text)
    return {func.qualname: func.node for func in collect_functions({path: tree}, {path: text})} if tree else {}


def reach_facts(tree, sources):
    """Yield a reach fact for each changed function or method with callers or inheriting subclasses."""
    for path, base_text in sources:
        before = {name: ast.unparse(node) for name, node in function_nodes(path, base_text).items()}
        changed = [func for func in tree.functions if func.module == path and before.get(func.qualname) != ast.unparse(func.node)]
        yield from filter(None, (reach_fact(tree, func, func.qualname in before) for func in changed))


def reach_fact(tree, func, existed):
    """Return the reach fact of one changed function, None when nothing calls or inherits it."""
    direct, every = tree.reach(key(func))
    heirs = tree.inheritors(func.class_name, func.node.name) if func.class_name else []
    parts = [f"inherited by {places(heirs, 'subclass')}"] if heirs else []
    if direct:
        deeper = f"; {len(every)} with callers of callers" if len(every) > len(direct) else ""
        parts.append(f"called by {places(direct, 'function')}{deeper}")
    if not parts:
        return None
    text = f"`{func.module}:{func.node.lineno}` `{func.qualname}()` {'changed' if existed else 'added'}: {'; '.join(parts)}"
    return Fact("reach", text, outside_tests(every) + outside_tests(heirs))


def parameter_defaults(node):
    """Return {parameter: default source} for the parameters of a function that carry a default."""
    args = node.args
    positional = [*args.posonlyargs, *args.args]
    found = {arg.arg: ast.unparse(value) for arg, value in zip(positional[len(positional) - len(args.defaults):], args.defaults)}
    found.update({arg.arg: ast.unparse(value) for arg, value in zip(args.kwonlyargs, args.kw_defaults) if value is not None})
    return found


def qualified_classes(node, prefix=""):
    """Yield (dotted name, ClassDef) for every class under node, nested ones named through their parents."""
    for child in ast.iter_child_nodes(node):
        named = isinstance(child, (ast.ClassDef, *FUNCTION_NODES))
        if isinstance(child, ast.ClassDef):
            yield prefix + child.name, child
        yield from qualified_classes(child, f"{prefix}{child.name}." if named else prefix)


def class_attributes(tree):
    """Return {Class.attribute: (value source, line, class name)} for the plain assignments in every class body."""
    found = {}
    for name, node in qualified_classes(tree) if tree else ():
        for child in node.body:
            if isinstance(child, (ast.Assign, ast.AnnAssign)) and child.value is not None:
                targets = child.targets if isinstance(child, ast.Assign) else [child.target]
                found.update({f"{name}.{target.id}": (ast.unparse(child.value), child.lineno, node.name) for target in targets if isinstance(target, ast.Name)})
    return found


def default_facts(tree, sources):
    """Yield a default fact for each parameter default and class attribute value that differs from the base."""
    for path, base_text in sources:
        before, after = function_nodes(path, base_text), {func.qualname: func for func in tree.functions if func.module == path}
        for name in sorted(before.keys() & after.keys()):
            yield from parameter_facts(tree, after[name], parameter_defaults(before[name]), parameter_defaults(after[name].node))
        yield from attribute_facts(tree, path, class_attributes(parse(base_text)), class_attributes(tree.modules[path]))


def parameter_facts(tree, func, old, new):
    """Yield a default fact for each parameter of func whose default differs between old and new."""
    if old == new:
        return
    heirs = tree.inheritors(func.class_name, func.node.name) if func.class_name else []
    for parameter in sorted(param for param in old.keys() | new.keys() if old.get(param) != new.get(param)):
        was, now = old.get(parameter, "no default"), new.get(parameter, "no default")
        text = f"`{func.module}:{func.node.lineno}` `{func.qualname}()` parameter `{parameter}` default `{was}` to `{now}`: {count(len(tree.reach(key(func))[0]), 'caller')}"
        yield Fact("default", text + (f", inherited by {places(heirs, 'subclass')}" if heirs else ""))


def attribute_facts(tree, path, before, after):
    """Yield a default fact for each class attribute whose value differs between before and after."""
    for name in sorted(before.keys() & after.keys()):
        (was, _line, _cls), (now, line, cls) = before[name], after[name]
        if was != now:
            heirs = tree.inheritors(cls, name.split(".")[-1])
            yield Fact("default", f"`{path}:{line}` `{name}` `{was}` to `{now}`" + (f": inherited by {places(heirs, 'subclass')}" if heirs else ""))


def api_facts(names):
    """Yield one fact each for the public names removed, re-signed and added, from surface.diff()."""
    added, removed, changed = names
    for kind, rows, verb in (("api-removed", removed, "removed"), ("api-changed", changed, "re-signed"), ("api-added", added, "added")):
        if rows:
            more = f" and {len(rows) - SHOWN} more" if len(rows) > SHOWN else ""
            yield Fact(kind, f"{count(len(rows), 'public name')} {verb}: {', '.join(f'`{row[0]}`' for row in rows[:SHOWN])}{more}")


def migration_facts(change):
    """Yield a fact for each new, edited or deleted Django migration outside tests, with its operations."""
    for status, _old, path in change.statuses:
        pure = PurePosixPath(path)
        if "migrations" not in pure.parts[:-1] or pure.suffix != ".py" or pure.name == "__init__.py" or is_test(path):
            continue
        if status != "A":
            yield Fact("migration-risky", f"`{path}` existing migration {'deleted' if status == 'D' else 'edited'}")
            continue
        operations = migration_operations(parse(change.head(path)))
        counts = Counter(name for name, _line in operations)
        kind = "migration-risky" if RISKY_OPERATIONS & counts.keys() else "migration-new"
        summary = ", ".join(f"{number} {name}" for name, number in counts.items()) or "no operations"
        yield Fact(kind, f"`{path}:{operations[0][1] if operations else 1}` new migration: {summary}")


def migration_operations(tree):
    """Return [(operation name, line)] for the calls in a migration's `operations` list."""
    for node in ast.walk(tree) if tree else ():
        if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "operations" for target in node.targets):
            calls = [item for item in getattr(node.value, "elts", ()) if isinstance(item, ast.Call)]
            return [((dotted(call.func) or "?").split(".")[-1], call.lineno) for call in calls]
    return []


def requirement_lines(values):
    """Return {normalized name: (name as written, specifier)} for requirement strings, comments and blanks left out."""
    found = {}
    for value in values:
        match = REQUIREMENT.match(value)
        if match:
            found[re.sub(r"[-_.]+", "-", match[1]).lower()] = (match[1], match[2].replace(" ", ""))
    return found


def declared(path, text):
    """Return {scope: {name: (name as written, specifier)}} from setup.cfg or pyproject.toml; scopes: install, python, extra X."""
    try:
        if path.endswith(".toml"):
            project = tomllib.loads(text).get("project", {})
            extras, python, field = project.get("optional-dependencies", {}), project.get("requires-python", ""), "requires-python"
            scopes = {INSTALL: project.get("dependencies", []), **{f"extra {name}": values for name, values in extras.items()}}
        else:
            parser = configparser.ConfigParser(interpolation=None)
            parser.read_string(text)
            extras = parser.items("options.extras_require") if parser.has_section("options.extras_require") else []
            python, field = parser.get("options", "python_requires", fallback=""), "python_requires"
            scopes = {INSTALL: parser.get("options", "install_requires", fallback=""), **{f"extra {name}": value for name, value in extras}}
            scopes = {scope: value.splitlines() for scope, value in scopes.items()}
    except (configparser.Error, tomllib.TOMLDecodeError):
        return {INSTALL: {}, "python": {}}
    return {**{scope: requirement_lines(values) for scope, values in scopes.items()}, "python": {"python": (field, python.replace(" ", ""))} if python else {}}


def floor(specifier):
    """Return the lowest version a specifier admits, as a tuple of numbers; empty when it sets none."""
    return max((tuple(int(part) for part in re.findall(r"\d+", version)) for version in FLOOR.findall(specifier)), default=())


def line_of(text, pattern):
    """Return the number of the first line of text that matches pattern once its whitespace is removed, else 1."""
    found = re.compile(pattern, re.IGNORECASE)
    return next((number for number, line in enumerate(text.splitlines(), start=1) if found.search(re.sub(r"\s", "", line))), 1)


def requirement_at(text, requirement):
    """Return the line declaring a (name as written, specifier) requirement."""
    name, specifier = map(re.escape, requirement)
    return line_of(text, rf"(?<![\w.-]){name}(=[\"']?)?{specifier}(?![\w.-])")


def dependency_facts(change):
    """Yield a fact for each extra, requirement or Python bound that setup.cfg or pyproject.toml changes."""
    for status, old, path in change.statuses:
        if PurePosixPath(path).name in PACKAGING and status != "D":
            yield from packaging_facts(path, (change.at_base([old]).get(old, ""), change.head(path)))  # pragma: no mutate


def packaging_facts(path, texts):
    """Yield the facts of one packaging file given its (base, head) texts: extras added or removed, then bounds per scope."""
    before, after = declared(path, texts[0]), declared(path, texts[1])
    for scope in sorted(before.keys() | after.keys()):
        extra = scope.removeprefix("extra ")
        if scope in before and scope in after:
            yield from bound_facts(path, texts, (before[scope], after[scope]), "" if extra == scope else f" in extra `{extra}`")
            continue
        removed = scope not in after
        listed = ", ".join(f"`{name}{spec}`" for name, spec in (before if removed else after)[scope].values())
        line = line_of(texts[0] if removed else texts[1], "^[\"']?" + re.escape(extra) + "[\"']?=")
        yield Fact("requirement-removed" if removed else "requirement-changed", f"`{path}:{line}` extra `{extra}` {'removed' if removed else 'added'}: {listed}")


def bound_facts(path, texts, scopes, where):
    """Yield a fact for each requirement a scope adds, removes or re-bounds; a raised floor is its own kind."""
    (base_text, head_text), (before, after) = texts, scopes
    for name in sorted(before.keys() | after.keys()):
        old, new = before.get(name), after.get(name)
        if old == new:
            continue
        if new is None:
            yield Fact("requirement-removed", f"`{path}:{requirement_at(base_text, old)}` `{old[0]}{old[1]}` removed{where}")
        elif old is None:
            yield Fact("requirement-changed", f"`{path}:{requirement_at(head_text, new)}` `{new[0]}{new[1]}` added{where}")
        else:
            raised = floor(new[1]) > floor(old[1])
            text = f"`{path}:{requirement_at(head_text, new)}` `{new[0]}` {'floor raised' if raised else 'bound changed'}{where}: `{old[1] or 'any'}` to `{new[1] or 'any'}`"
            yield Fact("floor-raised" if raised else "requirement-changed", text)


def template_name(path):
    """Return the name a template loader finds path under, the part after its last templates/ folder; None for other files."""
    parts = PurePosixPath(path).parts
    if "templates" not in parts[:-1] or not path.endswith(TEMPLATE_SUFFIXES):
        return None
    return "/".join(parts[len(parts) - parts[::-1].index("templates"):])


def template_edges(text):
    """Return [(target, is a variable, line)] for the extends and include tags of a template."""
    return [(match[2] or match[3], match[2] is None, number) for number, line in enumerate(text.splitlines(), start=1) for match in TEMPLATE_TAG.finditer(line)]


def literal_targets(text):
    """Return the literal extends and include targets of a template, in order."""
    return [target for target, variable, _line in template_edges(text) if not variable]


def template_graph(change, changed, base):
    """Return {template name: {(label, path, line)}} for the templates extending or including it, now and before the change."""
    graph = defaultdict(set)
    for path in (path for path in change.head_paths if template_name(path)):
        for target in template_edges(change.head(path)):
            graph[target[0]].update(set() if target[1] else {(f"`{template_name(path)}`", path, target[2])})
    for _status, old, new in changed:
        kept = set(literal_targets(change.head(new)))
        for target, variable, line in template_edges(base.get(old, "")):  # pragma: no mutate
            graph[target].update(set() if variable or target in kept else {(f"`{template_name(old)}` before this change", old, line)})
    return graph


def template_facts(change, tree):
    """Yield one fact per changed template: what extends, includes or names it; under a docs-templates glob it goes under Docs."""
    changed = [(status, old, new) for status, old, new in change.statuses if template_name(new)]
    if not changed:
        return
    base = change.at_base([old for _status, old, _new in changed])
    graph = template_graph(change, changed, base)
    for status, old, path in changed:
        reached = template_reach(graph, template_name(path))
        switches = variable_switches(literal_targets(base.get(old, "")), change.head(path), tree.strings)  # pragma: no mutate
        code = [(None, where, line) for where, line in tree.strings.get(template_name(path), ())]
        parts = template_parts(reached, switches, code)
        verb = {"A": "added", "D": "deleted", "R": f"renamed from `{old}`"}.get(status, "changed")
        text = f"`{path}` {verb}" + (f": {'; '.join(parts)}" if parts else ", nothing extends, includes or names it")
        group = "Docs" if any(fnmatch(path, glob) for glob in change.settings["docs-templates"]) else "Code"
        reach = outside_tests(reached) + outside_tests(code) + sum(outside_tests(named) for _target, _was, named in switches)
        yield Fact("template-gone" if status == "D" and parts else "template", text, reach, group)


def template_parts(reached, switches, code):
    """Return the clauses of a template fact: the variables it now extends, the templates reaching it, the code naming it."""
    parts = [f"now extends or includes the variable `{target}`" + (f" (named in {places(named, 'place')})" if named else "") + f", was `{was}`" for target, was, named in switches]
    parts += [f"extended or included by {places(reached, 'template')}"] if reached else []
    return parts + ([f"named in {places(code, 'place')}"] if code else [])


def template_reach(graph, name):
    """Return every (label, path, line) that extends or includes the template name, directly or through other templates."""
    reached, stack = set(), [name]
    while stack:
        fresh = graph.get(stack.pop(), set()) - reached
        reached |= fresh
        stack += sorted(template_name(item[1]) for item in fresh)
    return reached


def variable_switches(before, text, strings):
    """Return (variable, literal it replaced, places naming the variable) for each extends or include now naming a variable."""
    gone = [target for target in before if target not in literal_targets(text)]
    variables = [target for target, variable, _line in template_edges(text) if variable] if gone else []
    return [(target, gone[0], [(None, file, number) for file, number in strings.get(target, ())]) for target in variables]


def facts(change, names):
    """Return the code facts of a change; names is surface.diff()'s (added, removed, changed)."""
    tree = Tree({path: change.head(path) for path in reach_paths(change)})
    sources = changed_sources(change, tree)
    return [
        *reach_facts(tree, sources), *default_facts(tree, sources), *api_facts(names),
        *migration_facts(change), *dependency_facts(change), *template_facts(change, tree),
    ]
