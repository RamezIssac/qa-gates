"""The pull request report: coverage and mutation testing on the changed lines, run against a real test suite."""

import sys
from pathlib import Path

from qa_gates import report
from qa_gates.cli import rerun_command
from qa_gates.report import coverage_section, default_test_command, mutation_section, pytest_args, source_files, spans

BASE = "def double(x):\n    return x * 2\n"
CHANGE = (
    "\n\ndef clamp(x, low, high):\n    if x < low:\n        return low\n    if x > high:\n        return high\n    return x\n"
    "\n\ndef unused(x):\n    return x + 1\n"
)
TESTS = "from pkg.calc import clamp, double\n\n\ndef test_double():\n    assert double(2) == 4\n\n\ndef test_clamp():\n    assert clamp(5, 0, 10) == 5\n    assert clamp(-1, 0, 10) == 0\n"
RUNNER = "import sys\n\nfrom pkg.calc import clamp, double\n\nsys.exit(0 if double(2) == 4 and clamp(5, 0, 10) == 5 and clamp(-1, 0, 10) == 0 else 1)\n"


def test_default_test_command_prefers_the_project_runner(repo):
    assert default_test_command() == "python -m pytest"
    repo.write("manage.py", "")
    assert default_test_command() == "python manage.py test"
    repo.write("setup.cfg", "[tool:pytest]\n")
    assert default_test_command() == "python -m pytest"
    repo.write("runtests.py", "")
    assert default_test_command() == "python runtests.py"


def test_source_files_leave_out_tests_migrations_runner_files_and_other_roots(repo):
    paths = ("pkg/a.py", "pkg/tests/test_a.py", "pkg/migrations/0001.py", "other/b.py", "test_c.py", "noxfile.py", "pkg/tasks.py")
    for path in paths:
        repo.write(path, "x = 1\n")
    lines = {path: {1} for path in (*paths, "gone.py")}
    assert source_files(lines, ["."]) == ["other/b.py", "pkg/a.py", "pkg/tasks.py"]
    assert source_files(lines, ["pkg"]) == ["pkg/a.py", "pkg/tasks.py"]
    assert source_files(lines, ["pkg"], ("tasks.py",)) == ["pkg/a.py"]


def test_coverage_section_lines_branches_and_minimums():
    data = {"totals": {"covered_lines": 8, "num_statements": 10, "covered_branches": 3, "num_branches": 4}}
    rows = [("pkg/a.py", {3, 4, 5, 9}, {5, 9}, {(3, 4), (3, 5)}, {(3, 5)})]
    lines, below = coverage_section(data, rows, 75, 40)
    assert lines[2] == ("Changed lines **50.0%** (2 of 4), changed branches **50.0%** (1 of 2); total **80.0%** (8 of 10) statements, "
                        "**75.0%** (3 of 4) branches. Below the 75% minimum for changed lines.")
    assert lines[-1] == "| `pkg/a.py` | 2 of 4 | 5, 9 | 1 of 2 |" and below
    assert coverage_section(data, rows, None, 60)[0][2].endswith("Below the 60% minimum for changed branches.")
    assert coverage_section(data, rows, 50, 50) == (lines[:2] + [lines[2].split(" Below")[0], *lines[3:]], False)
    no_branches = {"totals": {"covered_lines": 8, "num_statements": 10}}
    assert coverage_section(no_branches, [], 75) == (["### Coverage", "", "Changed lines: no executable source lines changed; total **80.0%** (8 of 10) statements."], False)
    assert coverage_section(None, [], None, 50) == (["### Coverage", "", "No coverage data, see the job log."], True)
    assert spans({1, 2, 3, 7, 9, 10}) == "1-3, 7, 9-10"


def test_mutation_section_caps_the_survivor_rows(monkeypatch):
    monkeypatch.setattr(report, "MAX_SURVIVORS", 2)
    found = [{"path": "a.py", "status": status, "line": line, "original": "x + 1", "mutant": "x - 1"}
             for line, status in enumerate(["killed", "survived", "no tests", "survived", "timeout", "not checked", "segfault"], 1)]
    text = "\n".join(mutation_section(found))
    assert "7 mutants on the changed lines: 3 survived." in text and "| 7 | 1 | 3 | 1 | 1 | 1 |" in text
    assert "| `a.py:2` | `x + 1` | `x - 1` |" in text and "a.py:4" not in text and "1 more: rerun locally" in text
    assert mutation_section([]) == ["No mutants on the changed lines."]
    assert report.cell("") == "_(nothing)_" and report.cell("a|`b`" + "x" * 200).endswith("...`")
    old = 'return "[" + ", ".join(quote(value) for value in values) + "]"'
    assert report.excerpt(old, old.replace('"[" +', '"[" -')) == ('return "[" + ", ".join(quote...', 'return "[" - ", ".join(quote...')
    assert report.excerpt("x = 1", "x = 1 + 0") == ("x = 1", "x = 1 + 0") and report.excerpt("f(a, b)", "f(b)")[1] == "f(b)"


