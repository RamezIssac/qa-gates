"""The shots list in the settings, pixel comparing and framing, and the output folder, without a browser."""

import json
import os
from html import escape
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageDraw

from qa_gates import cli, config, shots, shots_compare, shots_page
from qa_gates.shots_browser import Shot

LIST = {"serve": "python -m http.server {port}", "pages": ["/", {"path": "/a/", "name": "a tab", "click": ["#t"], "login": False}, {"links": "/"}]}


def page(size=(400, 600), color="white"):
    """Return a blank RGB picture."""
    return Image.new("RGB", size, color)


def painted(image, *boxes, color=(0, 0, 0)):
    """Return a copy of image with each box filled."""
    copy = image.copy()
    for box in boxes:
        ImageDraw.Draw(copy).rectangle((box[0], box[1], box[2] - 1, box[3] - 1), fill=color)
    return copy


def test_shots_list_defaults_and_entries():
    """A path string, a table with click and login, and a links entry; widths default to 1440 and 390."""
    found = config.parse({"shots": LIST}).shots
    assert found.widths == (1440, 390) and found.languages == () and found.prepare == () and found.login == {}
    assert found.pages == (config.Page("/", "/"), config.Page("/a/", "a tab", ("#t",), False), config.Page("/", "/", links=True))
    assert config.parse({}).shots is None


def test_shots_list_login_and_languages():
    """Login names its page and the environment variables per field; languages and prepare are lists of strings."""
    table = {**LIST, "languages": ["ar"], "prepare": ["make data"], "widths": [800],
             "login": {"page": "/login/", "fields": {"username": "QA_USER", "password": "QA_PASSWORD"}}}
    found = config.parse({"shots": table}).shots
    assert (found.languages, found.prepare, found.widths) == (("ar",), ("make data",), (800,))
    assert found.login == {"page": "/login/", "fields": {"username": "QA_USER", "password": "QA_PASSWORD"}}


@pytest.mark.parametrize(("change", "message"), [
    ({"colour": 1}, "unknown key shots.colour"),
    ({"serve": "python -m http.server"}, "shots.serve must be a shell command holding {port}"),
    ({"widths": [1440, 100]}, "shots.widths must be whole numbers of at least 200"),
    ({"widths": [True]}, "shots.widths must be whole numbers of at least 200"),
    ({"widths": []}, "shots.widths must be whole numbers of at least 200"),
    ({"pages": []}, "shots.pages must list at least one page"),
    ({"pages": ["dashboard"]}, "shots.pages 1: 'dashboard' must be a path starting with /"),
    ({"pages": [3]}, "shots.pages 1 must be a path or a table"),
    ({"pages": [{"path": "/", "links": "/"}]}, "shots.pages 1: give exactly one of path or links"),
    ({"pages": [{"name": "x"}]}, "shots.pages 1: give exactly one of path or links"),
    ({"pages": [{"links": "/", "click": ["#a"]}]}, "shots.pages 1: links takes no click or name"),
    ({"pages": [{"path": "/", "size": 1}]}, "unknown key shots.pages 1: size"),
    ({"pages": ["/", {"path": "/", "click": ["#a"]}]}, "shots.pages: name '/' is used twice"),
    ({"pages": [{"path": "/", "click": "#a"}]}, "shots.pages 1: click must be a list of strings"),
    ({"prepare": "make"}, "shots.prepare must be a list of strings"),
    ({"languages": [""]}, "shots.languages must be a list of strings"),
    ({"login": {"page": "/login/"}}, "shots.login needs page (a path) and fields"),
    ({"login": {"page": "login", "fields": {"u": "U"}}}, "shots.login needs page (a path) and fields"),
    ({"login": {"page": "/l/", "fields": {"u": ""}}}, "shots.login.fields.u must name an environment variable"),
    ({"login": {"page": "/l/", "fields": {"u": "U"}, "user": "x"}}, "unknown key shots.login.user"),
])
def test_shots_list_errors(change, message):
    """Each malformed part of the list names its key."""
    with pytest.raises(ValueError, match="^" + message.replace("(", r"\(").replace(")", r"\)").replace("{", r"\{").replace("}", r"\}")):
        config.parse({"shots": {**LIST, **change}})


