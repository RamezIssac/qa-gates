"""Blast radius: every fact kind on one fixture repository, the rating rule, and the parsers behind the docs facts."""

import re
from pathlib import Path

from qa_gates import blast, blast_code, blast_docs, config
from qa_gates.blast import Fact

BASE = {
    "pkg/__init__.py": "",
    "pkg/core.py": (
        "from django.utils.translation import gettext as _\n\n\n"
        "def helper(rows):\n    return rows\n\n\n"
        "def label():\n    return _('Hello')\n\n\n"
        "class Base:\n    limit = 5\n\n    def run(self, rows, size=1):\n        return helper(rows)\n\n\n"
        "class Child(Base):\n    pass\n\n\n"
        "class Own(Base):\n    limit = 7\n\n    def extra(self):\n        return 1\n\n\n"
        "class BaseView:\n    pass\n\n\ndef make():\n    return Base.run(Base(), [])\n"
    ),
    "pkg/broken.py": "def oops(:\n",
    "pkg/views.py": (
        "from pkg.core import helper\n\n\n"
        "def page(request):\n    return helper([request])\n\n\n"
        "def top(request):\n    return page(request)\n\n\n"
        "CONTEXT = {'guide_base': 'guide/base.html', 'page': 'app/page.html'}\n"
    ),
    "pkg/urls.py": "from pkg import views\n\nroutes = [views.top]\n",
    "pkg/migrations/__init__.py": "",
    "pkg/migrations/0001_initial.py": "from django.db import migrations\n\n\nclass Migration(migrations.Migration):\n    operations = []\n",
    "pkg/templates/app/base.html": "<html>{% block body %}{% endblock %}</html>\n",
    "pkg/templates/app/page.html": '{% extends "app/base.html" %}\n{% block body %}{% include "app/row.html" %}{% endblock %}\n',
    "pkg/templates/app/row.html": "<tr></tr>\n",
    "pkg/templates/app/list.html": '{% extends "app/base.html" %}\n',
    "pkg/templates/app/detail.html": '{% extends "app/list.html" %}\n',
    "pkg/docs/templates/guide/base.html": "<main>{% block content %}{% endblock %}</main>\n",
    "pkg/docs/templates/guide/index.html": '{% extends "guide/base.html" %}\n',
    "pkg/locale/ar/LC_MESSAGES/django.po": (
        'msgid ""\nmsgstr ""\n"Language: ar\\n"\n\n'
        'msgid "Hello"\nmsgstr "Marhaba"\n\n'
        '#, fuzzy\nmsgid "Draft"\nmsgstr "Musawwada"\n'
    ),
    "tests/test_core.py": "from pkg.core import Base\n\n\nclass Mine(Base):\n    pass\n\n\ndef test_run():\n    assert Mine().run([1])\n",
    "setup.cfg": (
        "[metadata]\nname = pkg\ndescription = A Django package\n\n[options]\npython_requires = >=3.10\ninstall_requires =\n"
        "    django>=3.2\n    # a comment line\n    requests\n\n[options.extras_require]\nold =\n    flask\napi =\n    httpx>=0.20\n"
    ),
    "docs/source/conf.py": "project = 'pkg'\n",
    "docs/source/index.rst": "Pkg\n===\n\n.. toctree::\n   :maxdepth: 2\n\n   intro\n   old\n   settings\n",
    "docs/source/intro.rst": ".. _intro:\n\nIntro\n=====\n\nSee :doc:`old`.\n\n.. literalinclude:: ../../pkg/views.py\n",
    "docs/source/old.rst": "Old\n===\n",
    "docs/source/settings.rst": "Settings\n========\n\nTheme settings\n--------------\n\nPick a theme. See :ref:`intro`.\n",
}

