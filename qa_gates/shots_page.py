"""The output folder of `qa-gates shots`: index.html, sheet.png, proof.md, shots.json, and publishing proof.md's pictures."""

import json
import os
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from html import escape
from pathlib import Path

from PIL import Image

from . import shots_compare as compare
from .shots import result_problems

STYLE = """
:root{color-scheme:light;--ink:#1f2328;--muted:#59636e;--line:#d1d9e0;--bg:#f6f8fa;--new:#b42318;--newbg:#fee4e2}
*{box-sizing:border-box}
body{margin:0;font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--ink);background:var(--bg)}
main{max-width:1640px;margin:0 auto;padding:28px 24px 64px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:20px;margin:36px 0 12px}h3{font-size:17px;margin:0 0 2px}
.meta,.note{color:var(--muted);margin:0 0 12px}code{font-size:13px;background:#eef1f4;padding:1px 5px;border-radius:4px}
.counts{display:flex;flex-wrap:wrap;gap:10px;list-style:none;margin:18px 0 8px;padding:0}
.counts li{background:#fff;border:1px solid var(--line);border-radius:8px;padding:8px 14px;min-width:110px}
.counts b{display:block;font-size:22px;line-height:1.2}
.screen{background:#fff;border:1px solid var(--line);border-radius:10px;padding:16px 16px 12px;margin:0 0 22px}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:14px;direction:ltr;margin-top:12px}
figure{margin:0;min-width:0}figcaption{font-size:12px;font-weight:600;letter-spacing:.05em;text-transform:uppercase;color:var(--muted);margin:0 0 4px}
img{display:block;max-width:100%;height:auto;border:1px solid var(--line);background:#fff}
details{margin-top:12px}summary{cursor:pointer;color:var(--muted)}
.full img{max-height:none}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;background:#fff;font-size:14px}
th,td{border:1px solid var(--line);padding:6px 9px;text-align:left;vertical-align:top;overflow-wrap:anywhere}
th{background:#eef1f4}
.tag{display:inline-block;padding:0 8px;border-radius:999px;font-size:12px;font-weight:600;white-space:nowrap;background:#eef1f4;color:var(--muted)}
.tag.new{background:var(--newbg);color:var(--new)}
ul.plain{margin:0;padding-left:20px}
@media (max-width:720px){main{padding:18px 12px 48px}.pair{grid-template-columns:1fr}h1{font-size:22px}}
"""
OWN = ("index.html", "proof.md", "shots.json")
TAGS = {True: '<span class="tag new">new</span>', False: '<span class="tag">was there before</span>'}


def write(output, results, info, publish=False):
    """Write the output folder for results and return the paths written; publish pushes proof.md's pictures first."""
    output.mkdir(parents=True, exist_ok=True)
    for old in [*output.glob("sheet*.png"), *output.glob("img/*.png"), *(output / name for name in OWN)]:
        old.unlink(missing_ok=True)
    (output / "img").mkdir(exist_ok=True)
    order = ("changed", "new screen", "not steady")
    pictured, saved = [], []
    for result in sorted((result for result in results if result.state in order), key=lambda result: order.index(result.state)):
        try:
            saved.append(save(output, len(saved) + 1, result))
            pictured.append(result)
        except Exception as error:  # the screen is listed as failed, the other screens are kept
            for path in (output / "img").glob(f"{len(saved) + 1:02d}-{result.screen.key}-*.png"):
                path.unlink()
            result.state, result.error = "failed", f"its pictures could not be saved: {type(error).__name__}: {error}"
    shown = [result for result in pictured if result.state != "not steady"]
    pictures = saved[:len(shown)]
    sheets = compare.sheets([(f"{number}. {result.screen.title}", Image.open(output / files["pair"]))
                             for number, (result, files) in enumerate(zip(shown, pictures), start=1)])
    names = ["sheet.png"] if len(sheets) == 1 else [f"sheet-{number}.png" for number in range(1, len(sheets) + 1)]
    for name, sheet in zip(names, sheets):
        sheet.save(output / name, optimize=True)
    links = {files["pair"]: files["pair"] for files in pictures}
    problems = [(result, problem) for result in results for problem in result_problems(result)]
    (output / "index.html").write_text(page(results, pictured, saved, problems, info, sheets=names), encoding="utf-8")
    (output / "proof.md").write_text(proof(results, shown, pictures, problems, info, links=links), encoding="utf-8")
    (output / "shots.json").write_text(json.dumps(record(results, saved, pictured, info), indent=1, ensure_ascii=False), encoding="utf-8")
    if publish:
        links = push(output, list(links), info["root"])
        (output / "proof.md").write_text(proof(results, shown, pictures, problems, info, links=links), encoding="utf-8")
    return [output / "index.html", *(output / name for name in names), output / "proof.md", output / "shots.json"]


