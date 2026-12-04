"""Project settings, the checklist command with custom steps, and the fallback proof page."""

import datetime
from pathlib import Path

import pytest

from qa_gates import config

CHECKLIST = """
[tool.qa-gates.checklist]
skip = ["mutants"]

[[tool.qa-gates.checklist.step]]
name = "migrations"
run = "exit 0"
after = "gates"

[[tool.qa-gates.checklist.step]]
name = "changelog"
instruction = "Add a line to CHANGELOG.md."
required = false

[[tool.qa-gates.checklist.step]]
name = "lint-docs"
run = "echo broken; exit 3"
after = "mutants"
"""


def test_defaults_without_a_settings_file(tmp_path):
    settings = config.load(tmp_path)
    assert settings.rules == {"QA401": True, "QA402": False, "QA403": True, "QA801": False}
    assert settings.limits == {"max-comment-lines": 2, "max-docstring-sentences": 3}
    assert [step.name for step in settings.steps] == ["gates", "interaction", "simplify", "mutants", "proof", "pr-text"]
    assert settings.enabled("QA101")


def test_pyproject_and_standalone_file_resolve_the_same(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[tool.qa-gates]\nenable = ["QA402"]\ndisable = ["QA403"]\nmax-comment-lines = 4\n')
    from_pyproject = config.load(tmp_path)
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    (tmp_path / ".qa-gates.toml").write_text('enable = ["QA402"]\ndisable = ["QA403"]\nmax-comment-lines = 4\n')
    from_standalone = config.load(tmp_path)
    assert from_pyproject.rules == from_standalone.rules == {"QA401": True, "QA402": True, "QA403": False, "QA801": False}
    assert from_pyproject.limits == from_standalone.limits
    assert (from_pyproject.source, from_standalone.source) == ("pyproject.toml", ".qa-gates.toml")


def test_both_settings_files_stop_the_hook(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[tool.qa-gates]\n")
    (tmp_path / ".qa-gates.toml").write_text("")
    with pytest.raises(SystemExit, match="keep one"):
        config.load(tmp_path)


@pytest.mark.parametrize(("table", "message"), [
    ({"colour": 1}, "unknown key colour"),
    ({"enable": ["QA802"]}, "QA802 is not a configurable rule"),
    ({"enable": ["QA402"], "disable": ["QA402"]}, "both enabled and disabled"),
    ({"max-comment-lines": 0}, "max-comment-lines must be a whole number"),
    ({"checklist": {"skip": ["lint"]}}, "lint is not a built-in step"),
    ({"checklist": {"step": [{"name": "gates", "run": "true"}]}}, "already used"),
    ({"checklist": {"step": [{"name": "x", "run": "true", "instruction": "y"}]}}, "exactly one of run or instruction"),
    ({"checklist": {"step": [{"name": "x"}]}}, "exactly one of run or instruction"),
    ({"checklist": {"step": [{"name": "x", "run": "true", "after": "deploy"}]}}, "names no earlier step"),
    ({"checklist": {"step": [{"name": "x", "run": "true", "when": "always"}]}}, "unknown key checklist.step 1: when"),
])
def test_malformed_settings_name_the_key(table, message):
    with pytest.raises(ValueError, match=message):
        config.parse(table)


def test_interaction_step_can_be_skipped():
    steps = config.parse({"checklist": {"skip": ["interaction"]}}).steps
    assert [(step.name, step.skipped) for step in steps][:3] == [("gates", False), ("interaction", True), ("simplify", False)]


def test_checklist_orders_custom_steps_and_shows_skipped_ones(repo):
    repo.write("pyproject.toml", CHECKLIST)
    assert repo.run("checklist") == (0, """qa-checklist (pyproject.toml)
- [ ] gates
- [ ] migrations (command): exit 0
- [ ] interaction
- [ ] simplify
- [-] mutants: skipped by pyproject.toml [checklist] skip
- [ ] lint-docs (command): echo broken; exit 3
- [ ] proof
- [ ] pr-text
- [ ] changelog (instruction, advisory): Add a line to CHANGELOG.md.
""")


def test_command_steps_pass_on_exit_code(repo):
    repo.write("pyproject.toml", CHECKLIST.replace('instruction = "Add a line to CHANGELOG.md."', 'run = "exit 1"'))
    assert repo.run("checklist", "--run", "migrations") == (0, "- [x] migrations: passed, exit 0\n")
    code, out = repo.run("checklist", "--run", "lint-docs")
    assert code == 1 and out.startswith("- [ ] lint-docs: failed, exit 3\nbroken")
    assert repo.run("checklist", "--run", "changelog")[0] == 0
    assert "not a command step" in repo.run("checklist", "--run", "gates")[0]


def test_proof_fallback_page(repo):
    repo.write(".gitignore", "proofs/\n")
    repo.write("checklist.txt", "qa-checklist\n- [x] gates: clean\n")
    repo.write("qa-report.md", "## qa-gates report\n\nChanged lines **100.0%** (4 of 4); total **80.0%**.\n\n"
               "6 mutants on the changed lines: 6 killed, 0 survived, 0 timeout, 0 untested.\n")
    code, out = repo.run("proof", "--topic", "retry", "--checklist", "checklist.txt", "--test-command", "echo 3 passed",
                         "--before", "2 files changed, 53 insertions(+)", "--after", "2 files changed, 48 insertions(+)")
    page = Path(f"proofs/{datetime.date.today():%Y-%m-%d}_retry/index.md").read_text()
    assert code == 0 and "wrote proofs/" in out and "not gitignored" not in out
    assert "- [x] gates: clean" in page
    assert "`echo 3 passed` exited 0." in page and "3 passed" in page
    assert "- Changed lines **100.0%** (4 of 4); total **80.0%**." in page
    assert "- 6 mutants on the changed lines: 6 killed, 0 survived, 0 timeout, 0 untested." in page
    assert "| before | 2 files changed, 53 insertions(+) |" in page and "| after | 2 files changed, 48 insertions(+) |" in page


def test_proof_warns_when_proofs_are_not_ignored(repo):
    repo.write("checklist.txt", "- [x] gates\n")
    code, out = repo.run("proof", "--topic", "t", "--checklist", "checklist.txt", "--test-command", "exit 1",
                         "--report", "missing.md", "--before", "a", "--after", "b")
    page = next(Path("proofs").glob("*_t/index.md")).read_text()
    assert code == 0 and "proofs/ is not gitignored" in out
    assert "exited 1." in page and "no summary found in missing.md" in page
