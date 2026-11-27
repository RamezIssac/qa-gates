"""Opt-in extras: new clones fail, new dead code and deptry issues are listed without failing."""

import sys

CLONE = "".join(f"    total_{n} = values[{n}] * {n} + offset\n    if total_{n} > limit:\n        return total_{n}\n" for n in range(8))


def test_only_new_clones_fail(repo):
    repo.write("pkg/a.py", f"def first(values, offset, limit):\n{CLONE}    return 0\n")
    repo.write("pkg/b.py", f"def second(values, offset, limit):\n{CLONE}    return 1\n")
    repo.commit()
    assert repo.run("duplicates")[0] == 0
    repo.write("pkg/c.py", f"def third(values, offset, limit):\n{CLONE}    return 2\n")
    code, out = repo.run("duplicates")
    assert code == 1 and "pkg/c.py" in out


def test_dead_code_lists_new_unused_code_and_passes(repo):
    repo.write("pkg/m.py", "def legacy_unused():\n    return 1\n")
    repo.commit()
    repo.write("pkg/m.py", "def legacy_unused():\n    return 1\n\n\ndef fresh_unused():\n    return 2\n")
    code, out = repo.run("dead-code", "--src", "pkg")
    assert code == 0 and "fresh_unused" in out and "legacy_unused" not in out


def test_deptry_needs_the_project_environment(repo):
    code, out = repo.run("deptry", "--python", "missing/bin/python")
    assert code == 1 and "deptry needs the project installed" in out


def test_deptry_reports_through_the_project_interpreter(repo):
    repo.write("pyproject.toml", '[project]\nname = "demo"\nversion = "0"\ndependencies = ["left-pad-unused"]\n')
    repo.write("demo/__init__.py", "import json\n")
    code, out = repo.run("deptry", "--python", sys.executable)
    assert code == 0 and "DEP002" in out and "left-pad-unused" in out
