"""Patch targets in tests: unittest.mock and pytest monkeypatch, checked against the boundary allowlist."""

import ast
import textwrap

from qa_gates.patches import patch_calls


def targets(source, module="pkg/tests/test_a.py"):
    """Return {(owner, target)} for the patch calls in source."""
    return {(owner, target) for _, target, owner in patch_calls(ast.parse(textwrap.dedent(source)), module)}


def test_mock_patch_forms_resolve_through_imports():
    result = targets("""
        from unittest import mock
        from unittest.mock import patch
        from pkg.models import Thing


        class TestA:
            @mock.patch("pkg.models.helper")
            def test_string(self, helper):
                with patch("pkg.models.requests.post"), patch("subprocess.run"):
                    pass

            def test_object(self):
                with mock.patch.object(Thing, "save"):
                    self.client.patch("/url/")
    """)
    assert result == {
        ("TestA.test_string", "pkg.models.helper"),
        ("TestA.test_string", "pkg.models.requests.post"),
        ("TestA.test_string", "subprocess.run"),
        ("TestA.test_object", "pkg.models.Thing.save"),
    }


def test_relative_imports_mocker_and_dynamic_targets():
    result = targets("""
        from ..models import Thing
        from unittest.mock import patch


        def test_mocker(mocker, name, thing):
            mocker.patch.object(Thing, "save")
            patch(f"pkg.{name}")
            patch.object(thing, "save")
    """)
    assert result == {("test_mocker", "pkg.models.Thing.save"), ("test_mocker", None)}


def test_monkeypatch_calls_are_patches():
    result = targets("""
        from pkg import transitions
        from pkg.models import Thing


        def test_monkey(monkeypatch):
            monkeypatch.setitem(transitions.BY_KEY, "go", None)
            monkeypatch.setattr(Thing, "save", lambda self: None)
            monkeypatch.setattr("pkg.models.helper", lambda: None)
            monkeypatch.delattr(Thing, "close")
            monkeypatch.setenv("TOKEN", "x")
            monkeypatch.chdir("/tmp")
    """)
    assert result == {
        ("test_monkey", "pkg.transitions.BY_KEY"),
        ("test_monkey", "pkg.models.Thing.save"),
        ("test_monkey", "pkg.models.helper"),
        ("test_monkey", "pkg.models.Thing.close"),
        ("test_monkey", "os.environ"),
    }


def test_hook_gates_new_internal_patches_and_allows_the_boundary(repo):
    legacy = 'from unittest.mock import patch\n\n\ndef test_old():\n    patch("pkg.models.old")\n'
    repo.write("tests/test_a.py", legacy)
    repo.commit()
    repo.write("tests/test_a.py", legacy + '\n\ndef test_new(monkeypatch):\n    patch("pkg.mail.smtplib.SMTP")\n    patch("pkg.models.new")\n'
               '    patch("pkg.clock.now")\n    monkeypatch.setenv("A", "b")\n')
    code, out = repo.run("patches", "--allow", "pkg.clock", "tests/test_a.py")
    assert code == 1 and "tests/test_a.py:10: QA501 patch target pkg.models.new" in out
    assert "pkg.models.old" not in out and "smtplib" not in out and "pkg.clock" not in out and "os.environ" not in out


def test_unresolvable_targets_are_advisory(repo):
    repo.write("tests/test_a.py", 'from unittest.mock import patch\n\n\ndef test_x(name):\n    patch(f"pkg.{name}")\n')
    code, out = repo.run("patches", "tests/test_a.py")
    assert code == 0 and "QA502" in out and "(advisory)" in out
