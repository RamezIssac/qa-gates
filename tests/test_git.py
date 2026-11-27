"""The base commit and changed lines every line-filtered hook relies on."""

from qa_gates.git import base_commit, changes, files_at


def test_lines_added_since_head(repo):
    repo.write("m.py", "a = 1\nb = 2\nc = 3\n")
    repo.commit()
    repo.write("m.py", "a = 1\nb = 20\nc = 3\nd = 4\n")
    touched = changes(["m.py"])
    assert touched.lines["m.py"] == {2, 4}
    assert touched.touches("m.py", 1, 2) and not touched.touches("m.py", 1) and not touched.touches("m.py", 3)


def test_untracked_file_is_wholly_new_and_rename_keeps_old_lines(repo):
    repo.write("old.py", "a = 1\nb = 2\nc = 3\nd = 4\ne = 5\n")
    repo.commit()
    repo.git("mv", "old.py", "moved.py")
    repo.write("moved.py", "a = 1\nb = 2\nc = 3\nd = 4\ne = 50\n")
    repo.write("fresh.py", "x = 1\n")
    touched = changes(["moved.py", "fresh.py"])
    assert touched.lines["moved.py"] == {5}
    assert touched.touches("fresh.py", 1) and "fresh.py" in touched.new_files


def test_from_ref_uses_the_merge_base(repo, monkeypatch):
    repo.write("m.py", "a = 1\n")
    repo.commit()
    base = repo.git("rev-parse", "HEAD").strip()
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("m.py", "a = 1\nb = 2\n")
    repo.commit()
    repo.git("checkout", "-q", "main")
    repo.write("other.py", "z = 1\n")
    repo.commit()
    repo.git("checkout", "-q", "feature")
    monkeypatch.setenv("PRE_COMMIT_FROM_REF", "main")
    monkeypatch.setenv("PRE_COMMIT_TO_REF", "HEAD")
    assert base_commit() == base
    assert changes(["m.py"]).lines["m.py"] == {2}


def test_files_mode_and_empty_repository_count_every_line(repo, monkeypatch):
    repo.write("m.py", "a = 1\n")
    assert changes(["m.py"]).everything
    repo.commit()
    monkeypatch.setenv("QA_GATES_MODE", "files")
    assert changes(["m.py"]).touches("m.py", 1)


def test_files_at_reads_the_commit_not_the_working_tree(repo):
    repo.write("pkg/a.py", "a = 1\n")
    repo.write("pkg/notes.txt", "not python\n")
    repo.commit()
    repo.write("pkg/a.py", "a = 2\n")
    assert files_at("HEAD", ["pkg"]) == {"pkg/a.py": "a = 1\n"}
