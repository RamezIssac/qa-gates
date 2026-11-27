"""Cognitive complexity: new and changed functions over 15 fail, baseline functions may not rise, noqa is refused."""

import json

NESTED = "".join(f"{'    ' * (depth + 1)}if x > {depth}:\n" for depth in range(6)) + "    " * 7 + "return 1\n"
COMPLEX = f"def tangled(x):\n{NESTED}    return 0\n"


def test_new_complex_function_fails_and_simple_one_passes(repo):
    repo.write("m.py", "def simple(x):\n    return x\n")
    repo.commit()
    repo.write("m.py", "def simple(x):\n    return x\n\n\n" + COMPLEX)
    code, out = repo.run("complexity", "m.py")
    assert code == 1 and "m.py:5: QA601 cognitive complexity of tangled is 21, the limit is 15" in out


def test_untouched_legacy_function_passes_and_touched_one_needs_the_baseline(repo):
    repo.write("m.py", COMPLEX + "\n\ndef other():\n    return 1\n")
    repo.commit()
    repo.write("m.py", COMPLEX + "\n\ndef other():\n    return 2\n")
    assert repo.run("complexity", "m.py") == (0, "")
    edited = COMPLEX.replace("return 0", "return -1")
    repo.write("m.py", edited)
    assert repo.run("complexity", "m.py")[0] == 1
    assert repo.run("complexity", "--update-baseline")[0] == 0
    assert json.loads((repo.root / "qa-baseline.json").read_text()) == {"QA601": {"m.py::tangled": 21}}
    assert repo.run("complexity", "m.py") == (0, "")


def test_baseline_function_may_not_rise(repo):
    repo.write("m.py", COMPLEX)
    repo.commit()
    repo.run("complexity", "--update-baseline")
    repo.commit()
    repo.write("m.py", COMPLEX.replace("    return 0", "    if x:\n        return 2\n    return 0"))
    code, out = repo.run("complexity", "m.py")
    assert code == 1 and "rose from 21 (baseline) to 22" in out


def test_a_change_cannot_baseline_itself(repo):
    repo.write("m.py", COMPLEX)
    repo.commit()
    repo.run("complexity", "--update-baseline")
    repo.commit()
    repo.write("m.py", COMPLEX.replace("    return 0", "    if x:\n        return 2\n    return 0") + "\n\n" + COMPLEX.replace("tangled", "fresh"))
    repo.run("complexity", "--update-baseline")
    code, out = repo.run("complexity", "m.py")
    assert code == 1 and "tangled rose from 21 (baseline) to 22" in out and "fresh is 21, the limit is 15" in out


def test_lower_score_prints_a_note_and_passes(repo):
    repo.write("qa-baseline.json", json.dumps({"QA601": {"m.py::tangled": 30}}))
    repo.write("m.py", COMPLEX)
    code, out = repo.run("complexity", "m.py")
    assert code == 0 and "dropped from 30 to 21" in out


def test_noqa_is_refused_and_the_exceptions_file_waives(repo):
    repo.write("m.py", COMPLEX.replace("def tangled(x):", "def tangled(x):  # noqa: complexipy"))
    assert repo.run("complexity", "m.py")[0] == 1
    repo.write("qa-exceptions.toml", """
        [[exception]]
        function = "m.py::tangled"
        rule = "QA601"
        reason = "Parser state machine, measured and accepted."
        date = 2026-11-27
    """)
    assert repo.run("complexity", "m.py") == (0, "")


def test_methods_are_named_with_their_class(repo):
    repo.write("m.py", "class Box:\n" + "".join(f"    {line}\n" for line in COMPLEX.splitlines()))
    code, out = repo.run("complexity", "m.py")
    assert code == 1 and "of Box.tangled is" in out


def test_hotspots_rank_complex_functions_by_commits(repo):
    repo.write("m.py", COMPLEX + "\n\ndef flat(x):\n    if x:\n        return 1\n    return 0\n")
    repo.commit()
    repo.write("m.py", COMPLEX.replace("return 0", "return 5") + "\n\ndef flat(x):\n    if x:\n        return 1\n    return 0\n")
    repo.commit()
    code, out = repo.run("hotspots", "m.py")
    assert code == 0 and out.index("m.py:1 tangled") < out.index("flat")
    assert "42  m.py:1 tangled  (cognitive 21, 2 commits)" in out
