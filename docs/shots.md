# Before and after pictures: `qa-gates shots`

`qa-gates shots --base <ref>` photographs every screen a project lists, once on the old version and once on the new, compares the two pictures pixel by pixel and keeps the screens that changed, before and after side by side with each change framed.

```sh
pip install 'qa-gates[shots]' && playwright install chromium
qa-gates shots --base origin/main
```

## What a run does

1. **Two copies.** The old version is a temporary git worktree at the merge base of `--base` and `HEAD`. The new version is a copy of the working tree (tracked and untracked files, ignored files left out). Both run with the project's interpreter (`.venv/bin/python` when the project has one, else the interpreter qa-gates runs in) on free ports.
2. **The same data.** `prepare` runs in each copy. Every Python process of a copy starts with `random` and `uuid.uuid4` seeded the same way, `PYTHONHASHSEED=0`, and `datetime.now`, `utcnow`, `today` and `date.today` standing still at the run's start: random demo data and a form's default time come out the same on both sides.
3. **The old code.** Each copy's root comes first on `PYTHONPATH`, ahead of an editable install. Every Python process of a copy logs a file it opens from the working copy (apart from `.venv`); the run stops with exit code 1 when one did, naming the first file.
4. **Still pictures.** Chromium at each width, 900 px tall, full page. Animations, transitions and the caret are off, motion reduced, time zone UTC, the browser clock starts at the run's start and stops 10 minutes later before the picture, fonts and requests settle first (no request open for half a second). Each picture gets a fresh browser context.
5. **Compare.** Pixels that differ in any colour channel are grouped into regions; each region gets a red frame. A page that changed height is framed from its first differing row to the bottom. When the lower part of a frame is the old pixels moved up or down, that part is cut off and the change says "the rest moved down by N px". The crop keeps 48 px around the frame, at least 640 by 240 px and at most 1000 px tall, light gray past the end of the shorter picture; the full pages stay beside it.
6. **Taken twice.** A screen that differs is taken once more on both sides. When either side differs from its own first picture, the screen is listed as "not steady", with the place and its first and second picture, and its difference is set aside.
7. **New screens.** A page that cannot be opened, or answers 400 and up, on the old version and opens on the new one is a new screen: the after picture alone.
8. **Problems.** On the new version: HTTP status 400 and up, script errors, failed requests of the page and sideways scrolling, each marked "new" or "was there before" (the old version shows it too).

The servers, the worktree and the temporary folder are removed at the end, also after Ctrl+C, SIGTERM or a failure; the run stops only the process groups it started.

## Output

The folder `proofs/shots/` (`--output` to change it):

| File | Holds |
|---|---|
| `index.html` | Counts, the changed screens (each change before and after, the full pages framed), new screens, problems, screens not steady, the unchanged count. Opens from the file, fits a phone. |
| `sheet.png` | Every changed screen on one picture, numbered; `sheet-1.png`, `sheet-2.png` and on when one sheet passes 6000 px. A model reads this picture once. |
| `proof.md` | The pull request's Proof section: the counts and one captioned before and after picture per changed screen. |
| `shots.json` | The run and every screen: state, frames, HTTP status, problems, picture files. |

`--publish` pushes the pictures `proof.md` embeds to the branch `<branch>-proofs` on the GitHub `origin`, writes their `https://github.com/<owner>/<repo>/blob/<branch>-proofs/...?raw=true` links into `proof.md` and checks that each answers 200. Without it nothing leaves the machine. The link check reads without a login: `--publish` suits public repositories; on a private one the files are written and the check stops the run.

The terminal prints the screens, the pictures, the seconds, the changed screens by name, the problems and the files written. The exit code is 0 with or without changed screens, 1 when a prepare command fails, a server does not start, the login fails, a listed page or click target cannot be opened on the new version, or a copy read a file from the working copy, and 2 without the `shots` extra.

## The list

The project keeps its screens in `[tool.qa-gates.shots]` of `pyproject.toml`, or `[shots]` of `.qa-gates.toml`.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `serve` | shell command with `{port}` | required | Starts the project on that port, in the copy's root |
| `pages` | list | required | A path, a table `{path, name, click, login}`, or `{links = "/start/"}` |
| `prepare` | list of shell commands | `[]` | Run in each copy before the start: migrations, demo data |
| `widths` | list of whole numbers, at least 200 | `[1440, 390]` | Window widths in px |
| `languages` | list of language codes | none | Sent as the browser locale and `Accept-Language` |
| `login` | table `{page, fields}` | none | The login form's path, and per form field the NAME of the environment variable holding its value |

A page table takes `path`, a short `name` (default: the path), `click` (CSS selectors clicked in order, the first visible match of each) and `login = false` for a page seen without logging in. `{links = "/"}` stands for every same-site link on that start page, on either version, without logout, static, media and download links.
With `login`, the run fills each field, presses Enter in the last one and fails when the browser stays on the login page; a page that later lands on the login page fails too.

## Worked example

The reporting demo of django-slick-reporting, 35 pages behind the links of `/`, no login:

```toml
[shots]
prepare = ["python demo_proj/manage.py migrate --noinput", "python demo_proj/manage.py create_entries"]
serve = "python demo_proj/manage.py runserver 127.0.0.1:{port} --noreload"
pages = [{links = "/"}]
```

`qa-gates shots --base origin/develop` on a branch that replaces the dashboard's question box: 70 screens (35 pages at 1440 and 390 px), 144 pictures, 200 seconds. Changed: `/dashboard/ at 1440 px` and `/dashboard/ at 390 px`; the first change frames the question box and says "the rest moved up by 30 px". The same version against itself (`--base HEAD` on a clean tree): 70 of 70 identical, 183 seconds.

A list with login, Arabic and clicks:

```toml
[shots]
prepare = ["python demo/manage.py migrate --noinput", "python demo/manage.py create_demo_data"]
serve = "python demo/manage.py runserver 127.0.0.1:{port} --noreload"
languages = ["ar"]
login = {page = "/login/", fields = {username = "QA_USER", password = "QA_PASSWORD"}}
pages = [
    {path = "/login/", name = "login", login = false},
    "/",
    {path = "/", name = "my view panel", click = [".view-toggle"]},
]
```

## Limits

- A screen missing from the list is not seen.
- A changed number on a page shows as a difference.
- A chart that moved can redraw a few rows differently: those rows get their own small frame.
- The server's clock stands still only in Python processes: a time from the database server or from another language still moves.
- A fault that needs special data needs that data in the project's demo data.
- Both copies run on the interpreter and packages of the working copy: a change to the requirements shows only after they are installed.

Note: give `runserver` the `--noreload` flag and not the reloader, because the reloader's second process restarts on file events in the copy.
Note: point `prepare` at a database inside the project folder (SQLite in the copy) and not at a shared database server, because both copies prepare the same database there.
Note: extend `PYTHONPATH` in `serve` (`PYTHONPATH=demo:$PYTHONPATH`) and not replace it, because the copy's root on it keeps the old version on its own code.
