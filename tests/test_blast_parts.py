"""Blast radius parts on small inputs: git paths, the class and caller graph, migrations, packaging, templates, docs pages
and gettext messages."""

import ast
import re
import types
from pathlib import Path

import pytest

from qa_gates import blast, blast_code, blast_docs, config, docs
from qa_gates.blast import Fact


def stub(head, base, renames=()):
    """A stand-in for blast.Change over dicts of {path: text}; statuses list renames first, then the rest by path."""
    moved = {new for _old, new in renames} | {old for old, _new in renames}
    statuses = [("R", old, new) for old, new in renames] + [
        ("A" if path not in base else "D" if path not in head else "M", path, path)
        for path in sorted(head.keys() | base.keys()) if path not in moved and head.get(path) != base.get(path)
    ]
    return types.SimpleNamespace(
        statuses=statuses, head_paths=sorted(head), base_paths=set(base), docs_source="docs", settings=dict(config.BLAST_RADIUS),
        head=lambda path: head.get(path, ""), at_base=lambda paths: {path: base[path] for path in paths if path in base},
    )


def lines(facts):
    """Render facts as "level text" strings."""
    return [f"{fact.level} {fact.text}" for fact in facts]


def test_paths_tests_modules_and_places():
    assert [blast.is_test(path) for path in ("pkg/tests/helpers.py", "pkg/test_a.py", "pkg/a_test.py", "pkg/a_tests.py", "conftest.py")] == [True] * 5
    assert [blast.is_test(path) for path in ("pkg/testing.py", "tests.py", "pkg/tests")] == [False] * 3
    assert blast.module_of("pkg/__init__.py") == "pkg" and blast.module_of("pkg/sub/mod.py") == "pkg.sub.mod"
    assert blast.count(1, "class") == "1 class" and blast.count(2, "class") == "2 classes" and blast.count(0, "page") == "0 pages"
    items = [("`d`", "tests/test_d.py", 4), ("`a`", "a.py", 9), (None, "b.py", 2), ("`c`", "c.py", 1), ("`a`", "a.py", 9)]
    assert blast.places(items, "place") == "4 places (1 in tests): `a` (`a.py:9`), `b.py:2`, `c` (`c.py:1`) and 1 more"


def test_change_reads_renames_unicode_paths_and_the_docs_source(repo):
    repo.write("docs/café.rst", "Café\n====\n")
    repo.write("old.py", "x = 1\n" * 20)
    repo.write("docs/a/b/conf.py", "")
    repo.write("docs/z/conf.py", "")
    repo.write("app/conf.py", "")
    repo.commit()
    base = repo.git("rev-parse", "HEAD").strip()
    repo.git("mv", "old.py", "new.py")
    Path(repo.root, "bad.txt").write_bytes(b"ok \xff\n")
    change = blast.Change(base, dict(config.BLAST_RADIUS))
    assert change.statuses == [("R", "old.py", "new.py")]
    assert "docs/café.rst" in change.head_paths and "docs/café.rst" in change.base_paths and "" not in change.base_paths
    assert change.docs_source == "docs/z" and change.head("bad.txt") == "ok \ufffd\n" and change.head("missing.txt") == ""
    assert blast.Change(base, {"docs-source": "site/"}).docs_source == "site"
    Path(repo.root, "docs/z/conf.py").unlink()
    repo.git("rm", "-q", "--cached", "docs/z/conf.py", "docs/a/b/conf.py")
    assert blast.Change(base, dict(config.BLAST_RADIUS)).docs_source == "docs"