def test_identical_pictures_have_no_frame():
    """The same picture twice gives no frame."""
    assert shots_compare.frames(page(), page()) == []


def test_one_change_gets_one_tight_frame():
    """A filled box gives exactly its own box, even a change of one colour unit in one channel."""
    assert shots_compare.frames(page(), painted(page(), (40, 50, 90, 70))) == [(40, 50, 90, 70)]
    assert shots_compare.frames(page(), painted(page(), (10, 20, 11, 21), color=(255, 255, 254))) == [(10, 20, 11, 21)]


def test_distant_changes_get_their_own_frames_and_near_ones_share_one():
    """Two changes far apart give two frames top to bottom; two a few pixels apart give one."""
    apart = painted(page(), (300, 500, 320, 520), (10, 10, 30, 30))
    assert shots_compare.frames(page(), apart) == [(10, 10, 30, 30), (300, 500, 320, 520)]
    near = painted(page(), (10, 10, 30, 30), (40, 10, 60, 30))
    assert shots_compare.frames(page(), near) == [(10, 10, 60, 30)]


def test_grouping_reach_is_gap_cells():
    """Cells GAP apart join, cells GAP + 1 apart stay separate."""
    assert len(shots_compare.groups({(0, 0), (shots_compare.GAP, shots_compare.GAP)})) == 1
    assert len(shots_compare.groups({(0, 0), (shots_compare.GAP + 1, 0)})) == 2


def test_a_page_that_grew_is_framed_from_the_first_row_that_differs():
    """A longer page is framed full width from its first differing row, or from the old bottom when the top is the same."""
    assert shots_compare.frames(page(), painted(page((400, 800)), (0, 120, 5, 125))) == [(0, 120, 400, 800)]
    assert shots_compare.frames(page(), page((400, 800))) == [(0, 600, 400, 800)]
    assert shots_compare.grown(page((400, 600)), page((420, 600))) == (0, 0, 420, 600)


def test_crop_box_keeps_space_around_and_stays_inside():
    """A crop pads the frame, widens and heightens it to the minimum and stays inside the picture."""
    assert shots_compare.crop_box((700, 400, 800, 450), (1440, 2000)) == (430, 352, 1070, 592)
    assert shots_compare.crop_box((0, 0, 20, 20), (300, 100)) == (0, 0, 300, 100)
    assert shots_compare.crop_box((1400, 10, 1440, 20), (1440, 2000)) == (800, 0, 1440, 240)
    assert shots_compare.crop_box((0, 0, 1440, 5000), (1440, 5000))[3] == shots_compare.MAX_CROP_HEIGHT


def test_crops_are_marked_and_cover_the_same_area():
    """Both crops of a change are the same size and carry the red mark."""
    before, after = page((900, 900)), painted(page((900, 900)), (400, 400, 450, 450))
    (left, right, group), = shots_compare.crops(before, after, shots_compare.moves(before, after, [(400, 400, 450, 450)]))
    assert left.size == right.size == (640, 240) and len(group) == 1
    assert shots_compare.MARK in {color for _, color in left.getcolors(10_000)}


def test_sheets_split_when_too_tall():
    """Rows go on one sheet up to SHEET_HEIGHT, then on a new sheet; a wide picture is fitted to SHEET_WIDTH."""
    tall = page((3200, 4000))
    found = shots_compare.sheets([("1", tall), ("2", tall), ("3", tall), ("4", tall)])
    assert [sheet.width for sheet in found] == [shots_compare.SHEET_WIDTH] * len(found) and len(found) == 2
    assert all(sheet.height <= shots_compare.SHEET_HEIGHT for sheet in found)
    assert shots_compare.sheets([]) == []


def test_side_by_side_and_fit():
    """Before and after sit next to each other under their labels; fit keeps proportions and leaves small pictures alone."""
    joined = shots_compare.side_by_side(page((100, 50)), page((120, 80)), gap=10)
    assert joined.width == 230 and joined.height == 80 + shots_compare.label("x", 10).height
    assert shots_compare.fit(page((3200, 1000)), 1600).size == (1600, 500)
    assert shots_compare.fit(page((300, 100)), 1600).size == (300, 100)


