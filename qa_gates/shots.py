"""`qa-gates shots`: photograph the project's listed screens in the old and the new version and keep the ones that changed."""

import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import ExitStack, suppress
from dataclasses import dataclass, field
from pathlib import Path

from . import config
from .git import git
from .report import test_environment

INSTALL = "qa-gates shots needs its extra: pip install 'qa-gates[shots]' && playwright install chromium"
READY_SECONDS = 90
# Loaded through PYTHONPATH by every process of a copy: the same random numbers, uuid4 and clock, and a log of files read from the working copy.
SITECUSTOMIZE = '''import datetime, os, random, sys, uuid
random.seed(0)
_uuids = random.Random(0)
uuid.uuid4 = lambda: uuid.UUID(int=_uuids.getrandbits(128), version=4)
_now, _date, _datetime = float(os.environ["QA_GATES_SHOTS_NOW"]), datetime.date, datetime.datetime
class _Real(type):
    def __instancecheck__(cls, value):
        return isinstance(value, cls.__bases__[0])
    def __subclasscheck__(cls, other):
        return issubclass(other, cls.__bases__[0])
class _Date(_date, metaclass=_Real):
    today = classmethod(lambda cls: _date.fromtimestamp(_now))
class _DateTime(_datetime, metaclass=_Real):
    now = classmethod(lambda cls, tz=None: _datetime.fromtimestamp(_now, tz))
    today = classmethod(lambda cls: _datetime.fromtimestamp(_now))
    utcnow = classmethod(lambda cls: _datetime.fromtimestamp(_now, datetime.timezone.utc).replace(tzinfo=None))
datetime.date, datetime.datetime = _Date, _DateTime
_root, _log, *_skip = os.environ["QA_GATES_SHOTS_WATCH"].split(os.pathsep)
def _watch(event, args):
    path = os.fsdecode(args[0]) if event == "open" and isinstance(args[0], (str, bytes)) else ""
    if path.startswith(_root) and not path.startswith(tuple(_skip)) and path != _log:
        with open(_log, "a", encoding="utf-8") as log:
            log.write(path + "\\n")
sys.addaudithook(_watch)
'''


class Failure(Exception):
    """A server that does not start, a failed prepare command or a login that does not work: the run stops."""


@dataclass(frozen=True)
class Screen:
    """One picture to take on both sides: a page at one width in one language."""

    name: str
    path: str
    width: int
    language: str = ""
    click: tuple = ()
    login_page: str = ""

    @property
    def title(self):
        """Return the name a person reads, such as `/dashboard/ at 390 px, ar`."""
        return f"{self.name} at {self.width} px" + (f", {self.language}" if self.language else "")

    @property
    def key(self):
        """Return a file-name slug unique to the screen."""
        slug = re.sub(r"[^a-z0-9]+", "-", self.name.lower()).strip("-") or "home"
        return f"{slug}-{self.width}" + (f"-{self.language}" if self.language else "")


@dataclass
class Side:
    """One running version: its copy, environment, server and the login cookies per language."""

    name: str
    copy: Path
    env: dict
    log: Path
    port: int = 0
    states: dict = field(default_factory=dict)

    @property
    def url(self):
        """Return the server's address without a trailing slash."""
        return f"http://127.0.0.1:{self.port}"


@dataclass
class Result:
    """What the run found for one screen: its state, the two shots and the changed boxes."""

    screen: Screen
    state: str  # changed, unchanged, not steady, new screen, failed
    old: object
    new: object
    files: dict
    boxes: list = field(default_factory=list)
    unsteady: str = ""  # the side whose two pictures differ, its boxes in boxes and its second picture in files["again"]
    error: str = ""  # why a failed screen has no pictures