def test_tree_follows_lineage_imports_and_module_callers():
    tree = blast_code.Tree({
        "m.py": "class Z:\n    pass\nclass A(Z): pass\nclass C: pass\nclass B(C): pass\nclass D(A, B): pass\nclass Y(Z): pass\nclass W(Y): pass\n",
        "n.py": "import m\n\n\nclass E(m.Z):\n    pass\n",
        "k.py": (
            "class K:\n    @classmethod\n    def make(cls):\n        return cls.build()\n\n    @staticmethod\n    def build():\n        pass\n\n\n"
            "class L:\n    def build(self):\n        pass\n"
        ),
        "pkg/sub/__init__.py": "from .a import f\nf()\n",
        "pkg/sub/a.py": "def f():\n    pass\n\n\ndef __dunder__():\n    pass\n",
        "pkg/sub/b.py": "from . import a\na.f()\n",
        "src/c.py": "import pkg.sub.a as alias\nalias.f()\nobj.__dunder__()\n",
    })
    assert tree.ancestors("D") == {"D", "A", "B", "C", "Z"}
    assert tree.related("Z") == {"Z", "A", "D", "Y", "W", "E"}
    direct, every = tree.reach(("pkg/sub/a.py", "f", 1))
    assert sorted(direct) == sorted(every) == [("`pkg.sub.b`", "pkg/sub/b.py", 1), ("`pkg.sub`", "pkg/sub/__init__.py", 1), ("`src.c`", "src/c.py", 1)]
    assert tree.reach(("pkg/sub/a.py", "__dunder__", 5)) == ([], [])
    assert tree.reach(("k.py", "K.build", 7))[0] == [("`K.make()`", "k.py", 3)]


def test_reach_paths_skip_migrations_venvs_and_the_docs_source():
    change = stub({path: "" for path in (
        "pkg/a.py", "pkg/docs/views.py", "tests/test_a.py", "docs/tools/build.py", "docs/source/conf.py",
        "pkg/migrations/0001_initial.py", ".venv/lib/x.py", "pkg/notes.txt",
    )}, {})
    change.docs_source = "docs/source"
    assert blast_code.reach_paths(change) == ["docs/tools/build.py", "pkg/a.py", "pkg/docs/views.py", "tests/test_a.py"]


def test_defaults_cover_keyword_only_new_defaults_and_nested_classes():
    func = ast.parse("def f(a, b=1, *, c, d=2):\n    pass\n").body[0]
    assert blast_code.parameter_defaults(func) == {"b": "1", "d": "2"}
    source = "class Outer:\n    class Inner:\n        x = 1\n\n\ndef f():\n    class Local:\n        y: int = 2\n        z: int\n"
    assert blast_code.class_attributes(ast.parse(source)) == {"Outer.Inner.x": ("1", 3, "Inner"), "f.Local.y": ("2", 8, "Local")}
    head = "def helper(rows, size=None):\n    return rows\n\n\ndef page():\n    return helper([])\n\n\ndef top():\n    return page()\n\n\ndef other(a):\n    pass\n"
    tree = blast_code.Tree({"a.py": head})
    facts = blast_code.default_facts(tree, [("a.py", "def helper(rows):\n    return rows\n\n\ndef other(a=1):\n    pass\n")])
    assert lines(facts) == [
        "high `a.py:1` `helper()` parameter `size` default `no default` to `None`: 1 caller",
        "high `a.py:13` `other()` parameter `a` default `1` to `no default`: 0 callers",
    ]
    assert list(blast_code.attribute_facts(tree, "a.py", {}, {"A.x": ("1", 2, "A")})) == []
    nested = blast_code.Tree({"n.py": "class Outer:\n    class Inner:\n        x = 1\n\n\nclass Sub(Outer.Inner):\n    x = 3\n\n\nclass Plain(Outer.Inner):\n    pass\n"})
    before, after = {"Outer.Inner.x": ("1", 3, "Inner"), "Lone.y": ("1", 9, "Lone")}, {"Outer.Inner.x": ("2", 3, "Inner"), "Lone.y": ("2", 9, "Lone")}
    assert lines(blast_code.attribute_facts(nested, "n.py", before, after)) == [
        "high `n.py:9` `Lone.y` `1` to `2`", "high `n.py:3` `Outer.Inner.x` `1` to `2`: inherited by 1 subclass: `Plain` (`n.py:10`)",
    ]


