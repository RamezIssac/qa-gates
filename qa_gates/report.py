"""The pull request report: blast radius, changed-line and total coverage, mutation testing on the changed lines, the public API.

`qa-gates report` runs the project's tests and writes one markdown comment; the reusable workflow posts it on the PR.
"""

import importlib.metadata
import json
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import traceback
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path, PurePosixPath

from . import blast, blast_code, blast_docs, config, surface
from .callgraph import skipped_dir
from .git import added_lines, git

MARKER = "<!-- qa-gates report -->"
VENV = Path(".venv")
COVERAGE_PTH_VERSION = (7, 10)
OMIT = ("*/tests/*", "*/test_*.py", "*/*_tests.py", "*/conftest.py", "*/migrations/*", "*/.venv/*", "*/venv/*")
MUTANT_STATUS = {"failure": "survived", "error": "timeout", "skipped": "untested"}
PYTEST_CONFIG = (("pyproject.toml", "[tool.pytest"), ("setup.cfg", "[tool:pytest]"), ("tox.ini", "[pytest]"), ("pytest.ini", ""))


def default_test_command():
    """Pick the test command: runtests.py, else pytest when configured, else Django's manage.py test, else pytest."""
    if Path("runtests.py").exists():
        return "python runtests.py"
    configured = any(Path(name).exists() and marker in Path(name).read_text(encoding="utf-8") for name, marker in PYTEST_CONFIG)
    if configured or Path("conftest.py").exists() or not Path("manage.py").exists():
        return "python -m pytest"
    return "python manage.py test"


def test_environment():
    """Return (python, env) for the tests: the project's .venv when it has one, else this interpreter, first on PATH."""
    python = (VENV / "bin" / "python").absolute() if (VENV / "bin" / "python").exists() else Path(sys.executable)
    env = {**os.environ, "PATH": f"{python.parent}{os.pathsep}{os.environ.get('PATH', '')}"}
    if python.parent.parent == VENV.absolute():
        env["VIRTUAL_ENV"] = str(VENV.absolute())
    return str(python), env


def source_files(lines, roots):
    """Return the changed .py files under roots that hold code: no tests, migrations or files without added lines."""
    inside = [PurePosixPath(root) for root in roots if root != "."]
    found = []
    for path, numbers in sorted(lines.items()):
        pure = PurePosixPath(path)
        if not numbers or pure.suffix != ".py" or not Path(path).exists() or surface.TEST_MODULE.match(pure.name):
            continue
        if any(map(skipped_dir, pure.parts[:-1])) or (inside and not any(pure.is_relative_to(root) for root in inside)):
            continue
        found.append(path)
    return found


def ensure_coverage(python, env):
    """Install this run's pinned coverage into the test interpreter unless it already has 7.10 or later (its .pth hook)."""
    check = f"import coverage, sys; sys.exit(coverage.version_info < {COVERAGE_PTH_VERSION})"
    if subprocess.run([python, "-c", check], env=env, capture_output=True, check=False).returncode == 0:
        return
    pinned = f"coverage=={importlib.metadata.version('coverage')}"
    subprocess.run([sys.executable, "-m", "pip", "--python", python, "install", "-q", pinned], check=True)


def measure(command, roots, workdir):
    """Run the tests with coverage in every Python process they start; return (test exit code, coverage JSON or None)."""
    rcfile, data_file, report_file = Path(workdir, "coveragerc"), Path(workdir, ".coverage"), Path(workdir, "coverage.json")
    sources, omit = "\n    ".join(roots), "\n    ".join(OMIT)
    settings = f"parallel = true\nconcurrency = multiprocessing,thread\nrelative_files = true\ndata_file = {data_file}\nsource =\n    {sources}\nomit =\n    {omit}\n"
    rcfile.write_text(f"[run]\n{settings}", encoding="utf-8")
    python, env = test_environment()
    ensure_coverage(python, env)
    print(f"qa-gates report: running the tests under coverage: {command}", flush=True)
    tests = subprocess.run(command, shell=True, env={**env, "COVERAGE_PROCESS_START": str(rcfile)}, check=False)
    tool = [sys.executable, "-m", "coverage"]
    subprocess.run([*tool, "combine", "-q", f"--rcfile={rcfile}"], check=False)
    subprocess.run([*tool, "json", "-q", f"--rcfile={rcfile}", "-o", str(report_file)], check=False)
    return tests.returncode, json.loads(report_file.read_text(encoding="utf-8")) if report_file.exists() else None