SCREEN = shots.Screen("/dashboard/", "/dashboard/", 390, "ar")


def result(state, folder, boxes=(), old=None, new=None):
    """Return a Result whose two pictures exist in folder."""
    files = {"old": folder / "old.png", "new": folder / "new.png"}
    page().save(files["old"])
    painted(page(), *boxes).save(files["new"])
    unsteady = "old" if state == "not steady" else ""
    files = {**files, "again": files["new"]} if unsteady else files
    return shots.Result(SCREEN, state, old or Shot(200), new or Shot(200), files, list(boxes), unsteady)


def test_screen_title_and_key():
    """The title names page, width and language; the key is a file-safe slug."""
    assert SCREEN.title == "/dashboard/ at 390 px, ar" and SCREEN.key == "dashboard-390-ar"
    assert shots.Screen("/", "/", 1440).key == "home-1440" and shots.Screen("/", "/", 1440).title == "/ at 1440 px"


def test_problems_are_marked_new_or_there_before(tmp_path):
    """A problem the old version showed too is there before; one only the new version shows is new."""
    old, new = Shot(200, errors=["boom"]), Shot(404, errors=["boom"], failed=["500 /x.js"], wide=12)
    found = shots.result_problems(result("changed", tmp_path, old=old, new=new))
    assert [(item["kind"], item["new"]) for item in found] == [
        ("status", True), ("script error", False), ("failed request", True), ("sideways scrolling", True)]
    assert shots.result_problems(result("failed", tmp_path, new=Shot(error="Timeout"))) == [
        {"kind": "cannot open", "detail": "Timeout", "new": True}]


INFO = {"base_ref": "origin/main", "base": "a" * 40, "head": "b" * 40, "root": ".", "widths": [390], "seconds": 7}


def test_output_folder(tmp_path):
    """A changed screen gets marked full pages, crops, a pair picture, a sheet, the proof section and the record."""
    results = [result("changed", tmp_path, [(40, 50, 90, 70)], new=Shot(200, wide=5)), result("unchanged", tmp_path),
               result("not steady", tmp_path, [(1, 1, 2, 2)])]
    out = tmp_path / "out"
    written = shots_page.write(out, results, INFO)
    assert [path.name for path in written] == ["index.html", "sheet.png", "proof.md", "shots.json"]
    assert sorted(path.name for path in (out / "img").iterdir() if path.name.startswith("01-")) == [
        "01-dashboard-390-ar-after.png", "01-dashboard-390-ar-before.png", "01-dashboard-390-ar-change-1-after.png",
        "01-dashboard-390-ar-change-1-before.png", "01-dashboard-390-ar-pair.png"]
    assert (out / "img" / "02-dashboard-390-ar-change-1-before.png").exists()
    proof = (out / "proof.md").read_text(encoding="utf-8")
    assert proof.startswith("## Proof\n\nBefore and after pictures by `qa-gates shots --base origin/main`: 3 screens (1 pages at 390 px), 1 changed, 1 unchanged, 1 new problems.")
    assert "![/dashboard/ at 390 px, ar, before and after](img/01-dashboard-390-ar-pair.png)" in proof
    assert "| /dashboard/ at 390 px, ar | sideways scrolling | 5 px wider than the window |" in proof
    html = (out / "index.html").read_text(encoding="utf-8")
    for text in ("<h2>Changed screens</h2>", "1 place changed", "<h2>Problems on the new version</h2>", "<h2>Not steady</h2>", "the old version differed from itself in 1 place", "Change 1: x 1 to 2, y 1 to 2", "First take",
                 "1 screens look the same before and after", 'href="sheet.png"', "@media (max-width:720px)"):
        assert text in html
    record = json.loads((out / "shots.json").read_text(encoding="utf-8"))
    assert [screen["state"] for screen in record["screens"]] == ["changed", "unchanged", "not steady"]
    assert record["screens"][0]["frames"] == [[40, 50, 90, 70]]