HEAD = {
    "pkg/core.py": (
        "from django.utils.translation import gettext as _\n\n\n"
        "def helper(rows):\n    return list(rows)\n\n\n"
        "def label():\n    return _('Hello there')\n\n\n"
        "class Base:\n    limit = 10\n\n    def run(self, rows, size=2):\n        return helper(rows)\n\n    def extra(self):\n        return 2\n\n\n"
        "class Child(Base):\n    def go(self):\n        return self.extra()\n\n\n"
        "class Own(Base):\n    limit = 7\n\n    def extra(self):\n        return 1\n\n\n"
        "class BaseView:\n    pass\n\n\ndef make():\n    return Base.run(Base(), [])\n"
    ),
    "pkg/migrations/0001_initial.py": BASE["pkg/migrations/0001_initial.py"] + "# squashed\n",
    "pkg/migrations/0002_drop.py": (
        "from django.db import migrations\n\n\nclass Migration(migrations.Migration):\n"
        "    operations = [\n        migrations.RemoveField('item', 'old'),\n        migrations.AddField('item', 'new', None),\n    ]\n"
    ),
    "pkg/templates/app/base.html": "<html><body>{% block body %}{% endblock %}</body></html>\n",
    "pkg/templates/app/page.html": BASE["pkg/templates/app/page.html"] + "<footer></footer>\n",
    "pkg/docs/templates/guide/base.html": "<main id='guide'>{% block content %}{% endblock %}</main>\n",
    "pkg/docs/templates/guide/index.html": "{% extends guide_base %}\n",
    "setup.cfg": (
        "[metadata]\nname = pkg\ndescription = A Django package\n\n[options]\npython_requires = >=3.11\ninstall_requires =\n"
        "    django>=4.2\n    # a comment line\n    rich\n\n[options.extras_require]\napi =\n    httpx>=0.20\ntheme =\n    jazzy>=1.0\n"
    ),
    "docs/source/conf.py": "project = 'pkg'\nextensions = ['myst_parser']\n",
    "docs/source/index.rst": "Pkg\n===\n\n.. toctree::\n   :maxdepth: 2\n\n   intro\n   settings\n   theming\n",
    "docs/source/intro.rst": "Intro\n=====\n\nSee :doc:`old`.\n\n.. literalinclude:: ../../pkg/views.py\n",
    "docs/source/settings.rst": "Settings\n========\n\nSee :ref:`intro`.\n",
    "docs/source/theming.rst": "Theming\n=======\n\nTheme settings\n--------------\n\nPick a theme.\n",
}


def change_facts(repo):
    """Commit BASE, write HEAD over it with old.rst and requests gone, and return the code and docs facts as text."""
    for path, text in BASE.items():
        repo.write(path, text)
    repo.commit()
    for path, text in HEAD.items():
        repo.write(path, text)
    Path(repo.root, "docs/source/old.rst").unlink()
    Path(repo.root, "pkg/views.py").write_text(BASE["pkg/views.py"] + "\n\ndef extra_view(request):\n    return top(request)\n", encoding="utf-8")
    repo.git("add", "-A")
    change = blast.Change(repo.git("rev-parse", "HEAD").strip(), config.load().blast_radius)
    names = ([("pkg.core.Base.extra", "method", "")], [], [])
    return blast_code.facts(change, names), blast_docs.facts(change)


