"""Private names: the deny list comes from the environment or from a file outside the repository."""

import pytest

from qa_gates.leaks import name_pattern


@pytest.fixture
def names_file(tmp_path_factory, monkeypatch):
    """A deny-list file outside the repository, with the environment list cleared."""
    path = tmp_path_factory.mktemp("config") / "private-names"
    path.write_text("# comment line\nacme-corp\nclient-x, globex\n", encoding="utf-8")
    monkeypatch.delenv("QA_PRIVATE_NAMES", raising=False)
    monkeypatch.setenv("QA_PRIVATE_NAMES_FILE", str(path))
    return path


def test_name_pattern_matches_whole_words_and_separator_variants():
    pattern = name_pattern("acme-corp")
    assert pattern.search("deploy to ACME_corp today") and pattern.search("acmecorp.io") and pattern.search("acme corp")
    assert not pattern.search("acme-corporation") and not pattern.search("megaacme-corp")


def test_touched_lines_with_a_private_name_fail_without_naming_it(repo, names_file):
    repo.write("README.md", "Built for Client-X in 2025.\n")
    repo.commit()
    repo.write("README.md", "Built for Client-X in 2025.\nRuns on the globex server.\nNothing private.\n")
    code, out = repo.run("name-leak", "README.md")
    assert code == 1 and out.strip() == "README.md:2: QA701 holds private name #3 of the deny list"


def test_environment_list_and_no_list(repo, monkeypatch):
    monkeypatch.setenv("QA_PRIVATE_NAMES_FILE", "missing/names")
    monkeypatch.setenv("QA_PRIVATE_NAMES", "initech")
    repo.write("app.py", "HOST = 'initech.example'\n")
    assert repo.run("name-leak", "app.py")[0] == 1
    monkeypatch.delenv("QA_PRIVATE_NAMES")
    code, out = repo.run("name-leak", "app.py")
    assert code == 0 and "no private names configured" in out


def test_a_tracked_names_file_stops_the_hook(repo, monkeypatch):
    repo.write("private-names", "initech\n")
    repo.commit()
    monkeypatch.setenv("QA_PRIVATE_NAMES_FILE", str(repo.root / "private-names"))
    stopped, _out = repo.run("name-leak", "private-names")
    assert "is tracked by git" in stopped
