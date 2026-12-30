# Before and after pictures: `qa-gates shots`

`qa-gates shots --base <ref>` photographs every screen a project lists, once on the old version and once on the new, compares the two pictures pixel by pixel and keeps the screens that changed, before and after side by side with each change marked in red.

```sh
pip install 'qa-gates[shots]' && playwright install chromium
qa-gates shots --base origin/main
```

## What a run does

1. **Two copies.** The old version is a temporary git worktree at the merge base of `--base` and `HEAD`. The new version is a copy of the working tree (tracked and untracked files, ignored files left out). Both run with the project's interpreter (`.venv/bin/python` when the project has one, else the interpreter qa-gates runs in) on free ports.
2. **The same data.** `prepare` runs in each copy. Every Python process of a copy starts with `random` and `uuid.uuid4` seeded the same way, `PYTHONHASHSEED=0`, and `datetime.now`, `utcnow`, `today` and `date.today` standing still at the run's start: random demo data and a form's default time come out the same on both sides.
3. **The old code.** Each copy's root comes first on `PYTHONPATH`, ahead of an editable install. Every Python process of a copy logs a file it opens from the working copy (apart from `.venv`); the run stops with exit code 1 when one did, naming the first file.
4. **Still pictures.** Chromium at each width, 900 px tall, full page. Animations, transitions and the caret are off, motion reduced, time zone UTC, the browser clock starts at the run's start and stops 10 minutes later before the picture, fonts and requests settle first (no request open for half a second). Each picture gets a fresh browser context.
5. **Compare.** Pixels that differ in any colour channel are grouped into regions; a region whose box lies inside another's is left to the outer one. In each region the rows of both pictures are matched in order, from the region's top to the page's end; a run of equal rows, such as blank space, counts once. What the match leaves over is a change, and the move of the matched rows after it reads "the rest moved down by N px". A changed screen has at least one mark: when no region leaves a change over, each region's box is marked. See [What gets a mark](#what-gets-a-mark).
6. **Marks.** A red line runs under each change (above it on a page's last rows), with a bar down its left side when the change is taller than 32 px. Where one side added or removed a part, or holds only blank rows against it, the other side gets a red arrow at the row where the part belongs. Changes whose crops overlap share one picture. A crop keeps 48 px around its changes, at least 640 by 240 px and at most 1000 px tall, light gray past the end of the shorter picture; the full pages stay beside it.
7. **Taken twice.** A screen that differs is taken once more on both sides. When either side differs from its own first picture, the screen is listed as "not steady", with the place and its first and second picture, and its difference is set aside. When a side cannot be opened the second time, the screen is failed, naming that side.
8. **New screens.** A page that cannot be opened, or answers 400 and up, on the old version and opens on the new one is a new screen: the after picture alone.
9. **Problems.** On the new version: HTTP status 400 and up, script errors, failed requests of the page and sideways scrolling, each marked "new" or "was there before" (the old version shows it too).

The servers, the worktree and the temporary folder are removed at the end, also after Ctrl+C, SIGTERM or a failure; the run stops only the process groups it started.

## Output

The folder `proofs/shots/` (`--output` to change it):

| File | Holds |
|---|---|
| `index.html` | Counts, the changed screens (each change before and after, the full pages marked), new screens, problems, failed screens with the reason, screens not steady, the unchanged count. Opens from the file, fits a phone. |
| `sheet.png` | Every changed screen on one picture, numbered; `sheet-1.png`, `sheet-2.png` and on when one sheet passes 6000 px. A model reads this picture once. |
| `proof.md` | The pull request's Proof section: the counts, one captioned before and after picture per changed screen, and each failed screen with the reason. |
| `shots.json` | The run and every screen: state, the regions that differ (`frames`), HTTP status, problems, picture files, and why a failed screen failed (`error`). |

`--publish` pushes the pictures `proof.md` embeds to the branch `<branch>-proofs` on the GitHub `origin`, writes their `https://github.com/<owner>/<repo>/blob/<branch>-proofs/...?raw=true` links into `proof.md` and checks that each answers 200. Without it nothing leaves the machine. The link check reads without a login: `--publish` suits public repositories; on a private one the files are written and the check stops the run.

The terminal prints the screens, the pictures, the seconds, the changed screens by name, the problems and the files written. The exit code is 0 with or without changed screens, 1 when a prepare command fails, a server does not start, the login fails, a listed page or click target cannot be opened on the new version, a screen that differs cannot be opened a second time, a screen's pictures cannot be saved, or a copy read a file from the working copy, and 2 without the `shots` extra. A failed screen leaves the other screens' pictures and every output file in place.

## What gets a mark

A part that only moved with the rest gets no mark; a part that changed does, also inside a part that moved. Two rules decide.

- **Lines on whole pixels.** A browser puts each line of text on whole pixels. In a part that moved, a line that moved one pixel more or less than the line above it moved with it. Lines that each move a pixel further, a third value, are a change: they grew taller.
- **Redrawn edges.** In a region where rows moved, a row counts as redrawn when each of its changed pixels mixes its old colour with the old colour of a pixel next to it (above, below, left or right), in one share for all three channels, give or take 3 levels. Rounded corners, borders, shadows and chart slices drawn a fraction of a pixel away look like this.

Worked example: the reporting demo's dashboard prints a JSON block with lines 17.14 px apart, and one change adds the line `"empty_group_row": null`. The lines under it move 17 or 18 px; at 390 px the code block also grew, so its rounded corners and the card's bottom edge are drawn up to 8 levels apart. Before these rules the picture held 6 frames at 1440 px and 8 at 390 px; now each width holds one mark, under the added line.

What the rules leave unmarked:

- A line that moved by itself one pixel inside a part that moved.
- In a region where rows moved, a change whose every pixel only mixes toward a neighbouring colour: a comma that turns into a full stop, a one-pixel border that turns a little paler.

A line that moved by itself while the lines around it stand still is marked, by one pixel too. So are a digit changed in a moved line, an added or removed line and a colour that is no mix of two old ones.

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

`qa-gates shots --base origin/develop` on a branch that replaces the dashboard's question box: 70 screens (35 pages at 1440 and 390 px), 146 pictures, 206 seconds. Changed: `/dashboard/ at 1440 px` and `/dashboard/ at 390 px`; each has one picture, with a mark under the question box and "the rest moved up by 30 px". The same version against itself (`--base HEAD` on a clean tree): 70 of 70 identical, 223 seconds.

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
- The marks leave out what [What gets a mark](#what-gets-a-mark) names.
- The server's clock stands still only in Python processes: a time from the database server or from another language still moves.
- A fault that needs special data needs that data in the project's demo data.
- Both copies run on the interpreter and packages of the working copy: a change to the requirements shows only after they are installed.

Note: give `runserver` the `--noreload` flag and not the reloader, because the reloader's second process restarts on file events in the copy.
Note: point `prepare` at a database inside the project folder (SQLite in the copy) and not at a shared database server, because both copies prepare the same database there.
Note: extend `PYTHONPATH` in `serve` (`PYTHONPATH=demo:$PYTHONPATH`) and not replace it, because the copy's root on it keeps the old version on its own code.