CODE = [
    "medium `pkg/core.py:4` `helper()` changed: called by 2 functions: `Base.run()` (`pkg/core.py:15`), `page()` (`pkg/views.py:4`); 7 with callers of callers",
    "medium `pkg/core.py:15` `Base.run()` changed: inherited by 3 subclasses (1 in tests): `Child` (`pkg/core.py:22`), `Own` (`pkg/core.py:27`), `Mine` (`tests/test_core.py:4`); called by 2 functions (1 in tests): `make()` (`pkg/core.py:38`), `test_run()` (`tests/test_core.py:8`)",
    "medium `pkg/core.py:18` `Base.extra()` added: inherited by 2 subclasses (1 in tests): `Child` (`pkg/core.py:22`), `Mine` (`tests/test_core.py:4`); called by 1 function: `Child.go()` (`pkg/core.py:23`)",
    "high `pkg/core.py:15` `Base.run()` parameter `size` default `1` to `2`: 2 callers, inherited by 3 subclasses (1 in tests): `Child` (`pkg/core.py:22`), `Own` (`pkg/core.py:27`), `Mine` (`tests/test_core.py:4`)",
    "high `pkg/core.py:13` `Base.limit` `5` to `10`: inherited by 2 subclasses (1 in tests): `Child` (`pkg/core.py:22`), `Mine` (`tests/test_core.py:4`)",
    "low 1 public name added: `pkg.core.Base.extra`",
    "high `pkg/migrations/0001_initial.py` existing migration edited",
    "high `pkg/migrations/0002_drop.py:6` new migration: 1 RemoveField, 1 AddField",
    "high `setup.cfg:13` extra `old` removed: `flask`",
    "medium `setup.cfg:15` extra `theme` added: `jazzy>=1.0`",
    "high `setup.cfg:8` `django` floor raised: `>=3.2` to `>=4.2`",
    "high `setup.cfg:10` `requests` removed",
    "medium `setup.cfg:10` `rich` added",
    "high `setup.cfg:6` `python_requires` floor raised: `>=3.10` to `>=3.11`",
    "medium `pkg/docs/templates/guide/base.html` changed: extended or included by 1 template: `guide/index.html` before this change (`pkg/docs/templates/guide/index.html:1`); named in 1 place: `pkg/views.py:12`",
    "medium `pkg/docs/templates/guide/index.html` changed: now extends or includes the variable `guide_base` (named in 1 place: `pkg/views.py:12`), was `guide/base.html`",
    "medium `pkg/templates/app/base.html` changed: extended or included by 3 templates: `app/detail.html` (`pkg/templates/app/detail.html:1`), `app/list.html` (`pkg/templates/app/list.html:1`), `app/page.html` (`pkg/templates/app/page.html:1`)",
    "medium `pkg/templates/app/page.html` changed: named in 1 place: `pkg/views.py:12`",
]

DOCS = [
    "high `docs/source/old.rst` page deleted, still pointed at by 1 place: `docs/source/intro.rst:4`",
    "low `docs/source/theming.rst` page added",
    "high `docs/source/intro.rst:1` label `intro` removed, still referenced by 1 place: `docs/source/settings.rst:4`",
    "medium `docs/source/index.rst:9` toctree removed `old`, added `theming`",
    'medium `docs/source/settings.rst:4` section "Theme settings" moved to `docs/source/theming.rst:4`',
    "medium `pkg/views.py` changed, feeds 1 page: `literalinclude` (`docs/source/intro.rst:6`)",
    "medium `docs/source/conf.py` changed: the Sphinx build of all 4 pages",
    'high `pkg/locale/ar/LC_MESSAGES/django.po` ar: 1 translated message gone from the source: "Hello" (`pkg/core.py:9`)',
]


def test_code_and_docs_facts_name_the_change_and_what_it_reaches(repo):
    code, docs = change_facts(repo)
    assert [f"{fact.level} {fact.text}" for fact in code] == CODE
    assert [f"{fact.level} {fact.text}" for fact in docs] == DOCS


def test_docs_templates_go_under_docs(repo):
    code, _docs = change_facts(repo)
    groups = {fact.text.split("`")[1]: fact.group for fact in code if fact.kind == "template"}
    assert groups == {
        "pkg/docs/templates/guide/base.html": "Docs", "pkg/docs/templates/guide/index.html": "Docs",
        "pkg/templates/app/base.html": "Code", "pkg/templates/app/page.html": "Code",
    }


LEVEL_GROUPS = {
    10: (
        "high", "default value changed (1), public name removed (1), migration that edits history or alters data (1), dependency floor raised (1), "
        "requirement or extra removed (1), deleted template still referenced (1), changed code with callers or subclasses (1), "
        "docs page deleted or renamed (1), label removed while pages refer to it (1), deleted file a page still includes (1), translated message gone from the source (1)",
        ["default", "api-removed", "migration-risky", "floor-raised", "requirement-removed", "template-gone", "reach"],
        ["page-gone", "label-dangling", "include-gone", "translation-lost"],
    ),
    1: (
        "medium", "changed code with callers or subclasses (1), changed template (1), public name re-signed (1), new migration (1), "
        "requirement or extra added or re-bounded (1), label removed (1), toctree entry removed (1), section moved to another page (1), "
        "changed file a page includes (1), Sphinx configuration changed (1)",
        ["reach", "template", "api-changed", "migration-new", "requirement-changed"],
        ["label-removed", "toctree-removed", "section-moved", "include-source", "docs-config"],
    ),
    0: (
        "low", "changed code with callers or subclasses (1), changed template (1), public name added (1), docs page added (1), toctree entry added (1), "
        "new include of an unchanged file (1)",
        ["reach", "template", "api-added"],
        ["page-added", "toctree-added", "include-added"],
    ),
}