def test_public_names_list_three_and_count_the_rest():
    added = [(f"pkg.n{number}",) for number in range(5)]
    facts = blast_code.api_facts((added, [("pkg.a",), ("pkg.b",), ("pkg.c",)], [("pkg.sig",)]))
    assert lines(facts) == [
        "high 3 public names removed: `pkg.a`, `pkg.b`, `pkg.c`", "medium 1 public name re-signed: `pkg.sig`",
        "low 5 public names added: `pkg.n0`, `pkg.n1`, `pkg.n2` and 2 more",
    ]


def test_migrations_rate_each_risky_operation_and_skip_other_files():
    header = "from django.db import migrations\n\n\nclass Migration(migrations.Migration):\n    a, b = 1, 2\n    operations = [\n"
    risky = ["RemoveField", "DeleteModel", "RenameField", "RenameModel", "AlterField", "RunSQL", "RunPython"]
    head = {f"pkg/migrations/{number:04}_risky.py": f"{header}        migrations.{name}('x'),\n    ]\n" for number, name in enumerate(risky, start=10)}
    head |= {
        "pkg/migrations/__init__.py": "x = 1\n", "pkg/migrations/0002_add.py": f"{header}        migrations.AddField('x'),\n    ]\n",
        "pkg/migrations/0003_empty.py": f"{header}    ]\n", "pkg/migrations/0004_odd.py": f"{header}        factory()('x'),\n    ]\n",
        "tests/migrations/0001_test.py": f"{header}    ]\n", "pkg/migrations/notes.txt": "x", "pkg/migrations.py": "x = 1\n",
    }
    found = lines(blast_code.migration_facts(stub(head, {"pkg/migrations/0001_initial.py": "x = 1\n", "pkg/migrations/__init__.py": ""})))
    assert found[:4] == [
        "high `pkg/migrations/0001_initial.py` existing migration deleted", "medium `pkg/migrations/0002_add.py:7` new migration: 1 AddField",
        "medium `pkg/migrations/0003_empty.py:1` new migration: no operations", "medium `pkg/migrations/0004_odd.py:7` new migration: 1 ?",
    ]
    assert found[4:] == [f"high `pkg/migrations/{number:04}_risky.py:7` new migration: 1 {name}" for number, name in enumerate(risky, start=10)]


PYPROJECT_BASE = """[project]
dependencies = ["aaa>=1", "Django>=4.2", "requests", "x>=1"]
[project.optional-dependencies]
api = ["httpx>=0.20"]
"""
PYPROJECT_HEAD = """[project]
requires-python = ">= 3.11"
dependencies = ["aaa>=1", "django>=4.2,<5", "requests>=2", "x", "Rich_Text>=1"]
[project.optional-dependencies]
api = ["httpx>=0.20,<1"]
new = ["one", "two>=1"]
"""


def test_packaging_reads_pyproject_extras_bounds_and_skips_deleted_files():
    deleted = "[options]\ninstall_requires =\n    a\n"
    found = lines(blast_code.dependency_facts(stub({"pyproject.toml": PYPROJECT_HEAD}, {"pyproject.toml": PYPROJECT_BASE, "setup.cfg": deleted})))
    assert found == [
        "medium `pyproject.toml:5` `httpx` bound changed in extra `api`: `>=0.20` to `>=0.20,<1`",
        "medium `pyproject.toml:6` extra `new` added: `one`, `two>=1`",
        "medium `pyproject.toml:3` `django` bound changed: `>=4.2` to `>=4.2,<5`",
        "high `pyproject.toml:3` `requests` floor raised: `any` to `>=2`",
        "medium `pyproject.toml:3` `Rich_Text>=1` added",
        "medium `pyproject.toml:3` `x` bound changed: `>=1` to `any`",
        "medium `pyproject.toml:2` `requires-python>=3.11` added",
    ]
    assert blast_code.requirement_lines(["Rich_Text >= 1", "# django>=1", ""]) == {"rich-text": ("Rich_Text", ">=1")}
    cfg = "[options]\npython_requires = >= 3.11\n[options.extras_require]\nDocs =\n    sphinx\n"
    assert lines(blast_code.packaging_facts("setup.cfg", ("[options]\n", cfg))) == [
        "medium `setup.cfg:4` extra `docs` added: `sphinx`", "medium `setup.cfg:2` `python_requires>=3.11` added",
    ]
    assert lines(blast_code.packaging_facts("setup.cfg", (deleted, "[options]\n"))) == ["high `setup.cfg:3` `a` removed"]
    assert lines(blast_code.dependency_facts(stub({"setup.cfg": deleted}, {}))) == ["medium `setup.cfg:3` `a` added"]
    assert blast_code.line_of("a\nb\n", "z") == 1


