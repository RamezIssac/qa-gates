"""The pull request report: blast radius, changed-line and branch coverage, mutation testing on the changed lines, the public API.

`qa-gates report` runs the project's tests and writes one markdown comment; the reusable workflow posts it on the PR.
"""

import importlib.metadata
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import traceback
from collections import Counter
from pathlib import Path, PurePosixPath

from . import blast, blast_code, blast_docs, config, surface
from .callgraph import skipped_dir
from .git import added_lines, git

MARKER = "<!-- qa-gates report -->"
VENV = Path(".venv")
COVERAGE_PTH_VERSION = (7, 10)
OMIT = ("*/tests/*", "*/test_*.py", "*/*_tests.py", "*/conftest.py", "*/migrations/*", "*/.venv/*", "*/venv/*")
EXCLUDE = ("noxfile.py", "fabfile.py", "runtests.py")  # runner configuration, left out of coverage and mutation
PYTEST_CONFIG = (("pyproject.toml", "[tool.pytest"), ("setup.cfg", "[tool:pytest]"), ("tox.ini", "[pytest]"), ("pytest.ini", ""))
DRIVER = Path(__file__).with_name("mutation.py")
MAX_COMMENT = 65_000  # GitHub refuses comments over 65,536 characters
MAX_ADDON = 20_000
MAX_SURVIVORS, MAX_CELL = 40, 150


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


def source_files(lines, roots, exclude=EXCLUDE):
    """Return the changed .py files under roots that hold code: no tests, migrations, excluded globs or files without added lines."""
    inside = [PurePosixPath(root) for root in roots if root != "."]
    found = []
    for path, numbers in sorted(lines.items()):
        pure = PurePosixPath(path)
        if not numbers or pure.suffix != ".py" or not Path(path).exists() or surface.TEST_MODULE.match(pure.name):
            continue
        if any(map(skipped_dir, pure.parts[:-1])) or (inside and not any(pure.is_relative_to(root) for root in inside)):
            continue
        if not any(pure.match(glob) for glob in exclude):
            found.append(path)
    return found


def ensure(python, env, package, check):
    """Install this run's pinned version of package into the test interpreter unless the Python `check` exits 0 there."""
    if subprocess.run([python, "-c", check], env=env, capture_output=True, check=False).returncode == 0:
        return
    pinned = f"{package}=={importlib.metadata.version(package)}"
    subprocess.run([sys.executable, "-m", "pip", "--python", python, "install", "-q", pinned], check=True)


def measure(command, roots, exclude, workdir):
    """Run the tests with line and branch coverage in every Python process they start; return (exit code, coverage JSON or None)."""
    rcfile, data_file, report_file = Path(workdir, "coveragerc"), Path(workdir, ".coverage"), Path(workdir, "coverage.json")
    sources, omit = "\n    ".join(str(Path(root).absolute()) for root in roots), "\n    ".join([*OMIT, *(f"*/{glob}" for glob in exclude)])
    settings = f"branch = true\nparallel = true\nconcurrency = multiprocessing,thread\nrelative_files = true\ndata_file = {data_file}\n"
    rcfile.write_text(f"[run]\n{settings}source =\n    {sources}\nomit =\n    {omit}\n", encoding="utf-8")
    python, env = test_environment()
    ensure(python, env, "coverage", f"import coverage, sys; sys.exit(coverage.version_info < {COVERAGE_PTH_VERSION})")
    print(f"qa-gates report: running the tests under coverage: {command}", flush=True)
    tests = subprocess.run(command, shell=True, env={**env, "COVERAGE_PROCESS_START": str(rcfile)}, check=False)
    tool = [sys.executable, "-m", "coverage"]
    subprocess.run([*tool, "combine", "-q", f"--rcfile={rcfile}"], check=False)
    subprocess.run([*tool, "json", "-q", f"--rcfile={rcfile}", "-o", str(report_file)], check=False)
    return tests.returncode, json.loads(report_file.read_text(encoding="utf-8")) if report_file.exists() else None