def test_rating_takes_the_highest_level_and_names_its_grounds():
    for reach, (level, grounds, code, docs) in LEVEL_GROUPS.items():
        lines = blast.render([Fact(kind, kind, reach=reach) for kind in [*code, *docs]])
        assert lines[:6] == [
            "### Blast radius", "", f"**{level.capitalize()}**, set by the facts rated {level} below: {grounds}.", "",
            "Advisory: [the rule](https://github.com/RamezIssac/qa-gates/blob/main/docs/configuration.md#blast-radius) rates each fact and the section takes the highest.", "",
        ]
        assert lines[6:] == ["**Code**", "", *(f"- **{level}** {kind}" for kind in code), "", "**Docs**", "", *(f"- **{level}** {kind}" for kind in docs)]
    lines = blast.render([Fact("page-added", "`b.rst` added"), Fact("floor-raised", "`setup.cfg:3` django"), Fact("template", "t", group="Docs")])
    assert lines[2] == "**High**, set by the facts rated high below: dependency floor raised (1)."
    assert lines[6:] == ["**Code**", "", "- **high** `setup.cfg:3` django", "", "**Docs**", "", "- **low** t", "- **low** `b.rst` added"]
    assert [Fact("reach", "", reach=count).level for count in (0, 1, 9, 10)] == ["low", "medium", "medium", "high"] and Fact("reach", "").level == "low"
    assert blast.render([]) == ["### Blast radius", "", "**Low.** The change reaches nothing else in the repository."]


def test_a_changed_template_rates_at_most_medium():
    assert [Fact("template", "", reach=count).level for count in (0, 1, 9, 10, 25)] == ["low", "medium", "medium", "medium", "medium"]
    assert Fact("template-gone", "", reach=0).level == "high"


def test_report_puts_the_blast_radius_first_and_survives_its_errors(repo, monkeypatch):
    for path, text in BASE.items():
        repo.write(path, text)
    repo.commit()
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("setup.cfg", HEAD["setup.cfg"])
    repo.commit()
    code, _out = repo.run("report", "--base", "main", "--no-coverage", "--no-mutation", "--output", "r.md")
    lines = Path(repo.root, "r.md").read_text(encoding="utf-8").split("\n")[:-2]  # without the commit footer
    assert code == 0 and lines[1:3] == ["## qa-gates report", ""] and re.fullmatch(r"Base `[0-9a-f]{12}`, tests: `.+`\.", lines[3])
    assert lines[4:7] == ["", "### Blast radius", ""] and lines[-2:] == ["- **medium** `setup.cfg:10` `rich` added", ""]
    repo.write("pyproject.toml", "[tool.qa-gates.blast-radius]\nlocale = 'x'\n")
    code, _out = repo.run("report", "--base", "main", "--no-coverage", "--no-mutation", "--output", "r.md")
    lines = Path(repo.root, "r.md").read_text(encoding="utf-8").split("\n")[:-2]
    assert code == 0 and lines[5:] == ["### Blast radius", "", "Not computed, the error is in the job log.", ""]
    Path(repo.root, "pyproject.toml").unlink()
    with monkeypatch.context() as patched:
        patched.setattr("qa_gates.surface.diff", lambda base, roots: 1 / 0)
        code, _out = repo.run("report", "--base", "main", "--no-coverage", "--no-mutation", "--output", "r.md")
    lines = Path(repo.root, "r.md").read_text(encoding="utf-8").split("\n")[:-2]
    assert code == 0 and lines[5:] == ["### Blast radius", "", "Not computed, the error is in the job log.", ""]
    repo.run("report", "--base", "main", "--no-coverage", "--no-mutation", "--no-blast-radius", "--public", "--output", "r.md")
    lines = Path(repo.root, "r.md").read_text(encoding="utf-8").split("\n")
    assert "### Blast radius" not in lines and lines[4:7] == ["", "### Public API", ""] and lines[-2] == "---"