def test_output_folder_without_changes_and_a_new_screen(tmp_path):
    """A new screen shows its after picture alone; a second run removes the pictures of the first."""
    out = tmp_path / "out"
    (out / "img").mkdir(parents=True)
    (out / "img" / "stale.png").write_bytes(b"")
    (out / "sheet-3.png").write_bytes(b"")
    shots_page.write(out, [result("new screen", tmp_path, old=Shot(error="404"))], INFO)
    assert sorted(path.name for path in (out / "img").iterdir()) == ["01-dashboard-390-ar-after.png", "01-dashboard-390-ar-pair.png"]
    assert not (out / "sheet-3.png").exists() and "new screen, no before" in (out / "index.html").read_text(encoding="utf-8")
    shots_page.write(out, [result("unchanged", tmp_path)], INFO)
    assert not list(out.glob("sheet*.png")) and "None: every screen looks the same" in (out / "index.html").read_text(encoding="utf-8")


def test_summary_lists_changed_screens_by_name(tmp_path):
    """The terminal summary counts screens and pictures and names the changed ones."""
    results = [result("changed", tmp_path, [(1, 1, 5, 5)]), result("unchanged", tmp_path)]
    text = shots.summary(results, INFO, 9, [Path("proofs/shots/index.html")])
    assert text.splitlines()[:3] == ["qa-gates shots: 2 screens, 6 pictures, 9 s, base aaaaaaaaaaaa", "  changed 1: /dashboard/ at 390 px, ar", "  new screen 0"]
    assert "  problems 0: 0 new, 0 were there before" in text and text.endswith("  proofs/shots/index.html") and "\n  unchanged 1\n" in text


def test_watch_logs_files_read_from_the_working_copy(tmp_path):
    """The copies' sitecustomize seeds random and uuid4 and logs a file opened under the watched root."""
    hooks, root, log = tmp_path / "hooks", tmp_path / "repo", tmp_path / "read.log"
    hooks.mkdir()
    root.mkdir()
    (hooks / "sitecustomize.py").write_text(shots.SITECUSTOMIZE, encoding="utf-8")
    (root / "code.py").write_text("", encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(hooks), "QA_GATES_SHOTS_NOW": "0", "QA_GATES_SHOTS_WATCH": os.pathsep.join([str(root) + os.sep, str(log), str(root / "skip") + os.sep])}
    (root / "skip").mkdir()
    (root / "skip" / "own.py").write_text("", encoding="utf-8")
    code = f"import random, uuid; open({str(root / 'code.py')!r}).close(); open({str(root / 'skip' / 'own.py')!r}).close(); print(random.random(), uuid.uuid4())"
    first, second = (subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True).stdout for _ in range(2))
    assert first == second
    assert log.read_text(encoding="utf-8").splitlines() == [str(root / "code.py")] * 2
    side = shots.Side("old", root, env, tmp_path / "server.log")
    with pytest.raises(shots.Failure, match="the old copy read 1 files from the working copy"):
        shots.check_reads({"old": side})


def test_snapshot_copies_tracked_and_untracked_files_only(repo):
    """The new copy holds tracked and untracked files, not ignored ones or the output folder."""
    repo.write(".gitignore", "db.sqlite3\n")
    repo.write("app.py", "x = 1\n")
    repo.commit()
    repo.write("new.py", "y = 2\n")
    repo.write("db.sqlite3", "data")
    repo.write("proofs/shots/index.html", "old")
    shots.snapshot(repo.root, repo.root.parent / "copy", Path("proofs/shots"))
    copied = sorted(str(path.relative_to(repo.root.parent / "copy")) for path in (repo.root.parent / "copy").rglob("*") if path.is_file())
    assert copied == [".gitignore", "app.py", "new.py"]


def test_without_the_extra_it_says_what_to_install(monkeypatch, capsys):
    """Without playwright the command prints the install line and exits 2."""
    monkeypatch.setitem(sys.modules, "playwright", None)
    assert shots.run("main") == 2
    assert capsys.readouterr().err.strip() == shots.INSTALL