def save(output, number, result):
    """Save the pictures of one shown screen under img/ and return their names relative to output."""
    stem = f"img/{number:02d}-{result.screen.key}"
    after = Image.open(result.files["new"]).convert("RGB")
    if result.state == "new screen":
        after.save(output / f"{stem}-after.png", optimize=True)
        top = after.crop((0, 0, after.width, min(after.height, compare.MAX_CROP_HEIGHT)))
        compare.stack([compare.label("New screen, no before", top.width), top], gap=0).save(output / f"{stem}-pair.png", optimize=True)
        return {"after": f"{stem}-after.png", "pair": f"{stem}-pair.png", "crops": []}
    labels = ("First take", "Second take") if result.state == "not steady" else ("Before", "After")
    if result.state == "not steady":
        before, after = (Image.open(result.files[name]).convert("RGB") for name in (result.unsteady, "again"))
    else:
        before = Image.open(result.files["old"]).convert("RGB")
    names = {"before": f"{stem}-before.png", "after": f"{stem}-after.png", "pair": f"{stem}-pair.png", "crops": [], "labels": labels}
    changes = compare.moves(before, after, result.boxes)
    compare.marked(before, [change[0] for change in changes]).save(output / names["before"], optimize=True)
    compare.marked(after, [change[1] for change in changes]).save(output / names["after"], optimize=True)
    rows = []
    for index, (left, right, group) in enumerate(compare.crops(before, after, changes), start=1):
        crop = (f"{stem}-change-{index}-before.png", f"{stem}-change-{index}-after.png")
        left.save(output / crop[0], optimize=True)
        right.save(output / crop[1], optimize=True)
        box, dy = compare.union(change[1] for change in group), next((change[2] for change in reversed(group) if change[2]), 0)
        marks = f"{len(group)} marks, " if len(group) > 1 else ""
        moved = f"the rest moved {'down' if dy > 0 else 'up'} by {abs(dy)} px" if dy else ""
        names["crops"].append((*crop, f"{marks}x {box[0]} to {box[2]}, y {box[1]} to {box[3]}", moved))
        rows.append(compare.side_by_side(left, right, labels=labels))
    compare.stack(rows).save(output / names["pair"], optimize=True)
    return names


def figure(caption, src, alt):
    """Return an HTML figure holding one picture that opens full size when tapped."""
    return f'<figure><figcaption>{caption}</figcaption><a href="{escape(src)}"><img src="{escape(src)}" alt="{escape(alt)}" loading="lazy"></a></figure>'


def screen_section(number, result, files):
    """Return the HTML section of one changed or new screen: each change before and after, then the full pages."""
    screen, places = result.screen, len(files["crops"])
    what = {"new screen": "new screen, no before", "not steady": f"the {result.unsteady} version differed from itself in {places} place{'s' * (places != 1)}"}.get(
        result.state, f"{places} place{'s' * (places != 1)} changed")
    first, second = files.get("labels", ("Before", "After"))
    parts = [f'<section class="screen" id="s{number}"><h3>{number}. {escape(screen.title)}</h3>',
             f'<p class="note"><code>{escape(screen.path)}</code>{" after clicking " + escape(", ".join(screen.click)) if screen.click else ""}, {what}</p>']
    for index, (left, right, place, moved) in enumerate(files["crops"], start=1):
        parts.append(f'<p class="note">Change {index}: {escape(", ".join(filter(None, (place, moved))))}</p><div class="pair">{figure(first, left, f"{screen.title} {first}")}'
                     f'{figure(second, right, f"{screen.title} {second}")}</div>')
    if result.state == "new screen":
        parts.append(f'<div class="pair">{figure("After", files["after"], screen.title)}</div>')
    else:
        parts.append(f'<details class="full"><summary>Full pages, changes marked</summary><div class="pair">'
                     f'{figure(first, files["before"], f"{screen.title} {first}")}{figure(second, files["after"], f"{screen.title} {second}")}</div></details>')
    return "".join(parts) + "</section>"