def test_templates_report_added_deleted_renamed_and_unnamed_variables():
    base = {
        "app/templates/a/gone.html": "<p></p>\n", "app/templates/a/old.html": "<p></p>\n", "app/templates/a/user.html": '{% include "a/gone.html" %}\n',
        "app/templates/a/switch.html": '{% extends "a/old.html" %}\n',
    }
    head = {
        "app/templates/a/new.html": "<p></p>\n", "app/templates/a/fresh.txt": "hi\n", "app/templates/a/user.html": base["app/templates/a/user.html"],
        "app/templates/a/switch.html": "{% extends layout %}\n",
    }
    change = stub(head, base, renames=[("app/templates/a/old.html", "app/templates/a/new.html")])
    assert lines(blast_code.template_facts(change, blast_code.Tree({}))) == [
        "low `app/templates/a/new.html` renamed from `app/templates/a/old.html`, nothing extends, includes or names it",
        "low `app/templates/a/fresh.txt` added, nothing extends, includes or names it",
        "high `app/templates/a/gone.html` deleted: extended or included by 1 template: `a/user.html` (`app/templates/a/user.html:1`)",
        "low `app/templates/a/switch.html` changed: now extends or includes the variable `layout`, was `a/old.html`",
    ]
    suffixes = (".html", ".htm", ".txt", ".xml", ".jinja", ".j2")
    assert [blast_code.template_name(f"app/templates/x{suffix}") for suffix in suffixes] == [f"x{suffix}" for suffix in suffixes]
    assert blast_code.template_name("templates/a/templates/b.html") == "b.html" and blast_code.template_name("templates/x.html") == "x.html"
    assert blast_code.template_name("app/x.html") is None and blast_code.template_name("app/templates/x.py") is None


DOCS_BASE = {
    "docs/index.rst": ".. toctree::\n\n   intro\n   guide/start\n   old_md\n",
    "docs/intro.rst": ".. _keep:\n.. _drop:\n\nIntro\n=====\n",
    "docs/guide/start.md": "# Start\n\n{doc}`../intro`\n\n```{toctree}\nsub\n```\n",
    "docs/guide/sub.md": "# Sub\n",
    "docs/old_md.md": "# Old\n",
    "docs/legacy.rst": "Legacy\n======\n",
    "docs/unused.rst": "Unused\n======\n",
    "docs/api.rst": ".. automodule:: pkg\n.. autoclass:: pkg.mod.Thing\n.. include:: stable.txt\n",
    "docs/user.rst": ".. include:: gone.txt\n.. include:: old_md.md\n.. include:: legacy.rst\n",
    "docs/stable.txt": "same\n", "docs/gone.txt": "bye\n", "docs/snippet.txt": "one\n", "docs/extra.py": "x = 1\n",
    "src/pkg/__init__.py": "", "src/pkg/mod.py": "x = 1\n",
}
DOCS_HEAD = {
    **{path: DOCS_BASE[path] for path in ("docs/guide/sub.md", "docs/stable.txt", "docs/user.rst", "docs/extra.py")},
    "docs/index.rst": ".. toctree::\n\n   intro\n   guide/start\n   self\n   https://example.org\n   renamed.md\n   listed.rst\n   missing\n",
    "docs/intro.rst": ".. _keep:\n\nIntro\n=====\n",
    "docs/guide/start.md": "# Start\n\n{doc}`../intro`\n\n```{toctree}\nsub\nmore\n```\n\n```{include} /snippet.txt\n```\n",
    "docs/renamed.md": "# Old\n",
    "docs/listed.rst": "Listed\n======\n",
    "docs/orphan.rst": "Orphan\n======\n",
    "docs/api.rst": DOCS_BASE["docs/api.rst"] + ".. literalinclude:: extra.py\n.. include:: new.txt\n",
    "docs/snippet.txt": "two\n", "docs/new.txt": "new\n",
    "src/pkg/__init__.py": "x = 1\n", "src/pkg/mod.py": "x = 2\n",
}