def test_shots_list_boundaries():
    """Width 200 passes and 199 stops; the serve command, a blast-radius table and a named links entry are read as written."""
    assert config.parse({"shots": {**LIST, "widths": [200]}}).shots.widths == (200,)
    with pytest.raises(ValueError, match="at least 200"):
        config.parse({"shots": {**LIST, "widths": [199]}})
    found = config.parse({"shots": LIST, "blast-radius": {"docs-source": "guide"}})
    assert found.shots.serve == LIST["serve"] and found.blast_radius["docs-source"] == "guide"
    with pytest.raises(ValueError, match="links takes no click or name"):
        config.parse({"shots": {**LIST, "pages": [{"links": "/", "name": "x"}]}})


def test_grouping_reach_on_both_axes():
    """The reach is GAP cells along rows and columns, from whichever cell the group starts."""
    gap = shots_compare.GAP
    for first, second in (((0, 10), (0, 10 + gap)), ((10, 0), (10 + gap, 0))):
        assert len(shots_compare.groups({first, second})) == 1
    for first, second in (((0, 10), (0, 11 + gap)), ((10, 0), (11 + gap, 0))):
        assert len(shots_compare.groups({first, second})) == 2


def test_frames_are_ordered_top_to_bottom():
    """A change high on the right comes before one low on the left."""
    assert shots_compare.frames(page(), painted(page(), (10, 500, 20, 510), (300, 10, 310, 20))) == [(300, 10, 310, 20), (10, 500, 20, 510)]


def test_a_grown_page_ignores_what_both_share():
    """A line both versions hold is not a change; the frame starts at the first row that really differs."""
    shared = painted(page(), (0, 100, 400, 101))
    longer = painted(page((400, 800)), (0, 100, 400, 101), (0, 300, 1, 301))
    assert shots_compare.grown(shared, longer) == (0, 300, 400, 800)


def test_crop_box_edges():
    """A wide frame at the left edge starts at 0, a tall one stops at the picture's bottom, a narrow one widens in whole pixels."""
    assert shots_compare.crop_box((0, 0, 1000, 20), (1440, 2000))[0] == 0
    assert shots_compare.crop_box((0, 500, 700, 990), (1440, 1000)) == (0, 452, 748, 1000)
    widened = shots_compare.crop_box((500, 400, 900, 450), (1440, 2000))
    assert widened == (380, 352, 1020, 592) and all(isinstance(value, int) for value in widened)


def red(image):
    """Return the box holding the pixels of image painted in MARK, or None."""
    return ImageChops.difference(image, Image.new("RGB", image.size, shots_compare.MARK)).convert("L").point(lambda value: 255 * (value == 0)).getbbox()


@pytest.mark.parametrize(("box", "drawn"), [
    ((40, 10, 60, 22), (40, 24, 60, 27)),  # a line two rows under, MARK_WIDTH thick
    ((50, 10, 51, 11), (44, 13, 56, 16)),  # a narrow change gets a line ARROW wide
    ((50, 10, 63, 22), (50, 24, 63, 27)),  # a wider one a line as wide as it
    ((40, 5, 60, 598), (35, 0, 60, 598)),  # as tall as the page: the line goes to its top row
    ((40, 100, 60, 132), (40, 134, 60, 137)),  # 2 * TILE tall: no bar
    ((40, 100, 60, 133), (35, 100, 60, 138)),  # taller: a bar left of it, down to the line
    ((40, 580, 60, 595), (40, 597, 60, 600)),  # the line still fits under it
    ((40, 580, 60, 596), (40, 575, 60, 578)),  # the line goes above it
    ((40, 550, 60, 600), (35, 545, 60, 600)),  # a tall change on the last rows: line above, bar down to its bottom
    ((5, 100, 35, 150), (0, 100, 35, 155)),  # room for the bar on the left
    ((4, 100, 34, 150), (4, 100, 39, 155)),  # no room: the bar goes right
    ((100, 50, 200, 50), (85, 44, 98, 57)),  # an empty box: an arrow pointing right at its row
    ((16, 50, 200, 50), (1, 44, 14, 57)),
    ((15, 50, 200, 50), (203, 44, 216, 57)),  # no room on the left: the arrow points left from the right
])
def test_the_mark_lies_under_and_beside_the_change_not_on_it(box, drawn):
    """The mark covers no pixel of the box: a line under it, a bar beside a tall one, an arrow at an empty one."""
    marked = shots_compare.marked(page(), [box])
    assert red(marked) == drawn
    if box[3] > box[1]:
        assert red(marked.crop(box)) is None


