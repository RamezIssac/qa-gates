"""Fixtures: a throwaway git repository the hooks run in, and a runner for the qa-gates command."""

import subprocess
import textwrap
from pathlib import Path

import pytest

from qa_gates.cli import main

HOOK_ENV = ("PRE_COMMIT_FROM_REF", "PRE_COMMIT_TO_REF", "QA_GATES_MODE")


class Repo:
    """A git repository in a temporary directory, which is the working directory while the test runs."""

    def __init__(self, root, capsys):
        self.root, self.capsys = root, capsys
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "qa@example.com")
        self.git("config", "user.name", "qa")
        self.git("config", "commit.gpgsign", "false")

    def git(self, *args):
        """Run git in the repository and return stdout."""
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True, check=True).stdout

    def write(self, path, source):
        """Write dedented source to path, creating parent directories."""
        target = Path(self.root, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(textwrap.dedent(source).lstrip("\n"), encoding="utf-8")

    def commit(self, message="change"):
        """Stage everything and commit it."""
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def run(self, *argv):
        """Run `qa-gates argv` and return (exit code, stdout)."""
        self.capsys.readouterr()
        with pytest.raises(SystemExit) as stopped:
            main([str(arg) for arg in argv])
        return stopped.value.code, self.capsys.readouterr().out


@pytest.fixture
def repo(tmp_path, monkeypatch, capsys):
    """A fresh git repository with the hook environment variables cleared."""
    for name in HOOK_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    return Repo(tmp_path, capsys)
