"""The hook manifest: every entry parses, and this repository passes its own default gates in files mode."""

import re
import shlex
import subprocess
from pathlib import Path

import pytest
import yaml

from qa_gates.cli import build_parser, main

ROOT = Path(__file__).parent.parent
HOOKS = yaml.safe_load((ROOT / ".pre-commit-hooks.yaml").read_text())
SUFFIXES = {"python": ".py", "markdown": ".md", "rst": ".rst", "html": ".html"}


def test_every_entry_parses():
    for hook in HOOKS:
        program, *argv = shlex.split(hook["entry"])
        assert program == "qa-gates"
        assert build_parser().parse_args(argv).handler


@pytest.mark.parametrize("hook", [hook for hook in HOOKS if "gate" in hook["name"] and "opt-in" not in hook["name"]], ids=lambda hook: hook["id"])
def test_this_repository_passes_its_own_gates(hook, monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    monkeypatch.setenv("QA_GATES_MODE", "files")
    argv = shlex.split(hook["entry"])[1:]
    if hook.get("pass_filenames", True):
        tracked = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.split()
        suffixes = {SUFFIXES[kind] for kind in hook.get("types_or") or hook["types"]}
        argv += [path for path in tracked if Path(path).suffix in suffixes and not re.search(hook.get("exclude", "^$"), path)]
    with pytest.raises(SystemExit) as stopped:
        main(argv)
    assert stopped.value.code == 0, capsys.readouterr().out