def run(base_ref, output="proofs/shots", publish=False):
    """Take the pictures, write the output folder and print the summary; return the exit code."""
    try:
        import PIL  # noqa: F401
        import playwright  # noqa: F401
    except ImportError:
        print(INSTALL, file=sys.stderr)
        return 2
    shots = config.load().shots
    if shots is None:
        raise SystemExit(f"qa-gates shots: no [tool.qa-gates.shots] table in {config.PYPROJECT} or {config.STANDALONE}")
    started, previous = time.time(), signal.signal(signal.SIGTERM, interrupt)
    try:
        with ExitStack() as stack:
            info, results = take(shots, base_ref, Path(output), stack)
            from . import shots_page

            written = shots_page.write(Path(output), results, {**info, "seconds": round(time.time() - started)}, publish=publish)
    except Failure as error:
        print(f"qa-gates shots: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("qa-gates shots: interrupted, servers and copies removed", file=sys.stderr)
        return 130
    finally:
        signal.signal(signal.SIGTERM, previous)
    print(summary(results, info, round(time.time() - started), written))
    return 1 if any(result.state == "failed" for result in results) else 0


def interrupt(signum, frame):
    """Turn SIGTERM into KeyboardInterrupt, the cleanup runs the same way as after Ctrl+C."""
    raise KeyboardInterrupt


def take(shots, base_ref, output, stack):
    """Start both versions, photograph every screen and return (info, results); stack undoes every step."""
    root = Path(git("rev-parse", "--show-toplevel").decode().strip())
    base = git("merge-base", base_ref, "HEAD").decode().strip()
    temp = Path(tempfile.mkdtemp(prefix="qa-gates-shots-"))
    stack.callback(shutil.rmtree, temp, True)
    start_time = int(time.time())
    sides = copies(root, base, temp, output, stack, start_time=start_time)
    for side in sides.values():
        prepare(side, shots.prepare)
    for side in sides.values():
        start(side, shots.serve, stack)
    from playwright.sync_api import sync_playwright

    from .shots_browser import Camera

    with sync_playwright() as playwright:
        camera = Camera(playwright, start_time * 1000)
        screens = expand(shots, camera, sides)
        results = [photograph(camera, sides, screen, temp, shots.login) for screen in screens]
        camera.close()
    check_reads(sides)
    head = git("rev-parse", "HEAD").decode().strip()
    return {"base_ref": base_ref, "base": base, "head": head, "root": str(root), "widths": list(shots.widths)}, results


def copies(root, base, temp, output, stack, *, start_time):
    """Return the two sides: a git worktree at base and a copy of the working tree, each with its own environment."""
    old, new = temp / "old", temp / "new"
    git("-C", str(root), "worktree", "add", "--detach", "--quiet", str(old), base)
    stack.callback(remove_worktree, root, old)
    snapshot(root, new, output)
    (temp / "hooks").mkdir()
    (temp / "hooks" / "sitecustomize.py").write_text(SITECUSTOMIZE, encoding="utf-8")
    python, env = test_environment()
    paths = project_paths(python, env, root)
    skip = [str(Path(python).parent.parent) + os.sep, str(temp) + os.sep]
    sides = {}
    for name, copy in (("old", old), ("new", new)):
        own = [str(copy / path) for path in paths]
        sides[name] = Side(name, copy, {
            **env, "PYTHONHASHSEED": "0", "QA_GATES_SHOTS_NOW": str(start_time), "PYTHONPATH": os.pathsep.join([str(temp / "hooks"), str(copy), *own]),
            "QA_GATES_SHOTS_WATCH": os.pathsep.join([str(root) + os.sep, str(temp / f"read-{name}.log"), *skip]),
        }, temp / f"server-{name}.log")
    return sides


def project_paths(python, env, root):
    """Return the interpreter's import paths inside the repository (an editable install, PYTHONPATH), relative to it."""
    listed = subprocess.run([python, "-c", "import sys; print('\\n'.join(sys.path))"], env=env, cwd=root, capture_output=True, text=True, check=True)
    venv = Path(python).parent.parent
    found = []
    for line in filter(None, listed.stdout.splitlines()):
        path = Path(line).resolve()
        if path.is_relative_to(root) and not path.is_relative_to(venv) and path != root:
            found.append(path.relative_to(root))
    return found


def snapshot(root, target, output):
    """Copy the working tree's tracked and untracked files, without ignored ones and the output folder, to target."""
    listed = git("-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard").decode().split("\0")
    skip = (root / output).resolve()
    for name in filter(None, listed):
        source = root / name
        if source.is_relative_to(skip) or source.resolve().is_relative_to(skip) or (source.is_dir() and not source.is_symlink()):
            continue
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.is_symlink():
            destination.symlink_to(os.readlink(source))
        elif source.exists():
            shutil.copy2(source, destination)


def remove_worktree(root, path):
    """Remove the temporary worktree at path, only that one."""
    subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(path)], capture_output=True, check=False)


