"""Call-graph rules QA101, QA102 and QA201, including the false-positive fixes and new-against-base reporting."""

import textwrap

from qa_gates.callgraph import findings_for


def found(files):
    """Return {(code, function)} for a tree given as {path: source}."""
    return {(f.code, f.function) for f in findings_for({path: textwrap.dedent(text) for path, text in files.items()})}


def test_private_called_from_registered_entry_point():
    files = {"pkg/app.py": """
        def _run(x):
            return x + 1

        @app.get("/")
        def index():
            return _run(1) + _run(2)
    """}
    assert ("QA101", "_run") in found(files)


def test_transaction_atomic_and_property_setters_do_not_register():
    files = {"pkg/m.py": """
        class Order:
            @transaction.atomic
            def place(self):
                return self._legs() + self._legs()

            @django.db.transaction.atomic
            def cancel(self):
                return self._legs() + self._legs()

            @total.setter
            def total(self, value):
                return self._legs() + self._legs()

            def _legs(self):
                a = 1
                return a
    """}
    assert not {code for code, _ in found(files)} & {"QA101"}


def test_private_imported_by_another_module():
    files = {
        "pkg/masking.py": "def _raw(x):\n    return x\n\n\ndef use():\n    return _raw(1) + _raw(2)\n",
        "pkg/literals.py": "from .masking import _raw\n",
    }
    assert ("QA102", "_raw") in found(files)


def test_private_one_liner_called_once_and_public_names_skipped():
    files = {"pkg/m.py": """
        def _short():
            return 1

        def public_short():
            return 1

        def _twice():
            return 2

        def run():
            return _short() + public_short() + _twice() + _twice()
    """}
    assert {(code, name) for code, name in found(files) if code == "QA201"} == {("QA201", "_short")}


def test_single_use_skips_super_calls_values_strings_and_polymorphic_methods():
    files = {"pkg/m.py": """
        class Base:
            def _hook(self):
                return 1

        class Child(Base):
            def _hook(self):
                return super()._hook() + 1

            def _callback(self):
                return 2

            def _by_name(self):
                return 3

            def run(self):
                handlers = [self._callback]
                return self._hook() + getattr(self, "_by_name")() + handlers[0]()

        class Solo:
            def _only(self):
                return 4

            def go(self):
                return self._only()
    """}
    assert {(code, name) for code, name in found(files) if code == "QA201"} == {("QA201", "Solo._only")}


def test_hook_marker_and_noqa_exempt():
    files = {"pkg/m.py": """
        def _kept():  # hook
            return 1

        def _waived():  # noqa: QA201
            return 2

        def run():
            return _kept() + _waived()
    """}
    assert not {code for code, _ in found(files)} & {"QA201"}


def test_only_findings_new_against_the_base_fail(repo):
    legacy = "def _legacy():\n    return 1\n\n\ndef caller():\n    return _legacy()\n"
    repo.write("pkg/m.py", legacy)
    repo.commit()
    assert repo.run("callgraph", "--select", "QA201") == (0, "")
    repo.write("pkg/m.py", legacy + "\n\ndef _new():\n    return 2\n\n\ndef caller2():\n    return _new()\n")
    code, out = repo.run("callgraph", "--select", "QA201", "--src", "pkg")
    assert code == 1 and "_new()" in out and "_legacy" not in out


def test_dropping_a_caller_reports_the_unchanged_def(repo):
    repo.write("pkg/m.py", "def _helper():\n    return 1\n\n\ndef a():\n    return _helper()\n\n\ndef b():\n    return _helper()\n")
    repo.commit()
    repo.write("pkg/m.py", "def _helper():\n    return 1\n\n\ndef a():\n    return _helper()\n\n\ndef b():\n    return 1\n")
    code, out = repo.run("callgraph", "--select", "QA201")
    assert code == 1 and "pkg/m.py:1: QA201" in out


def test_files_mode_reports_legacy_findings(repo, monkeypatch):
    repo.write("pkg/m.py", "def _legacy():\n    return 1\n\n\ndef caller():\n    return _legacy()\n")
    repo.commit()
    monkeypatch.setenv("QA_GATES_MODE", "files")
    assert repo.run("callgraph", "--select", "QA201")[0] == 1