def page(results, shown, pictures, problems, info, *, sheets):
    """Return index.html: counts, changed screens, problems, screens that were not steady, then the unchanged count."""
    by_state = {state: [result for result in results if result.state == state] for state in ("changed", "new screen", "not steady", "failed", "unchanged")}
    new = sum(problem["new"] for _, problem in problems)
    counts = [("screens", len(results)), ("changed", len(by_state["changed"])), ("new screens", len(by_state["new screen"])),
              ("new problems", new), ("not steady", len(by_state["not steady"])), ("failed", len(by_state["failed"])), ("unchanged", len(by_state["unchanged"]))]
    body = [f"<h1>Screens before and after</h1><p class=\"meta\">{escape(meta(info))}</p>",
            '<ul class="counts">' + "".join(f"<li><b>{value}</b>{label}</li>" for label, value in counts) + "</ul>",
            '<p class="note">One picture of every change: ' + (", ".join(f'<a href="{escape(name)}">{escape(name)}</a>' for name in sheets) or "none") + ".</p>",
            "<h2>Changed screens</h2><p class=\"note\">A red line under a change marks it, with a bar down its left side when it is "
            "taller than 32 px. A red arrow on one side shows where the other side added or removed something.</p>" if shown else "<h2>Changed screens</h2><p>None: every screen looks the same before and after.</p>"]
    sections = [screen_section(number, result, files) for number, (result, files) in enumerate(zip(shown, pictures), start=1)]
    body += [section for result, section in zip(shown, sections) if result.state != "not steady"]
    body.append(problem_table(problems))
    if by_state["failed"]:
        items = "".join(f"<li>{escape(result.screen.title)}: {escape(result.error)}</li>" for result in by_state["failed"])
        body.append(f'<h2>Failed</h2><p class="note">These screens have no pictures.</p><ul class="plain">{items}</ul>')
    if by_state["not steady"]:
        body.append('<h2>Not steady</h2><p class="note">These screens differed from themselves when taken twice, '
                    "so a difference there proves nothing. The red mark shows where.</p>")
        body += [section for result, section in zip(shown, sections) if result.state == "not steady"]
    unchanged = "".join(f"<li>{escape(result.screen.title)}</li>" for result in by_state["unchanged"])
    body.append(f"<h2>Unchanged</h2><p>{len(by_state['unchanged'])} screens look the same before and after, pixel for pixel.</p>"
                f"<details><summary>List them</summary><ul class=\"plain\">{unchanged}</ul></details>")
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>Screens before and after</title><style>{STYLE}</style></head><body><main>{''.join(body)}</main></body></html>\n")


def problem_table(problems):
    """Return the HTML problems section: one row per problem of the new version, marked new or there before."""
    if not problems:
        return "<h2>Problems</h2><p>None on the new version: no status 400 and up, script error, failed request or sideways scrolling.</p>"
    rows = "".join(f"<tr><td>{escape(result.screen.title)}</td><td>{escape(problem['kind'])}</td><td>{escape(problem['detail'])}</td>"
                   f"<td>{TAGS[problem['new']]}</td></tr>"
                   for result, problem in sorted(problems, key=lambda item: not item[1]["new"]))
    return ('<h2>Problems on the new version</h2><div class="scroll"><table><thead><tr><th>Screen</th><th>Problem</th><th>Detail</th>'
            f"<th>Since</th></tr></thead><tbody>{rows}</tbody></table></div>")


def meta(info):
    """Return the line naming the base, the head, the date and the seconds taken."""
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return f"{info['base_ref']} ({info['base'][:12]}) against the working copy at {info['head'][:12]}, {day}, {info['seconds']} s"


