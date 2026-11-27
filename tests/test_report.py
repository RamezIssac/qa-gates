"""The pull request report: coverage and mutation testing on the changed lines, run against a real pytest suite."""

import sys
from pathlib import Path

from qa_gates.report import coverage_section, default_test_command, source_files, spans

BASE = "def double(x):\n    return x * 2\n"
CHANGE = (
    "\n\ndef clamp(x, low, high):\n    if x < low:\n        return low\n    if x > high:\n        return high\n    return x\n"
    "\n\ndef unused(x):\n    return x + 1\n"
)
TESTS = "from pkg.calc import clamp, double\n\n\ndef test_double():\n    assert double(2) == 4\n\n\ndef test_clamp():\n    assert clamp(5, 0, 10) == 5\n    assert clamp(-1, 0, 10) == 0\n"


def test_default_test_command_prefers_the_project_runner(repo):
    assert default_test_command() == "python -m pytest"
    repo.write("manage.py", "")
    assert default_test_command() == "python manage.py test"
    repo.write("setup.cfg", "[tool:pytest]\n")
    assert default_test_command() == "python -m pytest"
    repo.write("runtests.py", "")
    assert default_test_command() == "python runtests.py"


def test_source_files_leave_out_tests_migrations_and_other_roots(repo):
    for path in ("pkg/a.py", "pkg/tests/test_a.py", "pkg/migrations/0001.py", "other/b.py", "test_c.py"):
        repo.write(path, "x = 1\n")
    lines = {path: {1} for path in ("pkg/a.py", "pkg/tests/test_a.py", "pkg/migrations/0001.py", "other/b.py", "test_c.py", "gone.py")}
    assert source_files(lines, ["."]) == ["other/b.py", "pkg/a.py"]
    assert source_files(lines, ["pkg"]) == ["pkg/a.py"]


def test_coverage_section_and_minimum():
    data = {"totals": {"percent_covered": 80.0, "covered_lines": 8, "num_statements": 10}}
    lines, below = coverage_section(data, [("pkg/a.py", {3, 4, 5, 9}, {5, 9})], 75)
    assert "Changed lines **50.0%** (2 of 4); total **80.0%** (8 of 10 statements). Below the 75% minimum" in lines[2]
    assert lines[-1] == "| `pkg/a.py` | 2 of 4 | 5, 9 |" and below
    assert coverage_section(data, [], 75) == (["### Coverage", "", "Changed lines: no executable source lines changed; total **80.0%** (8 of 10 statements)."], False)
    assert spans({1, 2, 3, 7, 9, 10}) == "1-3, 7, 9-10"


def feature_branch(repo):
    """Commit BASE with one test on main, then BASE + CHANGE with partial tests on a feature branch."""
    repo.write("pkg/__init__.py", "")
    repo.write("pkg/calc.py", BASE)
    repo.write("tests/test_calc.py", "from pkg.calc import double\n\n\ndef test_double():\n    assert double(2) == 4\n")
    repo.write("pyproject.toml", '[tool.pytest.ini_options]\naddopts = "-p no:cacheprovider"\n')
    repo.commit()
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("pkg/calc.py", BASE + CHANGE)
    repo.write("tests/test_calc.py", TESTS)
    repo.commit()
    return f"{sys.executable} -m pytest -q tests"


def test_report_runs_the_suite_under_coverage_and_mutates_the_changed_lines(repo):
    command = feature_branch(repo)
    code, _out = repo.run("report", "--base", "main", "--test-command", command, "--public", "--coverage-min", "90", "--output", "r.md")
    text = Path(repo.root, "r.md").read_text(encoding="utf-8")
    assert code == 1 and text.startswith("<!-- qa-gates report -->")
    assert "Changed lines **75.0%** (6 of 8)" in text and "Below the 90% minimum" in text
    assert "| `pkg/calc.py` | 6 of 8 | 9, 14 |" in text
    assert "mutants on the changed lines:" in text and "survived" in text and "`pkg/calc.py:" in text
    assert "| `pkg.calc.clamp` | function | `(x, low, high)` |" in text


def test_mutation_budget_stops_mutmut_and_restores_the_sources(repo):
    command = feature_branch(repo)
    code, _out = repo.run("report", "--base", "main", "--test-command", command, "--no-coverage", "--mutation-minutes", "0.001", "--output", "r.md")
    assert code == 0 and "Stopped at the 0.001-minute budget" in Path(repo.root, "r.md").read_text(encoding="utf-8")
    assert Path(repo.root, "pkg/calc.py").read_text(encoding="utf-8") == BASE + CHANGE
    assert not Path(repo.root, "pkg/calc.py.bak").exists()


def test_coverage_follows_forked_workers(repo):
    repo.write("pkg/__init__.py", "")
    repo.write("pkg/work.py", "def square(x):\n    return x * x\n")
    repo.commit()
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("pkg/work.py", "def square(x):\n    return x * x\n\n\ndef cube(x):\n    return x * x * x\n")
    repo.write("run.py", "import multiprocessing\n\nfrom pkg.work import cube\n\nif __name__ == '__main__':\n"
               "    pool = multiprocessing.get_context('fork').Pool(2)\n    assert pool.map(cube, [2]) == [8]\n    pool.close()\n    pool.join()\n")
    repo.commit()
    repo.run("report", "--base", "main", "--test-command", f"{sys.executable} run.py", "--no-mutation", "--output", "r.md")
    assert "| `pkg/work.py` | 2 of 2 |  |" in Path(repo.root, "r.md").read_text(encoding="utf-8")