def test_each_box_gets_its_mark():
    """An arrow at an empty box and a line under the box after it: every box in the list is marked."""
    marked = shots_compare.marked(page(), [(100, 50, 200, 50), (100, 100, 200, 110)])
    assert red(marked.crop((0, 0, 400, 80))) == (85, 44, 98, 57) and red(marked.crop((0, 80, 400, 200))) == (100, 32, 200, 35)


def test_the_bar_runs_beside_the_change():
    """The bar of a tall change is MARK_WIDTH wide, two pixels from its left edge, and stops at the line under it."""
    marked = shots_compare.marked(page(), [(40, 100, 60, 150)])
    assert red(marked.crop((0, 100, 40, 152))) == (35, 0, 38, 52)


def banded(height, offset=0, inserted=0):
    """Return a 300 px wide page of rows that each hold their own grey, starting at offset, with an inserted red block above them."""
    image = page((300, height))
    draw = ImageDraw.Draw(image)
    for row in range(200):
        draw.line((0, offset + inserted + row, 299, offset + inserted + row), fill=(row, 255 - row, row // 2))
    if inserted:
        draw.rectangle((0, offset, 299, offset + inserted - 1), fill=(200, 0, 0))
    return image


def test_a_vertical_move_is_cut_out_of_the_frame():
    """A block inserted above moving rows keeps its frame; the moved rows below are not framed and the move is counted."""
    before, after = banded(600, offset=100), banded(600, offset=100, inserted=40)
    box, = shots_compare.frames(before, after)
    assert box == (0, 100, 300, 340)
    assert shots_compare.moves(before, after, [box]) == [((0, 100, 300, 100), (0, 100, 300, 140), 40)]


def test_a_page_that_grew_by_an_insert_frames_the_insert_only():
    """On a page that grew, the frame stops where the old rows continue lower down."""
    before, after = banded(400, offset=100), banded(440, offset=100, inserted=40)
    box, = shots_compare.frames(before, after)
    assert shots_compare.moves(before, after, [box]) == [((0, 100, 300, 100), (0, 100, 300, 140), 40)]


def test_without_a_move_the_frame_stays():
    """A change with no moved rows below keeps its whole box and a move of 0."""
    before, after = page(), painted(page(), (40, 50, 90, 70))
    assert shots_compare.moves(before, after, [(40, 50, 90, 70)]) == [((40, 50, 90, 70), (40, 50, 90, 70), 0)]


def test_the_part_past_the_shorter_picture_is_gray():
    """A crop reaching past the end of the shorter picture shows the page's light gray, not black."""
    before, after = page((300, 300)), painted(page((300, 500)), (0, 400, 300, 420))
    left, _, _ = shots_compare.crops(before, after, shots_compare.moves(before, after, shots_compare.frames(before, after)))[0]
    assert left.getpixel((left.width // 2, left.height - 2)) == shots_compare.GRAY


class Camera:
    """A stand-in camera: writes a blank picture and returns the Shot listed for the side's port."""

    def __init__(self, shots_by_url):
        self.shots_by_url = shots_by_url

    def shoot(self, url, screen, target, state=None):
        page().save(target)
        return self.shots_by_url[url]


def test_a_page_that_answered_404_before_is_a_new_screen(tmp_path):
    """404 on the old version and 200 on the new gives a new screen, without a before picture."""
    sides = {name: shots.Side(name, tmp_path, {}, tmp_path / "log", port) for name, port in (("old", 1), ("new", 2))}
    camera = Camera({"http://127.0.0.1:1": Shot(404), "http://127.0.0.1:2": Shot(200)})
    assert shots.photograph(camera, sides, SCREEN, tmp_path, {}).state == "new screen"
    camera = Camera({"http://127.0.0.1:1": Shot(200), "http://127.0.0.1:2": Shot(404)})
    assert shots.photograph(camera, sides, SCREEN, tmp_path, {}).state == "unchanged"


def test_the_copies_clock_stands_still(tmp_path):
    """datetime.now, utcnow, today and date.today give the run's start; real datetimes still pass isinstance."""
    (tmp_path / "sitecustomize.py").write_text(shots.SITECUSTOMIZE, encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(tmp_path), "QA_GATES_SHOTS_NOW": "1798560000",
           "QA_GATES_SHOTS_WATCH": os.pathsep.join([str(tmp_path / "none") + os.sep, str(tmp_path / "log")])}
    code = ("import datetime, time; from datetime import date, datetime as dt, timezone; time.sleep(1.1); "
            "print(dt.now(timezone.utc).isoformat(), dt.utcnow().isoformat(), date.today() == dt.today().date(), "
            "isinstance(dt.fromtimestamp(0), dt), isinstance(dt.fromtimestamp(0), date))")
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True).stdout.split()
    assert out == ["2026-12-29T16:00:00+00:00", "2026-12-29T16:00:00", "True", "True", "True"]


def test_a_fixed_sidebar_and_a_change_inside_the_moved_rows():
    """A column that stays put is left out of the move; each change inside the moved part gets a frame tight to its columns."""
    before = painted(banded(600, offset=100), (0, 0, 40, 600), color=(20, 20, 60))
    after = painted(banded(600, offset=100, inserted=40), (0, 0, 40, 600), (200, 220, 260, 240), (100, 310, 130, 320), color=(20, 20, 60))
    assert shots_compare.moves(before, after, shots_compare.frames(before, after)) == [
        ((40, 100, 300, 100), (40, 100, 300, 140), 40), ((200, 180, 260, 200), (200, 220, 260, 240), 40), ((100, 270, 130, 280), (100, 310, 130, 320), 40)]


def test_a_fixed_sidebar_on_a_page_that_grew():
    """On a longer page the sidebar column that stays put is still left out of the move."""
    before = painted(banded(400, offset=100), (0, 0, 40, 400), color=(20, 20, 60))
    after = painted(banded(440, offset=100, inserted=40), (0, 0, 40, 440), color=(20, 20, 60))
    assert shots_compare.moves(before, after, shots_compare.frames(before, after)) == [((40, 100, 300, 100), (40, 100, 300, 140), 40)]


def test_a_crop_below_a_long_move_holds_both_marks():
    """After a move of 100 rows the before crop still starts above the before frame."""
    before, after = banded(800, offset=100), painted(banded(800, offset=100, inserted=100), (100, 300, 130, 310))
    changes = shots_compare.moves(before, after, shots_compare.frames(before, after))
    old_box, new_box, dy = changes[-1]
    assert dy == 100 and old_box[1] == 200 and new_box[1] == 300
    left, _, _ = shots_compare.crops(before, after, changes[-1:])[0]
    assert shots_compare.MARK in {color for _, color in left.getcolors(100_000)}


def test_the_shots_command_is_listed_with_its_help(monkeypatch, capsys):
    """qa-gates --help lists the shots command and says the changed screens come marked."""
    monkeypatch.setenv("COLUMNS", "200")
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    assert "shots before and after pictures of the screens in [tool.qa-gates.shots], changed ones marked" in " ".join(capsys.readouterr().out.split())


def test_a_screen_whose_pictures_cannot_be_saved_fails_alone(tmp_path):
    """A screen whose picture cannot be read is failed with the error named; the other screens and every output file stay."""
    for name in "abcd":
        (tmp_path / name).mkdir()
    results = [result("changed", tmp_path / name, [(40, 50, 90, 70)]) for name in "abcd"]
    for found, name in zip(results[1:3], ("/broken/", "/lost/")):
        found.screen = shots.Screen(name, name, 390)
        found.files["old"].write_bytes(b"not a picture")
    out = tmp_path / "out"
    written = shots_page.write(out, results, INFO)
    errors = [found.error for found in results]
    assert [found.state for found in results] == ["changed", "failed", "failed", "changed"]
    assert errors[1].startswith("its pictures could not be saved: UnidentifiedImageError: cannot identify image file")
    assert sorted({path.name[:2] for path in (out / "img").iterdir()}) == ["01", "04"] and [path.name for path in written][-2:] == ["proof.md", "shots.json"]
    proof, html = (out / "proof.md").read_text(), (out / "index.html").read_text()
    assert (out / "sheet.png").exists() and "**2. /dashboard/ at 390 px, ar**" in proof
    assert f"**Failed: /broken/ at 390 px**: {errors[1]}\n\n**Failed: /lost/ at 390 px**: {errors[2]}\n" in proof
    assert f'<ul class="plain"><li>/broken/ at 390 px: {escape(errors[1])}</li><li>/lost/ at 390 px: {escape(errors[2])}</li></ul>' in html
    assert ('<ul class="counts"><li><b>4</b>screens</li><li><b>2</b>changed</li><li><b>0</b>new screens</li><li><b>0</b>new problems</li>'
            "<li><b>0</b>not steady</li><li><b>2</b>failed</li><li><b>0</b>unchanged</li></ul>") in html
    screens = json.loads((out / "shots.json").read_text())["screens"]
    assert [screen["error"] for screen in screens] == errors and screens[1]["status"] == {"old": 200, "new": 200}
    assert f"  failed 2: /broken/ at 390 px ({errors[1]}), /lost/ at 390 px ({errors[2]})" in shots.summary(results, INFO, 1, written)


class Takes:
    """A camera that saves the picture listed for each (side, second take), or returns the error listed instead."""

    def __init__(self, pictures):
        self.pictures = pictures

    def shoot(self, url, screen, target, state=None):
        picture = self.pictures["old" if url.endswith(":1") else "new", "-again" in target.name]
        if isinstance(picture, str):
            return Shot(error=picture)
        picture.save(target)
        return Shot(200)


def test_a_side_that_cannot_be_opened_again_fails_the_screen(tmp_path):
    """A screen that differs is failed when one side's second take fails, not steady when it differs, changed when both repeat."""
    sides = {name: shots.Side(name, tmp_path, {}, tmp_path / "log", port) for name, port in (("old", 1), ("new", 2))}
    old, new = page(), painted(page(), (5, 5, 50, 50))
    found = shots.photograph(Takes({("old", False): old, ("new", False): new, ("old", True): "Timeout 30000ms exceeded.", ("new", True): new}),
                             sides, SCREEN, tmp_path, {})
    assert (found.state, found.error) == ("failed", "the old version could not be opened again: Timeout 30000ms exceeded.")
    assert (found.screen, found.old.status, found.new.status, sorted(found.files)) == (SCREEN, 200, 200, ["new", "old"])
    found = shots.photograph(Takes({("old", False): old, ("new", False): "Timeout"}), sides, SCREEN, tmp_path, {})
    assert (found.state, found.error, found.screen, found.old.status, found.new.error) == ("failed", "the new version could not be opened: Timeout", SCREEN, 200, "Timeout")
    assert sorted(found.files) == ["new", "old"]
    flaky = painted(old, (100, 100, 120, 120)).convert("RGBA")
    found = shots.photograph(Takes({("old", False): old, ("new", False): new, ("old", True): flaky, ("new", True): "Timeout"}), sides, SCREEN, tmp_path, {})
    assert (found.state, found.error) == ("failed", "the new version could not be opened again: Timeout")
    found = shots.photograph(Takes({("old", False): old, ("new", False): new, ("old", True): flaky, ("new", True): new}), sides, SCREEN, tmp_path, {})
    assert (found.state, found.unsteady, found.boxes, found.files["again"].name) == ("not steady", "old", [(100, 100, 120, 120)], "dashboard-390-ar-old-again.png")
    found = shots.photograph(Takes({("old", False): old, ("new", False): new, ("old", True): old.convert("RGBA"), ("new", True): new}), sides, SCREEN, tmp_path, {})
    assert (found.state, found.boxes, found.error) == ("changed", [(5, 5, 50, 50)], "")
