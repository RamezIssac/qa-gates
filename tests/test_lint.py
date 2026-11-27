"""The ruff hooks: docstrings and positional arguments gate on touched signatures, type hints and size advise."""

LEGACY = '''
def legacy(a):
    if a:
        return 1
    return 2
'''


def test_docstrings_skip_legacy_bodies_and_flag_new_defs(repo):
    repo.write("m.py", LEGACY)
    repo.commit()
    repo.write("m.py", LEGACY.replace("return 2", "return 3"))
    assert repo.run("ruff", "--select", "D103", "--anchor", "signature", "m.py") == (0, "")
    repo.write("m.py", LEGACY + "\n\ndef added():\n    return 4\n")
    code, out = repo.run("ruff", "--select", "D103", "--anchor", "signature", "m.py")
    assert code == 1 and "m.py:7: D103" in out and "legacy" not in out


def test_a_changed_signature_counts_as_touching_the_def(repo):
    repo.write("m.py", "def legacy(\n    a,\n):\n    return a\n")
    repo.commit()
    repo.write("m.py", "def legacy(\n    a,\n    b=None,\n):\n    return a\n")
    code, out = repo.run("ruff", "--select", "D103", "--anchor", "signature", "m.py")
    assert code == 1 and "m.py:1: D103" in out


def test_positional_args_refuse_noqa_and_honour_the_exceptions_file(repo):
    repo.write("m.py", '"""Module."""\n\n\ndef wide(a, b, c, d, e, f):  # noqa: PLR0917\n    """Wide."""\n    return a\n')
    code, out = repo.run("ruff", "--select", "PLR0917", "--anchor", "signature", "--ignore-noqa", "m.py")
    assert code == 1 and "m.py:4: PLR0917" in out
    repo.write("qa-exceptions.toml", """
        [[exception]]
        function = "m.py::wide"
        rule = "PLR0917"
        reason = "Public signature that callers pass positionally."
        date = 2026-11-27
    """)
    assert repo.run("ruff", "--select", "PLR0917", "--anchor", "signature", "--ignore-noqa", "m.py") == (0, "")


def test_keyword_only_arguments_are_free(repo):
    repo.write("m.py", "def switches(a, b, *, c=1, d=2, e=3, f=4, g=5):\n    return a\n")
    assert repo.run("ruff", "--select", "PLR0917", "--anchor", "signature", "m.py") == (0, "")


def test_advisory_rules_print_and_pass(repo):
    repo.write("m.py", "def f(a):\n    return a\n")
    code, out = repo.run("ruff", "--select", "ANN", "--anchor", "signature", "--advisory", "m.py")
    assert code == 0 and "ANN001" in out and "(advisory)" in out


def test_function_anchor_reports_size_when_the_body_changes(repo):
    body = "".join(f"    if a == {n}:\n        return {n}\n" for n in range(8))
    repo.write("m.py", f"def many(a):\n{body}    return -1\n")
    repo.commit()
    assert repo.run("ruff", "--select", "PLR0911", "--anchor", "function", "--advisory", "m.py") == (0, "")
    repo.write("m.py", f"def many(a):\n{body}    return -2\n")
    code, out = repo.run("ruff", "--select", "PLR0911", "--anchor", "function", "--advisory", "m.py")
    assert code == 0 and "m.py:1: PLR0911" in out