def test_pytest_args_and_rerun_command():
    assert pytest_args("python -m pytest -q --ds tests.settings") == ["-q", "--ds", "tests.settings"]
    assert pytest_args(".venv/bin/pytest tests") == ["tests"] and pytest_args("python runtests.py") is None
    assert pytest_args("python -m nox") is None and pytest_args("pytest") == []
    argv = ["report", "--base", "origin/main", "--output", "/tmp/c.md", "--output=x.md", "--test-command", "python -m pytest -q"]
    assert rerun_command(argv) == "qa-gates report --base origin/main --test-command 'python -m pytest -q'"


def test_write_report_stays_under_the_comment_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "MAX_COMMENT", 30)
    report.write_report(tmp_path / "r.md", ["a" * 20, "b" * 20])
    assert (tmp_path / "r.md").read_text(encoding="utf-8") == "a" * 20 + "\n\nCut at GitHub's comment limit: rerun locally for the full report."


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
    repo.write("run_tests.py", RUNNER)
    repo.write("noxfile.py", "def tests(session):\n    session.run('pytest')\n")
    repo.commit()
    return f"{sys.executable} -m pytest -q tests"


def test_report_runs_the_suite_under_coverage_and_mutmut(repo):
    command = feature_branch(repo)
    argv = ["report", "--base", "main", "--test-command", command, "--public", "--coverage-min", "90", "--output", "r.md"]
    code, _out = repo.run(*argv, "--addon", "echo '## Add-on' && echo base $QA_GATES_BASE")
    text = Path(repo.root, "r.md").read_text(encoding="utf-8")
    base = repo.git("rev-parse", "main").strip()
    assert code == 1 and text.startswith("<!-- qa-gates report -->") and "The tests exited" not in text
    assert "Changed lines **75.0%** (6 of 8), changed branches **75.0%** (3 of 4)" in text and "Below the 90% minimum for changed lines" in text
    assert "| `pkg/calc.py` | 6 of 8 | 9, 14 | 3 of 4 |" in text and "noxfile.py" not in text
    assert "mutants on the changed lines:" in text and "| `pkg/calc.py:14` | `return x + 1` | `return x - 1` |" in text
    assert "| `pkg.calc.clamp` | function | `(x, low, high)` |" in text and f"## Add-on\nbase {base}" in text
    assert f"<sub>Commit `{repo.git('rev-parse', 'HEAD')[:7]}` against `main` (merge base `{base[:7]}`)." in text
    assert "Rerun locally: `qa-gates report --base main --test-command" in text and not Path(repo.root, "mutants").exists()


def test_a_shell_test_command_runs_once_per_mutant(repo):
    feature_branch(repo)
    code, _out = repo.run("report", "--base", "main", "--test-command", f"{sys.executable} run_tests.py", "--no-coverage", "--output", "r.md")
    text = Path(repo.root, "r.md").read_text(encoding="utf-8")
    assert code == 0 and "| `pkg/calc.py:14` | `return x + 1` | `return x - 1` |" in text
    assert "| `pkg/calc.py:" in text and " 0 | 0 | 0 |" in text  # no timeout, not run or other mutants


def test_a_shell_test_command_that_misses_the_mutants_copy_is_an_error(repo):
    feature_branch(repo)
    repo.write("run_tests.py", "import sys\n\nsys.exit(0)\n")
    repo.commit()
    repo.run("report", "--base", "main", "--test-command", f"{sys.executable} run_tests.py", "--no-coverage", "--output", "r.md")
    assert "mutmut stopped with an error, see the job log." in Path(repo.root, "r.md").read_text(encoding="utf-8")


def test_mutation_budget_stops_mutmut_and_cleans_up(repo):
    command = feature_branch(repo)
    code, _out = repo.run("report", "--base", "main", "--test-command", command, "--no-coverage", "--mutation-minutes", "0.001", "--output", "r.md")
    assert code == 0 and "Stopped at the 0.001-minute budget" in Path(repo.root, "r.md").read_text(encoding="utf-8")
    assert Path(repo.root, "pkg/calc.py").read_text(encoding="utf-8") == BASE + CHANGE and not Path(repo.root, "mutants").exists()


def test_a_failing_or_long_addon(repo, monkeypatch):
    repo.write("a.py", "x = 1\n")
    repo.commit()
    assert report.addon_part("exit 3", "abc") == ["### Add-on", "", "`exit 3` exited with code 3, see the job log.", ""]
    monkeypatch.setattr(report, "MAX_ADDON", 10)
    assert report.addon_part("printf 'line one\\nline two'", "abc") == ["line one\n\nCut at 10 characters: run `printf 'line one\\nline two'` for the rest.", ""]
    assert report.addon_part("true", "abc") == []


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
    assert "| `pkg/work.py` | 2 of 2 |  |  |" in Path(repo.root, "r.md").read_text(encoding="utf-8")


