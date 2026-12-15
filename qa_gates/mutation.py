"""mutmut 3 on the changed lines, run by `qa-gates report` with the project's interpreter: `python mutation.py run|results SPEC`.

SPEC is a JSON file from the report: the changed lines, the copy list, and the pytest arguments or the shell test command.
This file imports only the standard library and mutmut, the project's interpreter has no qa_gates.
"""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

KILLED, SURVIVED, TIMEOUT = 1, 0, 36  # mutmut's exit codes for these statuses


def configure(spec):
    """Point mutmut at the changed lines: the report's settings first, then the project's [tool.mutmut], then mutmut's defaults."""
    from mutmut import configuration

    project = configuration._config_reader()
    overrides = {
        "source_paths": spec["roots"],
        "only_mutate": list(spec["lines"]),
        "also_copy": [*project("also_copy", []), *spec["also_copy"]],
        "mutate_only_covered_lines": True,
        "use_git_change_detection": False,
        "pytest_add_cli_args": spec["pytest_args"] or [],
    }
    configuration._config_reader = lambda: lambda key, default: overrides.get(key, project(key, default))
    configuration.reset_config()
    import mutmut.__main__ as cli
    from mutmut.code_coverage import CoverageInfo

    covered = {str(Path("mutants", path).absolute()): set(lines) for path, lines in spec["lines"].items()}
    cli.gather_coverage = lambda _runner, _files: CoverageInfo(covered_lines=covered)
    return cli


def run_tests(command, name, timeout=None):
    """Run the shell test command in mutants/ with mutant `name` active; return its exit code, TIMEOUT when it runs too long."""
    roots = [str(root.absolute()) for root in (Path("mutants"), Path("mutants/src")) if root.is_dir()]
    env = {**os.environ, "MUTANT_UNDER_TEST": name, "PYTHONPATH": os.pathsep.join(filter(None, [*roots, os.environ.get("PYTHONPATH")]))}
    quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    process = subprocess.Popen(command, shell=True, cwd="mutants", env=env, start_new_session=True, **quiet)
    try:
        return process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        return TIMEOUT
    except BaseException:  # the report's budget stop: the suite goes down with the driver
        os.killpg(process.pid, signal.SIGKILL)
        raise


def run_command(cli, command):
    """Generate the mutants with mutmut, then run the whole test command once per mutant; return 1 when the setup check fails."""
    from mutmut.mutation.data import SourceFileMutationData

    Path("mutants").mkdir(exist_ok=True)
    cli.copy_src_dir()
    cli.copy_also_copy_files()
    cli.store_lines_covered_by_tests()
    cli.create_mutants(os.cpu_count() or 4)
    started = time.monotonic()
    if run_tests(command, ""):
        print("qa-gates mutation: the tests fail in the mutants/ copy without a mutant", flush=True)
        return 1
    limit = 2 * (time.monotonic() - started) + 30
    if not run_tests(command, "fail"):
        print("qa-gates mutation: the tests pass with every mutated function failing, they do not import mutants/", flush=True)
        return 1
    for path in cli.walk_mutatable_files():
        data = SourceFileMutationData(path=path)
        data.load()
        for name in data.exit_code_by_key:
            code = run_tests(command, name.replace("__init__.", ""), limit)
            data.exit_code_by_key[name] = code if code == TIMEOUT else KILLED if code else SURVIVED
            data.save()
            print(f"qa-gates mutation: {name} exit {code}", flush=True)
    return 0


def run(spec):
    """Run mutmut on the changed lines: its own runner for pytest arguments, else the shell test command per mutant."""
    cli = configure(spec)
    if spec["pytest_args"] is None:
        return run_command(cli, spec["command"])
    try:
        cli.cli(["run"], standalone_mode=False)
    except SystemExit as stop:  # also 1 when no test reaches a mutant; the report reads the results
        print(f"qa-gates mutation: mutmut exited {stop.code}", flush=True)
        return stop.code if isinstance(stop.code, int) else 1
    return 0


def mutant_lines(name, path, lines):
    """Return (line, original, mutant) of one mutant: the changed line its diff removes, 0 when none matches."""
    from mutmut.mutation.diff_apply import get_diff_for_mutant

    body = get_diff_for_mutant(name, path=path).splitlines()[2:]
    removed = next((row[1:].strip() for row in body if row.startswith("-")), "")
    added = next((row[1:].strip() for row in body if row.startswith("+")), "")
    source = Path(path).read_text(encoding="utf-8").splitlines()
    return min((number for number in lines if number <= len(source) and source[number - 1].strip() == removed), default=0), removed, added


def results(spec, output):
    """Write [{path, status, line, original, mutant}] for the mutants on the changed lines; line and diff for survivors only."""
    configure(spec)
    from mutmut.mutation.data import SourceFileMutationData
    from mutmut.stats import status_by_exit_code

    found = []
    for path, lines in sorted(spec["lines"].items()):
        data = SourceFileMutationData(path=Path(path))
        if not Path(data.meta_path).exists():
            continue
        data.load()
        for name, code in data.exit_code_by_key.items():
            status = status_by_exit_code[code]
            line, original, mutant = mutant_lines(name, path, lines) if status in ("survived", "no tests") else (0, "", "")
            found.append({"path": path, "status": status, "line": line, "original": original, "mutant": mutant})
    Path(output).write_text(json.dumps(found), encoding="utf-8")
    return 0


if __name__ == "__main__":
    action, spec_file = sys.argv[1], sys.argv[2]
    spec = json.loads(Path(spec_file).read_text(encoding="utf-8"))
    sys.exit(run(spec) if action == "run" else results(spec, sys.argv[3]))
