"""Prose rules: sentence cap on docstrings, comment blocks and em dashes, each on touched lines only."""

from qa_gates.prose import sentence_count

EM_DASH = "\u2014"


def test_sentence_count_reads_the_prose_before_sections():
    assert sentence_count("One. Two. Three. Four.") == 4
    assert sentence_count("Summary, e.g. version 1.5 or i.e. this.\n\nArgs:\n    x: One. Two. Three.") == 1
    assert sentence_count("Summary.\n\n:param x: One. Two. Three.") == 1
    assert sentence_count("Summary.\n\nParameters\n----------\nx : int\n    One. Two. Three.") == 1
    assert sentence_count("No terminator here") == 1
    assert sentence_count("") == 0


def test_docstring_cap_on_new_and_legacy_docstrings(repo):
    legacy = 'def old():\n    """One. Two. Three. Four."""\n    return 1\n'
    repo.write("m.py", legacy)
    repo.commit()
    repo.write("m.py", legacy.replace("return 1", "return 2"))
    assert repo.run("prose", "--select", "QA403", "m.py") == (0, "")
    repo.write("m.py", legacy + '\n\ndef new():\n    """Does one thing."""\n\n\ndef newer():\n    """A. B. C. D."""\n')
    code, out = repo.run("prose", "--select", "QA403", "m.py")
    assert code == 1 and "m.py:11: QA403 docstring has 4 sentences" in out and ":2:" not in out


def test_comment_blocks_over_two_lines(repo):
    repo.write("m.py", "# legacy one\n# legacy two\n# legacy three\nx = 1\n")
    repo.commit()
    repo.write("m.py", "# legacy one\n# legacy two\n# legacy three\nx = 1\n# two\n# lines\ny = 2\n")
    assert repo.run("prose", "--select", "QA401", "m.py") == (0, "")
    repo.write("m.py", "# legacy one\n# legacy two\n# legacy three\nx = 1\n# a\n# b\n# c\ny = 2\n")
    code, out = repo.run("prose", "--select", "QA401", "m.py")
    assert code == 1 and "m.py:5: QA401 comment block of 3 lines" in out and "m.py:1:" not in out


def test_em_dash_is_opt_in(repo):
    repo.write("m.py", f"NEW = 'c {EM_DASH} d'\n")
    assert repo.run("prose", "--select", "QA402", "m.py") == (0, "")
    repo.write(".qa-gates.toml", 'enable = ["QA402"]\n')
    code, out = repo.run("prose", "--select", "QA402", "m.py")
    assert code == 1 and "m.py:1: QA402" in out


def test_em_dash_on_touched_lines_in_code_and_docs(repo):
    repo.write(".qa-gates.toml", 'enable = ["QA402"]\n')
    repo.write("m.py", f"OLD = 'a {EM_DASH} b'\n")
    repo.write("README.md", f"Legacy {EM_DASH} text.\n")
    repo.commit()
    repo.write("m.py", f"OLD = 'a {EM_DASH} b'\nNEW = 'c {EM_DASH} d'\nOK = 'e {EM_DASH} f'  # noqa: QA402\n")
    repo.write("README.md", f"Legacy {EM_DASH} text.\nNew {EM_DASH} text.\n")
    code, out = repo.run("prose", "--select", "QA402", "m.py", "README.md")
    assert code == 1 and "m.py:2: QA402" in out and "README.md:2: QA402" in out
    assert "m.py:1:" not in out and "m.py:3:" not in out and "README.md:1:" not in out


def test_limits_and_disable_from_settings(repo):
    repo.write("m.py", '# a\n# b\n# c\nx = 1\n\n\ndef f():\n    """A. B. C. D."""\n')
    repo.write("pyproject.toml", "[tool.qa-gates]\nmax-comment-lines = 3\nmax-docstring-sentences = 4\n")
    assert repo.run("prose", "--select", "QA401,QA403", "m.py") == (0, "")
    repo.write("pyproject.toml", "[tool.qa-gates]\nmax-docstring-sentences = 3\ndisable = [\"QA401\"]\n")
    code, out = repo.run("prose", "--select", "QA401,QA403", "m.py")
    assert code == 1 and "QA403 docstring has 4 sentences, 1 to 3 expected" in out and "QA401" not in out