def changed_coverage(data, lines, files):
    """Return [(path, executable changed lines, the ones not run)] for the changed files coverage measured."""
    rows = []
    for path in files:
        measured = data["files"].get(path)
        if measured:
            executable = (set(measured["executed_lines"]) | set(measured["missing_lines"])) & lines[path]
            rows.append((path, executable, executable & set(measured["missing_lines"])))
    return rows


def spans(numbers):
    """Render sorted line numbers as ranges: 3, 5-7, 10."""
    found = []
    for number in sorted(numbers):
        if found and number == found[-1][1] + 1:
            found[-1][1] = number
        else:
            found.append([number, number])
    return ", ".join(str(first) if first == last else f"{first}-{last}" for first, last in found)


def coverage_section(data, rows, minimum):
    """Return (markdown lines, below minimum) for changed-line and total coverage."""
    if data is None:
        return ["### Coverage", "", "No coverage data, see the job log."], minimum is not None
    run = sum(len(executable - missing) for _path, executable, missing in rows)
    executable = sum(len(executable) for _path, executable, _missing in rows)
    totals = data["totals"]
    total = f"total **{totals['percent_covered']:.1f}%** ({totals['covered_lines']} of {totals['num_statements']} statements)"
    if not executable:
        return ["### Coverage", "", f"Changed lines: no executable source lines changed; {total}."], False
    percent = 100 * run / executable
    below = minimum is not None and percent < minimum
    verdict = f" Below the {minimum:g}% minimum for changed lines." if below else ""
    lines = ["### Coverage", "", f"Changed lines **{percent:.1f}%** ({run} of {executable}); {total}.{verdict}", ""]
    lines += ["| File | Changed lines run | Not run |", "|---|---|---|"]
    for path, changed, missing in rows:
        lines += [f"| `{path}` | {len(changed) - len(missing)} of {len(changed)} | {spans(missing)} |"] if changed else []
    return lines, below


def mutate(base, files, command, minutes):
    """Run mutmut 2 on the lines the change adds in files for at most minutes; return its exit code, None when stopped.

    The sources are restored afterwards and mutmut's `.bak` copies removed, also when it is stopped mid-mutant.
    """
    originals = {path: Path(path).read_bytes() for path in files}
    with tempfile.NamedTemporaryFile("wb", suffix=".patch", delete=False) as patch:
        patch.write(git("diff", "-U0", "--no-ext-diff", "--no-color", base, "--", *files))
    _python, env = test_environment()
    runner = f"sh -c {shlex.quote(command + ' || exit 1')}"
    mutmut = [sys.executable, "-m", "mutmut", "run", "--paths-to-mutate", ",".join(files), "--use-patch-file", patch.name]
    process = subprocess.Popen([*mutmut, "--runner", runner, "--CI", "--no-progress"], env=env, start_new_session=True)
    try:
        return process.wait(timeout=minutes * 60)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        return None
    finally:
        os.unlink(patch.name)
        for path, original in originals.items():
            if Path(path).read_bytes() != original:
                Path(path).write_bytes(original)
            Path(f"{path}.bak").unlink(missing_ok=True)


def mutants(lines):
    """Return [(path, line, status, diff)] from mutmut's cache for the mutants on the changed lines; none without a cache.

    mutmut may print a cache notice before the XML.
    """
    command = [sys.executable, "-m", "mutmut", "junitxml", "--untested-policy", "skipped"]
    junit = subprocess.run(command, capture_output=True, text=True, check=False)
    start = junit.stdout.find("<?xml")
    cases = ET.fromstring(junit.stdout[start:]).iter("testcase") if junit.returncode == 0 and start >= 0 else ()
    found = []
    for case in cases:
        path, line = os.path.normpath(case.get("file")), int(case.get("line"))
        if line in lines.get(path, ()):
            status = next((name for tag, name in MUTANT_STATUS.items() if case.find(tag) is not None), "killed")
            failure = case.find("failure")
            found.append((path, line, status, failure.text.strip() if failure is not None and failure.text else ""))
    return found