def test_coverage_edges_branch_sources_and_floors():
    measured = {"executed_lines": [3, 4, 6], "missing_lines": [5], "executed_branches": [[3, 4], [2, 4]], "missing_branches": [[3, 5]]}
    files = {"a.py": measured, "b.py": {"executed_lines": [1], "missing_lines": []}}
    rows = report.changed_coverage({"files": files}, {"a.py": {3, 4, 5}, "b.py": {1}}, ["a.py", "b.py"])
    assert rows == [("a.py", {3, 4, 5}, {5}, {(3, 4), (3, 5)}, {(3, 5)}), ("b.py", {1}, set(), set(), set())]
    assert report.ratio(0, 0) == "**100.0%** (0 of 0)"
    data = {"totals": {"covered_lines": 1, "num_statements": 2}}
    lines, below = coverage_section(data, [("a.py", {1, 2}, {2}, set(), set()), ("b.py", set(), set(), set(), set())], 50.4)
    assert lines[2].startswith("Changed lines **50.0%** (1 of 2); total") and below and "b.py" not in "\n".join(lines)
    assert coverage_section(data, [("a.py", {1, 2}, {2}, set(), set())], None, 99)[1] is False
    assert coverage_section(None, [], None, None)[1] is False


def test_cut_boundaries_and_trimming(repo, monkeypatch):
    repo.write("a.py", "x = 1\n")
    repo.commit()
    assert pytest_args("python -m pytest") == [] and report.cell("a|`b`") == "`a\\|'b'`" and report.cell("x" * 150) == f"`{'x' * 150}`"
    assert report.excerpt("x" * 40, "x" * 41) == ("..." + "x" * 16, "..." + "x" * 17)
    monkeypatch.setattr(report, "MAX_ADDON", 10)
    assert report.addon_part("printf 0123456789", "abc") == ["0123456789", ""]
    assert report.addon_part("printf 'a\\nb\\nccccccccc'", "abc")[0].startswith("a\nb\n\nCut at 10 characters")
    monkeypatch.setattr(report, "MAX_COMMENT", 10)
    report.write_report("r.md", ["0123456789"])
    assert Path("r.md").read_text(encoding="utf-8") == "0123456789"
    report.write_report("r.md", ["a", "b", "c" * 20])
    assert Path("r.md").read_text(encoding="utf-8").startswith("a\nb\n\nCut at GitHub's")
    monkeypatch.setattr(report, "MAX_SURVIVORS", 1)
    assert "more: rerun" not in "\n".join(mutation_section([{"path": "a.py", "status": "survived", "line": 1, "original": "a", "mutant": "b"}]))


def test_mutation_part_reads_the_driver_outcome(monkeypatch):
    checked, unchecked = {"status": "killed", "path": "a.py"}, {"status": "not checked", "path": "a.py"}
    outcomes = {"error": (1, [unchecked]), "partial": (1, [checked, unchecked]), "stopped": (None, [checked]), "done": (0, [checked])}
    texts = {}
    for name, outcome in outcomes.items():
        monkeypatch.setattr(report, "mutate", lambda spec, minutes, outcome=outcome: outcome)
        monkeypatch.setattr(report, "mutation_spec", lambda lines, files, command: {})
        texts[name] = "\n".join(report.mutation_part({"a.py": {1}}, ["a.py"], "true", 1))
    assert "mutmut stopped with an error" in texts["error"] and "mutmut stopped" not in texts["partial"]
    assert "Stopped at the 1-minute budget" in texts["stopped"] and "Stopped at" not in texts["done"] + texts["partial"]


def test_failing_silent_and_branch_floored_test_commands(repo):
    feature_branch(repo)
    code, _out = repo.run("report", "--base", "main", "--test-command", "exit 3", "--output", "r.md")
    text = Path(repo.root, "r.md").read_text(encoding="utf-8")
    assert code == 0 and "The tests exited with code 3" in text and "Skipped: the tests fail without mutations." in text
    assert "No coverage data, see the job log." in text
    argv = ["--base", "main", "--test-command", f"{sys.executable} run_tests.py", "--no-mutation", "--output", "r.md"]
    assert repo.run("report", *argv, "--branch-coverage-min", "80")[0] == 1
    text = Path(repo.root, "r.md").read_text(encoding="utf-8")
    assert "Below the 80% minimum for changed branches." in text
    repo.run("report", *argv, "--exclude", "calc.py")
    assert "Changed lines: no executable source lines changed" in Path(repo.root, "r.md").read_text(encoding="utf-8")