def changed_coverage(data, lines, files):
    """Return [(path, executable changed lines, the ones not run, changed-line branches, the ones not taken)] per measured file."""
    rows = []
    for path in files:
        measured = data["files"].get(path)
        if measured:
            executable = (set(measured["executed_lines"]) | set(measured["missing_lines"])) & lines[path]
            arcs = {kind: {tuple(arc) for arc in measured.get(kind, []) if arc[0] in lines[path]} for kind in ("executed_branches", "missing_branches")}
            missed = arcs["missing_branches"]
            rows.append((path, executable, executable & set(measured["missing_lines"]), arcs["executed_branches"] | missed, missed))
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


def ratio(part, whole):
    """Render part of whole as `**50.0%** (1 of 2)`; nothing to measure is 100%, as coverage.py reports it."""
    return f"**{100 * part / whole if whole else 100:.1f}%** ({part} of {whole})"


def coverage_section(data, rows, minimum=None, branch_minimum=None):
    """Return (markdown lines, below a minimum) for changed-line, changed-branch and total coverage."""
    if data is None:
        return ["### Coverage", "", "No coverage data, see the job log."], minimum is not None or branch_minimum is not None
    totals = data["totals"]
    total = f"total {ratio(totals['covered_lines'], totals['num_statements'])} statements"
    total += f", {ratio(totals['covered_branches'], totals['num_branches'])} branches" if totals.get("num_branches") else ""
    executable, branches = (sum(len(row[index]) for row in rows) for index in (1, 3))
    if not executable:
        return ["### Coverage", "", f"Changed lines: no executable source lines changed; {total}."], False
    run, taken = executable - sum(len(row[2]) for row in rows), branches - sum(len(row[4]) for row in rows)
    found = [("changed lines", run, executable, minimum), ("changed branches", taken, branches, branch_minimum)]
    below = [f"Below the {floor:g}% minimum for {name}." for name, part, whole, floor in found if floor is not None and whole and 100 * part / whole < floor]
    branch_text = f", changed branches {ratio(taken, branches)}" if branches else ""
    lines = ["### Coverage", "", " ".join([f"Changed lines {ratio(run, executable)}{branch_text}; {total}.", *below]), ""]
    lines += ["| File | Changed lines run | Not run | Changed branches taken |", "|---|---|---|---|"]
    for path, changed, missing, arcs, missed in rows:
        taken_text = f"{len(arcs) - len(missed)} of {len(arcs)}" if arcs else ""
        lines += [f"| `{path}` | {len(changed) - len(missing)} of {len(changed)} | {spans(missing)} | {taken_text} |"] if changed else []
    return lines, bool(below)


def pytest_args(command):
    """Return the arguments after pytest when command runs pytest (`pytest ...`, `python -m pytest ...`), else None."""
    words = shlex.split(command)
    if words and Path(words[0]).name == "pytest":
        return words[1:]
    if len(words) >= 3 and Path(words[0]).name.startswith("python") and words[1:3] == ["-m", "pytest"]:
        return words[3:]
    return None


def mutation_spec(lines, files, command):
    """Return the driver's settings: the changed lines, the top-level entries holding them, the rest of the tracked tree to copy."""
    roots = sorted({PurePosixPath(path).parts[0] for path in files})
    tracked = {PurePosixPath(path).parts[0] for path in git("ls-files", "-z").decode().split("\0") if path}
    return {"lines": {path: sorted(lines[path]) for path in files}, "roots": roots, "also_copy": sorted(tracked - set(roots) - {"mutants"}),
            "pytest_args": pytest_args(command), "command": command}


def stop(process):
    """Interrupt the driver's process group, mutmut saves the mutants it finished; kill it after 30 seconds."""
    os.killpg(process.pid, signal.SIGINT)
    try:
        process.wait(timeout=30)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()