def proof(results, shown, pictures, problems, info, *, links):
    """Return the pull request's Proof section: the counts, then one captioned before-and-after picture per changed screen."""
    pages = len({result.screen.name for result in results})
    widths = " and ".join(str(width) for width in info["widths"])
    changed = sum(result.state == "changed" for result in results)
    new = [item for item in problems if item[1]["new"]]
    lines = ["## Proof", "", f"Before and after pictures by `qa-gates shots --base {info['base_ref']}`: {len(results)} screens "
             f"({pages} pages at {widths} px), {changed} changed, {sum(r.state == 'unchanged' for r in results)} unchanged, "
             f"{len(new)} new problems.", ""]
    for number, (result, files) in enumerate(zip(shown, pictures), start=1):
        moved = "; ".join(crop[3] for crop in files["crops"] if crop[3])
        what = "new screen" if result.state == "new screen" else "before on the left, after on the right, each change marked in red" + (f"; {moved}" if moved else "")
        lines += [f"**{number}. {result.screen.title}**: {what}.", "", f"![{result.screen.title}, before and after]({links[files['pair']]})", ""]
    lines += [line for result in results if result.state == "failed" for line in (f"**Failed: {result.screen.title}**: {result.error}", "")]
    if new:
        lines += ["| Screen | New problem | Detail |", "|---|---|---|"]
        lines += [f"| {result.screen.title} | {problem['kind']} | {problem['detail'].replace('|', '/')} |" for result, problem in new]
    return "\n".join(lines).rstrip() + "\n"


def record(results, pictures, shown, info):
    """Return the shots.json content: the run and every screen with its state, frames, problems and pictures."""
    files = {id(result): names for result, names in zip(shown, pictures)}
    return {**info, "screens": [{
        "name": result.screen.name, "path": result.screen.path, "width": result.screen.width, "language": result.screen.language,
        "click": list(result.screen.click), "state": result.state, "frames": [list(box) for box in result.boxes],
        "status": {"old": result.old.status, "new": result.new.status}, "problems": result_problems(result), "error": result.error,
        "pictures": files.get(id(result), {}),
    } for result in results]}


def push(output, files, root):
    """Push files (relative to output) to the branch <current branch>-proofs on GitHub; return {file: URL}, each checked to answer 200."""
    def run(*args, env=None):
        """Run git in root and return its stdout."""
        return subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, check=True, env=env).stdout.strip()

    branch, head = run("rev-parse", "--abbrev-ref", "HEAD"), run("rev-parse", "--short=12", "HEAD")
    found = re.search(r"github\.com[:/]([^/]+)/(.+?)(?:\.git)?$", run("remote", "get-url", "origin"))
    if branch == "HEAD" or not found:
        raise SystemExit("qa-gates shots --publish needs a checked-out branch and an origin on github.com")
    target, folder = f"{branch}-proofs", f"shots/{head}"
    parent = run("ls-remote", "origin", f"refs/heads/{target}").split("\t")[0]
    with tempfile.TemporaryDirectory() as temp:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(temp, "index"))}
        if parent:
            run("fetch", "--quiet", "origin", target)
            run("read-tree", parent, env=env)
        for name in files:
            blob = run("hash-object", "-w", str((output / name).resolve()))
            run("update-index", "--add", "--cacheinfo", f"100644,{blob},{folder}/{name}", env=env)
        tree = run("write-tree", env=env)
        commit = run("commit-tree", tree, *(["-p", parent] if parent else []), "-m", f"qa-gates shots pictures of {head}")
    run("push", "--quiet", "origin", f"{commit}:refs/heads/{target}")
    links = {name: f"https://github.com/{found[1]}/{found[2]}/blob/{target}/{folder}/{name}?raw=true" for name in files}
    for link in links.values():
        answers(link)
    return links


def answers(link, tries=6):
    """Return when link answers 200; raise SystemExit naming it after tries attempts two seconds apart."""
    for _ in range(tries):
        try:
            with urllib.request.urlopen(link, timeout=20) as response:
                if response.status == 200:
                    return
        except urllib.error.URLError:
            pass
        time.sleep(2)
    raise SystemExit(f"qa-gates shots --publish: {link} does not answer 200")
