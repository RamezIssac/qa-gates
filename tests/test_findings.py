"""The qa-exceptions.toml format: every field required, unknown keys refused, one entry waives one rule on one function."""

from pathlib import Path

import pytest

from qa_gates.findings import Finding, load_exceptions, report

VALID = """
[[exception]]
function = "pkg/report.py::ReportBuilder.__init__"
rule = "PLR0917"
reason = "Public switch surface."
date = 2026-11-27
"""


def test_valid_entry_waives_only_its_function_and_rule(repo, capsys):
    repo.write("qa-exceptions.toml", VALID)
    assert load_exceptions() == {("pkg/report.py::ReportBuilder.__init__", "PLR0917")}
    waived = Finding("pkg/report.py", 3, "PLR0917", "too many", "ReportBuilder.__init__")
    other_rule = Finding("pkg/report.py", 3, "QA601", "too complex", "ReportBuilder.__init__")
    assert report([waived]) == 0
    assert report([waived, other_rule]) == 1
    assert "QA601" in capsys.readouterr().out


@pytest.mark.parametrize(("old", "new"), [
    pytest.param('reason = "Public switch surface."\n', "", id="missing reason"),
    pytest.param("date = 2026-11-27\n", "", id="missing date"),
    pytest.param('rule = "PLR0917"\n', 'rule = "PLR0917"\nowner = "me"\n', id="unknown key"),
    pytest.param("date = 2026-11-27", 'date = "27 Nov"', id="date not a TOML date"),
    pytest.param('reason = "Public switch surface."', 'reason = "  "', id="empty reason"),
])
def test_malformed_entries_stop_the_hook(repo, old, new):
    repo.write("qa-exceptions.toml", VALID.replace(old, new))
    with pytest.raises(SystemExit, match="exception 1"):
        load_exceptions()


def test_other_tables_are_refused(repo):
    repo.write("qa-exceptions.toml", VALID + "\n[settings]\nlimit = 20\n")
    with pytest.raises(SystemExit, match="only \\[\\[exception\\]\\] tables"):
        load_exceptions()


def test_the_shipped_example_is_valid():
    example = Path(__file__).parent.parent / "examples" / "qa-exceptions.toml"
    assert ("mypkg/reports.py::ReportBuilder.__init__", "PLR0917") in load_exceptions(example)


def test_module_level_findings_use_the_bare_path():
    assert Finding("docs/guide.md", 1, "QA402", "em dash").key == "docs/guide.md"