def mutate(spec, minutes):
    """Run mutmut 3 through the driver in the test interpreter for at most minutes; return (exit code or None when stopped, mutants)."""
    python, env = test_environment()
    env.pop("MUTANT_UNDER_TEST", None)  # a report run inside another mutmut run starts clean
    version = importlib.metadata.version("mutmut")
    ensure(python, env, "mutmut", f"import importlib.metadata as m, sys; sys.exit(m.version('mutmut') != {version!r})")
    shutil.rmtree("mutants", ignore_errors=True)
    with tempfile.TemporaryDirectory() as workdir:
        spec_file, found = Path(workdir, "spec.json"), Path(workdir, "mutants.json")
        spec_file.write_text(json.dumps(spec), encoding="utf-8")
        process = subprocess.Popen([python, str(DRIVER), "run", str(spec_file)], env=env, start_new_session=True)
        try:
            code = process.wait(timeout=minutes * 60)
        except subprocess.TimeoutExpired:
            code = None
            stop(process)
        subprocess.run([python, str(DRIVER), "results", str(spec_file), str(found)], env=env, check=False)
        mutants = json.loads(found.read_text(encoding="utf-8")) if found.exists() else None
    shutil.rmtree("mutants", ignore_errors=True)
    return code, mutants


def excerpt(old, new, context=16):
    """Trim the common start and end of a mutated line, keeping some context on each side."""
    start = len(os.path.commonprefix([old, new]))
    end = min(len(os.path.commonprefix([old[::-1], new[::-1]])), min(len(old), len(new)) - start)
    left, right = max(start - context, 0), max(end - context, 0)
    return tuple(("..." if left else "") + text[left:len(text) - right] + ("..." if right else "") for text in (old, new))


def cell(text):
    """Render one side of a mutant as a table cell: inline code, cut at MAX_CELL characters."""
    if not text:
        return "_(nothing)_"
    text = text if len(text) <= MAX_CELL else text[:MAX_CELL] + "..."
    return "`" + text.replace("|", "\\|").replace("`", "'") + "`"


def mutation_section(found):
    """Return markdown lines: mutant counts per status and up to MAX_SURVIVORS survivors with file:line, original and mutant."""
    if not found:
        return ["No mutants on the changed lines."]
    counts = Counter(mutant["status"] for mutant in found)
    survivors = sorted((m["path"], m["line"], m["original"], m["mutant"]) for m in found if m["status"] in ("survived", "no tests"))
    killed, timeout, not_run = counts["killed"], counts["timeout"], counts["not checked"]
    other = len(found) - killed - len(survivors) - timeout - not_run
    lines = [f"{len(found)} mutants on the changed lines: {len(survivors)} survived.", ""]
    lines += ["| Mutants | Killed | Survived | Timeout | Not run | Other |", "|---:|---:|---:|---:|---:|---:|"]
    lines += [f"| {len(found)} | {killed} | {len(survivors)} | {timeout} | {not_run} | {other} |"]
    if survivors:
        summary = f"{len(survivors)} surviving mutants: a missing test, or an equivalent mutant to mark with <code># pragma: no mutate</code>"
        lines += ["", f"<details><summary>{summary}</summary>", "", "| Location | Original | Mutant |", "|---|---|---|"]
        lines += [f"| `{path}:{line or '?'}` | {' | '.join(map(cell, excerpt(old, new)))} |" for path, line, old, new in survivors[:MAX_SURVIVORS]]
        lines += ["", f"{len(survivors) - MAX_SURVIVORS} more: rerun locally for the full list."] if len(survivors) > MAX_SURVIVORS else []
        lines += ["", "</details>"]
    return lines


def mutation_part(lines, files, command, minutes):
    """Return the markdown lines of mutation testing on the changed source lines, within a budget of minutes."""
    heading = ["### Mutation testing", ""]
    if not files:
        return [*heading, "No changed source lines to mutate.", ""]
    changed = sum(len(lines[path]) for path in files)
    print(f"qa-gates report: mutating {changed} changed lines in {len(files)} files, at most {minutes:g} minutes", flush=True)
    code, found = mutate(mutation_spec(lines, files, command), minutes)
    if found is None or (code not in (0, None) and found and all(mutant["status"] == "not checked" for mutant in found)):
        return [*heading, "mutmut stopped with an error, see the job log.", ""]
    print(f"qa-gates report: {len(found)} mutants on the changed lines", flush=True)
    stopped = [f"Stopped at the {minutes:g}-minute budget: the mutants it did not reach count as not run.", ""] if code is None else []
    return [*heading, *stopped, *mutation_section(found), ""]