def test_po_entries_skip_fuzzy_obsolete_and_untranslated_and_join_continuations():
    po = (
        'msgid ""\nmsgstr "Language: ar"\n\nmsgctxt "menu"\nmsgid "Open"\nmsgstr "Iftah"\n\n'
        'msgid ""\n"Long "\n"line"\nmsgstr "Tawil"\n\nmsgid "Empty"\nmsgstr ""\n\n#~ msgid "Gone"\n#~ msgstr "Raah"\n'
    )
    assert blast_docs.translated(po) == {("menu", "Open"), ("", "Long line")}
    assert blast_docs.language("app/locale/pt_BR/LC_MESSAGES/django.po") == "pt_BR"


def test_template_and_python_messages():
    template = '{% trans "Save" %} {% translate \'Close\' context "door" %}\n{% blocktrans trimmed %}\n  Hi {{ user.name }},\n  welcome\n{% endblocktrans %}'
    assert blast_docs.template_messages(template) == {("", "Save"): 1, ("door", "Close"): 1, ("", "Hi %(user.name)s, welcome"): 2}
    source = "from django.utils.translation import gettext_lazy as _, pgettext\n_('One')\npgettext('month', 'May')\n_(name)\n"
    assert blast_docs.python_messages(source) == {("", "One"): 2, ("month", "May"): 3}


def test_page_parsing_reads_labels_roles_toctrees_and_includes():
    rst = ".. _top:\n\nTitle\n=====\n\n:ref:`see <other>` :doc:`/guide/start`\n\n.. toctree::\n   :hidden:\n\n   First <one>\n   https://example.com\n\n.. include:: ../README.rst\n.. automodule:: pkg.core\n"
    page = blast_docs.parse_page("docs/source/sub/page.rst", rst, "docs/source", {"pkg.core": "pkg/core.py"})
    assert page.labels == {"top": 1} and page.refs == [("other", 6)] and page.docs == [("docs/source/guide/start", 6)]
    assert page.toctree == [("docs/source/sub/one", 11)] and page.headings == {"title": (3, "Title")}
    assert page.includes == [("docs/source/README.rst", 14, "include"), ("pkg/core.py", 15, "automodule")]
    md = "(intro)=\n# Intro\n\n```{toctree}\n:maxdepth: 1\nusage\n```\n\n```{literalinclude} ../../setup.py\n```\n"
    page = blast_docs.parse_page("docs/source/intro.md", md, "docs/source", {})
    assert page.labels == {"intro": 1} and page.toctree == [("docs/source/usage", 6)] and page.includes == [("setup.py", 9, "literalinclude")]


def test_requirements_floors_and_relative_imports():
    assert blast_code.declared("pyproject.toml", '[project]\nrequires-python = ">=3.11"\ndependencies = ["Django >= 5.2", "rich[jupyter]; python_version < \'4\'"]\n') == {
        "install": {"django": ("Django", ">=5.2"), "rich": ("rich", "")}, "python": {"python": ("requires-python", ">=3.11")},
    }
    assert blast_code.floor(">=5.2,<6") > blast_code.floor(">=4.2.10") > blast_code.floor("") == ()
    assert blast_code.declared("setup.cfg", "[options\n") == {"install": {}, "python": {}}
    assert blast_code.migration_operations(blast_code.parse("x = 1\n")) == []
    tree = blast_code.parse("from . import views\nfrom ..core import helper as h\nimport os.path\nimport json as j\n")
    assert blast_code.imports("pkg/sub/mod.py", tree) == {"views": "pkg.sub.views", "h": "pkg.core.helper", "os": "os", "j": "json"}


def test_blast_radius_settings():
    assert config.parse({}).blast_radius == config.BLAST_RADIUS
    settings = config.parse({"blast-radius": {"docs-source": "doc", "docs-templates": ["*/help/*"]}})
    assert settings.blast_radius == {"docs-source": "doc", "docs-templates": ("*/help/*",), "locale": config.BLAST_RADIUS["locale"]}
    for table, message in (({"colour": 1}, "unknown key blast-radius.colour"), ({"locale": "x"}, "list of globs"), ({"docs-source": 1}, "must be a path")):
        try:
            config.parse({"blast-radius": table})
        except ValueError as error:
            assert message in str(error)
        else:
            raise AssertionError(table)