def test_docs_pages_labels_toctrees_and_includes():
    change = stub(DOCS_HEAD, DOCS_BASE, renames=[("docs/old_md.md", "docs/renamed.md")])
    assert lines(blast_docs.facts(change)) == [
        "high `docs/old_md.md` page renamed to `docs/renamed.md`, still pointed at by 1 place: `docs/user.rst:2`",
        "high `docs/legacy.rst` page deleted, still pointed at by 1 place: `docs/user.rst:3`",
        "low `docs/listed.rst` page added",
        "low `docs/orphan.rst` page added, listed in no toctree",
        "high `docs/unused.rst` page deleted",
        "medium `docs/intro.rst:2` label `drop` removed, no page refers to it",
        "low `docs/guide/start.md:7` toctree added `more` (no such page)",
        "medium `docs/index.rst:7` toctree removed `old_md`, added `renamed`, `listed`, `missing` (no such page)",
        "high `docs/gone.txt` deleted, feeds 1 page: `include` (`docs/user.rst:1`)",
        "high `docs/legacy.rst` deleted, feeds 1 page: `include` (`docs/user.rst:3`)",
        "medium `docs/new.txt` added, feeds 1 page: `include` (`docs/api.rst:5`)",
        "medium `docs/snippet.txt` changed, feeds 1 page: `include` (`docs/guide/start.md:10`)",
        "medium `src/pkg/__init__.py` changed, feeds 1 page: `automodule` (`docs/api.rst:1`)",
        "medium `src/pkg/mod.py` changed, feeds 1 page: `autoclass` (`docs/api.rst:2`)",
        "low `docs/api.rst:4` now includes `docs/extra.py` (`literalinclude`)",
    ]
    edge = stub({"docs/plan.md": "# Plan\n", "archive/x.rst": "X\n=\n"}, {"drafts/plan.md": "# Plan\n", "docs/x.rst": "X\n=\n"},
                renames=[("drafts/plan.md", "docs/plan.md"), ("docs/x.rst", "archive/x.rst")])
    assert lines(blast_docs.facts(edge)) == ["low `docs/plan.md` page added, listed in no toctree", "high `docs/x.rst` page deleted"]
    names = ["automodule", "autoclass", "autofunction", "automethod", "autoattribute", "autoexception", "autodata"]
    page = blast_docs.parse_page("docs/api.rst", "".join(f".. {name}:: pkg.mod.x\n" for name in names), "docs", {"pkg.mod": "src/pkg/mod.py"})
    assert page.includes == [("src/pkg/mod.py", number, name) for number, name in enumerate(names, start=1)]
    index = stub({"docs/index.rst": "Home\n====\n", "docs/conf.py": "x = 2\n"}, {"docs/conf.py": "x = 1\n"})
    assert lines(blast_docs.facts(index)) == ["low `docs/index.rst` page added", "medium `docs/conf.py` changed: the Sphinx build of all 1 pages"]


