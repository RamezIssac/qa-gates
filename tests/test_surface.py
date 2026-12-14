"""Public API surface: added, removed and re-signed public names, honouring `__all__` and skipping private modules."""

from qa_gates.surface import diff, module_name, section


def test_module_names_skip_private_test_and_migration_modules():
    assert module_name("pkg/__init__.py") == "pkg"
    assert module_name("pkg/views.py") == "pkg.views"
    assert module_name("pkg/_internal.py") is None
    assert module_name("pkg/tests/test_views.py") is None
    assert module_name("pkg/migrations/0001_initial.py") is None
    assert module_name("conftest.py") is None


def test_added_removed_and_changed_names(repo):
    repo.write("pkg/__init__.py", "from .api import Report\n\n__all__ = ['Report']\n")
    repo.write("pkg/api.py", "LIMIT = 5\n\n\nclass Report:\n    def run(self, rows):\n        return rows\n\n    def _cache(self):\n        return None\n\n\ndef old():\n    return 1\n")
    repo.commit()
    repo.write("pkg/__init__.py", "from .api import Report, build\n\n__all__ = ['Report', 'build']\n")
    repo.write("pkg/api.py", "LIMIT = 5\n\n\nclass Report:\n    def run(self, rows, *, limit=LIMIT):\n        return rows\n\n    def _cache(self):\n        return None\n\n\ndef build(rows) -> Report:\n    return Report()\n\n\ndef _helper():\n    return 2\n")
    base = repo.git("rev-parse", "HEAD").strip()
    text = "\n".join(section(diff(base, ["."])))
    assert "2 added, 1 removed, 1 changed." in text
    assert "| `pkg.build` | import |" in text and "| `pkg.api.build` | function | `(rows) -> Report` |" in text
    assert "**Removed**" in text and "| `pkg.api.old` | function | `()` |" in text
    assert "| `pkg.api.Report.run` | method | `(self, rows)` to `(self, rows, *, limit=LIMIT)` |" in text
    assert "_helper" not in text and "_cache" not in text


def test_no_change(repo):
    repo.write("pkg/api.py", "def build():\n    return 1\n")
    repo.commit()
    repo.write("pkg/api.py", "def build():\n    return 2\n")
    assert section(diff(repo.git("rev-parse", "HEAD").strip(), ["."]))[-1] == "No public names added, removed or changed."