def mutation_section(found):
    """Return markdown lines: mutant counts per status and each survivor with its file:line and diff."""
    counts = Counter(status for _path, _line, status, _diff in found)
    lines = ["### Mutation testing", ""]
    if not found:
        return [*lines, "No mutants on the changed lines."]
    summary = ", ".join(f"{counts[status]} {status}" for status in ("killed", "survived", "timeout", "untested"))
    lines.append(f"{len(found)} mutants on the changed lines: {summary}.")
    survivors = [(path, line, diff) for path, line, status, diff in found if status == "survived"]
    if survivors:
        lines += ["", "**Surviving mutants**: a missing test, or an equivalent mutant to mark with `# pragma: no mutate`.", ""]
    for path, line, diff in survivors:
        lines += [f"`{path}:{line}`", "", "```diff", diff, "```", ""]
    return lines


def coverage_part(command, roots, lines, files, minimum):
    """Return (markdown lines, below minimum, tests failed) after running the tests under coverage."""
    with tempfile.TemporaryDirectory() as workdir:
        exit_code, data = measure(command, roots, workdir)
    section, below = coverage_section(data, changed_coverage(data, lines, files) if data else [], minimum)
    failed = [f"The tests exited with code {exit_code}: the numbers below are partial.", ""] if exit_code else []
    return [*failed, *section, ""], below, bool(exit_code)


def mutation_part(base, lines, files, command, minutes):
    """Return the markdown lines of mutation testing on the changed source lines, within a budget of minutes."""
    heading = ["### Mutation testing", ""]
    if not files:
        return [*heading, "No changed source lines to mutate.", ""]
    changed = sum(len(lines[path]) for path in files)
    print(f"qa-gates report: mutating {changed} changed lines in {len(files)} files, at most {minutes:g} minutes", flush=True)
    exit_code = mutate(base, files, command, minutes)
    if exit_code == 1:
        return [*heading, "mutmut stopped with a fatal error, see the job log.", ""]
    found = mutants(lines)
    print(f"qa-gates report: {len(found)} mutants on the changed lines", flush=True)
    stopped = [f"Stopped at the {minutes:g}-minute budget: the mutants it did not reach count as untested.", ""] if exit_code is None else []
    section = mutation_section(found)
    return [*section[:2], *stopped, *section[2:], ""]


def blast_part(base, names, roots):
    """Return the Blast radius section; an error becomes one line, its traceback goes to the log and the job carries on."""
    try:
        change = blast.Change(base, config.load().blast_radius)
        names = surface.diff(base, list(roots)) if names is None else names
        return [*blast.render([*blast_code.facts(change, names), *blast_docs.facts(change)]), ""]
    except (Exception, SystemExit):
        traceback.print_exc()
        return ["### Blast radius", "", "Not computed, the error is in the job log.", ""]


def write_report(output, parts):
    """Write the report's markdown lines to output."""
    Path(output).write_text("\n".join(parts), encoding="utf-8")


def run(base_ref, *, test_command="", coverage=True, mutation=True, public=False, blast_radius=True, roots=(".",), minimum=None, minutes=30, output="qa-report.md"):  # pragma: no mutate
    """Write the report on the change since the merge base of base_ref and HEAD; 1 when changed-line coverage is under minimum.

    The blast radius and public API are read before mutmut touches the sources, and the coverage part is on disk before mutation starts.
    """
    base = git("merge-base", base_ref, "HEAD").decode().strip()
    lines = added_lines(base)
    files, command = source_files(lines, roots), test_command or default_test_command()
    names = surface.diff(base, list(roots)) if public else None
    radius = blast_part(base, names, roots) if blast_radius else []
    parts, below, tests_failed = [MARKER, "## qa-gates report", "", f"Base `{base[:12]}`, tests: `{command}`.", "", *radius], False, False
    api = [*surface.section(names), ""] if public else []
    if coverage:
        section, below, tests_failed = coverage_part(command, roots, lines, files, minimum)
        parts += section
        write_report(output, [*parts, *api])
    if mutation:
        skipped = ["### Mutation testing", "", "Skipped: the tests fail without mutations.", ""]
        parts += skipped if tests_failed else mutation_part(base, lines, files, command, minutes)
    write_report(output, [*parts, *api])
    print(f"qa-gates report: wrote {output}")
    return 1 if below else 0