def test_messages_from_every_gettext_call_and_template_tag():
    names = ["_", "gettext", "gettext_lazy", "gettext_noop", "ugettext", "ugettext_lazy", "ngettext", "ngettext_lazy", "ungettext"]
    contexts = ["pgettext", "pgettext_lazy", "npgettext", "npgettext_lazy"]
    source = "".join(f"translation.{name}('{name}', 'other')\n" for name in names) + "".join(f"{name}('ctx', '{name}', 'many', 2)\n" for name in contexts)
    source += "_()\n_(name)\npgettext('ctx')\npgettext(ctx, 'x')\nfactory()('y')\n"
    assert blast_docs.python_messages(source) == {
        **{("", name): number for number, name in enumerate(names, start=1)},
        **{("ctx", name): number for number, name in enumerate(contexts, start=len(names) + 1)},
    }
    template = "\n{% trans 'A' %}\n{% blocktrans context 'menu' %}Open {{ x }}{% endblocktrans %}\n"
    assert blast_docs.template_messages(template) == {("", "A"): 2, ("menu", "Open %(x)s"): 3}
    assert blast_docs.unescape(r"a\nb\tc\"d\\e") == 'a\nb\tc"d\\e'
    po = '#, fuzzy\nmsgid "Fz"\nmsgstr "x"\n\n#, python-format\nmsgid "Py %s"\nmsgstr "y"\n'
    assert blast_docs.translated(po) == {("", "Py %s")}
    assert blast_docs.language("ar/LC_MESSAGES/x.po") == "ar" and blast_docs.language("po/de.po") == "de"


def test_translations_lost_show_three_shortened_messages():
    long = "A message that runs well past the forty character cut"
    texts = [long, "Second", "Before\\nline", "Fourth", "Moved"]
    source = "".join(f"_('{text}')\n" for text in texts)
    po = "".join(f'msgid "{text}"\nmsgstr "x"\n\n' for text in texts)
    de = "".join(f'msgid "{text}"\nmsgstr "x"\n\n' for text in texts[:3])
    files = {"other.py": "_('Moved')\n", "locale/ar/LC_MESSAGES/django.po": po, "locale/de/LC_MESSAGES/django.po": de}
    change = stub({**files, "app.py": ""}, {**files, "app.py": source})
    change.settings["locale"] = ("locale/*",)
    assert lines(blast_docs.translation_facts(change)) == [
        'high `locale/ar/LC_MESSAGES/django.po` ar: 4 translated messages gone from the source: "A message that runs well past the forty " (`app.py:1`), '
        '"Before line" (`app.py:3`), "Fourth" (`app.py:4`) and 1 more',
        'high `locale/de/LC_MESSAGES/django.po` de: 3 translated messages gone from the source: "A message that runs well past the forty " (`app.py:1`), '
        '"Before line" (`app.py:3`), "Second" (`app.py:2`)',
    ]
    po_stray = '"stray"\nmsgid "S"\nmsgstr ""\n"Tawil"\n'
    assert blast_docs.translated(po_stray) == {("", "S")}


def test_blast_radius_settings_errors_name_the_key():
    with pytest.raises(ValueError, match=r"^blast-radius\.docs-source must be a path, found 1$"):
        config.blast_radius({"docs-source": 1})
    with pytest.raises(ValueError, match=r"^blast-radius\.locale must be a list of globs, found 'x'$"):
        config.blast_radius({"locale": "x"})
    assert config.blast_radius({"locale": ["a/*.po"]})["locale"] == ("a/*.po",) and config.Settings().blast_radius == config.BLAST_RADIUS


def test_report_help_names_the_blast_radius(repo, monkeypatch):
    monkeypatch.setenv("COLUMNS", "200")
    _code, out = repo.run("--help")
    assert re.search(r"^ +report +blast radius, coverage, mutation testing and public API of a change, as one markdown comment$", out, re.M)
    _code, out = repo.run("report", "--help")
    assert re.search(r"^ +--no-blast-radius +leave out the advisory blast radius$", out, re.M)


def test_headings_read_atx_and_overlined_titles():
    assert list(docs.headings(["====", "Title", "====", "", "##  Sub", "#", "Text"], ".rst")) == [(2, "Title"), (5, "Sub"), (6, "")]