def coverage_part(command, roots, lines, files, *, minimum, branch_minimum, exclude):
    """Return (markdown lines, below a minimum, tests failed) after running the tests under coverage."""
    with tempfile.TemporaryDirectory() as workdir:
        exit_code, data = measure(command, roots, exclude, workdir)
    rows = changed_coverage(data, lines, files) if data else []
    section, below = coverage_section(data, rows, minimum, branch_minimum)
    failed = [f"The tests exited with code {exit_code}: the numbers below are partial.", ""] if exit_code else []
    return [*failed, *section, ""], below, bool(exit_code)


def addon_part(command, base):
    """Return the add-on section: the command's stdout cut at MAX_ADDON characters; a failure becomes one line."""
    _python, env = test_environment()
    print(f"qa-gates report: add-on: {command}", flush=True)
    done = subprocess.run(command, shell=True, env={**env, "QA_GATES_BASE": base}, stdout=subprocess.PIPE, text=True, check=False)
    if done.returncode:
        return ["### Add-on", "", f"`{command}` exited with code {done.returncode}, see the job log.", ""]
    text = done.stdout.strip()
    if len(text) > MAX_ADDON:
        text = f"{text[:MAX_ADDON].rpartition(chr(10))[0]}\n\nCut at {MAX_ADDON:,} characters: run `{command}` for the rest."
    return [text, ""] if text else []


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
    """Write the report's markdown lines to output, cut on a line end to stay under GitHub's comment limit."""
    text = "\n".join(parts)
    if len(text) > MAX_COMMENT:
        text = f"{text[:MAX_COMMENT].rpartition(chr(10))[0]}\n\nCut at GitHub's comment limit: rerun locally for the full report."
    Path(output).write_text(text, encoding="utf-8")


def run(base_ref, *, test_command="", coverage=True, mutation=True, public=False, blast_radius=True, roots=(".",), minimum=None,  # pragma: no mutate
        branch_minimum=None, exclude=(), addon="", rerun="", minutes=30, output="qa-report.md"):
    """Write the report on the change since the merge base of base_ref and HEAD; 1 when a coverage minimum is not met.

    The blast radius and public API are read first, and each finished part is on disk before mutation starts.
    """
    base = git("merge-base", base_ref, "HEAD").decode().strip()
    lines, exclude = added_lines(base), (*EXCLUDE, *exclude)
    files, command = source_files(lines, roots, exclude), test_command or default_test_command()
    names = surface.diff(base, list(roots)) if public else None
    radius = blast_part(base, names, roots) if blast_radius else []
    parts, below, tests_failed = [MARKER, "## qa-gates report", "", f"Base `{base[:12]}`, tests: `{command}`.", "", *radius], False, False
    commit = os.environ.get("HEAD_SHA") or git("rev-parse", "HEAD").decode().strip()  # CI checks out a merge commit
    tail = [*([*surface.section(names), ""] if public else []), *(addon_part(addon, base) if addon else [])]
    tail += ["---", f"<sub>Commit `{commit[:7]}` against `{base_ref}` (merge base `{base[:7]}`). Rerun locally: `{rerun or f'qa-gates report --base {base_ref}'}`.</sub>"]
    if coverage:
        section, below, tests_failed = coverage_part(command, roots, lines, files, minimum=minimum, branch_minimum=branch_minimum, exclude=exclude)
        parts += section
        write_report(output, [*parts, *tail])
    if mutation:
        skipped = ["### Mutation testing", "", "Skipped: the tests fail without mutations.", ""]
        parts += skipped if tests_failed else mutation_part(lines, files, command, minutes)
    write_report(output, [*parts, *tail])
    print(f"qa-gates report: wrote {output}")
    return 1 if below else 0
