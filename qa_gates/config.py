"""Project settings: `[tool.qa-gates]` in pyproject.toml or the top level of .qa-gates.toml, one of the two."""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

PYPROJECT, STANDALONE = "pyproject.toml", ".qa-gates.toml"
HOUSE_RULES = {"QA401": True, "QA402": False, "QA403": True, "QA801": False}  # code: on by default
LIMITS = {"max-comment-lines": 2, "max-docstring-sentences": 3}
BUILTIN_STEPS = ("gates", "interaction", "simplify", "mutants", "proof", "pr-text")
# Paths the report's blast radius reads; "" for docs-source finds the conf.py under docs/. Globs match across "/".
BLAST_RADIUS = {"docs-source": "", "docs-templates": ("*docs/templates/*",), "locale": ("*locale/*/LC_MESSAGES/*.po",)}
TOP_KEYS = {"enable", "disable", *LIMITS, "checklist", "blast-radius", "shots"}
CHECKLIST_KEYS = {"skip", "step"}
STEP_KEYS = {"name", "run", "instruction", "after", "required"}
SHOTS_KEYS, LOGIN_KEYS, PAGE_KEYS = {"prepare", "serve", "widths", "languages", "login", "pages"}, {"page", "fields"}, {"path", "links", "name", "click", "login"}


@dataclass(frozen=True)
class Step:
    """One checklist step: a built-in, a shell command (pass on exit code 0) or an instruction the agent follows."""

    name: str
    run: str = ""
    instruction: str = ""
    required: bool = True
    skipped: bool = False

    @property
    def kind(self):
        """`builtin`, `command` or `instruction`."""
        return "command" if self.run else "instruction" if self.instruction else "builtin"


@dataclass(frozen=True)
class Page:
    """One entry of the shots list: a path to photograph, or with `links` every link on that start page."""

    path: str
    name: str = ""
    click: tuple = ()
    login: bool = True
    links: bool = False


@dataclass(frozen=True)
class Shots:
    """The `shots` table: how to prepare and start the project, and which screens to photograph."""

    serve: str
    pages: tuple
    prepare: tuple = ()
    widths: tuple = (1440, 390)
    languages: tuple = ()
    login: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Settings:
    """The resolved settings: which house rules are on, their limits, and the ordered checklist."""

    rules: dict = field(default_factory=lambda: dict(HOUSE_RULES))
    limits: dict = field(default_factory=lambda: dict(LIMITS))
    steps: tuple = tuple(Step(name) for name in BUILTIN_STEPS)
    source: str = ""
    blast_radius: dict = field(default_factory=lambda: dict(BLAST_RADIUS))
    shots: Shots | None = None

    def enabled(self, code):
        """True unless `code` is a house rule switched off; the objective rules are always on."""
        return self.rules.get(code, True)


def load(root="."):
    """Read the settings under root; a malformed table stops the hook with its file and key."""
    pyproject, standalone = Path(root, PYPROJECT), Path(root, STANDALONE)
    table = tomllib.loads(pyproject.read_text(encoding="utf-8")).get("tool", {}).get("qa-gates") if pyproject.exists() else None
    if table is not None and standalone.exists():
        raise SystemExit(f"qa-gates settings: both {PYPROJECT} [tool.qa-gates] and {STANDALONE} exist, keep one")
    source = PYPROJECT if table is not None else STANDALONE
    if table is None:
        table = tomllib.loads(standalone.read_text(encoding="utf-8")) if standalone.exists() else {}
    try:
        return parse(table, source)
    except ValueError as error:
        raise SystemExit(f"{source}: {error}") from None


def parse(table, source=""):
    """Return Settings from the qa-gates table; raise ValueError naming the first bad key."""
    unknown(table, TOP_KEYS, "")
    enable, disable = set(table.get("enable", [])), set(table.get("disable", []))
    for code in sorted((enable | disable) - set(HOUSE_RULES)):
        raise ValueError(f"{code} is not a configurable rule, choose from {sorted(HOUSE_RULES)}")
    if enable & disable:
        raise ValueError(f"{sorted(enable & disable)} both enabled and disabled")
    rules = {code: (code in enable) or (default and code not in disable) for code, default in HOUSE_RULES.items()}
    limits = {name: table.get(name, default) for name, default in LIMITS.items()}
    for name, value in limits.items():
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ValueError(f"{name} must be a whole number of at least 1, found {value!r}")
    found = shots(table["shots"]) if "shots" in table else None
    return Settings(rules, limits, checklist(table.get("checklist", {})), source, blast_radius(table.get("blast-radius", {})), found)


def strings(value, where):
    """Return value as a tuple of strings; raise ValueError naming where when it is not a list of strings."""
    if not isinstance(value, (list, tuple)) or not all(isinstance(item, str) and item for item in value):
        raise ValueError(f"{where} must be a list of strings, found {value!r}")
    return tuple(value)