def prepare(side, commands):
    """Run the prepare commands in the side's copy; raise Failure with the log's end when one fails."""
    for command in commands:
        with side.log.open("a", encoding="utf-8") as log:
            log.write(f"$ {command}\n")
            log.flush()
            process = subprocess.Popen(command, shell=True, cwd=side.copy, env=side.env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                code = process.wait()
            except BaseException:
                end(process)
                raise
        if code:
            raise Failure(f"prepare failed in the {side.name} copy: {command}\n{tail(side.log)}")


def start(side, command, stack):
    """Start the side's server on a free port and wait until it answers; raise Failure when it exits or stays silent."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        side.port = probe.getsockname()[1]
    with side.log.open("a", encoding="utf-8") as log:
        process = subprocess.Popen(command.format(port=side.port), shell=True, cwd=side.copy, env=side.env, stdout=log,
                                   stderr=subprocess.STDOUT, start_new_session=True)
    stack.callback(end, process)
    deadline = time.monotonic() + READY_SECONDS
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise Failure(f"the {side.name} server exited with code {process.returncode}\n{tail(side.log)}")
        try:
            urllib.request.urlopen(side.url + "/", timeout=5)
            return
        except urllib.error.HTTPError:
            return
        except OSError:
            time.sleep(0.3)
    raise Failure(f"the {side.name} server did not answer on port {side.port} within {READY_SECONDS} s\n{tail(side.log)}")


def end(process):
    """Stop the process group the run started: SIGTERM, then SIGKILL to what is left of it after the leader or 10 seconds."""
    with suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGTERM)
        with suppress(subprocess.TimeoutExpired):
            process.wait(timeout=10)
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def tail(path, lines=15):
    """Return the last lines of a log file."""
    return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]) if path.exists() else ""


def login_state(camera, side, login, language):
    """Return the side's login cookies for language, logging in on first use."""
    if language not in side.states:
        try:
            side.states[language] = camera.login(side.url, login, language)
        except RuntimeError as error:
            raise Failure(f"{side.name} version: {error}") from None
    return side.states[language]


def expand(shots, camera, sides):
    """Return the screens: every page entry (a links entry gives every link of its start page on either side) at each width and language."""
    languages, pages = shots.languages or ("",), []
    for page in shots.pages:
        if not page.links:
            pages.append(page)
            continue
        found = set()
        for side in sides.values():
            state = login_state(camera, side, shots.login, languages[0]) if shots.login and page.login else None
            found |= camera.links(side.url, page.path, languages[0], state)
        pages += [config.Page(path, path, login=page.login) for path in sorted(found)]
    login_page = shots.login.get("page", "")
    return [Screen(page.name, page.path, width, language, page.click, login_page if shots.login and page.login else "")
            for page in pages for width in shots.widths for language in languages]


def photograph(camera, sides, screen, folder, login):
    """Photograph screen on both sides, compare, and take it once more on both sides when it differs."""
    from PIL import Image

    from .shots_compare import frames

    def take_both(round_):
        files = {name: folder / f"{screen.key}-{name}{round_}.png" for name in sides}
        states = {name: login_state(camera, side, login, screen.language) if screen.login_page else None for name, side in sides.items()}
        return files, {name: camera.shoot(side.url, screen, files[name], states[name]) for name, side in sides.items()}

    files, shots = take_both("")
    if shots["new"].error:
        return Result(screen, "failed", shots["old"], shots["new"], files, error=f"the new version could not be opened: {shots['new'].error}")
    if shots["old"].error or shots["old"].status >= 400 > shots["new"].status:
        return Result(screen, "new screen", shots["old"], shots["new"], files)
    images = {name: Image.open(path).convert("RGB") for name, path in files.items()}
    boxes = frames(images["old"], images["new"])
    if not boxes:
        return Result(screen, "unchanged", shots["old"], shots["new"], files)
    again, retaken = take_both("-again")
    for name in sides:
        if retaken[name].error:
            return Result(screen, "failed", shots["old"], shots["new"], files, error=f"the {name} version could not be opened again: {retaken[name].error}")
    for name in sides:
        moved = frames(images[name], Image.open(again[name]).convert("RGB"))
        if moved:
            return Result(screen, "not steady", shots["old"], shots["new"], {**files, "again": again[name]}, moved, unsteady=name)
    return Result(screen, "changed", shots["old"], shots["new"], files, boxes)


def check_reads(sides):
    """Raise Failure when a process of either copy read a file from the working copy, such as code through an editable install."""
    for side in sides.values():
        log = Path(side.env["QA_GATES_SHOTS_WATCH"].split(os.pathsep)[1])
        if log.exists():
            read = sorted(set(log.read_text(encoding="utf-8").splitlines()))
            raise Failure(f"the {side.name} copy read {len(read)} files from the working copy, first {read[0]}")


def summary(results, info, seconds, written):
    """Return the terminal summary: screens, changed ones by name, problems, seconds and the files written."""
    count = {state: [r for r in results if r.state == state] for state in ("changed", "new screen", "not steady", "failed", "unchanged")}
    problems = [problem for result in results for problem in result_problems(result)]
    pictures = sum(2 + 2 * (result.state in ("changed", "not steady")) for result in results)
    lines = [f"qa-gates shots: {len(results)} screens, {pictures} pictures, {seconds} s, base {info['base'][:12]}"]
    for state, found in count.items():
        names = "" if state == "unchanged" else ": " + ", ".join(result.screen.title + (f" ({result.error})" if result.error else "") for result in found)
        lines.append(f"  {state} {len(found)}{names if found else ''}")
    new = sum(problem["new"] for problem in problems)
    lines.append(f"  problems {len(problems)}: {new} new, {len(problems) - new} were there before")
    lines += [f"  {path}" for path in written]
    return "\n".join(lines)


def result_problems(result):
    """Return the new version's problems on the screen, each marked new or there before (seen on the old version too)."""
    if result.new is None:
        return []
    before = set(result.old.problems()) if result.old and not result.old.error else set()
    found = [{"kind": kind, "detail": detail, "new": (kind, detail) not in before} for kind, detail in result.new.problems()]
    if result.new.error:
        found.append({"kind": "cannot open", "detail": result.new.error, "new": True})
    return found