def shots(table):
    """Return Shots from the shots table: serve holds {port}, widths are whole numbers, login names its variables."""
    unknown(table, SHOTS_KEYS, "shots.")
    serve = table.get("serve")
    if not isinstance(serve, str) or "{port}" not in serve:
        raise ValueError(f"shots.serve must be a shell command holding {{port}}, found {serve!r}")
    widths = table.get("widths", [1440, 390])
    if not widths or not all(isinstance(width, int) and not isinstance(width, bool) and width >= 200 for width in widths):
        raise ValueError(f"shots.widths must be whole numbers of at least 200, found {widths!r}")
    login = login_table(table.get("login", {}))
    entries = table.get("pages") or []
    if not isinstance(entries, list) or not entries:
        raise ValueError("shots.pages must list at least one page")
    pages = tuple(page(entry, number) for number, entry in enumerate(entries, start=1))
    names = [entry.name for entry in pages if not entry.links]
    for name in sorted({name for name in names if names.count(name) > 1}):
        raise ValueError(f"shots.pages: name {name!r} is used twice, give each entry its own name")
    prepare = strings(table.get("prepare", []), "shots.prepare")
    return Shots(serve, pages, prepare, tuple(widths), strings(table.get("languages", []), "shots.languages"), login)


def login_table(login):
    """Return the login table: page is a path, fields map each form field to the NAME of an environment variable."""
    unknown(login, LOGIN_KEYS, "shots.login.")
    if login and not (isinstance(login.get("page"), str) and login["page"].startswith("/") and login.get("fields")):
        raise ValueError("shots.login needs page (a path) and fields (field name = environment variable name)")
    for name, variable in login.get("fields", {}).items():
        if not isinstance(variable, str) or not variable:
            raise ValueError(f"shots.login.fields.{name} must name an environment variable, found {variable!r}")
    return dict(login)


def page(entry, number):
    """Return the Page of one pages entry: a path string, or a table with path (or links) and its options."""
    entry = {"path": entry} if isinstance(entry, str) else entry
    where = f"shots.pages {number}"
    if not isinstance(entry, dict):
        raise ValueError(f"{where} must be a path or a table, found {entry!r}")
    unknown(entry, PAGE_KEYS, f"{where}: ")
    if ("path" in entry) == ("links" in entry):
        raise ValueError(f"{where}: give exactly one of path or links")
    path = entry.get("path", entry.get("links"))
    if not isinstance(path, str) or not path.startswith("/"):
        raise ValueError(f"{where}: {path!r} must be a path starting with /")
    if "links" in entry and ("click" in entry or "name" in entry):
        raise ValueError(f"{where}: links takes no click or name")
    click = strings(entry.get("click", []), f"{where}: click")
    return Page(path, str(entry.get("name") or path), click, bool(entry.get("login", True)), "links" in entry)


def blast_radius(table):
    """Return the blast-radius paths: docs-source a string, docs-templates and locale lists of globs."""
    unknown(table, set(BLAST_RADIUS), "blast-radius.")
    found = {**BLAST_RADIUS, **table}
    if not isinstance(found["docs-source"], str):
        raise ValueError(f"blast-radius.docs-source must be a path, found {found['docs-source']!r}")
    for key in ("docs-templates", "locale"):
        if not isinstance(found[key], (list, tuple)) or not all(isinstance(glob, str) for glob in found[key]):
            raise ValueError(f"blast-radius.{key} must be a list of globs, found {found[key]!r}")
        found[key] = tuple(found[key])
    return found


def checklist(table):
    """Return the ordered steps: built-ins (skipped ones kept, marked), custom steps placed after their `after` step."""
    unknown(table, CHECKLIST_KEYS, "checklist.")
    skip = set(table.get("skip", []))
    for name in sorted(skip - set(BUILTIN_STEPS)):
        raise ValueError(f"checklist.skip: {name} is not a built-in step, choose from {list(BUILTIN_STEPS)}")
    steps = [Step(name, skipped=name in skip) for name in BUILTIN_STEPS]
    for number, entry in enumerate(table.get("step", []), start=1):
        step, after = custom_step(entry, number, {step.name for step in steps})
        position = next((index for index, placed in enumerate(steps) if placed.name == after), None)
        if after and position is None:
            raise ValueError(f"checklist.step {number}: after = {after!r} names no earlier step")
        steps.insert(len(steps) if position is None else position + 1, step)
    return tuple(steps)


def custom_step(entry, number, taken):
    """Validate one [[checklist.step]] table and return (Step, the name it comes after)."""
    where = f"checklist.step {number}"
    unknown(entry, STEP_KEYS, f"{where}: ")
    name = str(entry.get("name", "")).strip()
    if not name or name in taken:
        raise ValueError(f"{where}: name {name!r} is empty or already used")
    if bool(entry.get("run")) == bool(entry.get("instruction")):
        raise ValueError(f"{where}: give exactly one of run or instruction")
    step = Step(name, entry.get("run", ""), entry.get("instruction", ""), bool(entry.get("required", True)))
    return step, entry.get("after", "")


def unknown(table, allowed, prefix):
    """Raise ValueError on the first key of table outside allowed."""
    for key in sorted(set(table) - allowed):
        raise ValueError(f"unknown key {prefix}{key}")
